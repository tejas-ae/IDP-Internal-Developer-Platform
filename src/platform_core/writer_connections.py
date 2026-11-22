"""Construct frozen original operator clients and inspect existing connections.

The preview performs fixed reads. It cannot issue grants, reserve an action,
dispatch a workflow, install a secret or change the selected resources.
"""

import configparser
import hashlib
import os
import re
import ssl
import stat
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import boto3
import certifi
from botocore import session as botocore_session
from botocore.config import Config
from botocore.credentials import Credentials

from platform_core.deletion_inventory import require
from platform_core.writer_context import OWNER_ID, REPOSITORY, REPOSITORY_ID
from platform_core.writer_delivery import PrivateGithubDelivery, frozen_s3
from platform_core.writer_mailbox import quiet_http
from platform_core.writer_operator import RetainedWriterSelection, _private_json

REGION = "us-east-1"
CLUSTER = "idp-development"
POD_IDENTITY_ADDON = "eks-pod-identity-agent"
ENDPOINTS = {
    "sts": "https://sts.us-east-1.amazonaws.com",
    "s3": "https://s3.us-east-1.amazonaws.com",
    "eks": "https://eks.us-east-1.amazonaws.com",
}
READS = {
    "sts": {"get_caller_identity"},
    "s3": {
        "get_bucket_location",
        "get_bucket_versioning",
        "get_bucket_encryption",
        "get_public_access_block",
        "get_bucket_ownership_controls",
    },
    "eks": {"describe_cluster", "describe_addon", "describe_update"},
}


