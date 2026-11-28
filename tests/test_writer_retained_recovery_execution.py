from dataclasses import replace
from pathlib import Path

import pytest
from test_writer_recovery_driver import rehearsal_for

from platform_core.deletion_inventory import checksum
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.writer_operator import _private_json
from platform_core.writer_retained_cache import DISABLED
from platform_core.writer_retained_recovery_execution import (
    RetainedRecoveryHooks,
    execute_retained_recovery,
    prepare_scope,
)

pytest_plugins = ("test_stopped_preparation_review",)


@pytest.fixture
def recovery(stopped, tmp_path, request):
    yield from recovery_case(stopped, tmp_path, stopped["freeze"](), getattr(request, "param", False))


def recovery_case(stopped, tmp_path, review, mode, *, successor=False):
    source = ("3" if successor else "2") * 40
    cache_aware = mode == "cache"
    full = bool(mode)
    scope = prepare_scope(
        review.path, review.digest, source_commit=source, verify_writers=full, cache_aware=cache_aware
    )
    paths = {name: Path(value) for name, value in scope["paths"].items()}
    cloud = paths["coordinator"].parents[1]
    progress = cloud / f"writer-retained-recovery-{paths['coordinator'].name}.progress.json"
    entry = progress.with_suffix("").with_suffix(".entry.json")
    approval = tmp_path / "approved.json"
    authority = {
        "scope_sha256": checksum(scope),
        "controller_sha256": scope["controller_sha256"],
        "published_scope_commit": source,
        "explicit_owner_approval": True,
    }
    durable_save(approval, authority)
    observations = rehearsal_for(stopped)
    del observations["kind"]
    if successor:
        from platform_core.writer_recovery_driver import _expectations
        from platform_core.writer_stopped_preparation import StoppedPreparationReview

        with StoppedPreparationReview(review.path, review.digest) as parent:
            expected = _expectations(parent, parent.plan())
        observations["run"].update(expected["run"])
        observations["job"].update(
            id=expected["job_id"], run_id=expected["run"]["id"], head_sha=expected["run"]["head_sha"]
        )
        observations["cache"].update(
            generation=expected["cache_generation"], observed_generation=expected["cache_generation"]
        )
    original = {name: path.read_bytes() for name, path in stopped["paths"].items()}
    calls = []
    pod = scope["retained_helper_pin"]

    def observe(current):
        calls.append("observe")
        assert current == scope
        return observations

    def record(name, filename, **receipt):
        path = paths[name] / filename
        path.parent.parent.mkdir(mode=0o700, exist_ok=True)
        durable_save(path, receipt)
        return {**receipt, "record_sha256": _private_json(path)[1]}

    def coordinator(current, prior):
        calls.append("coordinator")
        assert current == scope and prior == {}
        return record(
            "coordinator", "preparation.json", path=str(paths["coordinator"]), helper_uid=pod["uid"]
        )

    def delivery(current, prior):
        calls.append("delivery")
        assert current == scope
        assert set(prior) == (
            {"prepare_coordinator", "apply_cache"} if cache_aware else {"prepare_coordinator"}
        )
        return record(
            "delivery",
            "delivery.json",
            path=str(paths["delivery"]),
            source_commit=source,
            run_id=789,
            attempt=1,
        )

    def reserve(current, prior):
        calls.append("reserve")
        assert current == scope
        return record(
            "configuration",
            "reservation.json",
            path=str(paths["configuration"]),
            helper_uid=pod["uid"],
            configuration_name="holder-profile",
            creation_sha256=scope["parent_digests"]["creation"],
            coordinator_sha256=prior["prepare_coordinator"]["record_sha256"],
            delivery_sha256=prior["prepare_delivery"]["record_sha256"],
        )

    def send(current, prior):
        calls.append("send")
        assert current == scope
        pending, _ = _private_json(progress)
        assert pending["stage"] == "send_configuration" and pending["receipts"] == prior
        assert pending["configuration_send_entered"] is True
        assert _private_json(entry)[0]["state"] == "entered"
        return record(
            "configuration",
            "reservation.json",
            helper_uid=pod["uid"],
            namespace=pod["namespace"],
            configuration_name="holder-profile",
            reservation_sha256=prior["reserve_configuration"]["record_sha256"],
            acknowledged=True,
        )

    def verify(current, prior):
        calls.append("verify")
        assert current == scope and prior["send_configuration"]["acknowledged"] is True
        updated_path = paths["delivery"] / "delivery.json"
        durable_save(
            updated_path,
            {
                "steps": {
                    "secret": {"state": "checked"},
                    "dispatch": {"state": "checked", "response": {"workflow_run_id": 789}},
                    "publish": {"state": "checked"},
                }
            },
        )
        return record(
            "coordinator",
            "writer-verification.json",
            scope_sha256=checksum(scope),
            run_id=789,
            configuration_sha256=prior["send_configuration"]["record_sha256"],
            published_delivery_sha256=_private_json(updated_path)[1],
            credential_samples=4,
            publisher_denials=16,
            runner_state_denials=2,
            proofs_admitted=0,
        )

    def cache_update(operation, current, prior):
        calls.append(operation)
        assert current == scope
        binding = scope["credential_cache"]
        apply = operation == "apply"
        assert ("apply_cache" in prior) is not apply
        generation = binding["default_generation"] + (1 if apply else 2)
        observations["cache"].update(
            generation=generation,
            observed_generation=generation,
            configuration=DISABLED if apply else {},
        )
        request_sha = checksum(binding["requests"][operation])
        update_id = f"simulated-{operation}"
        journal = record(
            "coordinator",
            f"cache-{operation}-request.json",
            state="returned",
            send_claimed=True,
            request_sha256=request_sha,
            update_id=update_id,
        )
        return record(
            "coordinator",
            f"cache-{operation}.json",
            scope_sha256=checksum(scope),
            operation=operation,
            update_id=update_id,
            generation=generation,
            request_sha256=request_sha,
            request_record_sha256=journal["record_sha256"],
            daemonset_spec_sha256="a" * 64 if apply else binding["default_daemonset_spec_sha256"],
            verified_at="2026-11-21T00:00:00+00:00",
        )

    def apply_cache(scope, receipts):
        return cache_update("apply", scope, receipts)

    def restore_cache(scope, receipts):
        return cache_update("restore", scope, receipts)

    hooks = RetainedRecoveryHooks(
        observe,
        coordinator,
        delivery,
        reserve,
        send,
        verify if full else None,
        apply_cache if cache_aware else None,
        restore_cache if cache_aware else None,
    )

    def execute(selected=hooks, **changes):
        return execute_retained_recovery(
            review.path,
            review.digest,
            **{
                "source_commit": source,
                "approval": approval,
                "hooks": selected,
                "verify_writers": full,
                "cache_aware": cache_aware,
                **changes,
            },
        )

    yield dict(
        stopped=stopped,
        scope=scope,
        paths=paths,
        entry=entry,
        progress=progress,
        approval=approval,
        authority=authority,
        observations=observations,
        calls=calls,
        observe=observe,
        delivery=delivery,
        send=send,
        hooks=hooks,
        execute=execute,
        partial_scope=None if successor else prepare_scope(review.path, review.digest, source_commit=source),
        full_default_scope=None
        if successor
        else prepare_scope(review.path, review.digest, source_commit=source, verify_writers=full),
    )
    assert {name: path.read_bytes() for name, path in stopped["paths"].items()} == original


