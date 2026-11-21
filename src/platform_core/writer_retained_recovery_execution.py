"""One-use coordination for the retained helper. There are no account adapters here."""

import hashlib
import re
import threading
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Callable

from platform_core.deletion_inventory import checksum, require
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.writer_acknowledged_window import _exclusive_json, _private_directory
from platform_core.writer_operator import _private_json
from platform_core.writer_recovery_driver import _check_observations, _expectations
from platform_core.writer_stopped_preparation import StoppedPreparationReview


@dataclass(frozen=True, repr=False)
class RetainedRecoveryHooks:
    """Trusted code only. Hooks must independently read or verify their own effects."""

    observe_retained: Callable[[dict], dict]
    prepare_coordinator: Callable[[dict, dict], dict]
    prepare_delivery: Callable[[dict, dict], dict]
    reserve_configuration: Callable[[dict, dict], dict]
    send_configuration: Callable[[dict, dict], dict]


RECORDS = {
    "prepare_coordinator": ("coordinator", "preparation.json"),
    "prepare_delivery": ("delivery", "delivery.json"),
    "reserve_configuration": ("configuration", "reservation.json"),
    "send_configuration": ("configuration", "reservation.json"),
}

_ACTIVE_STAGE = ContextVar("retained_recovery_active_stage", default=None)


@dataclass
class _Stage:
    path: Path
    digest: str
    scope_sha256: str
    receipts_sha256: str
    name: str
    thread: int
    claimed: bool = False
    active: bool = True


def _require_retained_stage(review, scope, name, receipts):
    stage = _ACTIVE_STAGE.get()
    require(
        stage is not None
        and stage.active
        and not stage.claimed
        and stage.thread == threading.get_ident()
        and stage.path == review.path
        and stage.digest == review.digest
        and stage.scope_sha256 == checksum(scope)
        and stage.receipts_sha256 == checksum(receipts)
        and stage.name == name,
        "retained_recovery_active_stage_required",
    )
    return stage


def claim_retained_stage(review, scope, name, receipts):
    """Claim a running callback once. Files and copied scope data confer no lease."""
    _require_retained_stage(review, scope, name, receipts).claimed = True


def _invoke(review, scope, stage, hooks, receipts):
    owner = _Stage(
        review.path, review.digest, checksum(scope), checksum(receipts), stage, threading.get_ident()
    )
    token = _ACTIVE_STAGE.set(owner)
    try:
        return getattr(hooks, stage)(deepcopy(scope), deepcopy(receipts))
    finally:
        owner.active = False
        _ACTIVE_STAGE.reset(token)


def _scope(review, plan, source_commit):
    require(
        isinstance(source_commit, str) and re.fullmatch(r"[a-f0-9]{40}", source_commit),
        "retained_recovery_source_commit",
    )
    return {
        "schema": 1,
        "kind": "retained-helper-recovery-entry",
        "source_commit": source_commit,
        "controller_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "manifest_sha256": review.digest,
        "plan_sha256": checksum(plan),
        "binding": plan["binding"],
        "paths": plan["paths"],
        "retained_helper_pin": plan["retained_helper_pin"],
        "parent_digests": plan["parent_digests"],
        "observations_sha256": checksum(_expectations(review, plan)),
        "private_fetch_secrets": 1,
        "holding_workflow_dispatches": 1,
        "publisher_payload_writes": 0,
        "configuration_sends": 1,
        "helper_replacements": 0,
        "proof_admissions": 0,
        "resource_deletions": 0,
        "teardown": False,
    }


def prepare_scope(manifest, manifest_sha256, *, source_commit):
    """Read the original custody and derive the scope. No entry is created."""
    with StoppedPreparationReview(manifest, manifest_sha256) as review:
        return _scope(review, review.plan(), source_commit)


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def _check_record(scope, stage, digest):
    name, filename = RECORDS[stage]
    path = Path(scope["paths"][name])
    _private_directory(path)
    _, observed = _private_json(path / filename)
    require(observed == digest, "retained_recovery_record_changed")


