"""Reuse original-account connections for fresh, bounded operator resource reads.

No response cache, credential provider discovery, SDK writes or pagination loop
lives here. Policy dispatch retains OriginalWriterResources' one-shot CLI path.
"""

import json
import os
import re
import ssl
import stat
from copy import deepcopy
from datetime import datetime
from pathlib import Path

import boto3
import certifi
from botocore import session as botocore_session
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.state_reservation import MAX_OBJECT_BYTES
from platform_core.writer_connections import RetainedAwsIdentity
from platform_core.writer_mailbox import quiet_http
from platform_core.writer_operator import WriterOperatorCatalog
from platform_core.writer_sources import ENDPOINTS, OriginalWriterResources, WriterResourceFailure

PARAMETERS = {
    ("sts", "get-caller-identity"): {},
    ("iam", "get-role"): {"--role-name": "RoleName"},
    ("iam", "list-role-policies"): {"--role-name": "RoleName"},
    ("iam", "list-attached-role-policies"): {"--role-name": "RoleName"},
    ("iam", "list-role-tags"): {"--role-name": "RoleName"},
    ("iam", "get-role-policy"): {"--role-name": "RoleName", "--policy-name": "PolicyName"},
    ("iam", "get-policy"): {"--policy-arn": "PolicyArn"},
    ("iam", "get-policy-version"): {"--policy-arn": "PolicyArn", "--version-id": "VersionId"},
    ("ecr", "describe-repositories"): {"--repository-names": "repositoryNames"},
    ("ecr", "list-tags-for-resource"): {"--resource-arn": "resourceArn"},
    ("ecr", "get-repository-policy"): {"--repository-name": "repositoryName"},
    ("eks", "list-pod-identity-associations"): {
        "--cluster-name": "clusterName",
        "--max-results": "maxResults",
        "--next-token": "nextToken",
    },
    ("eks", "describe-pod-identity-association"): {
        "--cluster-name": "clusterName",
        "--association-id": "associationId",
    },
}


def _json_value(value):
    """Match the CLI's ISO timestamp representation without changing observations."""
    if isinstance(value, datetime):
        require(value.tzinfo is not None, "writer_reads_aware_timestamp")
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _json_value(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_value(v) for v in value]
    return value


