"""Original-action publisher delivery; no live CLI, action creation or cleanup.

Trusted orchestration supplies reviewed clients, source and TLS material. Each
external write consumes a durable slot. Lost replies never trigger a resend.
"""

import base64
import fcntl
import hashlib
import os
import re
import ssl
import stat
import subprocess
import threading
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from botocore.client import BaseClient
from botocore.credentials import Credentials

from platform_core.delete_guard import canonical_uuid, validate_snapshot
from platform_core.deletion_inventory import checksum, require
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_bootstrap import OriginalWriterOperator
from platform_core.writer_context import OWNER_ID, REPOSITORY, REPOSITORY_ID
from platform_core.writer_exchange import _canonical, _client_endpoint
from platform_core.writer_mailbox import MailboxPlan, quiet_http
from platform_core.writer_messages import _hash, _json
from platform_core.writer_operator import RetainedWriterSelection, WriterOperatorCatalog, _private_json
from platform_core.writer_profile_fetch import BODY_LIMIT, FetchGrant


class PrivateGithubDelivery:
    """Maintained CLI encrypts secrets from stdin; arguments never contain grants."""

    def __init__(self, executable, digest):
        self.tool = _PinnedFile(executable, digest, executable=True)

    def __repr__(self):
        return "PrivateGithubDelivery(private_stdin=True)"

    def _run(self, args, raw=None):
        quiet_http()
        self.tool.read()
        env = {
            k: v for k, v in os.environ.items() if k in {"HOME", "GH_CONFIG_DIR", "GH_TOKEN", "GITHUB_TOKEN"}
        }
        env.update(
            PATH="/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin",
            GH_HOST="github.com",
            GH_PROMPT_DISABLED="1",
            GH_PAGER="cat",
        )
        try:
            result = subprocess.run(
                [str(self.tool.path), *args],
                input=raw,
                capture_output=True,
                timeout=60,
                close_fds=True,
                env=env,
            )
            require(
                result.returncode == 0 and len(result.stdout) <= 1048576 and len(result.stderr) <= 65536,
                "publisher_delivery_github_unresolved",
            )
            self.tool.read()
            return result.stdout
        except Exception:
            raise Rejected("publisher_delivery_github_unresolved_no_raw_output") from None

    def read(self, suffix):
        require(
            suffix in {"", "git/ref/heads/main", "actions/secrets?per_page=100&page=1"},
            "publisher_delivery_fixed_read",
        )
        return _json(
            self._run(
                [
                    "api",
                    "--method",
                    "GET",
                    f"repos/{REPOSITORY}" + ("/" + suffix if suffix else ""),
                    "--hostname",
                    "github.com",
                    "--header",
                    "X-GitHub-Api-Version: 2026-03-10",
                ]
            )
        )

    def install_secret(self, name, raw):
        require(
            re.fullmatch(r"IDP_HOLDER_[A-F0-9]{64}_[A-F0-9]{32}", name)
            and isinstance(raw, bytes)
            and len(raw) <= 16384,
            "publisher_delivery_secret_scope",
        )
        self._run(["secret", "set", name, "--repo", REPOSITORY, "--app", "actions"], raw)
        return {"acknowledged": True}

    def dispatch(self, inputs):
        return _json(
            self._run(
                [
                    "api",
                    "--method",
                    "POST",
                    f"repos/{REPOSITORY}/actions/workflows/writer-probes.yml/dispatches",
                    "--hostname",
                    "github.com",
                    "--header",
                    "X-GitHub-Api-Version: 2026-03-10",
                    "--input",
                    "-",
                ],
                _canonical({"ref": "main", "inputs": inputs, "return_run_details": True}),
            )
        )


