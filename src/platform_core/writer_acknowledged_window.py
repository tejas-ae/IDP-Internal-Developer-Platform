"""One approved execution boundary for trusted acknowledged-recovery hooks.

This is orchestration, not an AWS client or permission sandbox. Native hooks
must use the original scoped journals/clients and independently verify their
results. Completing this record never admits proof or proves writer fencing.
Review, source evidence and owner approval do not restore a consumed attempt.
"""

import hashlib
import json
import os
import re
import stat
import sys
import threading
from copy import deepcopy
from dataclasses import dataclass, fields
from datetime import UTC, datetime
from pathlib import Path

from platform_core.deletion_inventory import checksum, require
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor
from platform_core.writer_operator import _private_json

BOUNDS = {
    "cache_response_timeout_seconds": 30,
    "cache_process_timeout_seconds": 720,
    "helper_secret_deletions": 1,
    "failed_helper_pod_deletions": 1,
    "helper_pods": 1,
    "operator_child_initializations": 1,
    "secret_send_reservations": 1,
    "empty_pre_release_assemblies": 1,
    "credential_agent_updates": 2,
    "workflow_dispatches": 1,
    "github_fetch_secrets": 1,
    "holder_secrets": 1,
    "bootstrap_objects": 1,
    "transport_objects": 4,
    "credential_samples": 4,
    "role_policy_installs": 2,
    "repository_policy_installs": 1,
    "publisher_denial_results": 16,
    "runner_state_denial_results": 2,
    "startup_seconds": 60,
    "release_wait_seconds": 240,
    "session_seconds": 900,
    "proof_admissions": 0,
    "application_resource_deletions": 0,
    "shared_teardown": False,
    "native_request_seconds": 15,
    "operator_handshake_seconds": 30,
}
SOURCE_INPUTS = (
    "writer_acknowledged_window.py",
    "writer_acknowledged_successor.py",
    "writer_acknowledged_controller.py",
    "writer_acknowledged_delivery.py",
    "holder_acknowledged_replacement.py",
    "writer_secret_release.py",
)
STAGES = ("replace_helper", "prepare_delivery", "apply_cache", "verify_writers")


@dataclass(frozen=True, repr=False)
class AcknowledgedWindowHooks:
    """Code-owned hooks, never loaded as functions from uploaded review data."""

    source_current: object
    published_controller: object
    native_preflight: object
    replace_helper: object
    prepare_delivery: object
    apply_cache: object
    verify_writers: object
    restore_cache_if_owned: object


def _private_directory(path):
    require(path.is_absolute() and path.resolve() == path, "acknowledged_window_original_path")
    info = path.lstat()
    require(
        stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700,
        "acknowledged_window_private_directory",
    )


def _stamp():
    return datetime.now(UTC).isoformat()


def _exclusive_json(path, value):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())
        handle.flush()
        os.fsync(handle.fileno())
    descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


