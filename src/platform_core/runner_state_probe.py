"""Read one current service-state object with the actual held runner session.

This is read-only, bounded holder-reported evidence. It cannot lock, write,
remove or unlock state, export credentials or admit a writer-fencing proof.
"""

import os
import re
import secrets
import stat
import subprocess
import tempfile
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from platform_core.delete_guard import canonical_uuid, fresh
from platform_core.deletion_inventory import checksum, require, state_resources
from platform_core.runner_contract import Rejected
from platform_core.state_reservation import MAX_OBJECT_BYTES, _object
from platform_core.web_identity import AwsFailure
from platform_core.writer_acquisition_tls import _deadline
from platform_core.writer_exchange import BODY_LIMIT, _canonical, _receive, _send
from platform_core.writer_messages import SESSION, HolderObservationJournal, _hash, _json, _stamp
from platform_core.writer_remote import _session

DENIALS = {"AccessDenied", "AccessDeniedException"}
ERRORS = DENIALS | {
    "NoSuchKey",
    "NoSuchBucket",
    "InvalidRange",
    "ExpiredToken",
    "ExpiredTokenException",
    "InvalidClientTokenId",
    "SlowDown",
    "InternalError",
    "unclassified",
}
SNAPSHOT = SESSION | {"started_at", "observed_at", "permission_denial_verified"}
ENVELOPE = {
    "schema",
    "command",
    "command_id",
    "challenge",
    "kind",
    "sample",
    "mode",
    "binding_sha256",
    "holder_selection_sha256",
    "acquisition_sha256",
    "policy_sha256",
    "session",
    "scope",
    "object",
    "created_at",
    "expires_at",
}
PIN = {"version_id", "etag", "raw_sha256", "content_sha256", "lineage", "serial", "bytes"}


def state_scope(service_id, account, bucket):
    require(
        canonical_uuid(service_id)
        and isinstance(account, str)
        and re.fullmatch(r"[0-9]{12}", account)
        and isinstance(bucket, str)
        and re.fullmatch(r"idp-state-[a-z0-9]{12,40}", bucket),
        "runner_state_scope",
    )
    return {
        "bucket": bucket,
        "key": f"services/{service_id}/terraform.tfstate",
        "account": account,
        "region": "us-east-1",
        "range": f"bytes=0-{MAX_OBJECT_BYTES - 1}",
    }


def object_pin(value):
    require(
        isinstance(value, dict)
        and set(value) == PIN
        and isinstance(value["version_id"], str)
        and 0 < len(value["version_id"]) <= 1024
        and value["version_id"] != "null"
        and isinstance(value["etag"], str)
        and re.fullmatch(r'"[0-9a-f]{32}(?:-[1-9][0-9]*)?"', value["etag"])
        and _hash(value["raw_sha256"])
        and _hash(value["content_sha256"])
        and canonical_uuid(value["lineage"])
        and type(value["serial"]) is int
        and value["serial"] >= 0
        and type(value["bytes"]) is int
        and 0 < value["bytes"] <= MAX_OBJECT_BYTES,
        "runner_state_object_pin",
    )
    return deepcopy(value)


def summarize_state(body, metadata, scope, service_id):
    require(
        isinstance(body, bytes)
        and 0 < len(body) <= MAX_OBJECT_BYTES
        and metadata.get("ContentLength") == len(body)
        and type(metadata.get("ContentLength")) is int
        and metadata.get("ServerSideEncryption") == "AES256"
        and metadata.get("DeleteMarker", False) is False
        and metadata.get("ContentRange") == f"bytes 0-{len(body) - 1}/{len(body)}",
        "runner_state_complete_encrypted_object",
    )
    state, pin = _object(
        {"body": body, "version_id": metadata.get("VersionId"), "etag": metadata.get("ETag")}
    )
    repo = state_resources(state, "service")["aws_ecr_repository.service"]
    name = "idp/services/" + service_id
    require(
        state.get("terraform_version") == "1.15.8"
        and canonical_uuid(state.get("lineage"))
        and type(state.get("serial")) is int
        and state["serial"] >= 0
        and repo.get("id") == repo.get("name") == name
        and repo.get("arn") == f"arn:aws:ecr:us-east-1:{scope['account']}:repository/{name}"
        and repo.get("image_tag_mutability") == "IMMUTABLE"
        and repo.get("force_delete") is False
        and repo.get("tags") == {"Project": "idp", "ServiceId": service_id, "ManagedBy": "terraform"},
        "runner_state_original_service_object",
    )
    return object_pin(pin | {"lineage": state["lineage"], "serial": state["serial"], "bytes": len(body)})