def frozen_s3(client):
    require(
        isinstance(client, BaseClient)
        and client.meta.service_model.service_name == "s3"
        and client.meta.region_name == "us-east-1"
        and client.meta.endpoint_url == "https://s3.us-east-1.amazonaws.com"
        and client.meta.config.signature_version == "s3v4"
        and client.meta.config.s3 == {"addressing_style": "virtual"}
        and client.meta.config.retries.get("total_max_attempts") == 1
        and client.meta.config.proxies == {}
        and 0 < client.meta.config.connect_timeout <= 5
        and 0 < client.meta.config.read_timeout <= 5
        and client._endpoint.http_session._verify is True
        and not client._endpoint.http_session._proxy_config._proxies
        and client._endpoint.http_session._manager.connection_pool_kw["ssl_context"].verify_mode
        == ssl.CERT_REQUIRED
        and client._endpoint.http_session._manager.connection_pool_kw["ssl_context"].minimum_version
        >= ssl.TLSVersion.TLSv1_2
        and client._endpoint.http_session._manager.connection_pool_kw["ssl_context"].keylog_filename is None
        and type(client._request_signer._credentials) is Credentials,
        "publisher_delivery_frozen_single_attempt_s3",
    )


def matches_retained_delivery_tls(previous, endpoint, ca, renewal):
    """Keep the original route and accept only the exact approved trust material."""
    if renewal is None:
        return endpoint == previous.get("endpoint") and ca == previous.get("ca_pem")
    return (
        isinstance(endpoint, dict)
        and isinstance(previous.get("endpoint"), dict)
        and set(endpoint) == set(previous["endpoint"])
        and all(endpoint[key] == previous["endpoint"][key] for key in ("address", "port", "server_name"))
        and isinstance(ca, str)
        and ca.isascii()
        and renewal
        == {
            "certificate_sha256": endpoint["certificate_sha256"],
            "ca_sha256": hashlib.sha256(ca.encode("ascii")).hexdigest(),
        }
    )


