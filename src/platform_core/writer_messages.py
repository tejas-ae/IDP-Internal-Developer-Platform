"""Durable one-shot observations of sessions already acquired by an original action.

The trusted send callback still needs the reviewed TLS transport. This component
issues no credentials and accepts no arbitrary command or cloud-denial proof.
"""

import hashlib
import json
import os
import secrets
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from platform_core.delete_guard import canonical_uuid, fresh
from platform_core.deletion_inventory import checksum, require
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.writer_acquisition import WriterAcquisitions
from platform_core.writer_auth import HolderTokenVerifier, _pairs

SESSION = {"kind", "session_binding_version", "role_sha256", "session_sha256", "expires_at"}
ENVELOPE = {
    "schema",
    "command",
    "command_id",
    "challenge",
    "kind",
    "sample",
    "binding_sha256",
    "holder_selection_sha256",
    "acquisition_sha256",
    "policy_sha256",
    "session",
    "created_at",
    "expires_at",
}


def _json(raw):
    def invalid(_):
        raise Rejected("holder_message_nonfinite_json")

    return json.loads(raw, object_pairs_hook=_pairs, parse_constant=invalid)


def _stamp(value):
    require(isinstance(value, str), "holder_message_time")
    result = datetime.fromisoformat(value)
    require(result.tzinfo is not None, "holder_message_time")
    return result


def _hash(value):
    return isinstance(value, str) and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _key(envelope):
    return checksum({k: envelope[k] for k in ("kind", "sample", "acquisition_sha256", "policy_sha256")})


def observation_envelope(e, binding_sha256, holder_scope):
    require(
        isinstance(e, dict)
        and set(e) == ENVELOPE
        and type(e["schema"]) is int
        and e["schema"] == 1
        and e["command"] == "observe_session"
        and canonical_uuid(e["command_id"])
        and _hash(e["challenge"])
        and e["kind"] in {"publisher", "runner"}
        and e["sample"] in {"old", "later"}
        and e["binding_sha256"] == binding_sha256
        and e["holder_selection_sha256"] == holder_scope
        and _hash(e["acquisition_sha256"])
        and _hash(e["policy_sha256"]),
        "holder_message_envelope",
    )
    s = e["session"]
    require(
        isinstance(s, dict)
        and set(s) == SESSION
        and s["kind"] == e["kind"]
        and type(s["session_binding_version"]) is int
        and s["session_binding_version"] == 2
        and _hash(s["role_sha256"])
        and _hash(s["session_sha256"]),
        "holder_message_session",
    )
    require(
        _stamp(e["expires_at"]) - _stamp(e["created_at"]) == timedelta(seconds=30)
        and _stamp(s["expires_at"]) > _stamp(e["expires_at"]),
        "holder_message_envelope_time",
    )