def test_wiring_reuses_retained_helper_with_independent_one_use_records(recovery):
    result = recovery["execute"]()
    assert recovery["calls"] == ["observe", "coordinator", "delivery", "reserve", "observe", "send"]
    assert result["state"] == "configuration_acknowledged"
    assert result["writer_verification_complete"] is False
    assert result == _private_json(recovery["progress"])[0]
    assert set(result["receipts"]) == {
        "prepare_coordinator",
        "prepare_delivery",
        "reserve_configuration",
        "send_configuration",
    }
    with pytest.raises(Rejected, match="recovery_already_started"):
        recovery["execute"]()
    assert recovery["calls"].count("send") == 1


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("scope_sha256", "0" * 64),
        ("controller_sha256", "0" * 64),
        ("published_scope_commit", "1" * 40),
        ("explicit_owner_approval", 1),
    ],
)
def test_approval_mismatch_stops_before_preflight(recovery, field, value):
    durable_save(recovery["approval"], {**recovery["authority"], field: value})
    with pytest.raises(Rejected, match="approval_mismatch"):
        recovery["execute"]()
    assert not recovery["calls"] and not recovery["entry"].exists()


def test_failed_preflight_consumes_entry_without_creating_recovery_paths(recovery):
    rehearsal = rehearsal_for(recovery["stopped"])
    hooks = replace(recovery["hooks"], observe_retained=lambda _: rehearsal)
    with pytest.raises(Rejected, match="stopped_requires_review"):
        recovery["execute"](hooks)
    assert not any(path.exists() for path in recovery["paths"].values())
    assert _private_json(recovery["progress"])[0]["stage"] == "read_only_preflight"
    with pytest.raises(Rejected, match="path_already_occupied"):
        recovery["execute"]()
    assert not recovery["calls"]


@pytest.mark.parametrize("drift", ["configuration_now_present", "coordinator_changed"])
def test_send_refuses_fresh_observation_or_record_drift(recovery, drift):
    def observe(scope):
        observed = recovery["observe"](scope)
        if recovery["calls"].count("observe") == 2:
            if drift == "configuration_now_present":
                observed["configuration"]["http_status"] = 200
            else:
                durable_save(recovery["paths"]["coordinator"] / "preparation.json", {"changed": True})
        return observed

    with pytest.raises(Rejected, match="stopped_requires_review"):
        recovery["execute"](replace(recovery["hooks"], observe_retained=observe))
    progress, _ = _private_json(recovery["progress"])
    assert progress["stage"] == "send_configuration" and "send_configuration" not in progress["receipts"]
    assert progress["configuration_send_entered"] is False
    assert "send" not in recovery["calls"]


def test_rejects_a_delivery_pointing_to_the_failed_original_run(recovery):
    def delivery(scope, prior):
        return {**recovery["delivery"](scope, prior), "run_id": recovery["observations"]["run"]["id"]}

    with pytest.raises(Rejected, match="stopped_requires_review"):
        recovery["execute"](replace(recovery["hooks"], prepare_delivery=delivery))
    assert recovery["calls"] == ["observe", "coordinator", "delivery"]