def _credentials_bytes(path):
    require(path.is_absolute() and path.resolve() == path, "writer_connection_original_credentials")
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(descriptor, "rb") as handle:
        before = os.fstat(handle.fileno())
        require(
            stat.S_ISREG(before.st_mode)
            and before.st_uid == os.getuid()
            and before.st_nlink == 1
            and stat.S_IMODE(before.st_mode) in {0o400, 0o600}
            and 0 < before.st_size <= 1048576,
            "writer_connection_private_credentials",
        )
        raw = handle.read(1048577)
        after = os.fstat(handle.fileno())
    attrs = ("st_dev", "st_ino", "st_mode", "st_uid", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns")
    require(
        all(getattr(before, k) == getattr(after, k) for k in attrs) and len(raw) == after.st_size,
        "writer_connection_credentials_changed",
    )
    return raw, tuple(getattr(after, k) for k in attrs)


class RetainedAwsIdentity:
    """Read the existing named static profile; bypass provider discovery/refresh."""

    def __init__(self, selection):
        require(isinstance(selection, RetainedWriterSelection), "writer_connection_original_selection")
        self.selection = selection
        self.credentials_path = Path.home() / ".aws/credentials"
        override = os.environ.get("AWS_SHARED_CREDENTIALS_FILE")
        require(
            not override or Path(override).expanduser() == self.credentials_path,
            "writer_connection_original_credentials",
        )
        self.context, self.foundation, self.inputs = self._inputs()
        account = self.context.get("account_id")
        require(
            isinstance(account, str)
            and re.fullmatch(r"[0-9]{12}", account)
            and self.foundation.get("account_id") == account
            and self.context.get("region") == self.foundation.get("region") == REGION
            and self.context.get("principal_type") == "user"
            and isinstance(self.context.get("principal_arn"), str)
            and re.fullmatch(
                rf"arn:aws:iam::{account}:user/[A-Za-z0-9+=,.@_/-]+", self.context["principal_arn"]
            )
            and isinstance(self.context.get("profile"), str)
            and bool(self.context["profile"])
            and isinstance(self.foundation.get("state_bucket_name"), str)
            and re.fullmatch(r"idp-state-[a-z0-9]{12,40}", self.foundation["state_bucket_name"]),
            "writer_connection_retained_identity",
        )
        raw, self.file_identity = _credentials_bytes(self.credentials_path)
        self.private_digest = hashlib.sha256(raw).digest()
        parser = configparser.RawConfigParser(strict=True)
        parser.read_string(raw.decode("utf-8"))
        require(not parser.defaults(), "writer_connection_no_credential_defaults")
        profile = self.context["profile"]
        require(parser.has_section(profile), "writer_connection_retained_profile")
        values = dict(parser[profile])
        require(
            set(values) == {"aws_access_key_id", "aws_secret_access_key"}
            and re.fullmatch(r"AKIA[A-Z0-9]{16}", values["aws_access_key_id"])
            and re.fullmatch(r"[A-Za-z0-9/+=]{40}", values["aws_secret_access_key"]),
            "writer_connection_static_credentials_required",
        )
        self._credentials = Credentials(values["aws_access_key_id"], values["aws_secret_access_key"])
        self.current()

    def __repr__(self):
        return "RetainedAwsIdentity(frozen_static_profile=True)"

    def _inputs(self):
        self.selection.current()
        private = self.selection.root / ".local/cloud"
        context, context_hash = _private_json(private / "context.json")
        foundation, foundation_hash = _private_json(private / "bootstrap.tfvars.json")
        return context, foundation, (context_hash, foundation_hash)

    def current(self):
        context, foundation, inputs = self._inputs()
        raw, identity = _credentials_bytes(self.credentials_path)
        require(
            context == self.context
            and foundation == self.foundation
            and inputs == self.inputs
            and identity == self.file_identity
            and hashlib.sha256(raw).digest() == self.private_digest,
            "writer_connection_original_inputs_changed",
        )

    def client(self, service):
        return self._client(service, read_timeout=5)

    def addon_update_client(self):
        """Wait for one EKS update reply without changing ordinary read bounds."""
        return self._client("eks", read_timeout=30)

    def _client(self, service, *, read_timeout):
        require(service in ENDPOINTS, "writer_connection_fixed_service")
        quiet_http()
        require(
            not os.environ.get("SSLKEYLOGFILE") and not os.environ.get("AWS_DATA_PATH"),
            "writer_connection_ambient_sdk_instrumentation",
        )
        self.current()
        credentials = self._credentials.get_frozen_credentials()
        session = botocore_session.Session()
        session.get_component("config_store").set_config_variable("profile", None)
        session.set_config_variable("config_file", os.devnull)
        session.set_config_variable("credentials_file", os.devnull)
        client = boto3.Session(
            botocore_session=session,
            aws_access_key_id=credentials.access_key,
            aws_secret_access_key=credentials.secret_key,
            region_name=REGION,
        ).client(
            service,
            endpoint_url=ENDPOINTS[service],
            verify=True,
            config=Config(
                signature_version="s3v4" if service == "s3" else "v4",
                s3={"addressing_style": "virtual"} if service == "s3" else None,
                retries={"total_max_attempts": 1, "mode": "standard"},
                proxies={},
                connect_timeout=3,
                read_timeout=read_timeout,
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )
        # Keep explicit hostname verification in the pinned SDK's private pool.
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_verify_locations(cafile=certifi.where())
        client._endpoint.http_session._manager.connection_pool_kw["ssl_context"] = context
        self.current()
        if service == "s3":
            frozen_s3(client)
        return client


class OriginalAwsReads:
    """Share fixed original-account reads without requiring a GitHub connection."""

    def __init__(self, identity, *, services=tuple(ENDPOINTS)):
        require(
            isinstance(identity, RetainedAwsIdentity)
            and isinstance(services, tuple)
            and bool(services)
            and len(set(services)) == len(services)
            and set(services) <= set(ENDPOINTS),
            "writer_connection_trusted_clients",
        )
        self.identity = identity
        self.clients = {}
        try:
            for service in services:
                self.clients[service] = identity.client(service)
        except Exception:
            self.close()
            raise
        self.requests = 0

    def _call(self, service, method, **kwargs):
        describe_update = (service, method) == ("eks", "describe_update")
        update_id = kwargs.get("updateId") if describe_update else None
        if describe_update:
            require(
                type(update_id) is str and re.fullmatch(r"[a-zA-Z0-9-]{1,128}", update_id),
                "writer_connection_fixed_eks_update",
            )
        expected = (
            {"name": CLUSTER, "addonName": POD_IDENTITY_ADDON, "updateId": update_id}
            if describe_update
            else {
                "Bucket": self.identity.foundation["state_bucket_name"],
                "ExpectedBucketOwner": self.identity.context["account_id"],
            }
            if service == "s3"
            else {"clusterName": CLUSTER, "addonName": POD_IDENTITY_ADDON}
            if method == "describe_addon" and service == "eks"
            else {"name": CLUSTER}
            if service == "eks"
            else {}
        )
        require(
            service in READS and method in READS[service] and kwargs == expected,
            "writer_connection_fixed_read",
        )
        quiet_http()
        self.identity.current()
        client = self.clients[service]
        operation = client.meta.method_to_api_mapping[method]
        event = f"before-send.{client.meta.service_model.service_id.hyphenize()}.{operation}"
        sent = False

        def check(request, **_):
            nonlocal sent
            quiet_http()
            self.identity.current()
            credentials = client._request_signer._credentials
            original = self.identity._credentials
            config = client.meta.config
            context = client._endpoint.http_session._manager.connection_pool_kw["ssl_context"]
            host = urlsplit(ENDPOINTS[service]).hostname
            path = None
            if service == "s3":
                bucket = self.identity.foundation["state_bucket_name"]
                # This pinned SDK deliberately uses path style for bucket location.
                if method == "get_bucket_location":
                    path = "/" + bucket
                else:
                    host = bucket + "." + host
                    path = "/"
                frozen_s3(client)
            elif service == "eks":
                path = "/clusters/" + CLUSTER
                if method == "describe_addon":
                    path += "/addons/" + POD_IDENTITY_ADDON
                elif describe_update:
                    path += "/updates/" + update_id
            address = urlsplit(request.url)
            require(
                not sent
                and client.meta.endpoint_url == ENDPOINTS[service]
                and client._endpoint.host == ENDPOINTS[service]
                and client.meta.region_name == REGION
                and type(credentials) is Credentials
                and credentials.get_frozen_credentials() == original.get_frozen_credentials()
                and config.retries.get("total_max_attempts") == 1
                and config.proxies == {}
                and not client._endpoint.http_session._proxy_config._proxies
                and client._endpoint.http_session._verify is True
                and context.verify_mode == ssl.CERT_REQUIRED
                and context.check_hostname
                and context.minimum_version >= ssl.TLSVersion.TLSv1_2
                and context.keylog_filename is None
                and address.scheme == "https"
                and address.netloc == host
                and (path is None or address.path == path),
                "writer_connection_frozen_single_send",
            )
            if service == "eks":
                require(
                    request.method == "GET"
                    and address.query == ("addonName=" + POD_IDENTITY_ADDON if describe_update else "")
                    and not address.fragment,
                    "writer_connection_fixed_eks_read",
                )
            sent = True
            self.requests += 1

        client.meta.events.register_first(event, check, unique_id="original-writer-preview")
        try:
            result = getattr(client, method)(**kwargs)
            require(sent, "writer_connection_http_observation_required")
            self.identity.current()
            return result
        finally:
            client.meta.events.unregister(event, unique_id="original-writer-preview")

    def close(self):
        for client in self.clients.values():
            client.close()


class WriterConnectionPreview(OriginalAwsReads):
    """Dated independent reads, never an atomic snapshot or activation authority."""

    def __init__(self, identity, github, source):
        require(
            isinstance(github, PrivateGithubDelivery)
            and isinstance(source, str)
            and re.fullmatch(r"[a-f0-9]{40}", source),
            "writer_connection_trusted_clients",
        )
        super().__init__(identity)
        self.github, self.source = github, source
        self.checks = {}
        self.stage = "not_started"

    def inspect(self):
        require(self.stage == "not_started", "writer_connection_preview_consumed")
        started = datetime.now(UTC)
        status = "connection_reads_unavailable"
        try:
            self.stage = "operator_identity"
            value = self._call("sts", "get_caller_identity")
            require(
                value["Account"] == self.identity.context["account_id"]
                and value["Arn"] == self.identity.context["principal_arn"],
                "writer_connection_actual_operator",
            )
            self.checks[self.stage] = True
            self.stage = "existing_bucket"
            bucket = {
                "Bucket": self.identity.foundation["state_bucket_name"],
                "ExpectedBucketOwner": self.identity.context["account_id"],
            }
            region = self._call("s3", "get_bucket_location", **bucket)
            require(region.get("LocationConstraint") is None, "writer_connection_bucket_region")
            version = self._call("s3", "get_bucket_versioning", **bucket)
            require(version.get("Status") == "Enabled", "writer_connection_bucket_versioning")
            encryption = self._call("s3", "get_bucket_encryption", **bucket)
            rules = encryption["ServerSideEncryptionConfiguration"]["Rules"]
            require(
                len(rules) == 1
                and rules[0]["ApplyServerSideEncryptionByDefault"] == {"SSEAlgorithm": "AES256"},
                "writer_connection_bucket_encryption",
            )
            access = self._call("s3", "get_public_access_block", **bucket)["PublicAccessBlockConfiguration"]
            require(
                access
                == dict.fromkeys(
                    ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets"),
                    True,
                ),
                "writer_connection_bucket_public_access",
            )
            ownership = self._call("s3", "get_bucket_ownership_controls", **bucket)["OwnershipControls"]
            require(
                ownership == {"Rules": [{"ObjectOwnership": "BucketOwnerEnforced"}]},
                "writer_connection_bucket_ownership",
            )
            self.checks[self.stage] = True
            self.stage = "existing_cluster_metadata"
            cluster = self._call("eks", "describe_cluster", name=CLUSTER)["cluster"]
            require(
                cluster["name"] == CLUSTER
                and cluster["arn"]
                == f"arn:aws:eks:{REGION}:{self.identity.context['account_id']}:cluster/{CLUSTER}"
                and cluster["status"] == "ACTIVE"
                and re.fullmatch(r"https://[A-Za-z0-9.-]+\.eks\.amazonaws\.com", cluster["endpoint"])
                and bool(cluster["certificateAuthority"]["data"]),
                "writer_connection_cluster_metadata",
            )
            self.checks[self.stage] = True
            self.stage = "repository_source"
            self.identity.current()
            repository = self.github.read("")
            require(
                repository["id"] == REPOSITORY_ID
                and repository["full_name"] == REPOSITORY
                and repository["owner"]["id"] == OWNER_ID,
                "writer_connection_repository",
            )
            branch = self.github.read("git/ref/heads/main")
            require(
                branch["ref"] == "refs/heads/main"
                and branch["object"]
                == {"type": "commit", "sha": self.source, "url": branch["object"]["url"]},
                "writer_connection_source",
            )
            self.identity.current()
            self.checks[self.stage] = True
            self.stage = "complete"
            status = "connection_reads_checked"
        except Exception:
            self.checks[self.stage] = False
        return {
            "classification": "Read-only original operator connections; not holder connectivity or permission proof",
            "started_at": started.isoformat(),
            "finished_at": datetime.now(UTC).isoformat(),
            "status": status,
            "stage": self.stage,
            "checks": dict(self.checks),
            "source_commit": self.source,
            "aws_http_sends": self.requests,
            "runtime_ready": False,
            "kubernetes_api_authenticated": False,
            "holder_dispatches": 0,
            "grants_prepared": 0,
            "external_writes": 0,
            "shared_teardown": False,
        }
