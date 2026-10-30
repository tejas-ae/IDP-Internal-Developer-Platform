# ruff: noqa: F811
"""Controlled Kubernetes observations, never live credential or Terraform exclusion proof."""

from copy import deepcopy
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
from test_delete_guard import case  # noqa: F401

from platform_core.runner_contract import Rejected, digest
from platform_core.runner_drain import RunnerDrainReader, runner_work_preconditions
from platform_core.runner_jobs import job_manifest


def physical_for(row, now):
    job = deepcopy(row["job"])
    job["metadata"].update(uid=row["job_uid"], resourceVersion="11")
    job["status"] = {"succeeded": 1, "conditions": [{"type": "Complete", "status": "True"}]}
    pod = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {
            "uid": "original-pod",
            "name": job["metadata"]["name"] + "-pod",
            "namespace": job["metadata"]["namespace"],
            "resourceVersion": "12",
            "ownerReferences": [
                {
                    "apiVersion": "batch/v1",
                    "kind": "Job",
                    "controller": True,
                    "uid": row["job_uid"],
                    "name": job["metadata"]["name"],
                }
            ],
        },
        "spec": deepcopy(job["spec"]["template"]["spec"]),
        "status": {
            "phase": "Succeeded",
            "containerStatuses": [
                {"name": "runner", "state": {"terminated": {"exitCode": 0, "finishedAt": now.isoformat()}}}
            ],
        },
    }

    def listing(kind, items):
        return {
            "apiVersion": "batch/v1" if kind == "Job" else "v1",
            "kind": kind + "List",
            "metadata": {"resourceVersion": "13"},
            "items": items,
        }

    jobs = listing("Job", [job])
    return {
        "service_id": row["service_id"],
        "namespace": job["metadata"]["namespace"],
        "started_at": now.isoformat(),
        "observed_at": now.isoformat(),
        "jobs_before": jobs,
        "jobs_after": deepcopy(jobs),
        "pods": listing("Pod", [pod]),
    }


@pytest.fixture
def drain_case(case):
    binding, snapshot, _, _, now = case
    op = snapshot["execution"]["provisioning_operation_id"]
    sid = binding["service_id"]
    job, _ = job_manifest(
        "idp-run-" + sid.replace("-", ""),
        "example@sha256:" + "0" * 64,
        {"service_id": sid, "operation_id": op, "generation": 1},
        "a" * 64,
    )
    row = {
        "operation_id": op,
        "service_id": sid,
        "generation": 1,
        "state": "provisioned",
        "job_uid": "original-job",
        "observed_at": now.isoformat(),
        "job": job,
        "job_sha256": digest(job),
        "approval_sha256": "a" * 64,
    }
    snapshot["runner_selections"] = [row]
    return binding, snapshot, physical_for(row, now), now


def check(case):
    return runner_work_preconditions(*case)


def test_original_complete_job_and_all_containers_terminated_are_read_only(drain_case):
    before = deepcopy(drain_case)
    result = check(drain_case)
    assert drain_case == before
    assert result["original_jobs"] == result["terminated_pods"] == 1
    assert set(result["checks"]) == {"original_runner_jobs_complete", "retained_runner_pods_terminated"}
    assert result["binding"]["evidence_mode"] == "synthetic"


@pytest.mark.parametrize("state", ["selected", "submission_pending", "submitted", "reconciliation_required"])
def test_unresolved_catalog_runner_refuses(drain_case, state):
    drain_case[1]["runner_selections"][0]["state"] = state
    with pytest.raises(Rejected, match="catalog_unresolved"):
        check(drain_case)


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "empty",
        "duplicate",
        "foreign",
        "future_generation",
        "boolean_generation",
        "changed_operation",
        "job_hash",
        "approval_hash",
        "uid_missing",
        "observation_missing",
        "provision_missing",
    ],
)
def test_catalog_selection_identity_and_complete_original_binding(drain_case, fault):
    snapshot = drain_case[1]
    row = snapshot["runner_selections"][0]
    match fault:
        case "missing":
            del snapshot["runner_selections"]
        case "empty":
            snapshot["runner_selections"] = []
        case "duplicate":
            snapshot["runner_selections"].append(deepcopy(row))
        case "foreign":
            row["service_id"] = str(uuid4())
        case "future_generation":
            row["generation"] = drain_case[0]["generation"]
        case "boolean_generation":
            row["generation"] = True
        case "changed_operation":
            row["operation_id"] = str(uuid4())
        case "job_hash":
            row["job_sha256"] = "b" * 64
        case "approval_hash":
            row["approval_sha256"] = "b" * 64
        case "uid_missing":
            row["job_uid"] = None
        case "observation_missing":
            row["observed_at"] = None
        case "provision_missing":
            snapshot["execution"]["provisioning_operation_id"] = str(uuid4())
            snapshot["execution"]["plan"]["provisioning_operation_id"] = snapshot["execution"][
                "provisioning_operation_id"
            ]
    with pytest.raises(Rejected):
        check(drain_case)