class HolderObservationJournal:
    """Serialize observations with the original acquisition lock and catalog guard.

    Create once alongside acquisitions.json; reopen that same retained directory
    after failure. A saved dispatch is never resent. read() exposes historical
    bounded records, not a fresh observation or a reconciliation authorization.
    """

    def __init__(self, coordinator, verifier, *, create=False, clock=None):
        require(
            isinstance(coordinator, WriterAcquisitions)
            and isinstance(verifier, HolderTokenVerifier)
            and type(create) is bool,
            "holder_message_components",
        )
        self.coordinator, self.verifier = coordinator, verifier
        self.binding = deepcopy(coordinator.binding)
        self.targets, self.holder_scope = coordinator.targets, verifier.scope
        self.clock = clock or (lambda: datetime.now(UTC))
        self.path = coordinator.directory / "holder-observations.json"
        self.poisoned = False
        with coordinator._lock():
            self._components()
            if create:
                require(not os.path.lexists(self.path), "holder_message_already_created")
                self._save(
                    {
                        "schema": 1,
                        "binding": self.binding,
                        "targets_sha256": self.targets,
                        "holder_selection_sha256": self.holder_scope,
                        "observations": {},
                    }
                )
            self._load()

    def _components(self):
        c, v = self.coordinator, self.verifier
        require(
            c.binding == v.binding == self.binding
            and c.targets == self.targets
            and v.scope == self.holder_scope
            and c.context_reader is v.contexts
            and c.contexts == v.contexts.contexts
            and c.publisher.guard == c.runner.guard == v.guard
            and checksum(v._selection()) == self.holder_scope,
            "holder_message_original_components_changed",
        )

    def _now(self):
        value = self.clock()
        require(isinstance(value, datetime) and value.tzinfo is not None, "holder_message_clock")
        return value

    def _window(self, envelope):
        now = self._now()
        started = _stamp(envelope["created_at"])
        require(started <= now <= _stamp(envelope["expires_at"]), "holder_message_window_expired_or_reversed")
        fresh(started.isoformat(), now)
        require(
            (_stamp(envelope["session"]["expires_at"]) - now).total_seconds() > 30,
            "holder_message_session_lifetime",
        )
        return now

    def _envelope(self, e):
        observation_envelope(e, checksum(self.binding), self.holder_scope)

    def _load(self):
        try:
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as handle:
                self.coordinator._private_file(handle.fileno())
                raw = handle.read(131073)
            require(len(raw) <= 131072, "holder_message_journal_size")
            d = _json(raw)
            require(
                isinstance(d, dict)
                and set(d)
                in (
                    {"schema", "binding", "targets_sha256", "holder_selection_sha256", "observations"},
                    {
                        "schema",
                        "binding",
                        "targets_sha256",
                        "holder_selection_sha256",
                        "observations",
                        "runner_state",
                    },
                )
                and type(d["schema"]) is int
                and d["schema"] == 1
                and d["binding"] == self.binding
                and d["targets_sha256"] == self.targets
                and d["holder_selection_sha256"] == self.holder_scope
                and isinstance(d["observations"], dict)
                and len(d["observations"]) <= 16,
                "holder_message_journal_scope",
            )
            if "runner_state" in d:
                from platform_core.runner_state_probe import validate_state_checks

                validate_state_checks(d["runner_state"], self.binding, self.holder_scope)
            identifiers, challenges = set(), set()
            for key, row in d["observations"].items():
                require(
                    isinstance(row, dict) and row.get("state") in {"prepared", "dispatched", "observed"},
                    "holder_message_record",
                )
                expected = {"state", "envelope", "request_sha256"}
                if row["state"] != "prepared":
                    expected.add("dispatched_at")
                if row["state"] == "observed":
                    expected.add("receipt")
                require(set(row) == expected, "holder_message_record_shape")
                e = row["envelope"]
                self._envelope(e)
                require(
                    e["command_id"] not in identifiers and e["challenge"] not in challenges,
                    "holder_message_duplicate_identity",
                )
                identifiers.add(e["command_id"])
                challenges.add(e["challenge"])
                require(
                    key == _key(e) and row["request_sha256"] == checksum(e), "holder_message_record_binding"
                )
                if row["state"] != "prepared":
                    require(
                        _stamp(e["created_at"]) <= _stamp(row["dispatched_at"]) <= _stamp(e["expires_at"]),
                        "holder_message_dispatch_time",
                    )
                if row["state"] == "observed":
                    self._receipt(row["receipt"], row)
            return d
        except Exception:
            raise Rejected("holder_message_original_journal_unavailable") from None

    def _save(self, journal):
        durable_save(self.path, journal)
        require(self._load() == journal, "holder_message_persistence_readback")

    def _current(self, kind, sample):
        from platform_core.writer_remote import remote_ready

        self._components()
        remote_ready(self.coordinator)
        role, publisher, runner = self.coordinator._current(kind)
        acquisitions = self.coordinator._load()
        row = acquisitions["slots"].get(kind + ":" + sample, {})
        require(
            row.get("state") == "observed"
            and all(v["state"] == "observed" for v in acquisitions["slots"].values()),
            "holder_message_observed_acquisition_required",
        )
        session = {k: row["session"][k] for k in SESSION}
        require(session["role_sha256"] == checksum(role), "holder_message_original_role")
        policy = checksum(
            {
                "identity": publisher["identity_fence"],
                "repository": publisher["repository_fence"],
                "runner": runner["runner_fence"],
                "publisher_journal": self.coordinator.publisher.journal,
                "runner_journal": self.coordinator.runner.journal,
            }
        )
        return {"session": session, "acquisition_sha256": checksum(row), "policy_sha256": policy}

    def _unchanged(self, envelope):
        current = self._current(envelope["kind"], envelope["sample"])
        require(
            all(envelope[k] == v for k, v in current.items()), "holder_message_acquisition_or_policy_changed"
        )
        self._window(envelope)

    def read(self):
        with self.coordinator._lock():
            self._components()
            return deepcopy(self._load())

    def prepare(self, kind, sample):
        require(not self.poisoned, "holder_message_restart_required")
        self.poisoned = True
        started = self._now()
        require(kind in {"publisher", "runner"} and sample in {"old", "later"}, "holder_message_sample")
        with self.coordinator._lock():
            journal = self._load()
            require(
                all(row["state"] == "observed" for row in journal["observations"].values()),
                "holder_message_pending_observation",
            )
            require(
                all(row["state"] == "observed" for row in journal.get("runner_state", {}).values()),
                "holder_message_pending_state_read",
            )
            require(len(journal["observations"]) < 16, "holder_message_capacity")
            current = self._current(kind, sample)
            now = started
            e = {
                "schema": 1,
                "command": "observe_session",
                "command_id": str(uuid4()),
                "challenge": secrets.token_hex(32),
                "kind": kind,
                "sample": sample,
                "binding_sha256": checksum(self.binding),
                "holder_selection_sha256": self.holder_scope,
                **current,
                "created_at": now.isoformat(),
                "expires_at": (now + timedelta(seconds=30)).isoformat(),
            }
            self._envelope(e)
            self._window(e)
            require(_key(e) not in journal["observations"], "holder_message_logical_replay_refused")
            journal["observations"][_key(e)] = {
                "state": "prepared",
                "envelope": e,
                "request_sha256": checksum(e),
            }
            self._save(journal)
            self._unchanged(e)
            self.poisoned = False
            return deepcopy(e)

    def _receipt(self, value, row):
        e = row["envelope"]
        require(
            isinstance(value, dict)
            and set(value)
            == {
                "classification",
                "request_sha256",
                "reply_sha256",
                "session",
                "authentication",
                "observed_at",
                "permission_denial_verified",
                "message_transport_verified",
                "independent_cloud_observation",
            }
            and value["classification"]
            == "Authenticated holder-reported session observation; no independent cloud denial proof"
            and value["request_sha256"] == row["request_sha256"]
            and _hash(value["reply_sha256"])
            and all(
                value[k] is False
                for k in (
                    "permission_denial_verified",
                    "message_transport_verified",
                    "independent_cloud_observation",
                )
            ),
            "holder_message_receipt",
        )
        s, auth = value["session"], value["authentication"]
        require(
            isinstance(s, dict)
            and set(s) == SESSION | {"started_at", "observed_at", "permission_denial_verified"}
            and all(s[k] == v for k, v in e["session"].items())
            and s["permission_denial_verified"] is False
            and isinstance(auth, dict)
            and set(auth) == {"token_identity_sha256", "observed_at", "expires_at"}
            and _hash(auth["token_identity_sha256"]),
            "holder_message_receipt_scope",
        )
        ended = _stamp(value["observed_at"])
        sent = _stamp(row["dispatched_at"])
        require(
            _stamp(e["created_at"]) <= sent <= ended <= _stamp(e["expires_at"])
            and sent - timedelta(seconds=5)
            <= _stamp(s["started_at"])
            <= _stamp(s["observed_at"])
            <= ended + timedelta(seconds=5)
            and sent <= _stamp(auth["observed_at"]) <= ended
            and (_stamp(s["expires_at"]) - ended).total_seconds() > 30
            and (_stamp(auth["expires_at"]) - ended).total_seconds() > 30,
            "holder_message_receipt_time",
        )
        fresh(s["started_at"], ended)

    def dispatch(self, envelope, send):
        """Call trusted send(canonical_request_bytes) once after durable dispatch.

        send returns (purpose_token, reply_bytes). The future TLS adapter must
        authenticate the operator endpoint, protect bodies/tokens, bound I/O and
        never retry. No adapter, listener or holder executor is installed here.
        """
        require(not self.poisoned, "holder_message_restart_required")
        self.poisoned = True
        try:
            require(callable(send), "holder_message_transport_required")
            self._envelope(envelope)
            with self.coordinator._lock():
                journal = self._load()
                row = journal["observations"].get(_key(envelope))
                require(
                    row is not None
                    and row["state"] == "prepared"
                    and row["envelope"] == envelope
                    and all(v is row or v["state"] == "observed" for v in journal["observations"].values()),
                    "holder_message_dispatch_replay_or_foreign",
                )
                self._unchanged(envelope)
                row.update(state="dispatched", dispatched_at=self._now().isoformat())
                self._save(journal)
                self._unchanged(envelope)
                token, raw = send(
                    json.dumps(envelope, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
                )
                require(isinstance(raw, bytes) and 0 < len(raw) <= 16384, "holder_message_reply_size")
                auth = self.verifier.verify(envelope["kind"], token)
                del token
                self._unchanged(envelope)
                reply = _json(raw)
                require(
                    isinstance(reply, dict)
                    and set(reply) == {"schema", "command_id", "challenge", "request_sha256", "session"}
                    and type(reply["schema"]) is int
                    and reply["schema"] == 1
                    and all(reply[k] == envelope[k] for k in ("command_id", "challenge"))
                    and reply["request_sha256"] == row["request_sha256"],
                    "holder_message_reply_binding",
                )
                receipt = {
                    "classification": "Authenticated holder-reported session observation; no independent cloud denial proof",
                    "request_sha256": row["request_sha256"],
                    "reply_sha256": hashlib.sha256(raw).hexdigest(),
                    "session": reply["session"],
                    "authentication": {
                        k: auth[k] for k in ("token_identity_sha256", "observed_at", "expires_at")
                    },
                    "observed_at": self._now().isoformat(),
                    "permission_denial_verified": False,
                    "message_transport_verified": False,
                    "independent_cloud_observation": False,
                }
                self._receipt(receipt, row)
                row.update(state="observed", receipt=receipt)
                self._save(journal)
                self._unchanged(envelope)
                require(
                    self._window(envelope) >= _stamp(receipt["observed_at"]), "holder_message_clock_reversed"
                )
                require(
                    (_stamp(auth["expires_at"]) - self._now()).total_seconds() > 30,
                    "holder_message_authentication_expired",
                )
                self.poisoned = False
                return deepcopy(receipt)
        except Exception:
            raise Rejected("holder_message_dispatch_unresolved_read_original_journal") from None