def test_lost_acknowledgment_preserves_partial_state_and_cannot_replay(recovery):
    def uncertain(scope, prior):
        recovery["send"](scope, prior)
        raise TimeoutError("simulated response loss")

    with pytest.raises(Rejected, match="stopped_requires_review"):
        recovery["execute"](replace(recovery["hooks"], send_configuration=uncertain))
    progress, _ = _private_json(recovery["progress"])
    assert progress["state"] == "stopped_requires_review"
    assert progress["stage"] == "send_configuration" and "send_configuration" not in progress["receipts"]
    assert progress["configuration_send_entered"] is True
    with pytest.raises(Rejected, match="recovery_already_started"):
        recovery["execute"]()
    assert recovery["calls"].count("send") == 1


@pytest.mark.parametrize("recovery", [True], indirect=True)
def test_full_verification_has_a_distinct_scope_and_checks_published_delivery(recovery):
    durable_save(
        recovery["approval"], {**recovery["authority"], "scope_sha256": checksum(recovery["partial_scope"])}
    )
    with pytest.raises(Rejected, match="approval_mismatch"):
        recovery["execute"]()
    assert not recovery["calls"] and not recovery["entry"].exists()
    durable_save(recovery["approval"], recovery["authority"])
    result = recovery["execute"]()
    assert (
        result["state"] == "writer_verification_observed" and result["writer_verification_complete"] is True
    )
    assert recovery["calls"] == ["observe", "coordinator", "delivery", "reserve", "observe", "send", "verify"]
    assert result["receipts"]["verify_writers"]["proofs_admitted"] == 0


@pytest.mark.parametrize("recovery", [True], indirect=True)
@pytest.mark.parametrize("fault", ["unacknowledged_bootstrap", "short_denial_count", "lost_verification"])
def test_failed_verification_preserves_configuration_and_refuses_replay(recovery, fault):
    original = recovery["hooks"].verify_writers

    def verify(scope, prior):
        if fault == "lost_verification":
            raise TimeoutError("simulated bootstrap response loss")
        result = original(scope, prior)
        if fault == "short_denial_count":
            return {**result, "publisher_denials": 15}
        delivery_path = recovery["paths"]["delivery"] / "delivery.json"
        delivery, _ = _private_json(delivery_path)
        delivery["steps"]["publish"]["state"] = "returned"
        durable_save(delivery_path, delivery)
        path = recovery["paths"]["coordinator"] / "writer-verification.json"
        record, _ = _private_json(path)
        record["published_delivery_sha256"] = _private_json(delivery_path)[1]
        durable_save(path, record)
        return {**record, "record_sha256": _private_json(path)[1]}

    with pytest.raises(Rejected, match="stopped_requires_review"):
        recovery["execute"](replace(recovery["hooks"], verify_writers=verify))
    progress, _ = _private_json(recovery["progress"])
    assert progress["stage"] == "verify_writers" and progress["writer_verification_complete"] is False
    assert progress["receipts"]["send_configuration"]["acknowledged"] is True
    with pytest.raises(Rejected, match="already_started"):
        recovery["execute"]()
    assert recovery["calls"].count("send") == 1


@pytest.mark.parametrize("recovery", ["cache"], indirect=True)
def test_cache_rollout_precedes_delivery_and_verification_requires_restoration(recovery):
    scope = recovery["scope"]
    requests = scope["credential_cache"]["requests"]
    assert scope["writer_verification"]["credential_cache_updates"] == 2
    assert requests["apply"]["clientRequestToken"] != requests["restore"]["clientRequestToken"]
    assert recovery["full_default_scope"]["writer_verification"]["credential_cache_updates"] == 0
    result = recovery["execute"]()
    assert recovery["calls"] == [
        "observe",
        "coordinator",
        "apply",
        "delivery",
        "reserve",
        "observe",
        "send",
        "verify",
        "restore",
    ]
    assert result["state"] == "writer_verification_observed"
    assert result["cache_restoration"] == "verified" and result["writer_verification_complete"] is True
    assert result["receipts"]["apply_cache"]["generation"] == 28
    assert result["receipts"]["restore_cache"]["generation"] == 29
    assert _private_json(recovery["progress"])[0] == result
    with pytest.raises(Rejected):
        recovery["execute"]()
    assert recovery["calls"].count("apply") == recovery["calls"].count("restore") == 1


@pytest.mark.parametrize("recovery", ["cache"], indirect=True)
def test_default_mode_approval_cannot_start_cache_mode(recovery):
    default_scope = recovery["full_default_scope"]
    durable_save(
        recovery["approval"],
        {**recovery["authority"], "scope_sha256": checksum(default_scope)},
    )
    with pytest.raises(Rejected, match="approval_mismatch"):
        recovery["execute"]()
    assert recovery["calls"] == [] and not recovery["entry"].exists()