@pytest.mark.parametrize("field", ["jobs_before", "jobs_after", "pods"])
@pytest.mark.parametrize("fault", ["continue", "remaining", "remaining_bool", "version", "wrong_kind"])
def test_incomplete_or_ambiguous_lists_are_never_empty_success(drain_case, field, fault):
    listing = drain_case[2][field]
    match fault:
        case "continue":
            listing["metadata"]["continue"] = "more"
        case "remaining":
            listing["metadata"]["remainingItemCount"] = 1
        case "remaining_bool":
            listing["metadata"]["remainingItemCount"] = False
        case "version":
            del listing["metadata"]["resourceVersion"]
        case "wrong_kind":
            listing["kind"] = "Status"
    with pytest.raises(Rejected):
        check(drain_case)


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "extra",
        "replaced",
        "changed_during_read",
        "changed_spec",
        "terminating",
        "active",
        "failed",
        "early_success",
        "uncounted",
        "missing_success",
        "duplicate_complete",
        "suspended",
    ],
)
def test_job_completion_requires_original_stable_inventory(drain_case, fault):
    physical = drain_case[2]
    job = physical["jobs_before"]["items"][0]
    match fault:
        case "missing":
            physical["jobs_before"]["items"] = []
        case "extra":
            extra = deepcopy(job)
            extra["metadata"].update(uid="extra", name="extra")
            physical["jobs_before"]["items"].append(extra)
        case "replaced":
            job["metadata"]["uid"] = "replacement"
        case "changed_during_read":
            job["metadata"]["resourceVersion"] = "99"
        case "changed_spec":
            job["spec"]["template"]["spec"]["containers"][0]["image"] = "other"
        case "terminating":
            job["status"]["terminating"] = 1
        case "active":
            job["status"]["active"] = 1
        case "failed":
            job["status"]["conditions"].append({"type": "Failed", "status": "True"})
        case "early_success":
            job["status"]["conditions"] = [{"type": "SuccessCriteriaMet", "status": "True"}]
        case "uncounted":
            job["status"]["uncountedTerminatedPods"] = {"succeeded": ["pending-accounting"]}
        case "missing_success":
            del job["status"]["succeeded"]
        case "duplicate_complete":
            job["status"]["conditions"] *= 2
        case "suspended":
            job["spec"]["suspend"] = True
    if fault != "changed_during_read":
        physical["jobs_after"] = deepcopy(physical["jobs_before"])
    with pytest.raises(Rejected):
        check(drain_case)