class OriginalWriterReadPool:
    """One caller-owned connection lifetime for one original catalog action."""

    def __init__(self, identity, catalog):
        require(
            isinstance(identity, RetainedAwsIdentity)
            and isinstance(catalog, WriterOperatorCatalog)
            and catalog.expected == identity.selection.expected
            and catalog.binding is not None,
            "writer_reads_original_components",
        )
        self.identity, self.catalog = identity, catalog
        self.binding = deepcopy(catalog.binding)
        self._original = identity, catalog
        self.scope = checksum(self._scope())
        self._clients, self._pins = {}, {}
        self.entered = self.closed = False
        self.requests = 0

    def __repr__(self):
        return "OriginalWriterReadPool(read_only=True, responses_cached=False)"

    def _scope(self):
        return {
            "binding": self.binding,
            "identity": self.identity.selection.scope,
            "endpoints": ENDPOINTS,
            "format": 1,
        }

    def __enter__(self):
        require(not self.entered and not self.closed, "writer_reads_already_used")
        self.entered = True
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        failure = False
        for client in self._clients.values():
            try:
                client.close()
            except Exception:
                failure = True
        require(not failure, "writer_reads_client_close_failed")

    def match(self, resources):
        require(
            isinstance(resources, ConnectedWriterResources)
            and resources.read_pool is self
            and self.entered
            and not self.closed
            and (self.identity, self.catalog) == self._original
            and self.scope == checksum(self._scope())
            and resources.identity is self.identity
            and resources.catalog is self.catalog
            and resources.binding == self.binding,
            "writer_reads_original_scope",
        )

    def _make_client(self, service):
        quiet_http()
        require(
            not os.environ.get("SSLKEYLOGFILE") and not os.environ.get("AWS_DATA_PATH"),
            "writer_reads_ambient_instrumentation",
        )
        self.identity.current()
        credentials = self.identity._credentials.get_frozen_credentials()
        session = botocore_session.Session()
        session.get_component("config_store").set_config_variable("profile", None)
        session.set_config_variable("config_file", os.devnull)
        session.set_config_variable("credentials_file", os.devnull)
        client = boto3.Session(
            botocore_session=session,
            aws_access_key_id=credentials.access_key,
            aws_secret_access_key=credentials.secret_key,
            region_name="us-east-1",
        ).client(
            "s3" if service == "s3api" else service,
            endpoint_url=ENDPOINTS[service],
            verify=True,
            config=Config(
                signature_version="s3v4" if service == "s3api" else "v4",
                s3={"addressing_style": "virtual"} if service == "s3api" else None,
                retries={"total_max_attempts": 1, "mode": "standard"},
                proxies={},
                connect_timeout=3,
                read_timeout=5,
                max_pool_connections=2,
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_verify_locations(cafile=certifi.where())
        client._endpoint.http_session._manager.connection_pool_kw["ssl_context"] = context
        return client

    def _client(self, service):
        quiet_http()
        require(
            service in ENDPOINTS
            and not os.environ.get("SSLKEYLOGFILE")
            and not os.environ.get("AWS_DATA_PATH"),
            "writer_reads_fixed_service",
        )
        if service not in self._clients:
            client = self._make_client(service)
            self._clients[service] = self._pins[service] = client
        client = self._clients[service]
        config, http = client.meta.config, client._endpoint.http_session
        tls = http._manager.connection_pool_kw["ssl_context"]
        expected = self.identity._credentials.get_frozen_credentials()
        actual = client._request_signer._credentials.get_frozen_credentials()
        require(
            client is self._pins[service]
            and client.meta.service_model.service_name == ("s3" if service == "s3api" else service)
            and client.meta.region_name == "us-east-1"
            and client.meta.endpoint_url == client._endpoint.host == ENDPOINTS[service]
            and config.signature_version == ("s3v4" if service == "s3api" else "v4")
            and config.retries.get("total_max_attempts") == 1
            and config.proxies == {}
            and config.connect_timeout == 3
            and config.read_timeout == 5
            and http._verify is True
            and not http._proxy_config._proxies
            and tls.check_hostname
            and tls.verify_mode == ssl.CERT_REQUIRED
            and tls.minimum_version >= ssl.TLSVersion.TLSv1_2
            and tls.keylog_filename is None
            and actual == expected
            and actual.token is None,
            "writer_reads_client_changed",
        )
        return client

    @staticmethod
    def _request(resources, args):
        require(
            isinstance(args, list) and len(args) >= 2 and all(isinstance(v, str) for v in args),
            "writer_reads_command_shape",
        )
        service, operation, *tail = args
        output = None
        if service == "s3api" and operation == "get-object":
            require(len(tail) == 7, "writer_reads_state_scope")
            output = Path(tail.pop())
        options = {}
        while tail:
            key = tail.pop(0)
            require(key.startswith("--") and key not in options, "writer_reads_command_options")
            if key == "--no-paginate":
                options[key] = True
            else:
                require(tail and not tail[0].startswith("--"), "writer_reads_command_value")
                options[key] = tail.pop(0)
        if output is not None:
            require(
                options
                == {
                    "--bucket": resources.backend["bucket"],
                    "--key": options.get("--key"),
                    "--expected-bucket-owner": resources.account,
                }
                and options["--key"] in {resources.backend["key"], resources.backend["key"] + ".tflock"},
                "writer_reads_state_scope",
            )
            return (
                "s3api",
                "get_object",
                {
                    "Bucket": options["--bucket"],
                    "Key": options["--key"],
                    "ExpectedBucketOwner": resources.account,
                },
                output,
            )
        if service == "ecr" and operation in {"describe-images", "batch-get-image"}:
            expected = {"--registry-id": resources.account, "--repository-name": resources.repository}
            params = {"registryId": resources.account, "repositoryName": resources.repository}
            if operation == "batch-get-image":
                digest = options.get("--image-ids", "")
                require(
                    re.fullmatch(r"imageDigest=sha256:[a-f0-9]{64}", digest), "writer_reads_fixture_digest"
                )
                expected["--image-ids"] = digest
                params["imageIds"] = [{"imageDigest": digest.split("=", 1)[1]}]
            require(options == expected, "writer_reads_fixture_scope")
            return service, operation.replace("-", "_"), params, None
        require((service, operation) in PARAMETERS, "writer_reads_read_only_operation")
        require(resources._arguments(args) is None, "writer_reads_read_only_operation")
        options.pop("--no-paginate", None)
        options.pop("--region", None)
        params = {PARAMETERS[service, operation][k]: v for k, v in options.items()}
        if "repositoryNames" in params:
            params["repositoryNames"] = [params["repositoryNames"]]
        if "maxResults" in params:
            params["maxResults"] = int(params["maxResults"])
        return service, operation.replace("-", "_"), params, None

    @staticmethod
    def _body(response, output):
        body = response.pop("Body", None)
        require(
            body is not None
            and callable(getattr(body, "read", None))
            and callable(getattr(body, "close", None)),
            "writer_reads_state_body",
        )
        try:
            length = response.get("ContentLength")
            require(type(length) is int and 0 < length <= MAX_OBJECT_BYTES, "writer_reads_state_length")
            require(output.is_absolute() and output.name == "object", "writer_reads_state_output")
            parent = output.parent.lstat()
            require(
                stat.S_ISDIR(parent.st_mode)
                and parent.st_uid == os.getuid()
                and stat.S_IMODE(parent.st_mode) == 0o700,
                "writer_reads_state_directory",
            )
            try:
                fd = os.open(output, os.O_WRONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            except OSError:
                raise Rejected("writer_reads_state_private_output") from None
            with os.fdopen(fd, "wb") as handle:
                info = os.fstat(handle.fileno())
                require(
                    stat.S_ISREG(info.st_mode)
                    and info.st_uid == os.getuid()
                    and info.st_nlink == 1
                    and stat.S_IMODE(info.st_mode) == 0o600
                    and info.st_size == 0,
                    "writer_reads_state_private_output",
                )
                raw = body.read(length + 1)
                require(isinstance(raw, bytes) and len(raw) == length, "writer_reads_state_length")
                handle.write(raw)
                handle.flush()
                named = output.lstat()
                require(
                    (named.st_dev, named.st_ino) == (info.st_dev, info.st_ino) and named.st_size == length,
                    "writer_reads_state_output_changed",
                )
        except BotoCoreError:
            raise WriterResourceFailure("sdk_transport_read_failed") from None
        finally:
            body.close()

    def read(self, resources, args):
        self.match(resources)
        resources.current()
        service, method, params, output = self._request(resources, deepcopy(args))
        client = self._client(service)
        self.requests += 1
        resources.commands += 1
        try:
            response = getattr(client, method)(**params)
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code", "sdk_read_failed")
            raise WriterResourceFailure(
                code
                if isinstance(code, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", code)
                else "sdk_read_failed"
            ) from None
        except BotoCoreError:
            raise WriterResourceFailure("sdk_transport_read_failed") from None
        try:
            resources.current()
            require(isinstance(response, dict), "writer_reads_response_shape")
            if output is not None:
                self._body(response, output)
            value = _json_value({k: v for k, v in response.items() if k != "ResponseMetadata"})
            raw = json.dumps(value, allow_nan=False)
            require(len(raw.encode()) <= 2_000_000, "writer_sources_response_size")
            resources.current()
            return json.loads(raw)
        finally:
            if isinstance(response, dict) and "Body" in response:
                response["Body"].close()


class ConnectedWriterResources(OriginalWriterResources):
    """Original selection/dispatch rules, with an explicitly owned read pool."""

    def __init__(self, identity, catalog, aws_executable, aws_digest, *, read_pool):
        require(isinstance(read_pool, OriginalWriterReadPool), "writer_reads_concrete_pool")
        self.read_pool = self._original_read_pool = read_pool
        super().__init__(identity, catalog, aws_executable, aws_digest)

    def _scope(self):
        return super()._scope() | {"read_pool_sha256": self.read_pool.scope}

    def current(self):
        require(self.read_pool is self._original_read_pool, "writer_reads_pool_changed")
        value = super().current()
        self.read_pool.match(self)
        return value

    def _execute(self, args, slot=None):
        if slot is not None:
            return super()._execute(args, slot)
        return self.read_pool.read(self, args)
