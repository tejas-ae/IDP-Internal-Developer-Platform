"""One-shot acquisition messages; trusted transport and actual hosting remain separate.

The operator retains original journals. The holder retains real session objects.
No credentials, arbitrary command, retry, journal import or live endpoint lives here.
"""

import hashlib
import os
import secrets
import threading
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from platform_core.delete_guard import canonical_uuid, fresh, validate_binding
from platform_core.deletion_inventory import checksum, require
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.writer_acquisition import WriterAcquisitions
from platform_core.writer_auth import HolderTokenVerifier
from platform_core.writer_exchange import HolderSessionExecutor, _canonical
from platform_core.writer_messages import SESSION, _hash, _json, _stamp
from platform_core.writer_session import WriterSession

NAME = "remote-acquisitions.json"
LIMIT = 16384
AUTH = {"token_identity_sha256", "observed_at", "expires_at"}


def _body(raw):
    require(isinstance(raw, bytes) and 0 < len(raw) <= LIMIT, "remote_acquisition_body_size")
    value = _json(raw)
    require(_canonical(value) == raw, "remote_acquisition_canonical_body")
    return value


def _window(e, clock):
    now = clock()
    require(isinstance(now, datetime) and now.tzinfo is not None, "remote_acquisition_clock")
    require(_stamp(e["created_at"]) <= now <= _stamp(e["expires_at"]), "remote_acquisition_window")
    fresh(e["created_at"], now)
    return now


def _session(s, e, now):
    require(
        isinstance(s, dict)
        and set(s) == SESSION | {"started_at", "observed_at", "permission_denial_verified"}
        and s["kind"] == e["kind"]
        and type(s["session_binding_version"]) is int
        and s["session_binding_version"] == 2
        and s["role_sha256"] == checksum(e["role"])
        and _hash(s["session_sha256"])
        and s["permission_denial_verified"] is False
        and _stamp(e["created_at"]) - timedelta(seconds=5)
        <= _stamp(s["started_at"])
        <= _stamp(s["observed_at"])
        <= now + timedelta(seconds=5)
        and (_stamp(s["expires_at"]) - now).total_seconds() > 30,
        "remote_acquisition_session",
    )
    fresh(s["started_at"], now)


def _envelope(e, binding, scope):
    require(
        isinstance(e, dict)
        and set(e)
        == {
            "schema",
            "command",
            "command_id",
            "challenge",
            "kind",
            "sample",
            "binding_sha256",
            "holder_selection_sha256",
            "targets_sha256",
            "role",
            "policy_sha256",
            "previous_session_sha256",
            "created_at",
            "expires_at",
        }
        and type(e["schema"]) is int
        and e["schema"] == 1
        and e["command"] == "acquire_session"
        and canonical_uuid(e["command_id"])
        and _hash(e["challenge"])
        and e["kind"] in {"publisher", "runner"}
        and e["sample"] in {"old", "later"}
        and e["binding_sha256"] == checksum(binding)
        and e["holder_selection_sha256"] == scope
        and all(_hash(e[k]) for k in ("targets_sha256", "policy_sha256"))
        and isinstance(e["role"], dict)
        and set(e["role"]) == {"name", "arn", "id"}
        and (
            e["previous_session_sha256"] is None
            if e["sample"] == "old"
            else _hash(e["previous_session_sha256"])
        )
        and _stamp(e["expires_at"]) - _stamp(e["created_at"]) == timedelta(seconds=30),
        "remote_acquisition_envelope",
    )


