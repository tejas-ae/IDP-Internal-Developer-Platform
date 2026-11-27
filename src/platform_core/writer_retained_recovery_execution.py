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
from platform_core.writer_retained_cache import DISABLED, cache_scope
from platform_core.writer_stopped_preparation import StoppedPreparationReview


@dataclass(frozen=True, repr=False)
class RetainedRecoveryHooks:
    """Trusted code only. Hooks must independently read or verify their own effects."""

    observe_retained: Callable[[dict], dict]
    prepare_coordinator: Callable[[dict, dict], dict]
    prepare_delivery: Callable[[dict, dict], dict]
    reserve_configuration: Callable[[dict, dict], dict]
    send_configuration: Callable[[dict, dict], dict]
    verify_writers: Callable[[dict, dict], dict] | None = None
    apply_cache: Callable[[dict, dict], dict] | None = None
    restore_cache: Callable[[dict, dict], dict] | None = None


RECORDS = {
    "prepare_coordinator": ("coordinator", "preparation.json"),
    "prepare_delivery": ("delivery", "delivery.json"),
    "reserve_configuration": ("configuration", "reservation.json"),
    "send_configuration": ("configuration", "reservation.json"),
    "verify_writers": ("coordinator", "writer-verification.json"),
    "apply_cache": ("coordinator", "cache-apply.json"),
    "restore_cache": ("coordinator", "cache-restore.json"),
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


def _require_retained_stage(review, scope, name, receipts=None, *, claimed=False):
    stage = _ACTIVE_STAGE.get()
    require(
        stage is not None
        and stage.active
        and stage.claimed is claimed
        and stage.thread == threading.get_ident()
        and stage.path == review.path
        and stage.digest == review.digest
        and stage.scope_sha256 == checksum(scope)
        and (receipts is None or stage.receipts_sha256 == checksum(receipts))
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


def _scope(review, plan, source_commit, *, verify_writers=False, cache_aware=False, delivery_tls=None):
    require(
        isinstance(source_commit, str) and re.fullmatch(r"[a-f0-9]{40}", source_commit),
        "retained_recovery_source_commit",
    )
    require(
        type(verify_writers) is type(cache_aware) is bool and (not cache_aware or verify_writers),
        "retained_recovery_verification_mode",
    )
    if review.continues_stopped_attempt:
        require(cache_aware and verify_writers, "retained_recovery_continuation_verification_required")
    scope = {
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
        "publisher_payload_writes": int(verify_writers),
        "configuration_sends": 1,
        "helper_replacements": 0,
        "proof_admissions": 0,
        "resource_deletions": 0,
        "teardown": False,
    }
    if verify_writers:
        fixture = review._json("review")["scope"]["native"].get("fixture_manifest_digest")
        require(
            isinstance(fixture, str) and re.fullmatch(r"sha256:[a-f0-9]{64}", fixture),
            "retained_recovery_reviewed_fixture_required",
        )
        scope["writer_verification"] = {
            "fixture_manifest_digest": fixture,
            "runner_authentications": 1,
            "publisher_authentications": 1,
            "mailbox_object_keys": 4,
            "credential_samples": 4,
            "role_deny_policies": 2,
            "repository_deny_policies": 1,
            "publisher_denials": 16,
            "runner_state_denials": 2,
            "credential_cache_updates": 2 if cache_aware else 0,
        }
    if delivery_tls is not None:
        require(
            type(delivery_tls) is dict
            and set(delivery_tls) == {"certificate_sha256", "ca_sha256"}
            and all(_digest(value) for value in delivery_tls.values()),
            "retained_recovery_delivery_tls_pin",
        )
        scope["delivery_tls"] = dict(delivery_tls)
    if cache_aware:
        scope["credential_cache"] = cache_scope(
            scope, review._json("cache_review")["scope"], _expectations(review, plan)["cache_generation"]
        )
    return scope


def prepare_scope(
    manifest, manifest_sha256, *, source_commit, verify_writers=False, cache_aware=False, delivery_tls=None
):
    """Read the original custody and derive the scope. No entry is created."""
    with StoppedPreparationReview(manifest, manifest_sha256) as review:
        return _scope(
            review,
            review.plan(),
            source_commit,
            verify_writers=verify_writers,
            cache_aware=cache_aware,
            delivery_tls=delivery_tls,
        )


def _digest(value):
    return isinstance(value, str) and re.fullmatch(r"[a-f0-9]{64}", value) is not None


def _check_record(scope, stage, digest):
    name, filename = RECORDS[stage]
    path = Path(scope["paths"][name])
    _private_directory(path)
    value, observed = _private_json(path / filename)
    require(observed == digest, "retained_recovery_record_changed")
    return value


def _receipt(stage, returned, scope, expected, receipts):
    if stage in {"apply_cache", "restore_cache"}:
        return _cache_receipt(stage, returned, scope, receipts)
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
        case "verify_writers":
            required = {
                "scope_sha256": checksum(scope),
                "run_id": receipts["prepare_delivery"]["run_id"],
                "configuration_sha256": receipts["send_configuration"]["record_sha256"],
                "credential_samples": scope["writer_verification"]["credential_samples"],
                "publisher_denials": scope["writer_verification"]["publisher_denials"],
                "runner_state_denials": scope["writer_verification"]["runner_state_denials"],
                "proofs_admitted": 0,
            }
    extra = {"run_id", "attempt"} if stage == "prepare_delivery" else set()
    if stage == "verify_writers":
        extra = {"published_delivery_sha256"}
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
            and returned["run_id"] not in expected.get("failed_holding_run_ids", (expected["run"]["id"],))
            and type(returned["attempt"]) is int
            and returned["attempt"] == 1,
            "retained_recovery_new_delivery_required",
        )
    if stage == "send_configuration":
        require(
            returned["record_sha256"] != returned["reservation_sha256"],
            "retained_recovery_acknowledgment_record_unchanged",
        )
    saved = _check_record(scope, stage, returned["record_sha256"])
    if stage == "verify_writers":
        digest = returned["published_delivery_sha256"]
        require(
            _digest(digest)
            and digest != receipts["prepare_delivery"]["record_sha256"]
            and {k: v for k, v in returned.items() if k != "record_sha256"} == saved,
            "retained_recovery_verification_record_changed",
        )
        delivery = _check_record(scope, "prepare_delivery", digest)
        require(
            set(delivery["steps"]) == {"secret", "dispatch", "publish"}
            and all(step["state"] == "checked" for step in delivery["steps"].values())
            and delivery["steps"]["dispatch"]["response"]["workflow_run_id"] == required["run_id"],
            "retained_recovery_bootstrap_unchecked",
        )
    return deepcopy(returned)


def _cache_receipt(stage, returned, scope, receipts):
    operation = "apply" if stage == "apply_cache" else "restore"
    binding = scope["credential_cache"]
    request_sha = checksum(binding["requests"][operation])
    generation = binding["default_generation"] + (1 if operation == "apply" else 2)
    require(
        type(returned) is dict
        and set(returned)
        == {
            "scope_sha256",
            "operation",
            "generation",
            "update_id",
            "request_sha256",
            "request_record_sha256",
            "daemonset_spec_sha256",
            "record_sha256",
            "verified_at",
        }
        and returned["scope_sha256"] == checksum(scope)
        and returned["operation"] == operation
        and type(returned["generation"]) is int
        and returned["generation"] == generation
        and returned["request_sha256"] == request_sha
        and type(returned["update_id"]) is str
        and re.fullmatch(r"[a-zA-Z0-9-]{1,128}", returned["update_id"])
        and all(
            _digest(returned[key])
            for key in ("request_record_sha256", "daemonset_spec_sha256", "record_sha256")
        ),
        "retained_recovery_cache_receipt_mismatch",
    )
    if operation == "restore":
        require(
            returned["daemonset_spec_sha256"] == binding["default_daemonset_spec_sha256"]
            and returned["update_id"] != receipts["apply_cache"]["update_id"],
            "retained_recovery_cache_restore_mismatch",
        )
    saved = _check_record(scope, stage, returned["record_sha256"])
    request_path = Path(scope["paths"]["coordinator"]) / f"cache-{operation}-request.json"
    journal, journal_sha = _private_json(request_path)
    require(
        {k: v for k, v in returned.items() if k != "record_sha256"} == saved
        and journal_sha == returned["request_record_sha256"]
        and journal.get("state") == "returned"
        and journal.get("send_claimed") is True
        and journal.get("request_sha256") == request_sha
        and journal.get("update_id") == returned["update_id"],
        "retained_recovery_cache_record_changed",
    )
    return deepcopy(returned)


def _absent(paths):
    require(
        all(not path.exists() and not path.is_symlink() for path in paths),
        "retained_recovery_path_already_occupied",
    )


def execute_retained_recovery(
    manifest,
    manifest_sha256,
    *,
    source_commit,
    approval,
    hooks,
    verify_writers=False,
    cache_aware=False,
    delivery_tls=None,
):
    """Wire one approved entry. Tests use simulated hooks. This module has no CLI."""
    require(
        type(hooks) is RetainedRecoveryHooks
        and all(
            callable(getattr(hooks, f.name))
            for f in fields(hooks)
            if f.name not in {"verify_writers", "apply_cache", "restore_cache"}
        )
        and type(verify_writers) is type(cache_aware) is bool
        and (callable(hooks.verify_writers) if verify_writers else hooks.verify_writers is None)
        and all(
            callable(hook) if cache_aware else hook is None
            for hook in (hooks.apply_cache, hooks.restore_cache)
        ),
        "retained_recovery_trusted_hooks_required",
    )
    with StoppedPreparationReview(manifest, manifest_sha256) as review:
        plan = review.plan()
        scope = _scope(
            review,
            plan,
            source_commit,
            verify_writers=verify_writers,
            cache_aware=cache_aware,
            delivery_tls=delivery_tls,
        )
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
            stages = (("prepare_coordinator", ("coordinator", "delivery", "configuration")),)
            if cache_aware:
                stages += (("apply_cache", ("delivery", "configuration")),)
            stages += (
                ("prepare_delivery", ("delivery", "configuration")),
                ("reserve_configuration", ("configuration",)),
                ("send_configuration", ()),
            )
            if verify_writers:
                stages += (("verify_writers", ()),)
            receipts = state["receipts"]
            try:
                for stage, waiting in stages:
                    state["stage"] = stage
                    review.current()
                    _absent(paths[name] for name in waiting)
                    if stage == "send_configuration":
                        send_expected = expected
                        if cache_aware:
                            send_expected = {
                                **expected,
                                "cache_generation": receipts["apply_cache"]["generation"],
                                "cache_configuration": DISABLED,
                            }
                        _check_observations(hooks.observe_retained(deepcopy(scope)), send_expected)
                        review.current()
                    for completed, receipt in receipts.items():
                        # The acknowledged send supersedes the reservation snapshot.
                        if stage == "verify_writers" and completed == "reserve_configuration":
                            continue
                        if completed == "apply_cache":
                            _cache_receipt(completed, receipt, scope, receipts)
                        else:
                            _check_record(scope, completed, receipt["record_sha256"])
                    if stage == "send_configuration":
                        state["configuration_send_entered"] = True
                    durable_save(progress, state)
                    result = _invoke(review, scope, stage, hooks, receipts)
                    receipts[stage] = _receipt(stage, result, scope, expected, receipts)
                    review.current()
            except BaseException:
                if cache_aware:
                    state["failed_stage"] = state["stage"]
                raise
            finally:
                if "apply_cache" in receipts:
                    state["stage"] = "restore_cache"
                    state["cache_restoration"] = "requires_review"
                    durable_save(progress, state)
                    review.current()
                    _cache_receipt("apply_cache", receipts["apply_cache"], scope, receipts)
                    result = _invoke(review, scope, "restore_cache", hooks, receipts)
                    receipts["restore_cache"] = _cache_receipt("restore_cache", result, scope, receipts)
                    state["cache_restoration"] = "verified"
                    review.current()
        except BaseException:
            state["state"] = "stopped_requires_review"
            durable_save(progress, state)
            raise Rejected("retained_recovery_stopped_requires_review") from None
        state["state"] = "writer_verification_observed" if verify_writers else "configuration_acknowledged"
        state["writer_verification_complete"] = verify_writers
        durable_save(progress, state)
        return deepcopy(state)