class RunnerStateCli:
    """Only current GetObject on the exact service key; no version or lock route."""

    def __call__(self, scope, session, budget):
        sid = scope["key"].removeprefix("services/").removesuffix("/terraform.tfstate")
        require(
            scope == state_scope(sid, session._account, scope["bucket"]) and session._kind == "runner",
            "runner_state_cli_original_runner",
        )
        env = {
            k: v
            for k, v in session.environment().items()
            if k.lower() not in {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}
            and k not in {"SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"}
        }
        with tempfile.TemporaryDirectory(prefix="idp-held-state-") as directory:
            path = Path(directory) / "state"
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            os.close(fd)
            remaining = budget.remaining()
            try:
                result = subprocess.run(
                    [
                        "aws",
                        "--region",
                        "us-east-1",
                        "--endpoint-url",
                        "https://s3.us-east-1.amazonaws.com",
                        "--output",
                        "json",
                        "--no-cli-pager",
                        "--cli-connect-timeout",
                        str(max(1, min(5, int(remaining)))),
                        "--cli-read-timeout",
                        str(max(1, int(remaining))),
                        "s3api",
                        "get-object",
                        "--bucket",
                        scope["bucket"],
                        "--key",
                        scope["key"],
                        "--expected-bucket-owner",
                        scope["account"],
                        "--range",
                        scope["range"],
                        str(path),
                    ],
                    env=env,
                    capture_output=True,
                    timeout=remaining,
                )
            except Exception:
                raise Rejected("runner_state_transport_uncertain_no_retry") from None
            require(
                len(result.stdout) <= 1048576 and len(result.stderr) <= 65536,
                "runner_state_cli_response_size",
            )
            if result.returncode:
                code = re.search(rb"An error occurred \(([A-Za-z0-9.]+)\)", result.stderr)
                raise AwsFailure(code[1].decode() if code else "unclassified")
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as handle:
                before = os.fstat(handle.fileno())
                require(
                    stat.S_ISREG(before.st_mode)
                    and before.st_uid == os.getuid()
                    and before.st_nlink == 1
                    and stat.S_IMODE(before.st_mode) == 0o600
                    and 0 < before.st_size <= MAX_OBJECT_BYTES,
                    "runner_state_private_body",
                )
                raw = handle.read(MAX_OBJECT_BYTES + 1)
                after = os.fstat(handle.fileno())
                require(
                    all(
                        getattr(before, k) == getattr(after, k)
                        for k in ["st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns"]
                    ),
                    "runner_state_body_changed",
                )
            return summarize_state(raw, _json(result.stdout), scope, sid)


