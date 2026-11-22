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
    review = stopped["freeze"]()
    source = "2" * 40
    mode = getattr(request, "param", False)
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
        partial_scope=prepare_scope(review.path, review.digest, source_commit=source),
        full_default_scope=prepare_scope(
            review.path, review.digest, source_commit=source, verify_writers=full
        ),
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