@pytest.mark.parametrize("recovery", ["cache"], indirect=True)
@pytest.mark.parametrize("failure", ["apply_cache", "verify_writers", "restore_cache"])
def test_failed_cache_window_preserves_receipts_and_never_retries(recovery, failure):
    def fail(*_):
        recovery["calls"].append(failure)
        raise TimeoutError("simulated boundary failure")

    hooks = replace(recovery["hooks"], **{failure: fail})
    with pytest.raises(Rejected, match="stopped_requires_review"):
        recovery["execute"](hooks)
    state, _ = _private_json(recovery["progress"])
    assert not state["writer_verification_complete"]
    if failure == "apply_cache":
        assert state["failed_stage"] == failure
        assert recovery["calls"] == ["observe", "coordinator", "apply_cache"]
    elif failure == "verify_writers":
        assert state["failed_stage"] == failure
        assert "verify_writers" not in state["receipts"]
        assert recovery["calls"][-2:] == ["verify_writers", "restore"]
        assert state["cache_restoration"] == "verified"
    else:
        assert state["stage"] == failure and "verify_writers" in state["receipts"]
        assert state["cache_restoration"] == "requires_review"
    calls = list(recovery["calls"])
    with pytest.raises(Rejected):
        recovery["execute"](hooks)
    assert recovery["calls"] == calls


@pytest.fixture
def stopped_attempt(recovery, tmp_path):
    return make_stopped_attempt(recovery, tmp_path, recovery["stopped"]["manifest"])