def _envelope(e, binding, holder_scope):
    require(
        isinstance(e, dict)
        and set(e) == ENVELOPE
        and type(e["schema"]) is int
        and e["schema"] == 1
        and e["command"] == "runner_state_read"
        and e["kind"] == "runner"
        and e["sample"] in {"old", "later"}
        and e["mode"] in {"baseline", "denial"}
        and (e["mode"] != "baseline" or e["sample"] == "old")
        and canonical_uuid(e["command_id"])
        and _hash(e["challenge"])
        and e["binding_sha256"] == checksum(binding)
        and e["holder_selection_sha256"] == holder_scope
        and _hash(e["acquisition_sha256"])
        and _hash(e["policy_sha256"])
        and isinstance(e["session"], dict)
        and set(e["session"]) == SESSION
        and e["session"]["kind"] == "runner"
        and type(e["session"]["session_binding_version"]) is int
        and e["session"]["session_binding_version"] == 2
        and all(_hash(e["session"][k]) for k in ["session_sha256", "role_sha256"])
        and isinstance(e["scope"], dict)
        and e["scope"]
        == state_scope(binding["service_id"], e["scope"].get("account"), e["scope"].get("bucket"))
        and 0 < (_stamp(e["expires_at"]) - _stamp(e["created_at"])).total_seconds() <= 30,
        "runner_state_envelope",
    )
    _stamp(e["session"]["expires_at"])
    object_pin(e["object"])


def _key(e):
    return checksum({k: e[k] for k in ["mode", "sample", "acquisition_sha256", "policy_sha256"]})


def _result(value):
    require(
        isinstance(value, dict)
        and set(value) == {"outcome", "object", "aws_error"}
        and value["outcome"] in {"allowed", "denied", "invalid", "uncertain"}
        and (value["aws_error"] is None or value["aws_error"] in ERRORS),
        "runner_state_result",
    )
    if value["outcome"] == "allowed":
        object_pin(value["object"])
        require(value["aws_error"] is None, "runner_state_result")
    else:
        require(value["object"] is None, "runner_state_result")
    require(value["outcome"] != "denied" or value["aws_error"] in DENIALS, "runner_state_explicit_denial")
    return deepcopy(value)


def validate_state_checks(checks, binding, holder_scope):
    require(isinstance(checks, dict) and len(checks) <= 8, "runner_state_history")
    ids, challenges = set(), set()
    for key, row in checks.items():
        require(
            isinstance(row, dict) and row.get("state") in {"prepared", "dispatched", "returned", "observed"},
            "runner_state_history_row",
        )
        expected = {"state", "envelope", "request_sha256", "authentication"}
        if row["state"] in {"returned", "observed"}:
            expected |= {"result", "returned_at"}
        require(set(row) == expected, "runner_state_history_fields")
        e = row["envelope"]
        _envelope(e, binding, holder_scope)
        require(
            key == _key(e)
            and row["request_sha256"] == checksum(e)
            and e["command_id"] not in ids
            and e["challenge"] not in challenges,
            "runner_state_history_binding",
        )
        ids.add(e["command_id"])
        challenges.add(e["challenge"])
        auth = row["authentication"]
        require(
            isinstance(auth, dict)
            and set(auth)
            == (
                set()
                if row["state"] == "prepared"
                else {"before", "after"}
                if row["state"] == "observed"
                else {"before"}
            ),
            "runner_state_auth_history",
        )
        for observation in auth.values():
            require(
                isinstance(observation, dict)
                and set(observation) == {"token_identity_sha256", "observed_at", "expires_at"}
                and _hash(observation["token_identity_sha256"])
                and _stamp(e["created_at"]) <= _stamp(observation["observed_at"]) <= _stamp(e["expires_at"])
                and (_stamp(observation["expires_at"]) - _stamp(observation["observed_at"])).total_seconds()
                > 30,
                "runner_state_auth_history",
            )
        if "result" in row:
            value = _result(row["result"])
            require(_stamp(e["created_at"]) <= _stamp(row["returned_at"]), "runner_state_result_time")
            if row["state"] == "observed":
                require(
                    _stamp(row["returned_at"]) <= _stamp(e["expires_at"])
                    and value["outcome"] == ("allowed" if e["mode"] == "baseline" else "denied")
                    and (
                        value["object"] == e["object"] if e["mode"] == "baseline" else value["object"] is None
                    ),
                    "runner_state_history_outcome",
                )