class PublisherDelivery:
    """One retained delivery directory per original action; never a writer replacement."""

    def __init__(self, selection, catalog, github, s3, bucket, owner, source, endpoint, ca, *, create=False):
        require(
            isinstance(selection, RetainedWriterSelection)
            and isinstance(catalog, WriterOperatorCatalog)
            and isinstance(github, PrivateGithubDelivery)
            and type(create) is bool
            and isinstance(bucket, str)
            and re.fullmatch(r"idp-state-[a-z0-9]{12,40}", bucket)
            and isinstance(owner, str)
            and re.fullmatch(r"[0-9]{12}", owner)
            and isinstance(source, str)
            and re.fullmatch(r"[a-f0-9]{40}", source)
            and endpoint.get("address") == "127.0.0.1"
            and "PRIVATE KEY" not in ca,
            "publisher_delivery_trusted_inputs",
        )
        _client_endpoint(endpoint, ca)
        frozen_s3(s3)
        self.selection, self.catalog, self.github, self.s3 = selection, catalog, github, s3
        self.scope = {
            "bucket": bucket,
            "owner": owner,
            "source": source,
            "endpoint": deepcopy(endpoint),
            "ca_pem": ca,
        }
        self.scope_hash = checksum(self.scope)
        self.create, self.used, self.closed, self.poisoned = create, False, False, False
        self.fd = self.directory = self.identity = self.binding = None
        self.mutex = threading.Lock()

    def __repr__(self):
        return f"PublisherDelivery(open={self.fd is not None}, private_records=True)"

    def _directory_path(self, binding):
        return self.selection.root / ".local/cloud/writer-delivery" / checksum(binding)

    def _local(self):
        require(not self.closed and self.fd is not None, "publisher_delivery_not_open")
        self.selection.current()
        require(
            self.selection.expected == self.catalog.expected and checksum(self.scope) == self.scope_hash,
            "publisher_delivery_original_scope",
        )
        require(
            self.directory == self._directory_path(self.binding)
            and self.directory.resolve() == self.directory,
            "publisher_delivery_original_path",
        )
        info = self.directory.lstat()
        require(
            stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o700
            and (info.st_dev, info.st_ino) == self.identity,
            "publisher_delivery_original_directory",
        )
        opened, named = os.fstat(self.fd), (self.directory / "delivery.lock").lstat()
        for value in (opened, named):
            OriginalWriterOperator._file(value)
            require(value.st_size == 0, "publisher_delivery_lock_changed")
        require(
            (opened.st_dev, opened.st_ino) == (named.st_dev, named.st_ino), "publisher_delivery_lock_changed"
        )
        require(
            {p.name for p in self.directory.iterdir()} <= {"delivery.lock", "delivery.json"},
            "publisher_delivery_unknown_file",
        )

    def _current(self):
        self._local()
        snapshot = self.catalog.guard(deepcopy(self.binding))
        validate_snapshot(self.binding, snapshot, self.catalog.clock())
        require(
            snapshot["execution"]["plan"]["ownership"].get("repository_arn")
            == f"arn:aws:ecr:us-east-1:{self.scope['owner']}:repository/idp/services/{self.binding['service_id']}",
            "publisher_delivery_original_account",
        )
        frozen_s3(self.s3)
        self._local()

    def _read(self):
        self._local()
        path = self.directory / "delivery.json"
        OriginalWriterOperator._file(path.lstat())
        value, _ = _private_json(path)
        require(
            path.stat().st_size <= 262144
            and isinstance(value, dict)
            and set(value) == {"schema", "binding", "scope", "nonce", "grant", "steps"}
            and type(value["schema"]) is int
            and value["schema"] == 1
            and value["binding"] == self.binding
            and canonical_uuid(value["nonce"])
            and value["scope"] == self.scope
            and isinstance(value["steps"], dict)
            and set(value["steps"]) <= {"secret", "dispatch", "publish"},
            "publisher_delivery_original_record",
        )
        for name, row in value["steps"].items():
            require(
                isinstance(row, dict)
                and set(row)
                in (
                    {"state", "request_sha256"},
                    {"state", "request_sha256", "response"},
                    {"state", "request_sha256", "payload"},
                    {"state", "request_sha256", "payload", "response"},
                )
                and row["state"] in {"dispatched", "returned", "checked"}
                and _hash(row["request_sha256"])
                and (row["state"] != "dispatched") == ("response" in row)
                and ("payload" in row) == (name == "publish"),
                "publisher_delivery_step_record",
            )
        return value

    def _save(self, value):
        self._local()
        require(len(_canonical(value)) <= 196608, "publisher_delivery_record_size")
        durable_save(self.directory / "delivery.json", value)
        require(self._read() == value, "publisher_delivery_persistence_readback")

    def _source(self):
        repo = self.github.read("")
        require(
            repo.get("id") == REPOSITORY_ID
            and type(repo.get("id")) is int
            and repo.get("full_name") == REPOSITORY
            and repo.get("owner", {}).get("id") == OWNER_ID,
            "publisher_delivery_repository_changed",
        )
        value = self.github.read("git/ref/heads/main")
        require(
            value.get("ref") == "refs/heads/main"
            and value.get("object", {}).get("type") == "commit"
            and value["object"].get("sha") == self.scope["source"],
            "publisher_delivery_main_changed",
        )

    def __enter__(self):
        require(not self.used and not self.closed, "publisher_delivery_already_used")
        self.used = True
        try:
            self.selection.current()
            require(self.selection.expected == self.catalog.expected, "publisher_delivery_original_catalog")
            require(
                self.catalog.inspect()["current_action_observed"],
                "publisher_delivery_original_action_required",
            )
            self.binding = deepcopy(self.catalog.binding)
            self.directory = self._directory_path(self.binding)
            require(self.directory.resolve() == self.directory, "publisher_delivery_original_path")
            info = self.directory.lstat()
            require(
                stat.S_ISDIR(info.st_mode)
                and info.st_uid == os.getuid()
                and stat.S_IMODE(info.st_mode) == 0o700,
                "publisher_delivery_private_directory",
            )
            self.identity = info.st_dev, info.st_ino
            if self.create:
                require(not any(self.directory.iterdir()), "publisher_delivery_fresh_directory_required")
            flags = os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
            if self.create:
                flags |= os.O_CREAT | os.O_EXCL
            self.fd = os.open(self.directory / "delivery.lock", flags, 0o600)
            OriginalWriterOperator._file(os.fstat(self.fd))
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Rejected("publisher_delivery_busy") from None
            self._current()
            self._source()
            if self.create:
                self._save(
                    {
                        "schema": 1,
                        "binding": self.binding,
                        "scope": deepcopy(self.scope),
                        "nonce": str(uuid4()),
                        "grant": None,
                        "steps": {},
                    }
                )
            self._read()
            self._current()
            return self
        except BaseException:
            self.close()
            raise

    def prepare_grant(self, *, seconds=900):
        require(self.mutex.acquire(blocking=False), "publisher_delivery_busy")
        try:
            require(
                not self.poisoned and type(seconds) is int and 60 <= seconds <= 900,
                "publisher_delivery_prepare",
            )
            self._current()
            row = self._read()
            require(row["grant"] is None and not row["steps"], "publisher_delivery_grant_already_prepared")
            self.poisoned = True
            self._source()
            key = f"holder-bootstrap/{checksum(self.binding)}/{row['nonce']}/publisher.json"
            quiet_http()
            url = self.s3.generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": self.scope["bucket"],
                    "Key": key,
                    "ExpectedBucketOwner": self.scope["owner"],
                },
                ExpiresIn=seconds,
                HttpMethod="GET",
            )
            date = parse_qs(urlsplit(url).query)["X-Amz-Date"][0]
            created = datetime.strptime(date, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
            value = {
                "schema": 1,
                "binding_sha256": checksum(self.binding),
                "nonce": row["nonce"],
                "bucket": self.scope["bucket"],
                "owner": self.scope["owner"],
                "created_at": created.isoformat(),
                "expires_at": (created + timedelta(seconds=seconds)).isoformat(),
                "url": url,
                "certificate_sha256": self.scope["endpoint"]["certificate_sha256"],
                "ca_sha256": hashlib.sha256(self.scope["ca_pem"].encode("ascii")).hexdigest(),
            }
            grant = FetchGrant(_canonical(value), clock=self.catalog.clock)
            row["grant"] = value
            self._save(row)
            self._current()
            self.poisoned = False
            return grant
        except Exception:
            self.poisoned = True
            raise Rejected("publisher_delivery_signing_unresolved_no_urls") from None
        finally:
            self.mutex.release()

    def grant(self):
        self._current()
        row = self._read()
        require(row["grant"] is not None, "publisher_delivery_grant_required")
        grant = FetchGrant(_canonical(row["grant"]), clock=self.catalog.clock)
        require(
            grant["binding_sha256"] == checksum(self.binding)
            and grant["nonce"] == row["nonce"]
            and grant["owner"] == self.scope["owner"]
            and grant["bucket"] == self.scope["bucket"]
            and grant["certificate_sha256"] == self.scope["endpoint"]["certificate_sha256"]
            and grant["ca_sha256"] == hashlib.sha256(self.scope["ca_pem"].encode("ascii")).hexdigest(),
            "publisher_delivery_original_grant",
        )
        return grant

    def _write_once(self, name, request, call, summarize, validate, *, payload=None):
        require(self.mutex.acquire(blocking=False), "publisher_delivery_busy")
        try:
            require(not self.poisoned, "publisher_delivery_restart_required")
            self._current()
            row = self._read()
            require(name not in row["steps"], "publisher_delivery_no_resend")
            self.poisoned = True
            step = {"state": "dispatched", "request_sha256": checksum(request)}
            if payload is not None:
                step["payload"] = payload
            row["steps"][name] = step
            self._save(row)
            self._current()
            response = summarize(call())
            # Preserve returned public identifiers before a later guard can fail.
            step.update(state="returned", response=response)
            self._save(row)
            validate(response)
            self._current()
            step["state"] = "checked"
            self._save(row)
            self.poisoned = False
            return deepcopy(response)
        except Exception:
            raise Rejected("publisher_delivery_unresolved_no_resend") from None
        finally:
            self.mutex.release()

    def install_secret(self):
        grant = self.grant()
        row = self._read()
        name = f"IDP_HOLDER_{checksum(self.binding)}_{row['nonce'].replace('-', '')}".upper()
        self._source()
        listed = self.github.read("actions/secrets?per_page=100&page=1")
        require(
            type(listed.get("total_count")) is int
            and isinstance(listed.get("secrets"), list)
            and 0 <= listed["total_count"] <= 100
            and len(listed["secrets"]) == listed["total_count"],
            "publisher_delivery_secret_inventory",
        )
        names = [v["name"] for v in listed["secrets"]]
        require(len(names) == len(set(names)) and name not in names, "publisher_delivery_secret_exists")
        return self._write_once(
            "secret",
            {"name": name, "grant_sha256": hashlib.sha256(grant.raw).hexdigest()},
            lambda: self.github.install_secret(name, grant.raw),
            lambda value: {"acknowledged": value.get("acknowledged") is True},
            lambda value: require(value["acknowledged"], "publisher_delivery_secret_ack"),
        )

    def _validate_run_id(self, run):
        require(type(run) is int and run > 0, "publisher_delivery_run_reply")

    def dispatch(self):
        grant = self.grant()
        row = self._read()
        require(
            row["steps"].get("secret", {}).get("state") == "checked"
            and row["steps"].get("secret", {}).get("response") == {"acknowledged": True},
            "publisher_delivery_secret_required",
        )
        self._source()
        inputs = {
            "binding_sha256": checksum(self.binding),
            "bootstrap_nonce": row["nonce"],
            "bootstrap_secret": f"IDP_HOLDER_{checksum(self.binding)}_{row['nonce'].replace('-', '')}".upper(),
        }
        require(grant.remaining() > 30, "publisher_delivery_grant_reserve")

        def summarize(value):
            result = {}
            if isinstance(value, dict):
                for k in ("workflow_run_id", "run_url", "html_url"):
                    v = value.get(k)
                    if (k == "workflow_run_id" and type(v) is int and v > 0) or (
                        k != "workflow_run_id"
                        and isinstance(v, str)
                        and len(v) <= 512
                        and v.startswith(("https://api.github.com/", "https://github.com/"))
                    ):
                        result[k] = v
            return result

        def valid(value):
            run = value.get("workflow_run_id")
            self._validate_run_id(run)
            require(
                type(run) is int
                and value
                == {
                    "workflow_run_id": run,
                    "run_url": f"https://api.github.com/repos/{REPOSITORY}/actions/runs/{run}",
                    "html_url": f"https://github.com/{REPOSITORY}/actions/runs/{run}",
                },
                "publisher_delivery_run_reply",
            )

        return self._write_once("dispatch", inputs, lambda: self.github.dispatch(inputs), summarize, valid)

    def publish(self, operator, mailbox, *, preparation_budget=None):
        from platform_core.writer_bootstrap_deadline import PublisherBootstrapDeadline

        require(
            preparation_budget is None or type(preparation_budget) is PublisherBootstrapDeadline,
            "publisher_delivery_preparation_budget",
        )
        require(
            isinstance(operator, OriginalWriterOperator)
            and operator.binding == self.binding
            and operator.catalog is self.catalog
            and operator.selection is self.selection,
            "publisher_delivery_original_operator",
        )
        operator.guard(deepcopy(self.binding))
        grant, row = self.grant(), self._read()
        require(
            row["steps"].get("dispatch", {}).get("state") == "checked",
            "publisher_delivery_checked_dispatch_required",
        )
        run = row["steps"].get("dispatch", {}).get("response", {}).get("workflow_run_id")
        reader = operator.contexts.publisher
        if preparation_budget is not None:
            preparation_budget.remaining(reader.scope)
        c = reader.selected["context"]
        require(
            c == {"source": self.scope["source"], "run_id": str(run), "attempt": "1"}
            and reader.selected["job_id"] > 0,
            "publisher_delivery_original_job",
        )
        operator.verifier._current("publisher")
        check_run = operator.verifier._github_job()
        plan = MailboxPlan(mailbox, self.binding, "holder", clock=self.catalog.clock)
        require(plan.bucket == grant["bucket"] and plan.owner == grant["owner"], "publisher_delivery_mailbox")
        expires = min(grant.expires, plan.expires)
        now = self.catalog.clock()
        require(
            now + timedelta(seconds=30) < expires and grant.created <= now,
            "publisher_delivery_publish_window",
        )
        role = {k: operator.publisher.selected["role"][k] for k in ("name", "arn", "id")}
        profile = {
            "schema": 1,
            "binding": self.binding,
            "holder_selection_sha256": operator.verifier.scope,
            "kind": "publisher",
            "account": self.scope["owner"],
            "role": role,
            "context": c,
            "check_run_id": check_run,
            "endpoint": self.scope["endpoint"],
            "lifetime_seconds": min(900, int((expires - now).total_seconds())),
        }
        payload = {
            "schema": 1,
            "binding_sha256": checksum(self.binding),
            "nonce": row["nonce"],
            "job_id": reader.selected["job_id"],
            "created_at": now.isoformat(),
            "expires_at": expires.isoformat(),
            "profile": profile,
            "ca_pem": self.scope["ca_pem"],
            "mailbox": mailbox,
        }
        body = _canonical(payload)
        require(len(body) <= BODY_LIMIT, "publisher_delivery_payload_size")
        key = f"holder-bootstrap/{checksum(self.binding)}/{row['nonce']}/publisher.json"

        def call():
            operator.guard(deepcopy(self.binding))
            operator.verifier._current("publisher")
            quiet_http()
            sends = 0

            def one_send(request, **_):
                nonlocal sends
                if preparation_budget is not None:
                    preparation_budget.remaining(reader.scope)
                frozen_s3(self.s3)
                require(sends == 0, "publisher_delivery_sdk_resend_refused")
                sends += 1
                require(
                    request.url == f"https://{grant['bucket']}.s3.us-east-1.amazonaws.com/{key}",
                    "publisher_delivery_sdk_target",
                )

            event = "before-send.s3.PutObject"
            identity = "idp-delivery-" + row["nonce"]
            self.s3.meta.events.register_first(event, one_send, unique_id=identity)
            try:
                response = self.s3.put_object(
                    Bucket=grant["bucket"],
                    Key=key,
                    ExpectedBucketOwner=grant["owner"],
                    Body=body,
                    ContentLength=len(body),
                    ContentType="application/json",
                    CacheControl="no-store",
                    ServerSideEncryption="AES256",
                    IfNoneMatch="*",
                    ChecksumSHA256=base64.b64encode(hashlib.sha256(body).digest()).decode(),
                )
                require(sends == 1, "publisher_delivery_sdk_send_unobserved")
                return response
            finally:
                self.s3.meta.events.unregister(event, unique_id=identity)

        def summarize(value):
            result = {
                "status": value.get("ResponseMetadata", {}).get("HTTPStatusCode"),
                "encryption": value.get("ServerSideEncryption"),
            }
            for k in ("ETag", "VersionId", "ChecksumSHA256"):
                v = value.get(k)
                if isinstance(v, str) and 0 < len(v) <= 256 and all(32 < ord(x) < 127 for x in v):
                    result[k] = v
            return result

        def valid(value):
            require(
                value.get("status") == 200
                and value.get("encryption") == "AES256"
                and isinstance(value.get("ETag"), str)
                and value.get("ChecksumSHA256") == base64.b64encode(hashlib.sha256(body).digest()).decode(),
                "publisher_delivery_put_reply",
            )

        result = self._write_once(
            "publish",
            {"key": key, "body_sha256": hashlib.sha256(body).hexdigest()},
            call,
            summarize,
            valid,
            payload=payload,
        )
        operator.guard(deepcopy(self.binding))
        return result

    def close(self):
        self.closed = True
        if self.fd is not None:
            descriptor, self.fd = self.fd, None
            os.close(descriptor)

    def __exit__(self, *_):
        self.close()
