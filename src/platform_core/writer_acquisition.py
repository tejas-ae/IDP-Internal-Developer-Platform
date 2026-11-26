"""Serialize original-action credential collection with private durable intent.

This is an internal operator component, not an HTTP authorization endpoint or a
holding workflow. Trusted callers retain this journal and the old session objects.
Local file locking serializes cooperating users of this same retained directory.
"""

import fcntl
import json
import os
import re
import stat
from contextlib import contextmanager
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

from platform_core.delete_guard import canonical_uuid, fresh, validate_binding
from platform_core.deletion_inventory import checksum, require
from platform_core.publication_action import ActionPublicationFence
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.runner_fence import RunnerFence
from platform_core.writer_session import WriterSession, writer_role

WORKFLOW = ".github/workflows/writer-probes.yml"
SLOTS = {f"{kind}:{sample}" for kind in ("publisher", "runner") for sample in ("old", "later")}


class WriterAcquisitions:
    """Connect trusted collector functions to original policy/catalog controllers.

    context_reader(kind) must freshly observe the selected holding run or admitted
    Pod, returning started_at/observed_at/context. It is trusted internal code;
    uploaded booleans or saved inventories cannot replace it. The authenticated
    remote bridge and holding contexts are separate, still unconnected work.

    Create once at the original private path; restart with create=False. Missing,
    foreign or uncertain journals cannot be adopted or cleared. Old credentials
    stay in memory; restarting loses that capability and cannot recreate it from
    the saved fingerprint. No workflow dispatch, policy write or proof admission
    is performed by this component.
    """

    def __init__(
        self, directory, binding, publisher, runner, contexts, context_reader, *, create=False, clock=None
    ):
        validate_binding(binding)
        require(
            binding["evidence_mode"] == "aws" and binding["step"] == "writers_fenced",
            "writer_acquisition_original_live_action_required",
        )
        require(
            isinstance(publisher, ActionPublicationFence)
            and isinstance(runner, RunnerFence)
            and callable(context_reader)
            and isinstance(contexts, dict)
            and set(contexts) == {"publisher", "runner"}
            and all(isinstance(v, dict) for v in contexts.values())
            and type(create) is bool,
            "writer_acquisition_components_required",
        )
        self.directory = Path(directory)
        self.binding, self.contexts = deepcopy(binding), deepcopy(contexts)
        self.publisher, self.runner = publisher, runner
        self.context_reader = context_reader
        self.clock = clock or (lambda: datetime.now(UTC))
        self.targets = checksum(self._targets())
        self.path = self.directory / "acquisitions.json"
        self.held, self.poisoned = {}, False
        with self._lock():
            self._check_initial_sources()
            if create:
                require(not os.path.lexists(self.path), "writer_acquisition_already_created")
                self._save(
                    {"schema": 1, "binding": self.binding, "targets_sha256": self.targets, "slots": {}}
                )
            self._load()

    def _check_initial_sources(self):
        self._current("publisher")
        self._current("runner")

    def _targets(self):
        return {
            "publisher": self.publisher.selected,
            "runner": self.runner.selected,
            "contexts": self.contexts,
        }

    def _now(self):
        now = self.clock()
        require(isinstance(now, datetime) and now.tzinfo is not None, "writer_acquisition_clock")
        return now

    def _fresh(self, started):
        now = self._now()
        require(now >= started, "writer_acquisition_clock_reversed")
        fresh(started.isoformat(), now)
        return now

    @contextmanager
    def _lock(self):
        # The operator owns and retains this directory; never create a new one on restart.
        info = self.directory.lstat()
        require(
            stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700,
            "writer_acquisition_private_directory_required",
        )
        descriptor = os.open(
            self.directory / "acquisitions.lock",
            os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
            0o600,
        )
        try:
            self._private_file(descriptor)
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Rejected("writer_acquisition_busy") from None
            yield
        finally:
            os.close(descriptor)

    @staticmethod
    def _private_file(descriptor):
        info = os.fstat(descriptor)
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.getuid()
            and info.st_nlink == 1
            and stat.S_IMODE(info.st_mode) == 0o600,
            "writer_acquisition_private_file_required",
        )

    def _load(self):
        try:
            descriptor = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(descriptor, "rb") as handle:
                self._private_file(handle.fileno())
                raw = handle.read(65537)
            require(len(raw) <= 65536, "writer_acquisition_journal_size")
            journal = json.loads(raw)
        except OSError, ValueError:
            raise Rejected("writer_acquisition_original_journal_unavailable") from None
        require(
            isinstance(journal, dict)
            and set(journal) == {"schema", "binding", "targets_sha256", "slots"}
            and type(journal["schema"]) is int
            and journal["schema"] == 1
            and journal["binding"] == self.binding
            and journal["targets_sha256"] == self.targets
            and isinstance(journal["slots"], dict)
            and set(journal["slots"]).issubset(SLOTS),
            "writer_acquisition_journal_changed",
        )
        for slot, row in journal["slots"].items():
            require(
                isinstance(row, dict)
                and set(row)
                in ({"state", "intent", "intent_sha256"}, {"state", "intent", "intent_sha256", "session"})
                and row["state"] in {"dispatched", "observed"}
                and (row["state"] == "observed") == ("session" in row)
                and isinstance(row["intent"], dict)
                and row["intent_sha256"] == checksum(row["intent"])
                and row["intent"].get("kind") == slot.split(":")[0]
                and canonical_uuid(row["intent"].get("acquisition_id")),
                "writer_acquisition_slot_changed",
            )
            kind, sample = slot.split(":")
            self._intent(row["intent"], kind)
            previous = row["intent"]["previous_session_sha256"]
            require(
                previous is None
                if sample == "old"
                else isinstance(previous, str) and re.fullmatch(r"[a-f0-9]{64}", previous),
                "writer_acquisition_previous_scope",
            )
            if row["state"] == "observed":
                observation = row["session"]
                require(
                    isinstance(observation, dict)
                    and set(observation)
                    == {
                        "kind",
                        "session_binding_version",
                        "role_sha256",
                        "session_sha256",
                        "expires_at",
                        "observed_at",
                    }
                    and observation["kind"] == kind
                    and type(observation["session_binding_version"]) is int
                    and observation["session_binding_version"] == 2
                    and observation["role_sha256"] == checksum(row["intent"]["role"])
                    and isinstance(observation["session_sha256"], str)
                    and re.fullmatch(r"[a-f0-9]{64}", observation["session_sha256"]),
                    "writer_acquisition_session_record_changed",
                )
        return journal

    def _intent(self, intent, kind):
        extra = {"execution", "workflow", "session_name"} if kind == "publisher" else {"pod_context"}
        account = self.runner.selected["backend"]["allowed_account_ids"][0]
        role = writer_role(self.binding["service_id"], account, kind, getattr(self, kind).selected["role"])
        require(
            isinstance(intent, dict)
            and set(intent)
            == {"kind", "role", "service_id", "acquisition_id", "previous_session_sha256"} | extra
            and intent["kind"] == kind
            and intent["role"] == role
            and intent["service_id"] == self.binding["service_id"]
            and canonical_uuid(intent["acquisition_id"]),
            "writer_acquisition_intent_scope",
        )
        if kind == "publisher":
            require(
                intent["execution"] == self.contexts[kind]
                and intent["workflow"] == WORKFLOW
                and isinstance(intent["session_name"], str)
                and re.fullmatch(r"idp-writer-[a-f0-9]{32}", intent["session_name"]),
                "writer_acquisition_publisher_scope",
            )
        else:
            require(intent["pod_context"] == self.contexts[kind], "writer_acquisition_runner_scope")

    def _save(self, journal):
        durable_save(self.path, journal)
        require(self._load() == journal, "writer_acquisition_persistence_readback")

    def _components_current(self):
        require(
            self.publisher.binding == self.runner.binding == self.binding
            and self.publisher.guard == self.runner.guard
            and checksum(self._targets()) == self.targets,
            "writer_acquisition_original_components_changed",
        )

    def _unacquired_preparation(self):
        """Check local custody/catalog before creating an empty probe journal.

        No holder observation, credential access or probe dispatch is authorized.
        Actual operations retain _current's fresh policy and context reads.
        """
        self._components_current()
        require(
            not self.poisoned
            and not self.held
            and not self._load()["slots"]
            and not self.publisher.journal["steps"]
            and self.runner.journal["state"] == "prepared",
            "writer_acquisition_unacquired_preparation_required",
        )
        self.publisher._guard()
        self.runner._guard()

    def _current(self, kind):
        self._components_current()
        publisher, runner = self.publisher.read(), self.runner.read()
        account = self.runner.selected["backend"]["allowed_account_ids"][0]
        require(
            self.publisher.selected["service_id"]
            == self.runner.selected["service_id"]
            == self.binding["service_id"]
            and self.publisher.selected["repository"]["arn"].split(":")[4] == account
            and self.publisher.selected["role"]["id"] != self.runner.selected["role"]["id"],
            "writer_acquisition_original_roles_changed",
        )
        role = writer_role(self.binding["service_id"], account, kind, getattr(self, kind).selected["role"])
        context = self.context_reader(kind)
        require(
            isinstance(context, dict)
            and set(context) == {"started_at", "observed_at", "context"}
            and context["context"] == self.contexts[kind],
            "writer_acquisition_holding_context_changed",
        )
        now = self._now()
        fresh(context["started_at"], now)
        fresh(context["observed_at"], now)
        require(
            datetime.fromisoformat(context["started_at"])
            <= datetime.fromisoformat(context["observed_at"])
            <= now,
            "writer_acquisition_holding_context_time",
        )
        return role, publisher, runner

    def _barriers(self, kind, sample):
        role, publisher, runner = self._current(kind)
        p_steps = self.publisher.journal["steps"]
        if sample == "old":
            ready = (
                not p_steps
                and self.runner.journal["state"] == "prepared"
                and all(
                    value is None
                    for value in (
                        publisher["identity_fence"],
                        publisher["repository_fence"],
                        runner["runner_fence"],
                    )
                )
            )
        elif kind == "publisher":
            ready = (
                p_steps.get("identity", {}).get("state") == "observed"
                and "repository" not in p_steps
                and publisher["identity_fence"] is not None
                and publisher["repository_fence"] is None
                and self.runner.journal["state"] == "prepared"
                and runner["runner_fence"] is None
            )
        else:
            ready = (
                all(
                    p_steps.get(k, {}).get("state") == "observed" and publisher[k + "_fence"] is not None
                    for k in ("identity", "repository")
                )
                and self.runner.journal["state"] == "observed"
                and runner["runner_fence"] is not None
            )
        require(ready, "writer_acquisition_barrier_order")
        return role

    def collect(self, kind, sample, acquire):
        """acquire(begin, previous) calls the maintained collector in its held context.

        This callback is trusted code, not an arbitrary submitted program. Before
        issuer I/O it must invoke begin exactly once. No exception is retried;
        a saved dispatch stays unresolved even if acquisition may not have run.
        """
        require(not self.poisoned, "writer_acquisition_restart_required")
        require(
            kind in {"publisher", "runner"} and sample in {"old", "later"} and callable(acquire),
            "writer_acquisition_sample",
        )
        started = self._now()
        self.poisoned = True
        with self._lock():
            journal = self._load()
            require(
                not os.path.lexists(self.directory / "remote-acquisitions.json"),
                "writer_acquisition_remote_mode_requires_remote_path",
            )
            slot = kind + ":" + sample
            require(slot not in journal["slots"], "writer_acquisition_replay_refused")
            require(
                all(row["state"] == "observed" for row in journal["slots"].values()),
                "writer_acquisition_unresolved_dispatch",
            )
            role = self._barriers(kind, sample)
            previous = None
            if sample == "later":
                old = journal["slots"].get(kind + ":old", {})
                previous = self.held.get(kind)
                require(
                    old.get("state") == "observed" and isinstance(previous, WriterSession),
                    "writer_acquisition_old_session_not_held",
                )
                prior = previous.verify()
                require(
                    prior["session_sha256"] == old["session"]["session_sha256"],
                    "writer_acquisition_old_session_changed",
                )
            called = 0

            def begin(intent):
                nonlocal called
                called += 1
                require(called == 1, "writer_acquisition_begin_repeated")
                self._intent(intent, kind)
                require(
                    intent["previous_session_sha256"] == (prior["session_sha256"] if previous else None),
                    "writer_acquisition_intent_scope",
                )
                self._barriers(kind, sample)
                self._fresh(started)
                journal["slots"][slot] = {
                    "state": "dispatched",
                    "intent": deepcopy(intent),
                    "intent_sha256": checksum(intent),
                }
                self._save(journal)
                # Recheck after persistence; losing this acknowledgement never permits retry.
                self._barriers(kind, sample)
                self._fresh(started)
                return intent["acquisition_id"]

            session, receipt = acquire(begin, previous)
            row = journal["slots"].get(slot)
            require(
                called == 1
                and row is not None
                and isinstance(session, WriterSession)
                and isinstance(receipt, dict),
                "writer_acquisition_collector_result",
            )
            observed = session.verify()
            require(
                receipt.get("acquisition_id") == row["intent"]["acquisition_id"]
                and receipt.get("intent_sha256") == row["intent_sha256"]
                and isinstance(receipt.get("session"), dict)
                and receipt["session"].get("session_sha256") == observed["session_sha256"]
                and observed["kind"] == kind
                and observed["role_sha256"] == checksum(role)
                and receipt.get("permission_denial_verified") is False
                and receipt.get("issued_after_barrier_verified") is False,
                "writer_acquisition_collector_binding",
            )
            if previous is not None:
                checked = previous.verify()
                require(
                    checked["session_sha256"] == prior["session_sha256"] != observed["session_sha256"],
                    "writer_acquisition_previous_or_cached_session",
                )
            self._barriers(kind, sample)
            now = self._fresh(started)
            require(
                all(
                    (datetime.fromisoformat(v["expires_at"]) - now).total_seconds() > 30
                    for v in (observed, checked if previous else None)
                    if v
                ),
                "writer_acquisition_lifetime",
            )
            row.update(
                state="observed",
                session={
                    k: observed[k]
                    for k in (
                        "kind",
                        "session_binding_version",
                        "role_sha256",
                        "session_sha256",
                        "expires_at",
                        "observed_at",
                    )
                },
            )
            self._save(journal)
            self._barriers(kind, sample)
            now = self._fresh(started)
            require(
                all(
                    (datetime.fromisoformat(v["expires_at"]) - now).total_seconds() > 30
                    for v in (observed, checked if previous else None)
                    if v
                ),
                "writer_acquisition_lifetime",
            )
            if sample == "old":
                self.held[kind] = session
            self.poisoned = False
            return session, deepcopy(receipt)