def _receipt(stage, returned, scope, expected, receipts):
    helper = scope["retained_helper_pin"]
    match stage:
        case "prepare_coordinator":
            required = {"path": scope["paths"]["coordinator"], "helper_uid": helper["uid"]}
        case "prepare_delivery":
            required = {"path": scope["paths"]["delivery"], "source_commit": scope["source_commit"]}
        case "reserve_configuration":
            required = {
                "path": scope["paths"]["configuration"],
                "helper_uid": helper["uid"],
                "configuration_name": expected["secret_name"],
                "creation_sha256": scope["parent_digests"]["creation"],
                "coordinator_sha256": receipts["prepare_coordinator"]["record_sha256"],
                "delivery_sha256": receipts["prepare_delivery"]["record_sha256"],
            }
        case "send_configuration":
            required = {
                "helper_uid": helper["uid"],
                "namespace": helper["namespace"],
                "configuration_name": expected["secret_name"],
                "reservation_sha256": receipts["reserve_configuration"]["record_sha256"],
                "acknowledged": True,
            }
    extra = {"run_id", "attempt"} if stage == "prepare_delivery" else set()
    require(
        type(returned) is dict
        and set(returned) == required.keys() | extra | {"record_sha256"}
        and _digest(returned["record_sha256"])
        and all(
            type(returned[key]) is type(value) and returned[key] == value for key, value in required.items()
        ),
        "retained_recovery_receipt_mismatch",
    )
    if stage == "prepare_delivery":
        require(
            type(returned["run_id"]) is int
            and returned["run_id"] > 0
            and returned["run_id"] != expected["run"]["id"]
            and type(returned["attempt"]) is int
            and returned["attempt"] == 1,
            "retained_recovery_new_delivery_required",
        )
    if stage == "send_configuration":
        require(
            returned["record_sha256"] != returned["reservation_sha256"],
            "retained_recovery_acknowledgment_record_unchanged",
        )
    _check_record(scope, stage, returned["record_sha256"])
    return deepcopy(returned)


def _absent(paths):
    require(
        all(not path.exists() and not path.is_symlink() for path in paths),
        "retained_recovery_path_already_occupied",
    )


def execute_retained_recovery(manifest, manifest_sha256, *, source_commit, approval, hooks):
    """Wire one approved entry. Tests use simulated hooks. This module has no CLI."""
    require(
        type(hooks) is RetainedRecoveryHooks and all(callable(getattr(hooks, f.name)) for f in fields(hooks)),
        "retained_recovery_trusted_hooks_required",
    )
    with StoppedPreparationReview(manifest, manifest_sha256) as review:
        plan = review.plan()
        scope = _scope(review, plan, source_commit)
        scope_sha256 = checksum(scope)
        authority, approval_sha256 = _private_json(approval)
        require(
            authority
            == {
                "scope_sha256": scope_sha256,
                "controller_sha256": scope["controller_sha256"],
                "published_scope_commit": source_commit,
                "explicit_owner_approval": True,
            }
            and authority.get("explicit_owner_approval") is True,
            "retained_recovery_approval_mismatch",
        )
        expected = _expectations(review, plan)
        cloud = review.runtime / ".local/cloud"
        _private_directory(cloud)
        paths = {key: Path(value) for key, value in plan["paths"].items()}
        key = paths["coordinator"].name
        entry = cloud / f"writer-retained-recovery-{key}.entry.json"
        progress = cloud / f"writer-retained-recovery-{key}.progress.json"
        _absent((entry, progress))
        state = {
            "scope_sha256": scope_sha256,
            "approval_sha256": approval_sha256,
            "state": "entered",
            "stage": "read_only_preflight",
            "receipts": {},
            "configuration_send_entered": False,
            "writer_verification_complete": False,
        }
        # A stopped entry consumes approval, including failures before the send.
        # Never use the progress snapshot as authority to resume or replay it.
        _exclusive_json(entry, state)
        try:
            _check_observations(hooks.observe_retained(deepcopy(scope)), expected)
            require(review.plan() == plan, "retained_recovery_plan_changed")
            for stage, waiting in (
                ("prepare_coordinator", ("coordinator", "delivery", "configuration")),
                ("prepare_delivery", ("delivery", "configuration")),
                ("reserve_configuration", ("configuration",)),
                ("send_configuration", ()),
            ):
                state["stage"] = stage
                review.current()
                _absent(paths[name] for name in waiting)
                if stage == "send_configuration":
                    _check_observations(hooks.observe_retained(deepcopy(scope)), expected)
                    review.current()
                for completed, receipt in state["receipts"].items():
                    _check_record(scope, completed, receipt["record_sha256"])
                if stage == "send_configuration":
                    state["configuration_send_entered"] = True
                durable_save(progress, state)
                result = _invoke(review, scope, stage, hooks, state["receipts"])
                state["receipts"][stage] = _receipt(stage, result, scope, expected, state["receipts"])
                review.current()
        except BaseException:
            state["state"] = "stopped_requires_review"
            durable_save(progress, state)
            raise Rejected("retained_recovery_stopped_requires_review") from None
        state["state"] = "configuration_acknowledged"
        durable_save(progress, state)
        return deepcopy(state)