class AcknowledgedExecutionAdapter:
    def __init__(self, preparation, plan, hooks, *, source_commit, native_scope):
        require(
            sys.flags.optimize == 0
            and type(preparation) is AcknowledgedPreparationSuccessor
            and type(hooks) is AcknowledgedWindowHooks
            and all(callable(getattr(hooks, field.name)) for field in fields(hooks))
            and isinstance(source_commit, str)
            and re.fullmatch(r"[a-f0-9]{40}", source_commit)
            and type(native_scope) is dict,
            "acknowledged_window_original_components",
        )
        preparation.unprogressed()
        self.preparation = self._preparation = preparation
        self.hooks = self._hooks = hooks
        self.plan = deepcopy(plan)
        self._plan_hash = checksum(self.plan)
        review = preparation.context.review
        self.ledger, self.runtime = review.ledger, preparation.selection.root
        digests = self.plan["parent_digests"]
        original = review.scope
        retained_digests = {
            "claim": review._pins[Path(original["operator_claim_path"])]["sha256"],
            "reservation": review._pins[Path(original["secret_reservation_directory"]) / "reservation.json"][
                "sha256"
            ],
            "delivery": review._pins[Path(original["delivery_directory"]) / "delivery.json"]["sha256"],
        }
        require(
            set(digests) == {"claim", "reservation", "delivery"}
            and digests == retained_digests
            and all(type(v) is str and re.fullmatch(r"[a-f0-9]{64}", v) for v in digests.values())
            and self.plan["consumed_scope_sha256"] == review.review["scope_sha256"]
            and digests["claim"] == preparation.parent_claim_hash,
            "acknowledged_window_original_plan",
        )
        key = checksum({"scope": self.plan["consumed_scope_sha256"], **digests})
        self.execution = self.ledger / "writer-acknowledged-binding-windows" / key
        require(
            self.plan["paths"]
            == {
                "coordinator_review": str(preparation.directory),
                "delivery_review": str(
                    self.runtime
                    / ".local/cloud/writer-acknowledged-delivery-successors"
                    / checksum(preparation.binding)
                    / digests["delivery"]
                ),
                "window_review": str(self.execution),
            },
            "acknowledged_window_original_paths",
        )
        self.controller_sha256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
        self.scope = {
            "schema": 1,
            "binding": deepcopy(preparation.binding),
            "recovery_plan_sha256": self._plan_hash,
            "retained_scope_sha256": self.plan["consumed_scope_sha256"],
            "preparation_scope_sha256": preparation.scope,
            "retained_helper_scope_sha256": preparation.retained_helper.scope,
            "source_commit": source_commit,
            "controller_sha256": self.controller_sha256,
            "native": deepcopy(native_scope),
            "bounds": deepcopy(BOUNDS),
        }
        self.scope_sha256 = checksum(self.scope)
        self.review_directory = self.ledger / "writer-acknowledged-binding-reviews" / key / self.scope_sha256
        self._paths = self.ledger, self.runtime, self.execution, self.review_directory
        self.used = False
        self._entry_lease = self._execution_lease = None
        self._active_hook = self._thread = None
        self._claimed_hooks = set()

    def __repr__(self):
        return "AcknowledgedExecutionAdapter(automatic_retry=False, native_proof_admission=False)"

    def authorize_hook(self, hooks, stage, scope):
        """Consume one code-owned call while execute() owns its original stage.

        Files alone cannot recover this lease. Native hook implementations call
        this before any request; their own journals still bound individual sends.
        """
        self._current()
        require(
            hooks is self.hooks
            and scope == self.scope
            and self.used
            and self._entry_lease is not None
            and self._active_hook == stage
            and threading.get_ident() == self._thread
            and stage not in self._claimed_hooks
            and (stage == "native_preflight" or self._execution_lease is not None),
            "acknowledged_window_active_hook_required",
        )
        require(
            stage in {*STAGES, "native_preflight", "restore_cache_if_owned"}, "acknowledged_window_hook_scope"
        )
        self._claimed_hooks.add(stage)

    def _invoke(self, stage):
        require(self._active_hook is None, "acknowledged_window_hook_busy")
        self._active_hook = stage
        try:
            return getattr(self.hooks, stage)(deepcopy(self.scope))
        finally:
            self._active_hook = None

    def _current(self, *, unprogressed=False):
        require(
            self.preparation is self._preparation
            and self.hooks is self._hooks
            and (self.ledger, self.runtime, self.execution, self.review_directory) == self._paths
            and checksum(self.plan) == self._plan_hash
            and checksum(self.scope) == self.scope_sha256
            and self.scope["bounds"] == BOUNDS
            and all(type(self.scope["bounds"][k]) is type(v) for k, v in BOUNDS.items())
            and self.scope["preparation_scope_sha256"] == self.preparation.scope
            and hashlib.sha256(Path(__file__).read_bytes()).hexdigest() == self.controller_sha256,
            "acknowledged_window_scope_changed",
        )
        self.preparation.unprogressed() if unprogressed else self.preparation.current()
        _private_directory(self.ledger)
        for path in (self.execution, self.review_directory):
            require(path.is_absolute() and path.resolve() == path, "acknowledged_window_original_path")

    def _source(self):
        self._current()
        proof = self.hooks.source_current()
        counts = proof.get("python_counts", {})
        require(
            proof.get("success") is True
            and proof.get("source_commit") == self.scope["source_commit"]
            and type(counts.get("tests")) is int
            and counts["tests"] >= 4994
            and all(type(counts.get(k)) is int and counts[k] == 0 for k in ("failures", "errors", "skipped"))
            and proof.get("terraform_mock_passed") == 49
            and proof.get("application_container_checks") == 6
            and proof.get("holder_container_checks") == 22,
            "acknowledged_window_complete_source_required",
        )
        hashes = proof.get("critical_source_hashes", {})
        for name in SOURCE_INPUTS:
            key = "src/platform_core/" + name
            require(
                hashes.get(key) == hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest(),
                "acknowledged_window_source_input_changed",
            )
        self._current()

    def write_review(self):
        require(not self.used, "acknowledged_window_already_used")
        self._current(unprogressed=True)
        self._source()
        require(not self.execution.exists(), "acknowledged_window_consumed")
        for parent in (self.review_directory.parent.parent, self.review_directory.parent):
            parent.mkdir(mode=0o700, exist_ok=True)
            _private_directory(parent)
        self.review_directory.mkdir(mode=0o700)
        durable_save(
            self.review_directory / "window-review.json",
            {
                "scope": self.scope,
                "scope_sha256": self.scope_sha256,
                "controller_sha256": self.controller_sha256,
                "prepared_at": _stamp(),
                "execution_authorized": False,
                "native_preflight_performed": False,
            },
        )
        return self.review_directory

    def _authority(self):
        self._current(unprogressed=True)
        _private_directory(self.review_directory)
        require(not self.execution.exists(), "acknowledged_window_consumed")
        require(
            not (self.review_directory / "launch-entry.json").exists(), "acknowledged_window_entry_consumed"
        )
        review, _ = _private_json(self.review_directory / "window-review.json")
        approval, _ = _private_json(self.review_directory / "window-approval.json")
        require(
            review["scope"] == self.scope
            and review["scope_sha256"] == self.scope_sha256
            and review["controller_sha256"] == self.controller_sha256
            and review["execution_authorized"] is False
            and set(approval)
            == {"scope_sha256", "controller_sha256", "published_scope_commit", "explicit_owner_approval"}
            and approval["explicit_owner_approval"] is True
            and approval["scope_sha256"] == self.scope_sha256
            and approval["controller_sha256"] == self.controller_sha256
            and isinstance(approval["published_scope_commit"], str)
            and re.fullmatch(r"[a-f0-9]{40}", approval["published_scope_commit"]),
            "acknowledged_window_explicit_approval_required",
        )
        return approval

    def execute(self):
        require(not self.used, "acknowledged_window_already_used")
        approval = self._authority()  # Missing authority stops before native hooks.
        self.used = True
        entry = self.review_directory / "launch-entry.json"
        entry_state = {"scope_sha256": self.scope_sha256, "state": "entered", "entered_at": _stamp()}
        _exclusive_json(entry, entry_state)
        self._entry_lease, self._thread = object(), threading.get_ident()
        try:
            self._source()
            self.hooks.published_controller(
                approval["published_scope_commit"], self.controller_sha256, self.scope_sha256
            )
            self._current(unprogressed=True)
            self._invoke("native_preflight")
            self._current(unprogressed=True)
            self._source()
        except BaseException:
            entry_state.update(state="preflight_stopped_requires_review", stopped_at=_stamp())
            durable_save(entry, entry_state)
            raise Rejected("acknowledged_window_preflight_stopped_requires_review") from None
        parent = self.execution.parent
        parent.mkdir(mode=0o700, exist_ok=True)
        _private_directory(parent)
        self.execution.mkdir(mode=0o700)  # A partial claim also forbids replay.
        self._execution_lease = object()
        state = {
            "scope_sha256": self.scope_sha256,
            "controller_sha256": self.controller_sha256,
            "state": "claimed",
            "started_at": _stamp(),
            "stages": {},
            "proofs_admitted": 0,
            "application_resource_deletions": 0,
            "shared_teardown": False,
            "native_effect_counts_inferred": False,
        }
        record = self.execution / "window-execution.json"
        durable_save(record, state)
        cache_started = failed = restoration_failed = False
        try:
            for stage in STAGES:
                state.update(stage=stage)
                state["stages"][stage] = "entered"
                durable_save(record, state)
                self._current(unprogressed=stage != "verify_writers")
                self._source()
                if stage == "apply_cache":
                    cache_started = True
                self._invoke(stage)
                self._current()
                state["stages"][stage] = "returned"
                durable_save(record, state)
        except BaseException:
            failed = True
            state.update(state="stopped_requires_review", stopped_at=_stamp())
            durable_save(record, state)
        finally:
            if cache_started:
                try:
                    self._source()
                    self._invoke("restore_cache_if_owned")
                    self._current()
                    state["cache_restoration"] = "owned_hook_returned"
                except BaseException:
                    restoration_failed = True
                    state.update(state="cache_restoration_requires_review", stopped_at=_stamp())
                durable_save(record, state)
        if failed or restoration_failed:
            raise Rejected("acknowledged_window_stopped_requires_review") from None
        state.update(state="completed", completed_at=_stamp(), native_writer_proof_claimed=False)
        durable_save(record, state)
        return deepcopy(state)