class RunnerStateControl:
    """Trusted operator-owned current-object callback, not a saved inventory importer."""

    def __init__(self, journal, reader):
        require(
            isinstance(journal, HolderObservationJournal) and callable(reader),
            "runner_state_control_components",
        )
        self.journal, self.reader = journal, reader
        self._original = journal, reader, journal.coordinator
        r = journal.coordinator.runner.selected
        self.scope = state_scope(
            journal.binding["service_id"], r["backend"]["allowed_account_ids"][0], r["backend"]["bucket"]
        )
        self.scope_sha = checksum(self.scope)

    def collect(self, budget):
        require(
            self.journal is self._original[0]
            and self.reader is self._original[1]
            and self.journal.coordinator is self._original[2]
            and checksum(self.scope) == self.scope_sha,
            "runner_state_control_changed",
        )
        original_scope = deepcopy(self.scope)
        self.journal._components()
        budget.remaining()
        value = self.reader(deepcopy(self.scope), budget)
        require(
            self.scope == original_scope
            and checksum(self.scope) == self.scope_sha
            and self.journal is self._original[0]
            and self.reader is self._original[1]
            and self.journal.coordinator is self._original[2],
            "runner_state_control_changed_during_read",
        )
        require(
            isinstance(value, dict)
            and set(value) == {"scope", "object", "started_at", "observed_at"}
            and value["scope"] == self.scope,
            "runner_state_control_read",
        )
        now = self.journal._now()
        fresh(value["started_at"], now)
        fresh(value["observed_at"], now)
        require(
            _stamp(value["started_at"]) <= _stamp(value["observed_at"]) <= now,
            "runner_state_control_read_time",
        )
        budget.remaining()
        return object_pin(value["object"])