def make_stopped_attempt(
    recovery,
    tmp_path,
    original,
    *,
    successor=False,
    journals=False,
    before_delivery=False,
    send_started=False,
):
    """Run the existing one-use controller up to the recorded local stop."""
    from platform_core.writer_recovery_driver import _expectations
    from platform_core.writer_retained_stop import EVIDENCE
    from platform_core.writer_stopped_preparation import StoppedPreparationReview

    scope, paths = recovery["scope"], recovery["paths"]
    owner = tmp_path / "attempt-evidence"
    owner.mkdir(mode=0o700)
    scope_sha = checksum(scope)
    failed_stage = (
        "send_configuration"
        if send_started
        else "prepare_delivery"
        if before_delivery
        else "reserve_configuration"
    )
    operator_scope = "1" * 64
    run_id, job_id = (790, 7900) if successor else (789, 7890)
    body_hash = ("7" if successor else "6") * 64
    if journals:
        run_id, job_id, body_hash = 791, 7910, "8" * 64
    original_sha = _private_json(original)[1]
    with StoppedPreparationReview(original, original_sha) as view:
        expected = _expectations(view, view.plan())
        cached = view._json("cache_review")["scope"]
        selected_helper = view._json("selection")["selected"]

    def write(root, file, row):
        root.mkdir(parents=True, mode=0o700, exist_ok=True)
        path = root / file
        durable_save(path, row)
        return _private_json(path)[1]

    def prepare(_, prior):
        assert not prior
        root = paths["coordinator"]
        if before_delivery:
            root.mkdir(parents=True, mode=0o700)
            (root / "operator").mkdir(mode=0o700)
        pin = {"path": str(root), "helper_uid": scope["retained_helper_pin"]["uid"]}
        return {
            **pin,
            "record_sha256": write(
                root,
                "preparation.json",
                {**pin, "scope_sha256": scope_sha, "operator_scope_sha256": operator_scope},
            ),
        }

    def deliver(current, prior):
        if before_delivery:
            raise Rejected("retained_native_delivery_connection_changed")
        root = paths["delivery"]
        row = {
            "binding": scope["binding"],
            "scope": {"source": scope["source_commit"]},
            "nonce": f"delivery-{run_id}"
            if journals
            else ("successor-nonce" if successor else "stopped-delivery-nonce"),
            "steps": {
                "secret": {"state": "checked"},
                "dispatch": {"state": "checked", "response": {"workflow_run_id": run_id}},
            },
        }
        digest = write(root, "delivery.json", row)
        (root / "delivery.lock").touch(mode=0o600)
        return dict(
            path=str(root),
            source_commit=scope["source_commit"],
            run_id=run_id,
            attempt=1,
            record_sha256=digest,
        )

    def stop(current, prior):
        assert current == scope and "prepare_delivery" in prior
        root = paths["coordinator"] / "operator"
        root.mkdir(mode=0o700)
        parent = recovery["stopped"]["values"]["coordinator_receipt"]
        operator = {
            **parent,
            "directory": str(root),
            "scope_sha256": operator_scope,
        }
        (root / "operator.lock").touch(mode=0o600)
        if successor:
            (root / "acquisitions.lock").touch(mode=0o600)
        write(root, "preparation.json", operator)
        write(
            root.parent,
            "operator.claim.json",
            {
                "schema": 1,
                "receipt": operator,
                "directory_identity": [root.stat().st_dev, root.stat().st_ino],
            },
        )
        write(root, "publisher-fence.json", {"binding": scope["binding"], "component": {"steps": {}}})
        write(root, "runner-fence.json", {"binding": scope["binding"], "state": "prepared"})
        if journals:
            binding = scope["binding"]
            pub_target, runner_target = {"service": "fixture"}, {"backend": "fixture"}
            write(
                root,
                "publisher-fence.json",
                {"binding": binding, "component": {"steps": {}, "target": pub_target}},
            )
            write(
                root, "runner-fence.json", {"binding": binding, "state": "prepared", "target": runner_target}
            )
            context = {"source": scope["source_commit"], "run_id": str(run_id), "attempt": "1"}
            publisher = {"context": context, "job_id": job_id, "workflow_id": expected["run"]["workflow_id"]}
            targets = checksum(
                {
                    "publisher": pub_target,
                    "runner": runner_target,
                    "contexts": {"publisher": context, "runner": selected_helper["context"]},
                }
            )
            holder = checksum({"binding": binding, "publisher": publisher, "runner": selected_helper})
            base = {"schema": 1, "binding": binding}
            write(root, "acquisitions.json", {**base, "targets_sha256": targets, "slots": {}})
            common = {**base, "targets_sha256": targets, "holder_selection_sha256": holder}
            write(root, "remote-acquisitions.json", {**common, "requests": {}})
            write(root, "holder-observations.json", {**common, "observations": {}})
            write(
                root, "publisher-probes.json", {**base, "target_sha256": checksum(pub_target), "requests": {}}
            )
        path = paths["configuration"]
        slot = {
            "path": str(path),
            "helper_uid": scope["retained_helper_pin"]["uid"],
            "configuration_name": "holder-profile",
            "creation_sha256": scope["parent_digests"]["creation"],
            "coordinator_sha256": prior["prepare_coordinator"]["record_sha256"],
            "delivery_sha256": prior["prepare_delivery"]["record_sha256"],
        }
        selected = {
            "body_sha256": body_hash,
            "binding": scope["binding"],
            "parent_scope": "e" * 64,
            "parent_record_sha256": slot["creation_sha256"],
            "directory": str(path),
            "stopped_configuration": slot,
            "retained_account_sha256": checksum([scope, expected, cached]),
            "custody_scope": checksum(
                {
                    "creation_scope": "e" * 64,
                    "record_sha256": slot["creation_sha256"],
                    "selected": selected_helper,
                }
            ),
        }
        digest = write(
            path,
            "reservation.json",
            {
                "schema": 1,
                "purpose": "original-pod-secret-successor-reservation",
                "state": "reserved",
                "native_send_authorized": False,
                "original_pod_uid": slot["helper_uid"],
                "scope_sha256": checksum(selected),
                "selection": selected,
                "slots": {
                    "secret": {
                        "dispatched": True,
                        "send_claimed": True,
                        "acknowledged": None,
                        "body_sha256": body_hash,
                    }
                },
            },
        )
        if send_started:
            return {**slot, "record_sha256": digest}
        raise Rejected("publisher_bootstrap_preparation_expired")

    def send_expired(current, prior):
        assert current == scope and "reserve_configuration" in prior
        raise Rejected("publisher_bootstrap_preparation_expired")

    (owner / EVIDENCE["approval"]).write_bytes(recovery["approval"].read_bytes())
    (owner / EVIDENCE["approval"]).chmod(0o600)
    hooks = replace(
        recovery["hooks"], prepare_coordinator=prepare, prepare_delivery=deliver, reserve_configuration=stop
    )
    if send_started:
        hooks = replace(hooks, send_configuration=send_expired)
    with pytest.raises(Rejected, match="stopped_requires_review"):
        recovery["execute"](hooks, approval=owner / EVIDENCE["approval"])
    assert recovery["calls"] == (
        ["observe", "apply", "observe", "restore"] if send_started else ["observe", "apply", "restore"]
    )

    generation = expected["cache_generation"] + 2
    cache = {"mode": "default", "generation": generation, "observed_generation": generation, "ready": True}
    rows = {
        "scope": scope,
        "attempt": {
            "failure": "retained_recovery_stopped_requires_review",
            "execution_requested": True,
            "verified": False,
            "diagnostics": [
                {
                    "stage": failed_stage,
                    "code": "retained_native_delivery_connection_changed"
                    if before_delivery
                    else "publisher_bootstrap_preparation_expired",
                }
            ],
        },
        "job_diagnostic": {
            "run_id": run_id,
            "job_id": job_id,
            "allowlisted_codes": ["profile_fetch_deadline"],
            "raw_log_sha256": "8" * 64,
        },
        "holding_run": {
            "databaseId": run_id,
            "headSha": scope["source_commit"],
            "headBranch": "main",
            "event": "workflow_dispatch",
            "status": "completed",
            "conclusion": "failure",
            "attempt": 1,
            "jobs": [
                {
                    "databaseId": job_id,
                    "name": "Hold writer credentials",
                    "status": "completed",
                    "conclusion": "failure",
                }
            ],
        },
        "readback": {
            "scope_sha256": scope_sha,
            "verified": True,
            "persistent_cloud_writes": 0,
            "entry_exists": True,
            "controller_state": "stopped_requires_review",
            "failed_stage": failed_stage,
            "configuration_send_entered": send_started,
            "configuration_secret_present": False,
            "writer_verification_complete": False,
            "helper_same_uid": True,
            "helper_phase": "Pending",
            "cache_restoration": "verified",
            "cache_requests": {
                operation: {"state": "returned", "send_claimed": True, "update_id": f"simulated-{operation}"}
                for operation in ("apply", "restore")
            },
            "cache": cache,
            "publisher_deny_present": False,
            "runner_deny_present": False,
            "service_repository_policy_present": False,
        },
    }
    if before_delivery:
        for external in ("job_diagnostic", "holding_run"):
            del rows[external]
    digests = {EVIDENCE[key]: write(owner, EVIDENCE[key], row) for key, row in rows.items()}
    if before_delivery:
        return owner, original, original_sha
    write(
        owner,
        EVIDENCE["outcome"],
        {
            "scope_sha256": scope_sha,
            "controller_attempt_stopped_at": failed_stage,
            "approved_source": scope["source_commit"],
            "approval_entry_consumed": True,
            "local_secret_slot_send_claimed": True,
            "local_secret_slot_acknowledged": False,
            "kubernetes_configuration_send_stage_entered": send_started,
            "credential_agent": cache,
            "publisher_failure_code": "profile_fetch_deadline",
            "holding_job_conclusion": "failure",
            "resource_deletions": 0,
            "teardown": False,
            "input_sha256": digests,
        },
    )
    return owner, original, original_sha