@pytest.mark.parametrize(
    "fault",
    [
        "missing",
        "extra_orphan",
        "duplicate_uid",
        "duplicate_name",
        "foreign_namespace",
        "terminating",
        "running",
        "pending",
        "unknown",
        "wrong_owner_uid",
        "wrong_owner_name",
        "not_controller",
        "wrong_owner_api",
        "running_container",
        "waiting_container",
        "missing_status",
        "extra_status",
        "duplicate_status",
        "no_containers",
        "future_finish",
        "naive_finish",
    ],
)
def test_all_namespace_pods_and_container_statuses_must_be_terminal(drain_case, fault):
    physical = drain_case[2]
    pods = physical["pods"]["items"]
    pod = pods[0]
    match fault:
        case "missing":
            pods.clear()
        case "extra_orphan":
            extra = deepcopy(pod)
            extra["metadata"].update(uid="extra", name="extra", ownerReferences=[])
            pods.append(extra)
        case "duplicate_uid":
            pods.append(deepcopy(pod))
        case "duplicate_name":
            extra = deepcopy(pod)
            extra["metadata"]["uid"] = "other"
            pods.append(extra)
        case "foreign_namespace":
            pod["metadata"]["namespace"] = "other"
        case "terminating":
            pod["metadata"]["deletionTimestamp"] = drain_case[3].isoformat()
        case "running" | "pending" | "unknown":
            pod["status"]["phase"] = fault.title()
        case "wrong_owner_uid":
            pod["metadata"]["ownerReferences"][0]["uid"] = "other"
        case "wrong_owner_name":
            pod["metadata"]["ownerReferences"][0]["name"] = "other"
        case "not_controller":
            pod["metadata"]["ownerReferences"][0]["controller"] = False
        case "wrong_owner_api":
            pod["metadata"]["ownerReferences"][0]["apiVersion"] = "v1"
        case "running_container" | "waiting_container":
            pod["status"]["containerStatuses"][0]["state"] = {fault.split("_")[0]: {}}
        case "missing_status":
            pod["status"]["containerStatuses"] = []
        case "extra_status":
            pod["status"]["containerStatuses"].append({"name": "other"})
        case "duplicate_status":
            pod["status"]["containerStatuses"] *= 2
        case "no_containers":
            pod["spec"]["containers"] = []
        case "future_finish":
            pod["status"]["containerStatuses"][0]["state"]["terminated"]["finishedAt"] = (
                drain_case[3] + timedelta(seconds=6)
            ).isoformat()
        case "naive_finish":
            pod["status"]["containerStatuses"][0]["state"]["terminated"]["finishedAt"] = "2026-10-17T00:00:00"
    with pytest.raises(Rejected):
        check(drain_case)


@pytest.mark.parametrize(
    "definition,status",
    [("initContainers", "initContainerStatuses"), ("ephemeralContainers", "ephemeralContainerStatuses")],
)
@pytest.mark.parametrize("running", [False, True])
def test_init_sidecars_and_debug_containers_are_included(drain_case, definition, status, running):
    pod = drain_case[2]["pods"]["items"][0]
    pod["spec"][definition] = [{"name": "extra", "image": "example"}]
    pod["status"][status] = [
        {
            "name": "extra",
            "state": {"running": {}}
            if running
            else {"terminated": {"exitCode": 0, "finishedAt": drain_case[3].isoformat()}},
        }
    ]
    if running:
        with pytest.raises(Rejected, match="container_not_terminated"):
            check(drain_case)
    else:
        assert check(drain_case)["terminated_pods"] == 1


@pytest.mark.parametrize(
    "fault", ["stale_start", "stale_finish", "future", "reversed", "service", "namespace", "stale_catalog"]
)
def test_freshness_scope_and_current_action_are_required(drain_case, fault):
    physical, now = drain_case[2:]
    match fault:
        case "stale_start":
            physical["started_at"] = (now - timedelta(seconds=31)).isoformat()
        case "stale_finish":
            physical["observed_at"] = (now - timedelta(seconds=31)).isoformat()
        case "future":
            physical["observed_at"] = (now + timedelta(seconds=6)).isoformat()
        case "reversed":
            physical["started_at"] = (now + timedelta(seconds=1)).isoformat()
        case "service":
            physical["service_id"] = str(uuid4())
        case "namespace":
            physical["namespace"] = "shared"
        case "stale_catalog":
            drain_case[1]["observed_at"] = (now - timedelta(seconds=31)).isoformat()
    with pytest.raises(Rejected):
        check(drain_case)


def test_reader_uses_only_three_unfiltered_gets_and_brackets_pods(drain_case):
    physical = drain_case[2]
    paths = []

    def handler(request):
        assert request.method == "GET" and not request.url.query
        paths.append(request.url.path)
        return httpx.Response(
            200, json=physical["pods" if request.url.path.endswith("/pods") else "jobs_before"]
        )

    with httpx.Client(base_url="https://example.invalid", transport=httpx.MockTransport(handler)) as client:
        observed = RunnerDrainReader(client).collect(drain_case[0]["service_id"])
    assert paths == [
        "/apis/batch/v1/namespaces/" + physical["namespace"] + "/jobs",
        "/api/v1/namespaces/" + physical["namespace"] + "/pods",
        "/apis/batch/v1/namespaces/" + physical["namespace"] + "/jobs",
    ]
    assert runner_work_preconditions(drain_case[0], drain_case[1], observed)["original_jobs"] == 1