class OperatorRunnerStateProbe:
    def __init__(self, connection, control):
        from platform_core.writer_runtime import OperatorHolderConnection

        require(
            isinstance(connection, OperatorHolderConnection)
            and connection.kind == "runner"
            and isinstance(control, RunnerStateControl)
            and control.journal is connection.journal
            and control.journal.coordinator is connection.remote.coordinator
            and control.journal.verifier is connection.remote.verifier,
            "runner_state_original_components",
        )
        self.connection, self.control = connection, control
        self._original = connection, control, connection.journal
        self.poisoned = False

    def baseline(self):
        return self._run("old", "baseline")

    def deny(self, sample):
        return self._run(sample, "denial")

    def _current(self, e):
        require(
            self.connection is self._original[0]
            and self.control is self._original[1]
            and self.control.journal is self._original[2],
            "runner_state_components_changed",
        )
        journal = self.control.journal
        c = journal.coordinator
        current = journal._current("runner", e["sample"])
        require(all(current[k] == e[k] for k in current), "runner_state_context_changed")
        _, publisher, runner = c._current("runner")
        p = c.publisher.journal["steps"]
        if e["mode"] == "baseline":
            require(
                not p
                and c.runner.journal["state"] == "prepared"
                and publisher["identity_fence"] is None
                and publisher["repository_fence"] is None
                and runner["runner_fence"] is None,
                "runner_state_baseline_before_barriers",
            )
        else:
            require(
                all(
                    p.get(k, {}).get("state") == "observed" and publisher[k + "_fence"] is not None
                    for k in ["identity", "repository"]
                )
                and c.runner.journal["state"] == "observed"
                and runner["runner_fence"] is not None,
                "runner_state_denial_after_barriers",
            )
        journal._window(e)

    def _snapshot(self, e, snapshot, budget):
        c = self.control.journal.coordinator
        role = {k: c.runner.selected["role"][k] for k in ["name", "arn", "id"]}
        _session(snapshot, e | {"role": role}, c.clock())
        require(all(snapshot[k] == e["session"][k] for k in SESSION), "runner_state_actual_session_changed")
        budget.remaining()

    def _run(self, sample, mode):
        require(
            not self.poisoned and sample in {"old", "later"} and mode in {"baseline", "denial"},
            "runner_state_one_shot",
        )
        conn, control = self.connection, self.control
        journal = control.journal
        c = journal.coordinator
        require(
            conn is self._original[0]
            and control is self._original[1]
            and journal is self._original[2]
            and conn.journal is journal
            and conn.remote.coordinator is c
            and conn.remote.verifier is journal.verifier,
            "runner_state_components_changed",
        )
        self.poisoned = True
        with conn._operation() as budget:
            now = journal._now()
            with c._lock():
                d = journal._load()
                checks = d.setdefault("runner_state", {})
                require(
                    len(checks) < 8
                    and all(r["state"] == "observed" for r in checks.values())
                    and all(r["state"] == "observed" for r in d["observations"].values()),
                    "runner_state_unresolved_history",
                )
                selected = control.collect(budget)
                require(
                    all(
                        r["envelope"]["scope"] == control.scope and r["envelope"]["object"] == selected
                        for r in checks.values()
                    ),
                    "runner_state_object_changed",
                )
                require(
                    not checks
                    if mode == "baseline"
                    else any(
                        r["envelope"]["mode"] == "baseline" and r["result"]["outcome"] == "allowed"
                        for r in checks.values()
                    ),
                    "runner_state_baseline_required",
                )
                e = {
                    "schema": 1,
                    "command": "runner_state_read",
                    "command_id": str(uuid4()),
                    "challenge": secrets.token_hex(32),
                    "kind": "runner",
                    "sample": sample,
                    "mode": mode,
                    "binding_sha256": checksum(conn.binding),
                    "holder_selection_sha256": conn.scope,
                    **journal._current("runner", sample),
                    "scope": deepcopy(control.scope),
                    "object": selected,
                    "created_at": now.isoformat(),
                    "expires_at": (now + timedelta(seconds=30)).isoformat(),
                }
                _envelope(e, conn.binding, conn.scope)
                _deadline(budget, e)
                self._current(e)
                key = _key(e)
                require(key not in checks, "runner_state_replay")
                row = checks[key] = {
                    "state": "prepared",
                    "envelope": e,
                    "request_sha256": checksum(e),
                    "authentication": {},
                }
                journal._save(d)
                self._current(e)
                _send(conn.channel, _canonical(e), BODY_LIMIT, budget)
                auth = conn._token(budget)
                intent = _json(_receive(conn.channel, BODY_LIMIT, budget))
                require(
                    isinstance(intent, dict)
                    and set(intent) == {"request_sha256", "session"}
                    and intent["request_sha256"] == checksum(e),
                    "runner_state_intent",
                )
                self._snapshot(e, intent["session"], budget)
                self._current(e)
                row["state"] = "dispatched"
                row["authentication"]["before"] = {
                    k: auth[k] for k in ["token_identity_sha256", "observed_at", "expires_at"]
                }
                journal._save(d)
                self._current(e)
                _send(
                    conn.channel,
                    _canonical(
                        {"schema": 1, "request_sha256": checksum(e), "dispatch_sha256": checksum(row)}
                    ),
                    BODY_LIMIT,
                    budget,
                )
                result = _result(_json(_receive(conn.channel, BODY_LIMIT, budget)))
                row.update(state="returned", result=result, returned_at=journal._now().isoformat())
                journal._save(d)
                require(result["outcome"] in {"allowed", "denied"}, "runner_state_uncertain_result")
                after_auth = conn._token(budget)
                after = _json(_receive(conn.channel, BODY_LIMIT, budget))
                self._snapshot(e, after, budget)
                self._current(e)
                require(control.collect(budget) == selected, "runner_state_control_object_changed")
                require(
                    result["outcome"] == ("allowed" if mode == "baseline" else "denied")
                    and (result["object"] == selected if mode == "baseline" else result["object"] is None),
                    "runner_state_unexpected_result_preserved",
                )
                row["state"] = "observed"
                row["authentication"]["after"] = {
                    k: after_auth[k] for k in ["token_identity_sha256", "observed_at", "expires_at"]
                }
                journal._save(d)
                self._current(e)
                completion = _canonical(
                    {"schema": 1, "request_sha256": checksum(e), "receipt_sha256": checksum(row)}
                )
                _send(conn.channel, completion, BODY_LIMIT, budget)
                conn._confirmation_ack(_canonical(e), completion, budget)
            self.poisoned = False
            return {
                "sample": sample,
                "mode": mode,
                "outcome": result["outcome"],
                "receipt_sha256": checksum(row),
                "permission_denial_verified": False,
                "state_write_or_lock_verified": False,
            }