def save_continuation(stopped_attempt, tmp_path):
    from platform_core.writer_retained_stop import freeze_continuation

    owner, original, digest = stopped_attempt
    manifest = tmp_path / "continuation.json"
    durable_save(manifest, freeze_continuation(original, digest, owner))
    return manifest, _private_json(manifest)[1]


@pytest.mark.parametrize("recovery", ["cache"], indirect=True)
def test_retained_stop_has_separate_paths_fresh_cache_and_excludes_both_claims(
    recovery, stopped_attempt, tmp_path
):
    from platform_core.writer_recovery_driver import _check_observations, _expectations
    from platform_core.writer_retained_recovery_execution import _receipt
    from platform_core.writer_stopped_preparation import StoppedPreparationReview

    owner, original, digest = stopped_attempt
    pins = [p for path in recovery["paths"].values() for p in path.rglob("*") if p.is_file()]
    previous = {
        path: path.read_bytes() for path in (*pins, *owner.iterdir(), recovery["entry"], recovery["progress"])
    }
    with pytest.raises(Rejected, match="already_started"):
        prepare_scope(original, digest, source_commit="3" * 40)
    manifest, sha = save_continuation(stopped_attempt, tmp_path)
    with StoppedPreparationReview(manifest, sha) as review:
        plan = review.plan()
        expected = _expectations(review, plan)
        assert expected["run"]["head_sha"] == recovery["scope"]["source_commit"]
        assert expected["run"]["id"] == 789 and expected["job_id"] == 7890
        assert expected["cache_generation"] == 29 and expected["failed_holding_run_ids"] == [123, 789]
        assert review.consumed_body_hashes() == ("b" * 64, "6" * 64)
        assert review.failed_deliveries() == ((123, "old-delivery-nonce"), (789, "stopped-delivery-nonce"))
        assert not plan["execution_ready"] and not plan["live_retry_authorized"]
    with pytest.raises(Rejected, match="continuation_verification_required"):
        prepare_scope(manifest, sha, source_commit="3" * 40)
    scope = prepare_scope(manifest, sha, source_commit="3" * 40, verify_writers=True, cache_aware=True)
    assert (
        scope["parent_digests"]["consumed_configuration_sha256"]
        == _private_json(recovery["paths"]["configuration"] / "reservation.json")[1]
    )
    assert scope["credential_cache"]["default_generation"] == 29
    assert scope["paths"].keys() == recovery["scope"]["paths"].keys()
    assert all(
        Path(path) not in recovery["paths"].values() and not Path(path).exists()
        for path in scope["paths"].values()
    )
    observations = recovery["observations"]
    with pytest.raises(Rejected, match="holding_job_changed"):
        _check_observations(observations, expected)
    observations["run"].update(expected["run"])
    observations["job"].update(id=7890, run_id=789, head_sha=expected["run"]["head_sha"])
    _check_observations(observations, expected)
    for run in expected["failed_holding_run_ids"]:
        candidate = {
            "path": scope["paths"]["delivery"],
            "source_commit": scope["source_commit"],
            "run_id": run,
            "attempt": 1,
            "record_sha256": "9" * 64,
        }
        with pytest.raises(Rejected, match="new_delivery_required"):
            _receipt("prepare_delivery", candidate, scope, expected, {})
    with pytest.raises(Rejected, match="approval_mismatch"):
        execute_retained_recovery(
            manifest,
            sha,
            source_commit="3" * 40,
            approval=owner / "owner-approval.json",
            hooks=recovery["hooks"],
            verify_writers=True,
            cache_aware=True,
        )
    assert {path: path.read_bytes() for path in previous} == previous


@pytest.mark.parametrize("recovery", ["cache"], indirect=True)
@pytest.mark.parametrize(
    "fault", ["configuration_send", "restoration", "owner", "operator_progress", "nonce", "slot"]
)
def test_continuation_refuses_untrusted_or_progressed_attempt(recovery, stopped_attempt, tmp_path, fault):
    from platform_core.writer_retained_stop import freeze_continuation

    owner, original, digest = stopped_attempt
    choices = {
        "configuration_send": (recovery["progress"], lambda row: row.update(configuration_send_entered=True)),
        "restoration": (recovery["progress"], lambda row: row.update(cache_restoration="requires_review")),
        "owner": (owner / "owner-approval.json", lambda row: row.update(explicit_owner_approval=False)),
        "operator_progress": (
            recovery["paths"]["coordinator"] / "operator/publisher-fence.json",
            lambda row: row["component"]["steps"].update(denial={"state": "checked"}),
        ),
        "nonce": (
            recovery["paths"]["delivery"] / "delivery.json",
            lambda row: row.update(nonce="old-delivery-nonce"),
        ),
        "slot": (
            recovery["paths"]["configuration"] / "reservation.json",
            lambda row: row["slots"]["secret"].update(acknowledged={"uid": "other"}),
        ),
    }
    path, change = choices[fault]
    row, _ = _private_json(path)
    change(row)
    durable_save(path, row)
    with pytest.raises(Rejected):
        freeze_continuation(original, digest, owner)