@pytest.mark.parametrize("code", [302, 403, 404, 429, 500])
def test_reader_never_treats_failed_read_as_absence(drain_case, code):
    calls = []

    def handler(request):
        calls.append(request.method)
        return httpx.Response(code, json={"kind": "Status"})

    with httpx.Client(base_url="https://example.invalid", transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(Rejected, match="read_unavailable"):
            RunnerDrainReader(client).collect(drain_case[0]["service_id"])
    assert calls == ["GET"]


@pytest.mark.parametrize("read_index", [0, 1, 2])
def test_reader_refuses_a_truncated_page_at_every_read(drain_case, read_index):
    count = 0

    def handler(request):
        nonlocal count
        field = "pods" if request.url.path.endswith("/pods") else "jobs_before"
        body = deepcopy(drain_case[2][field])
        if count == read_index:
            body["metadata"]["continue"] = "not-a-complete-snapshot"
        count += 1
        return httpx.Response(200, json=body)

    with httpx.Client(base_url="https://example.invalid", transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(Rejected, match="incomplete_list"):
            RunnerDrainReader(client).collect(drain_case[0]["service_id"])
    assert count == read_index + 1


@pytest.mark.parametrize("read_index", [0, 1, 2])
def test_transport_interruption_returns_no_inventory_and_never_retries(drain_case, read_index):
    count = 0

    def handler(request):
        nonlocal count
        count += 1
        if count == read_index + 1:
            raise httpx.ReadTimeout("simulated interrupted read")
        return httpx.Response(
            200, json=drain_case[2]["pods" if request.url.path.endswith("/pods") else "jobs_before"]
        )

    with httpx.Client(base_url="https://example.invalid", transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(httpx.ReadTimeout):
            RunnerDrainReader(client).collect(drain_case[0]["service_id"])
    assert count == read_index + 1


@pytest.mark.parametrize("counter", ["succeeded", "active", "terminating"])
def test_boolean_counters_do_not_establish_job_completion(drain_case, counter):
    for field in ("jobs_before", "jobs_after"):
        drain_case[2][field]["items"][0]["status"][counter] = counter == "succeeded"
    with pytest.raises(Rejected):
        check(drain_case)


def test_terminal_failed_pod_is_stopped_but_does_not_claim_success(drain_case):
    pod = drain_case[2]["pods"]["items"][0]
    pod["status"]["phase"] = "Failed"
    pod["status"]["containerStatuses"][0]["state"]["terminated"]["exitCode"] = 47
    assert check(drain_case)["terminated_pods"] == 1


def test_client_default_selector_cannot_hide_unrelated_pods(drain_case):
    def handler(request):
        return httpx.Response(200, json=drain_case[2]["jobs_before"])

    with httpx.Client(
        base_url="https://example.invalid",
        params={"labelSelector": "only-a-subset"},
        transport=httpx.MockTransport(handler),
    ) as client:
        with pytest.raises(Rejected, match="filtered_or_redirected_read"):
            RunnerDrainReader(client).collect(drain_case[0]["service_id"])


def test_validated_typed_list_supplies_only_omitted_item_type_fields(drain_case):
    for key in ("jobs_before", "jobs_after", "pods"):
        for item in drain_case[2][key]["items"]:
            item.pop("kind")
            item.pop("apiVersion")
    before = deepcopy(drain_case[2])
    result = check(drain_case)
    assert result["original_jobs"] == result["terminated_pods"] == 1
    assert drain_case[2] == before


@pytest.mark.parametrize(
    "field,value", [("kind", "Secret"), ("kind", None), ("apiVersion", "apps/v1"), ("apiVersion", None)]
)
def test_typed_list_never_overrides_an_explicit_wrong_item_type(drain_case, field, value):
    drain_case[2]["pods"]["items"][0][field] = value
    with pytest.raises(Rejected):
        check(drain_case)