class HeldRunnerStateProbe:
    def __init__(self, holder, api=None):
        from platform_core.writer_remote import HeldWriterAcquisitions

        require(
            isinstance(holder, HeldWriterAcquisitions) and holder.kind == "runner",
            "runner_state_actual_holder",
        )
        self.holder, self.api = holder, api or RunnerStateCli()
        self.used, self.ids, self.challenges = set(), set(), set()
        self.poisoned = False

    def execute(self, runtime, channel, raw, budget):
        require(not self.poisoned, "runner_state_holder_poisoned")
        self.poisoned = True
        e = _json(raw)
        holder = self.holder
        _envelope(e, holder.binding, holder.scope)
        require(
            raw == _canonical(e)
            and _key(e) not in self.used
            and e["command_id"] not in self.ids
            and e["challenge"] not in self.challenges
            and len(self.used) < 8
            and e["sample"] in holder.confirmed
            and e["sample"] in holder.held,
            "runner_state_original_confirmed_sample",
        )
        self.used.add(_key(e))
        self.ids.add(e["command_id"])
        self.challenges.add(e["challenge"])
        session = holder.held[e["sample"]]
        require(
            e["scope"] == state_scope(holder.binding["service_id"], session._account, e["scope"]["bucket"]),
            "runner_state_holder_account",
        )
        before = session.verify()
        require(all(before[k] == e["session"][k] for k in SESSION), "runner_state_holder_session")
        runtime._token(channel, budget)
        _send(
            channel,
            _canonical({"request_sha256": checksum(e), "session": {k: before[k] for k in SNAPSHOT}}),
            BODY_LIMIT,
            budget,
        )
        ack = _json(_receive(channel, BODY_LIMIT, budget))
        require(
            isinstance(ack, dict)
            and set(ack) == {"schema", "request_sha256", "dispatch_sha256"}
            and type(ack["schema"]) is int
            and ack["schema"] == 1
            and ack["request_sha256"] == checksum(e)
            and _hash(ack["dispatch_sha256"]),
            "runner_state_dispatch_ack",
        )
        result = {"outcome": "uncertain", "object": None, "aws_error": None}
        try:
            pin = object_pin(self.api(deepcopy(e["scope"]), session, budget))
            result.update(outcome="allowed", object=pin)
        except AwsFailure as error:
            code = error.code if error.code in ERRORS else "unclassified"
            result.update(outcome="denied" if code in DENIALS else "uncertain", aws_error=code)
        except Exception:
            result["outcome"] = "invalid"
        _send(channel, _canonical(_result(result)), BODY_LIMIT, budget)
        require(session is holder.held[e["sample"]], "runner_state_held_object_changed")
        after = session.verify()
        runtime._token(channel, budget)
        _send(channel, _canonical({k: after[k] for k in SNAPSHOT}), BODY_LIMIT, budget)
        completion = _receive(channel, BODY_LIMIT, budget)
        value = _json(completion)
        require(
            isinstance(value, dict)
            and set(value) == {"schema", "request_sha256", "receipt_sha256"}
            and type(value["schema"]) is int
            and value["schema"] == 1
            and value["request_sha256"] == checksum(e)
            and _hash(value["receipt_sha256"]),
            "runner_state_completion",
        )
        self.poisoned = False
        return completion