@pytest.mark.parametrize("recovery", ["cache"], indirect=True)
def test_continuation_manifest_rejects_a_changed_pinned_partial_file(recovery, stopped_attempt, tmp_path):
    from platform_core.writer_stopped_preparation import StoppedPreparationReview

    manifest, digest = save_continuation(stopped_attempt, tmp_path)
    path = recovery["paths"]["coordinator"] / "operator/runner-fence.json"
    row, _ = _private_json(path)
    durable_save(path, {**row, "state": "changed"})
    with pytest.raises(Rejected, match="file_changed"):
        with StoppedPreparationReview(manifest, digest):
            pytest.fail("A new read cannot adopt changes to the retained partial history.")


@pytest.mark.parametrize("recovery", ["cache"], indirect=True)
def test_separate_successor_pins_both_stops(recovery, stopped_attempt, tmp_path):
    from platform_core.writer_stopped_preparation import StoppedPreparationReview

    manifest, digest = save_continuation(stopped_attempt, tmp_path)
    parent = StoppedPreparationReview(manifest, digest)
    directory = tmp_path / "second"
    directory.mkdir()
    for second in recovery_case(recovery["stopped"], directory, parent, "cache", successor=True):
        evidence = make_stopped_attempt(second, directory, manifest, successor=True)
        leaf, leaf_digest = save_continuation(evidence, directory)
        with StoppedPreparationReview(leaf, leaf_digest) as review:
            assert [run for run, _ in review.failed_deliveries()] == [123, 789, 790]
            assert review.consumed_body_hashes() == ("b" * 64, "6" * 64, "7" * 64)
            assert review.default_cache_generation() == 31
            assert all(not Path(p).exists() for p in review.plan()["paths"].values())
        lock = second["paths"]["coordinator"] / "operator/acquisitions.lock"
        lock.write_bytes(b"changed")
        with pytest.raises(Rejected):
            with StoppedPreparationReview(leaf, leaf_digest):
                pass
        lock.write_bytes(b"")
        durable_save(manifest, {"changed": True})
        with pytest.raises(Rejected):
            with StoppedPreparationReview(leaf, leaf_digest):
                pass


@pytest.mark.parametrize("recovery", ["cache"], indirect=True)
def test_third_stop_requires_all_four_bound_empty_journals(recovery, stopped_attempt, tmp_path):
    from platform_core.writer_retained_stop import freeze_continuation
    from platform_core.writer_stopped_preparation import StoppedPreparationReview

    manifest, digest = save_continuation(stopped_attempt, tmp_path)
    for name in ("second", "third"):
        directory = tmp_path / name
        directory.mkdir()
        parent = StoppedPreparationReview(manifest, digest)
        for case in recovery_case(recovery["stopped"], directory, parent, "cache", successor=True):
            evidence = make_stopped_attempt(
                case, directory, manifest, successor=True, journals=name == "third"
            )
            manifest, digest = save_continuation(evidence, directory)
    with StoppedPreparationReview(manifest, digest) as review:
        assert review.stopped_attempt_count == 3
        assert review.default_cache_generation() == 33
        assert not review.plan()["execution_ready"]
    owner, parent_path, parent_digest = evidence
    root = case["paths"]["coordinator"] / "operator"
    for filename, key in (
        ("acquisitions.json", "slots"),
        ("remote-acquisitions.json", "requests"),
        ("holder-observations.json", "observations"),
        ("publisher-probes.json", "requests"),
    ):
        path = root / filename
        row, _ = _private_json(path)
        durable_save(path, {**row, key: {"unexpected": {}}})
        with pytest.raises(Rejected, match="empty_journals_changed"):
            freeze_continuation(parent_path, parent_digest, owner)
        durable_save(path, row)
    path.unlink()
    with pytest.raises(Rejected, match="inventory_changed"):
        freeze_continuation(parent_path, parent_digest, owner)


@pytest.mark.parametrize("recovery", ["cache"], indirect=True)
def test_renewed_delivery_tls_requires_a_new_approval_before_cache_update(recovery):
    renewal = {"certificate_sha256": "a" * 64, "ca_sha256": "b" * 64}
    with pytest.raises(Rejected, match="approval_mismatch"):
        recovery["execute"](delivery_tls=renewal)
    assert recovery["calls"] == []
    assert not recovery["entry"].exists()