def _read(c):
    fd = os.open(c.directory / NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as handle:
        c._private_file(handle.fileno())
        raw = handle.read(131073)
    require(len(raw) <= 131072, "remote_acquisition_journal_size")
    d = _json(raw)
    require(
        isinstance(d, dict)
        and set(d) == {"schema", "binding", "targets_sha256", "holder_selection_sha256", "requests"}
        and type(d["schema"]) is int
        and d["schema"] == 1
        and d["binding"] == c.binding
        and d["targets_sha256"] == c.targets
        and _hash(d["holder_selection_sha256"])
        and isinstance(d["requests"], dict)
        and len(d["requests"]) <= 4,
        "remote_acquisition_journal",
    )
    identifiers, challenges = set(), set()
    for slot, row in d["requests"].items():
        require(
            isinstance(row, dict)
            and set(row)
            in (
                {"state", "envelope", "request_sha256"},
                {"state", "envelope", "request_sha256", "begin"},
                {"state", "envelope", "request_sha256", "begin", "receipt"},
            )
            and row["state"] in {"dispatched", "observed"}
            and (row["state"] == "observed") == ("receipt" in row),
            "remote_acquisition_row",
        )
        e = row["envelope"]
        _envelope(e, c.binding, d["holder_selection_sha256"])
        require(
            slot == e["kind"] + ":" + e["sample"]
            and row["request_sha256"] == checksum(e)
            and e["command_id"] not in identifiers
            and e["challenge"] not in challenges,
            "remote_acquisition_request_changed",
        )
        identifiers.add(e["command_id"])
        challenges.add(e["challenge"])
        if "begin" in row:
            b = row["begin"]
            require(
                isinstance(b, dict)
                and set(b) == {"ack", "authentication"}
                and isinstance(b["ack"], dict)
                and set(b["ack"]) == {"schema", "request_sha256", "intent_sha256", "acquisition_id"}
                and type(b["ack"]["schema"]) is int
                and b["ack"]["schema"] == 1
                and b["ack"]["request_sha256"] == checksum(e)
                and _hash(b["ack"]["intent_sha256"])
                and canonical_uuid(b["ack"]["acquisition_id"]),
                "remote_acquisition_saved_begin",
            )
            _authentication(b["authentication"], e, _stamp(b["authentication"]["observed_at"]))
        if "receipt" in row:
            r = row["receipt"]
            require(
                isinstance(r, dict)
                and set(r)
                == {
                    "acquisition_sha256",
                    "reply_sha256",
                    "authentication",
                    "observed_at",
                    "message_transport_verified",
                    "independent_cloud_observation",
                    "permission_denial_verified",
                    "issued_after_barrier_verified",
                }
                and all(_hash(r[k]) for k in ("acquisition_sha256", "reply_sha256"))
                and all(
                    r[k] is False
                    for k in (
                        "message_transport_verified",
                        "independent_cloud_observation",
                        "permission_denial_verified",
                        "issued_after_barrier_verified",
                    )
                )
                and _stamp(e["created_at"]) <= _stamp(r["observed_at"]) <= _stamp(e["expires_at"]),
                "remote_acquisition_saved_receipt",
            )
            _authentication(r["authentication"], e, _stamp(r["observed_at"]))
    return d


def _authentication(a, e, now):
    require(
        isinstance(a, dict)
        and set(a) == AUTH
        and _hash(a["token_identity_sha256"])
        and _stamp(e["created_at"]) <= _stamp(a["observed_at"]) <= now
        and (_stamp(a["expires_at"]) - now).total_seconds() > 30,
        "remote_acquisition_authentication_time",
    )


def _policy(c):
    publisher, runner = c.publisher.read(), c.runner.read()
    return checksum(
        {
            "publisher_journal": c.publisher.journal,
            "runner_journal": c.runner.journal,
            "identity": publisher["identity_fence"],
            "repository": publisher["repository_fence"],
            "runner": runner["runner_fence"],
        }
    )


def _provenance(p, kind):
    expected = (
        {"kind", "execution_sha256"}
        if kind == "publisher"
        else {"kind", "pod_context_sha256", "token_claims_signature_verified_locally"}
    )
    require(
        isinstance(p, dict)
        and set(p) == expected
        and p["kind"] == ("verified_github_oidc" if kind == "publisher" else "fixed_pod_identity_agent")
        and _hash(p["execution_sha256" if kind == "publisher" else "pod_context_sha256"])
        and (kind == "publisher" or p["token_claims_signature_verified_locally"] is False),
        "remote_acquisition_provenance",
    )


def remote_ready(c):
    """Called under the original lock before another holder observation."""
    if not os.path.lexists(c.directory / NAME):
        return
    d, original = _read(c), c._load()
    require(
        set(d["requests"]) == set(original["slots"])
        and all(
            row["state"] == "observed"
            and row["receipt"]["acquisition_sha256"] == checksum(original["slots"][slot])
            and row["begin"]["ack"]["intent_sha256"] == original["slots"][slot]["intent_sha256"]
            and row["begin"]["ack"]["acquisition_id"] == original["slots"][slot]["intent"]["acquisition_id"]
            for slot, row in d["requests"].items()
        ),
        "remote_acquisition_unresolved",
    )


class RemoteWriterAcquisitions:
    """Operator-side durable protocol, driven by a trusted authenticated transport.

    exchange(request_bytes, begin) returns purpose_token, bounded_reply_bytes.
    It must protect the entire bidirectional exchange with reviewed TLS. This
    callback is not a public endpoint. Uncertainty consumes the original request.
    """

    def __init__(self, coordinator, verifier, *, create=False, clock=None):
        require(
            isinstance(coordinator, WriterAcquisitions)
            and isinstance(verifier, HolderTokenVerifier)
            and type(create) is bool,
            "remote_acquisition_components",
        )
        self.coordinator, self.verifier = coordinator, verifier
        self.binding, self.scope = deepcopy(coordinator.binding), verifier.scope
        self.clock = clock or (lambda: datetime.now(UTC))
        self.path, self.poisoned = coordinator.directory / NAME, False
        with coordinator._lock():
            self._components()
            if create:
                require(
                    not os.path.lexists(self.path) and not coordinator._load()["slots"],
                    "remote_acquisition_fresh_original_required",
                )
                self._save(
                    {
                        "schema": 1,
                        "binding": self.binding,
                        "targets_sha256": coordinator.targets,
                        "holder_selection_sha256": self.scope,
                        "requests": {},
                    }
                )
            self._load()

    def _components(self):
        c, v = self.coordinator, self.verifier
        require(
            c.binding == v.binding == self.binding
            and c.context_reader is v.contexts
            and c.contexts == v.contexts.contexts
            and c.publisher.guard == c.runner.guard == v.guard
            and v.scope == self.scope == checksum(v._selection()),
            "remote_acquisition_original_components",
        )

    def _load(self):
        d = _read(self.coordinator)
        require(d["holder_selection_sha256"] == self.scope, "remote_acquisition_holder_changed")
        return d

    def _save(self, d):
        durable_save(self.path, d)
        require(self._load() == d, "remote_acquisition_persistence_readback")

    def read(self):
        with self.coordinator._lock():
            self._components()
            return deepcopy(self._load())

    def _current(self, e):
        self._components()
        c = self.coordinator
        role = c._barriers(e["kind"], e["sample"])
        policy = _policy(c)
        require(role == e["role"] and policy == e["policy_sha256"], "remote_acquisition_policy_changed")
        return _window(e, self.clock)

    def collect(self, kind, sample, exchange):
        require(not self.poisoned, "remote_acquisition_restart_required")
        require(
            kind in {"publisher", "runner"} and sample in {"old", "later"} and callable(exchange),
            "remote_acquisition_sample",
        )
        self.poisoned = True
        c = self.coordinator
        with c._lock():
            self._components()
            d, original = self._load(), c._load()
            slot = kind + ":" + sample
            require(slot not in d["requests"] and slot not in original["slots"], "remote_acquisition_replay")
            remote_ready(c)
            started = self.clock()
            require(isinstance(started, datetime) and started.tzinfo is not None, "remote_acquisition_clock")
            role = c._barriers(kind, sample)
            previous = None
            if sample == "later":
                old = original["slots"].get(kind + ":old", {})
                require(old.get("state") == "observed", "remote_acquisition_old_required")
                previous = old["session"]["session_sha256"]
            e = {
                "schema": 1,
                "command": "acquire_session",
                "command_id": str(uuid4()),
                "challenge": secrets.token_hex(32),
                "kind": kind,
                "sample": sample,
                "binding_sha256": checksum(self.binding),
                "holder_selection_sha256": self.scope,
                "targets_sha256": c.targets,
                "role": role,
                "previous_session_sha256": previous,
                "policy_sha256": _policy(c),
                "created_at": started.isoformat(),
                "expires_at": (started + timedelta(seconds=30)).isoformat(),
            }
            _envelope(e, self.binding, self.scope)
            self._current(e)
            row = {"state": "dispatched", "envelope": e, "request_sha256": checksum(e)}
            d["requests"][slot] = row
            self._save(d)
            self._current(e)
            called = 0

            def begin(token, raw):
                nonlocal called
                called += 1
                require(called == 1, "remote_acquisition_begin_repeated")
                auth = self.verifier.verify(kind, token)
                intent = _body(raw)
                c._intent(intent, kind)
                require(intent["previous_session_sha256"] == previous, "remote_acquisition_previous_changed")
                self._current(e)
                original["slots"][slot] = {
                    "state": "dispatched",
                    "intent": intent,
                    "intent_sha256": checksum(intent),
                }
                c._save(original)
                ack = {
                    "schema": 1,
                    "request_sha256": checksum(e),
                    "intent_sha256": checksum(intent),
                    "acquisition_id": intent["acquisition_id"],
                }
                row["begin"] = {"ack": ack, "authentication": {k: auth[k] for k in AUTH}}
                self._save(d)
                self._current(e)
                _authentication(row["begin"]["authentication"], e, _window(e, self.clock))
                return _canonical(ack)

            token, raw = exchange(_canonical(e), begin)
            require(called == 1 and "begin" in row, "remote_acquisition_begin_required")
            auth = self.verifier.verify(kind, token)
            reply = _body(raw)
            require(
                isinstance(reply, dict)
                and set(reply)
                == {
                    "schema",
                    "request_sha256",
                    "intent_sha256",
                    "acquisition_id",
                    "session",
                    "previous",
                    "provenance",
                }
                and type(reply["schema"]) is int
                and reply["schema"] == 1
                and all(reply[k] == row["begin"]["ack"][k] for k in row["begin"]["ack"]),
                "remote_acquisition_reply_binding",
            )
            now = self._current(e)
            _session(reply["session"], e, now)
            if sample == "later":
                _session(reply["previous"], e, now)
                require(
                    reply["previous"]["session_sha256"] == previous != reply["session"]["session_sha256"]
                    and all(
                        reply["previous"][k] == original["slots"][kind + ":old"]["session"][k]
                        for k in SESSION
                    ),
                    "remote_acquisition_old_snapshot_changed",
                )
            else:
                require(reply["previous"] is None, "remote_acquisition_unexpected_previous")
            _provenance(reply["provenance"], kind)
            acquired = original["slots"][slot]
            acquired.update(
                state="observed", session={k: reply["session"][k] for k in SESSION | {"observed_at"}}
            )
            c._save(original)
            now = self._current(e)
            authentication = {k: auth[k] for k in AUTH}
            _authentication(authentication, e, now)
            receipt = {
                "acquisition_sha256": checksum(acquired),
                "reply_sha256": hashlib.sha256(raw).hexdigest(),
                "authentication": authentication,
                "observed_at": now.isoformat(),
                "message_transport_verified": False,
                "independent_cloud_observation": False,
                "permission_denial_verified": False,
                "issued_after_barrier_verified": False,
            }
            row.update(state="observed", receipt=receipt)
            self._save(d)
            now = self._current(e)
            _session(reply["session"], e, now)
            if reply["previous"] is not None:
                _session(reply["previous"], e, now)
            _authentication(authentication, e, now)
            remote_ready(c)
            self.poisoned = False
            return deepcopy(receipt)


class HeldWriterAcquisitions:
    """Holder-local actual objects; the trusted collector is the maintained issuer path.

    A failed or unknown exchange poisons this instance. Restart loses its objects;
    it cannot recover an old session from any saved metadata.
    """

    def __init__(self, binding, holder_scope, kind, collector, *, clock=None):
        validate_binding(binding)
        require(
            binding["evidence_mode"] == "aws"
            and binding["step"] == "writers_fenced"
            and _hash(holder_scope)
            and kind in {"publisher", "runner"}
            and callable(collector),
            "remote_holder_components",
        )
        self.binding, self.scope, self.kind = deepcopy(binding), holder_scope, kind
        self.collector, self.clock = collector, clock or (lambda: datetime.now(UTC))
        self.held, self.receipts, self.poisoned = {}, {}, False
        self.executors = {}
        self.intents, self.envelopes, self.confirmed = {}, {}, {}
        self.lock = threading.Lock()

    def collect(self, raw, begin):
        require(self.lock.acquire(blocking=False), "remote_holder_busy")
        try:
            require(not self.poisoned, "remote_holder_restart_required")
            self.poisoned = True
            e = _body(raw)
            _envelope(e, self.binding, self.scope)
            require(
                e["kind"] == self.kind and callable(begin) and e["sample"] not in self.held,
                "remote_holder_sample",
            )
            _window(e, self.clock)
            previous = self.held.get("old")
            require((previous is None) == (e["sample"] == "old"), "remote_holder_actual_old_required")
            if previous is not None:
                require(
                    previous.verify()["session_sha256"] == e["previous_session_sha256"],
                    "remote_holder_original_old_changed",
                )
            called, original_intent = 0, None

            def acknowledged(intent):
                nonlocal called, original_intent
                called += 1
                extra = (
                    {"execution", "workflow", "session_name"} if self.kind == "publisher" else {"pod_context"}
                )
                require(
                    called == 1
                    and isinstance(intent, dict)
                    and set(intent)
                    == {"kind", "role", "service_id", "acquisition_id", "previous_session_sha256"} | extra
                    and intent.get("kind") == self.kind
                    and intent.get("role") == e["role"]
                    and intent.get("service_id") == self.binding["service_id"]
                    and canonical_uuid(intent.get("acquisition_id"))
                    and intent.get("previous_session_sha256") == e["previous_session_sha256"],
                    "remote_holder_intent",
                )
                _window(e, self.clock)
                original_intent = deepcopy(intent)
                ack = _body(begin(_canonical(intent)))
                require(
                    isinstance(ack, dict)
                    and type(ack.get("schema")) is int
                    and ack
                    == {
                        "schema": 1,
                        "request_sha256": checksum(e),
                        "intent_sha256": checksum(intent),
                        "acquisition_id": intent["acquisition_id"],
                    },
                    "remote_holder_begin_acknowledgement",
                )
                _window(e, self.clock)
                return intent["acquisition_id"]

            session, receipt = self.collector(acknowledged, previous)
            require(
                called == 1
                and isinstance(session, WriterSession)
                and isinstance(receipt, dict)
                and receipt.get("acquisition_id") == original_intent["acquisition_id"]
                and receipt.get("intent_sha256") == checksum(original_intent)
                and receipt.get("permission_denial_verified") is False
                and receipt.get("issued_after_barrier_verified") is False,
                "remote_holder_collector_result",
            )
            observed = session.verify()
            require(
                receipt.get("session", {}).get("session_sha256") == observed["session_sha256"],
                "remote_holder_collector_session_changed",
            )
            prior = previous.verify() if previous is not None else None
            now = _window(e, self.clock)

            def selected(s):
                return {
                    k: s[k] for k in SESSION | {"started_at", "observed_at", "permission_denial_verified"}
                }

            observed = selected(observed)
            _session(observed, e, now)
            if prior is not None:
                prior = selected(prior)
                _session(prior, e, now)
                require(
                    prior["session_sha256"] == e["previous_session_sha256"] != observed["session_sha256"],
                    "remote_holder_cached_or_changed_session",
                )
            _provenance(receipt.get("provenance"), self.kind)
            body = {
                "schema": 1,
                "request_sha256": checksum(e),
                "intent_sha256": checksum(original_intent),
                "acquisition_id": original_intent["acquisition_id"],
                "session": observed,
                "previous": prior,
                "provenance": receipt["provenance"],
            }
            raw = _canonical(body)
            require(len(raw) <= LIMIT, "remote_acquisition_body_size")
            self.held[e["sample"]], self.receipts[e["sample"]] = session, deepcopy(body)
            self.intents[e["sample"]], self.envelopes[e["sample"]] = deepcopy(original_intent), deepcopy(e)
            self.poisoned = False
            return raw
        finally:
            self.lock.release()

    def executor(self, sample, acquisition):
        require(self.lock.acquire(blocking=False), "remote_holder_busy")
        try:
            return self._executor(sample, acquisition)
        finally:
            self.lock.release()

    def confirm(self, sample, raw):
        """Accept the authenticated operator's exact persisted acquisition metadata.

        This is a transport acknowledgement, not an independent storage proof or
        permission-denial observation. It neither issues nor rebuilds a session.
        """
        require(self.lock.acquire(blocking=False), "remote_holder_busy")
        try:
            require(
                not self.poisoned and sample in self.intents and sample not in self.confirmed,
                "remote_holder_completion_required",
            )
            value = _body(raw)
            require(
                isinstance(value, dict)
                and set(value) == {"schema", "request_sha256", "acquisition", "receipt_sha256"}
                and type(value["schema"]) is int
                and value["schema"] == 1
                and value["request_sha256"] == self.receipts[sample]["request_sha256"]
                and _hash(value["receipt_sha256"]),
                "remote_holder_completion_binding",
            )
            e, r = self.envelopes[sample], self.receipts[sample]
            now = _window(e, self.clock)
            _session(r["session"], e, now)
            if r["previous"] is not None:
                _session(r["previous"], e, now)
            expected = {
                "state": "observed",
                "intent": self.intents[sample],
                "intent_sha256": r["intent_sha256"],
                "session": {k: r["session"][k] for k in SESSION | {"observed_at"}},
            }
            require(value["acquisition"] == expected, "remote_holder_original_observed_acquisition")
            executor = self._executor(sample, value["acquisition"])
            self.confirmed[sample] = deepcopy(value)
            return executor
        except Exception:
            self.poisoned = True
            raise Rejected("remote_holder_completion_unresolved_no_retry") from None
        finally:
            self.lock.release()

    def _executor(self, sample, acquisition):
        require(
            not self.poisoned and sample in self.held and sample in self.receipts,
            "remote_holder_actual_session_required",
        )
        r = self.receipts[sample]
        require(
            acquisition.get("state") == "observed"
            and acquisition.get("intent_sha256") == r["intent_sha256"]
            and acquisition.get("intent", {}).get("acquisition_id") == r["acquisition_id"]
            and acquisition.get("session") == {k: r["session"][k] for k in SESSION | {"observed_at"}},
            "remote_holder_original_observed_acquisition",
        )
        if sample not in self.executors:
            self.executors[sample] = HolderSessionExecutor(
                self.binding, self.scope, self.kind, sample, acquisition, self.held[sample], clock=self.clock
            )
        return self.executors[sample]
