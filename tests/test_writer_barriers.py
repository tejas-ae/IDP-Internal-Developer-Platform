# ruff: noqa: F811
"""Real component composition with simulated IAM, GitHub and Kubernetes HTTP."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from test_delete_guard import case  # noqa: F401
from test_publication_action import setup as publication_case  # noqa: F401
from test_publication_closure import REPOSITORY, Reader, build_rows
from test_publication_fence import setup as policy_case  # noqa: F401
from test_runner_drain import physical_for
from test_runner_fence import fence_case

from platform_core.delete_execution import CHECKS
from platform_core.publication_closure import PublicationRunReader
from platform_core.runner_contract import Rejected, digest
from platform_core.runner_drain import RunnerDrainReader
from platform_core.runner_fence import RunnerFence
from platform_core.runner_jobs import job_manifest
from platform_core.writer_barriers import WriterBarriers


@pytest.fixture
def setup(case, publication_case):
    open_publisher, p_api, p_saved, binding, catalog, selected, _ = publication_case
    _, _, deployment_selection, deployment, now = case
    # All identities are newly generated contract fixtures, not historical plans.
    selected["role"]["id"] = "AROA" + "B" * 17
    p_api.value["role"]["id"] = selected["role"]["id"]
    catalog["execution"]["plan"]["ownership"]["publisher_role_id"] = selected["role"]["id"]
    catalog["build_requests"] = build_rows(binding, catalog)
    job, _ = job_manifest(
        "idp-run-" + binding["service_id"].replace("-", ""),
        "example@sha256:" + "0" * 64,
        {
            "service_id": binding["service_id"],
            "operation_id": catalog["execution"]["provisioning_operation_id"],
            "generation": 1,
        },
        "a" * 64,
    )
    row = {
        "operation_id": catalog["execution"]["provisioning_operation_id"],
        "service_id": binding["service_id"],
        "generation": 1,
        "state": "provisioned",
        "job_uid": "original-job",
        "observed_at": now.isoformat(),
        "job": job,
        "job_sha256": digest(job),
        "approval_sha256": "a" * 64,
    }
    catalog["runner_selections"] = [row]
    physical = physical_for(row, now)
    publisher = open_publisher()
    runner, r_api, r_saved, *_ = fence_case(binding, catalog)
    runner.guard = publisher.guard
    reader = Reader(catalog["build_requests"])
    calls = []

    def respond(request):
        calls.append(str(request.url))
        return httpx.Response(
            200, json=deepcopy(physical["pods" if request.url.path.endswith("/pods") else "jobs_before"])
        )

    client = httpx.Client(transport=httpx.MockTransport(respond), base_url="https://kubernetes.invalid")
    publications, jobs = PublicationRunReader(reader, REPOSITORY), RunnerDrainReader(client)

    def open_coordinator(pub=publisher, run=runner, **options):
        return WriterBarriers(
            binding,
            pub,
            run,
            publications,
            jobs,
            deployment_selection,
            lambda: deepcopy(deployment),
            **options,
        )

    def restart():
        pub = open_publisher(p_saved[-1])
        run = RunnerFence(
            binding,
            runner.selected,
            r_api,
            pub.guard,
            lambda v: r_saved.append(deepcopy(v)),
            state_reader=runner.state_reader,
            association_reader=runner.association_reader,
            journal=r_saved[-1],
        )
        return open_coordinator(pub, run)

    try:
        yield {
            "open": open_coordinator,
            "restart": restart,
            "publisher": publisher,
            "runner": runner,
            "p_api": p_api,
            "r_api": r_api,
            "p_saved": p_saved,
            "r_saved": r_saved,
            "binding": binding,
            "catalog": catalog,
            "reader": reader,
            "physical": physical,
            "deployment": deployment,
            "calls": calls,
        }
    finally:
        client.close()


def test_connected_components_observe_all_original_writers_without_claiming_full_proof(setup):
    s = setup
    result = s["open"]().advance()
    assert s["p_api"].writes == ["identity", "repository"] and len(s["r_api"].writes) == 1
    assert result["binding"] == s["binding"] and all(result["checks"].values())
    assert not set(result["checks"]) & set(CHECKS["writers_fenced"])
    observations = result["observations"]
    assert observations["publications"]["terminal_attempts"] == 2
    assert observations["runner_work"]["original_jobs"] == observations["runner_work"]["terminated_pods"] == 1
    assert result["requires_permission_effectiveness_and_accepted_request_reconciliation"]
    assert result["requires_continuous_native_state_exclusion"]
    assert len(s["calls"]) == 6


def test_successful_restart_and_read_only_observation_never_repeat_policies(setup):
    s = setup
    s["open"]().advance()
    counts = (len(s["p_api"].writes), len(s["r_api"].writes))
    restarted = s["restart"]()
    assert restarted.advance()["binding"] == s["binding"]
    assert restarted.observe()["binding"] == s["binding"]
    assert counts == (len(s["p_api"].writes), len(s["r_api"].writes))


@pytest.mark.parametrize("target", ["publisher", "runner"])
def test_lost_policy_reply_stops_later_effects_and_reloads_original_child_journals(setup, target):
    s = setup
    api = s["p_api"] if target == "publisher" else s["r_api"]
    api.lost = True
    c = s["open"]()
    with pytest.raises(TimeoutError):
        c.advance()
    with pytest.raises(Rejected, match="writer_barriers_restart_required"):
        c.advance()
    with pytest.raises(Rejected, match="writer_barriers_restart_required"):
        c.observe()
    if target == "publisher":
        assert not s["r_api"].writes
    api.lost = False
    assert s["restart"]().advance()["binding"] == s["binding"]
    assert s["p_api"].writes == ["identity", "repository"] and len(s["r_api"].writes) == 1


@pytest.mark.parametrize("target", ["publisher", "runner"])
def test_absent_dispatched_policy_blocks_without_resend_or_later_effects(setup, target):
    s = setup
    api = s["p_api"] if target == "publisher" else s["r_api"]
    api.visible = False
    with pytest.raises(Rejected, match="writer_barriers_policy_unresolved"):
        s["open"]().advance()
    before = (deepcopy(s["p_api"].writes), deepcopy(s["r_api"].writes))
    with pytest.raises(Rejected, match="writer_barriers_policy_unresolved"):
        s["restart"]().advance()
    assert before == (s["p_api"].writes, s["r_api"].writes)
    if target == "publisher":
        assert not s["r_api"].writes


@pytest.mark.parametrize(
    "fault",
    [
        "active_publication",
        "missing_attempt",
        "running_pod",
        "incomplete_jobs",
        "old_git_condition",
        "old_application_condition",
        "stale_deployment",
        "unresolved_catalog",
    ],
)
def test_preflight_refusals_prevent_every_policy_write(setup, fault):
    s = setup
    if fault == "active_publication":
        s["reader"].runs[0]["status"] = "in_progress"
    elif fault == "missing_attempt":
        s["reader"].runs[0]["run_attempt"] = 2
    elif fault == "running_pod":
        s["physical"]["pods"]["items"][0]["status"]["containerStatuses"][0]["state"] = {"running": {}}
    elif fault == "incomplete_jobs":
        s["physical"]["jobs_before"]["metadata"]["continue"] = "next"
    elif fault == "old_git_condition":
        s["catalog"]["git_writes"][0]["expected_commit"] = s["deployment"]["head"]
    elif fault == "old_application_condition":
        s["catalog"]["application_writes"][0]["expected_version"] = s["deployment"]["application"][
            "metadata"
        ]["resourceVersion"]
    elif fault == "stale_deployment":
        s["deployment"]["observed_at"] = (datetime.now(UTC) - timedelta(seconds=31)).isoformat()
    else:
        s["catalog"]["git_writes"][0]["state"] = "writing"
    with pytest.raises(KeyError if fault == "missing_attempt" else Rejected):
        s["open"]().advance()
    assert not s["p_api"].writes and not s["r_api"].writes


@pytest.mark.parametrize("change", ["intent", "run", "generation"])
def test_current_action_drift_after_publisher_barriers_stops_runner_policy(setup, change):
    s = setup
    original = s["publisher"].persist

    def save(record):
        original(record)
        if record["component"]["steps"].get("repository", {}).get("state") == "observed":
            if change == "intent":
                s["catalog"]["service"]["desired_state"] = "present"
            elif change == "run":
                s["catalog"]["operation"]["workflow_run_id"] = "another-run"
            else:
                s["catalog"]["service"]["generation"] += 1

    s["publisher"].persist = save
    with pytest.raises(Rejected):
        s["open"]().advance()
    assert s["p_api"].writes == ["identity", "repository"] and not s["r_api"].writes


def test_new_publication_during_final_policy_save_refuses_combined_observation(setup):
    s = setup
    original = s["runner"].save

    def save(record):
        original(record)
        if record["state"] == "observed":
            s["reader"].runs[0]["status"] = "in_progress"

    s["runner"].save = save
    c = s["open"]()
    with pytest.raises(Rejected):
        c.advance()
    assert len(s["r_api"].writes) == 1
    with pytest.raises(Rejected, match="writer_barriers_restart_required"):
        c.observe()


def test_observation_requires_all_original_durably_observed_policies(setup):
    with pytest.raises(Rejected, match="writer_barriers_policy_observation_required"):
        setup["open"]().observe()
    assert not setup["p_api"].writes and not setup["r_api"].writes


@pytest.mark.parametrize(
    "fault",
    [
        "foreign_binding",
        "different_catalog_guard",
        "target_changed",
        "same_role_identity",
        "different_account",
    ],
)
def test_components_cannot_be_mixed_or_reselected(setup, fault):
    s = setup
    c = s["open"]()
    if fault == "foreign_binding":
        s["runner"].binding["run_id"] = "foreign"
    elif fault == "different_catalog_guard":
        s["runner"].guard = lambda _: deepcopy(s["catalog"])
    elif fault == "target_changed":
        s["publisher"].selected["repository"]["created_at"] = "other"
    elif fault == "same_role_identity":
        s["publisher"].selected["role"]["id"] = s["runner"].selected["role"]["id"]
    else:
        s["runner"].selected["backend"]["allowed_account_ids"] = ["999900001111"]
    with pytest.raises(Rejected):
        c.advance()
    assert not s["p_api"].writes and not s["r_api"].writes


def test_policy_calls_follow_the_existing_three_step_order(setup):
    s, calls = setup, []
    s["p_api"].before_put = lambda: calls.append("publisher")
    s["r_api"].before_put = lambda: calls.append("runner")
    s["open"]().advance()
    assert calls == ["publisher", "publisher", "runner"]
    assert s["p_api"].writes == ["identity", "repository"]


@pytest.mark.parametrize("kind", ["identity", "repository", "runner"])
def test_policy_disappearance_during_final_inventory_cannot_be_reported_as_observed(setup, kind):
    s = setup

    def read_workflow():
        if s["runner"].journal["state"] == "observed":
            if kind == "runner":
                s["r_api"].value["runner_fence"] = None
            else:
                s["p_api"].value[kind + "_fence"] = None
        return deepcopy(s["reader"].workflow)

    s["reader"].responses["actions/workflows/publish.yml"] = read_workflow
    with pytest.raises(Rejected, match="disappeared"):
        s["open"]().advance()
    assert s["p_api"].writes == ["identity", "repository"] and len(s["r_api"].writes) == 1


def test_lost_dispatch_save_acknowledgement_cannot_be_cleared_by_the_coordinator(setup):
    s = setup
    original = s["publisher"].persist

    def save(record):
        original(record)
        if record["component"]["steps"].get("repository", {}).get("state") == "dispatched":
            raise OSError("saved but acknowledgement lost")

    s["publisher"].persist = save
    c = s["open"]()
    with pytest.raises(OSError):
        c.advance()
    with pytest.raises(Rejected, match="writer_barriers_restart_required"):
        c.advance()
    assert s["p_api"].writes == ["identity"] and not s["r_api"].writes
    with pytest.raises(Rejected, match="writer_barriers_policy_unresolved"):
        s["restart"]().advance()
    assert s["p_api"].writes == ["identity"] and not s["r_api"].writes


def test_slow_collection_does_not_reuse_a_stale_observation_window(setup, monkeypatch):
    from platform_core import writer_barriers

    clock = {"offset": 0}

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(seconds=clock["offset"])

    s = setup
    c = s["open"]()
    original = c.deployment_reader

    def slow():
        clock["offset"] = 31
        return original()

    c.deployment_reader = slow
    monkeypatch.setattr(writer_barriers, "datetime", Clock)
    with pytest.raises(Rejected, match="stale_observation"):
        c.advance()
    assert not s["p_api"].writes and not s["r_api"].writes