@pytest.mark.parametrize("recovery", ["cache"], indirect=True)
def test_pre_delivery_stop_inherits_history_and_selects_unused_paths(recovery, stopped_attempt, tmp_path):
    from platform_core.writer_retained_stop import freeze_continuation
    from platform_core.writer_stopped_preparation import StoppedPreparationReview

    parent, parent_sha = save_continuation(stopped_attempt, tmp_path)
    directory = tmp_path / "before-delivery"
    directory.mkdir()
    reader = StoppedPreparationReview(parent, parent_sha)
    for stopped in recovery_case(recovery["stopped"], directory, reader, "cache", successor=True):
        evidence, _, _ = make_stopped_attempt(stopped, directory, parent, before_delivery=True)
        manifest = directory / "continuation.json"
        durable_save(manifest, freeze_continuation(parent, parent_sha, evidence, before_delivery=True))
        manifest_sha = _private_json(manifest)[1]
        renewal = {"certificate_sha256": "a" * 64, "ca_sha256": "b" * 64}
        scope = prepare_scope(
            manifest,
            manifest_sha,
            source_commit="4" * 40,
            verify_writers=True,
            cache_aware=True,
            delivery_tls=renewal,
        )
        assert scope["delivery_tls"] == renewal
        assert scope["credential_cache"]["default_generation"] == 31
        assert set(scope["paths"].values()).isdisjoint(map(str, stopped["paths"].values()))
        assert all(not Path(path).exists() for path in scope["paths"].values())
        with StoppedPreparationReview(manifest, manifest_sha) as review:
            assert review.failed_job()["run_id"] == 789
            assert [run for run, _ in review.failed_deliveries()] == [123, 789]
            assert review.consumed_body_hashes() == ("b" * 64, "6" * 64)
            assert not review.plan()["execution_ready"]
        stopped["paths"]["delivery"].symlink_to(directory / "missing")
        with pytest.raises(Rejected, match="pre_delivery_paths_changed"):
            with StoppedPreparationReview(manifest, manifest_sha):
                pytest.fail("The absent delivery identity must stay absent.")


@pytest.mark.parametrize("recovery", ["cache"], indirect=True)
def test_send_stage_stop_pins_claim_and_requires_terminal_job_evidence(recovery, stopped_attempt, tmp_path):
    from platform_core.writer_retained_stop import freeze_continuation, inspect_send_stop
    from platform_core.writer_stopped_preparation import StoppedPreparationReview

    parent, parent_sha = save_continuation(stopped_attempt, tmp_path)
    directory = tmp_path / "send-started"
    directory.mkdir()
    reader = StoppedPreparationReview(parent, parent_sha)
    for stopped in recovery_case(recovery["stopped"], directory, reader, "cache", successor=True):
        evidence, _, _ = make_stopped_attempt(
            stopped, directory, parent, successor=True, journals=True, send_started=True
        )
        candidate = inspect_send_stop(parent, parent_sha, evidence)
        assert candidate["holding_run_id"] == 791
        assert candidate["default_cache_generation"] == 31
        assert candidate["terminal_job_verification_required"]
        assert set(candidate["plan"]["paths"].values()).isdisjoint(map(str, stopped["paths"].values()))
        with pytest.raises(Rejected, match="retained_inventory_changed"):
            freeze_continuation(parent, parent_sha, evidence)

        holding = evidence / "holding-run.json"
        original_holding = holding.read_bytes()
        holding.unlink()
        with pytest.raises(FileNotFoundError):
            freeze_continuation(parent, parent_sha, evidence, send_started=True)
        assert inspect_send_stop(parent, parent_sha, evidence) == candidate
        holding.write_bytes(original_holding)
        holding.chmod(0o600)
        terminal, _ = _private_json(holding)
        durable_save(holding, {**terminal, "status": "in_progress"})
        with pytest.raises(Rejected, match="failed_delivery"):
            freeze_continuation(parent, parent_sha, evidence, send_started=True)
        holding.write_bytes(original_holding)
        manifest = directory / "continuation.json"
        durable_save(manifest, freeze_continuation(parent, parent_sha, evidence, send_started=True))
        manifest_sha = _private_json(manifest)[1]
        with StoppedPreparationReview(manifest, manifest_sha) as review:
            assert review.plan()["paths"] == candidate["plan"]["paths"]
            assert review.failed_job()["run_id"] == 791
            assert review.consumed_body_hashes() == ("b" * 64, "6" * 64, "8" * 64)
        pin = {"certificate_sha256": "a" * 64, "ca_sha256": "b" * 64}
        scope = prepare_scope(
            manifest,
            manifest_sha,
            source_commit="4" * 40,
            verify_writers=True,
            cache_aware=True,
            delivery_tls=pin,
        )
        assert scope["delivery_tls"] == pin
        assert scope["paths"] == candidate["plan"]["paths"]
        assert scope["credential_cache"]["default_generation"] == 31
        reservation = stopped["paths"]["configuration"] / "reservation.json"
        record, _ = _private_json(reservation)
        record["slots"]["secret"]["acknowledged"] = {"uid": "unexpected"}
        durable_save(reservation, record)
        with pytest.raises(Rejected, match="retained_receipt_changed"):
            inspect_send_stop(parent, parent_sha, evidence)
        with pytest.raises(Rejected, match="file_changed"):
            with StoppedPreparationReview(manifest, manifest_sha):
                pytest.fail("An altered send claim cannot be adopted.")
