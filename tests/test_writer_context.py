# ruff: noqa: F811
"""Concrete GET readers and real coordinator/collectors; no live hosting or API calls."""

import json
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
import test_writer_probe_credentials as credential_tests
from test_delete_guard import case  # noqa: F401
from test_publication_action import setup as publication_case  # noqa: F401
from test_publication_fence import setup as policy_case  # noqa: F401
from test_writer_acquisition import setup as acquisition_case  # noqa: F401
from test_writer_barriers import setup as barriers_case  # noqa: F401
from test_writer_probe_credentials import setup as issuer_case  # noqa: F401

from platform_core import writer_acquisition
from platform_core.deletion_inventory import object_pin
from platform_core.runner_contract import Rejected
from platform_core.writer_acquisition import WriterAcquisitions
from platform_core.writer_context import (
    JOB,
    OWNER_ID,
    REPOSITORY,
    REPOSITORY_ID,
    STEP,
    WORKFLOW,
    GithubHoldingReader,
    PodHoldingReader,
    WriterHoldingContexts,
)


@pytest.fixture
def setup(acquisition_case):
    a = acquisition_case
    stamp = a["issuer"].now.isoformat()
    context = a["contexts"]["publisher"]
    repo = {"id": REPOSITORY_ID, "full_name": REPOSITORY, "owner": {"id": OWNER_ID}}
    run = {
        "id": int(context["run_id"]),
        "run_attempt": int(context["attempt"]),
        "workflow_id": 120,
        "path": WORKFLOW,
        "head_sha": context["source"],
        "head_branch": "main",
        "event": "workflow_dispatch",
        "status": "in_progress",
        "conclusion": None,
        "repository": repo,
        "head_repository": deepcopy(repo),
        "created_at": stamp,
        "updated_at": stamp,
    }
    job = {
        "id": 345,
        "run_id": int(context["run_id"]),
        "head_sha": context["source"],
        "head_branch": "main",
        "name": JOB,
        "status": "in_progress",
        "conclusion": None,
        "started_at": stamp,
        "completed_at": None,
        "labels": ["ubuntu-24.04"],
        "steps": [
            {"number": 1, "name": "Set up job", "status": "completed", "conclusion": "success"},
            {
                "number": 2,
                "name": STEP,
                "status": "in_progress",
                "conclusion": None,
                "started_at": stamp,
                "completed_at": None,
            },
            {"number": 3, "name": "Post checkout", "status": "queued", "conclusion": None},
        ],
    }

    class Github:
        repository = REPOSITORY

        def __init__(self):
            self.run = deepcopy(run)
            self.attempt = deepcopy(run)
            self.workflow = {"id": 120, "path": WORKFLOW, "state": "active"}
            self.job = deepcopy(job)
            self.total = 1
            self.calls = []
            self.hook = lambda path: None

        def read(self, path):
            self.calls.append(path)
            self.hook(path)
            if path == "actions/workflows/writer-probes.yml":
                return deepcopy(self.workflow)
            if path == f"actions/runs/{context['run_id']}":
                return deepcopy(self.run)
            if path == f"actions/runs/{context['run_id']}/attempts/{context['attempt']}":
                return deepcopy(self.attempt)
            assert (
                path
                == f"actions/runs/{context['run_id']}/attempts/{context['attempt']}/jobs?per_page=100&page=1"
            )
            return {"total_count": self.total, "jobs": [deepcopy(self.job)]}

    gh = Github()
    c = a["contexts"]["runner"]
    ns = c["namespace"]
    image = "fixture/holder@sha256:" + "d" * 64
    namespace = {
        "apiVersion": "v1",
        "kind": "Namespace",
        "metadata": {"name": ns, "uid": str(uuid4()), "resourceVersion": "1"},
        "status": {"phase": "Active"},
    }
    sa = {
        "apiVersion": "v1",
        "kind": "ServiceAccount",
        "metadata": {
            "name": "terraform",
            "namespace": ns,
            "uid": c["service_account_uid"],
            "resourceVersion": "1",
        },
        "automountServiceAccountToken": False,
    }
    pod = {
        "apiVersion": "v1",
        "kind": "Pod",
        "metadata": {
            "name": c["pod_name"],
            "namespace": ns,
            "uid": c["pod_uid"],
            "resourceVersion": "1",
            "creationTimestamp": stamp,
            "labels": {"writer-action": a["s"]["binding"]["action_id"]},
        },
        "spec": {
            "serviceAccountName": "terraform",
            "automountServiceAccountToken": False,
            "restartPolicy": "Never",
            "nodeName": "selected-node",
            "securityContext": {
                "runAsNonRoot": True,
                "runAsUser": 10000,
                "seccompProfile": {"type": "RuntimeDefault"},
            },
            "containers": [
                {
                    "name": "holder",
                    "image": image,
                    "command": ["python", "hold_session.py"],
                    "securityContext": {
                        "allowPrivilegeEscalation": False,
                        "readOnlyRootFilesystem": True,
                        "capabilities": {"drop": ["ALL"]},
                    },
                }
            ],
        },
        "status": {
            "phase": "Running",
            "conditions": [
                {"type": k, "status": "True"} for k in ["Initialized", "ContainersReady", "Ready"]
            ],
            "containerStatuses": [
                {
                    "name": "holder",
                    "ready": True,
                    "started": True,
                    "restartCount": 0,
                    "state": {"running": {"startedAt": stamp}},
                    "containerID": "containerd://" + "a" * 64,
                    "imageID": image,
                }
            ],
        },
    }
    state = {
        "acquisition": a,
        "gh": gh,
        "objects": {"namespace": namespace, "service_account": sa, "pod": pod},
        "kube_calls": [],
        "kube_hook": lambda key: None,
        "status": 200,
    }
    paths = {
        "namespace": "/api/v1/namespaces/" + ns,
        "service_account": f"/api/v1/namespaces/{ns}/serviceaccounts/terraform",
        "pod": f"/api/v1/namespaces/{ns}/pods/{c['pod_name']}",
    }

    def handle(request):
        assert request.method == "GET" and not request.url.query
        key = next(k for k, v in paths.items() if v == request.url.path)
        state["kube_calls"].append(key)
        state["kube_hook"](key)
        return httpx.Response(state["status"], json=deepcopy(state["objects"][key]))

    client = credential_tests.ORIGINAL_CLIENT(
        base_url="https://eks.invalid", transport=httpx.MockTransport(handle)
    )

    def selection():
        result = {"context": deepcopy(c)}
        for key, kind, name, space in [
            ("namespace", "Namespace", ns, None),
            ("service_account", "ServiceAccount", "terraform", ns),
            ("pod", "Pod", c["pod_name"], ns),
        ]:
            result[key] = object_pin(state["objects"][key], kind, name, space)
        return result

    def readers():
        args = (a["s"]["binding"],)
        guard = a["s"]["publisher"].guard
        p = GithubHoldingReader(
            *args, {"context": context, "workflow_id": 120, "job_id": 345}, gh, guard, clock=a["issuer"].clock
        )
        r = PodHoldingReader(*args, selection(), client, guard, clock=a["issuer"].clock)
        return p, r

    state.update(client=client, selection=selection, readers=readers)
    state["publisher"], state["runner"] = readers()
    try:
        yield state
    finally:
        client.close()


def test_concrete_readers_bracket_original_objects_and_return_only_bounded_context(setup):
    p = setup["publisher"].collect()
    r = setup["runner"].collect()
    assert (
        p["context"] == setup["acquisition"]["contexts"]["publisher"]
        and r["context"] == setup["acquisition"]["contexts"]["runner"]
    )
    assert len(setup["gh"].calls) == 8 and setup["kube_calls"] == [
        "namespace",
        "service_account",
        "pod",
        "pod",
        "service_account",
        "namespace",
    ]
    for reader in [setup["publisher"], setup["runner"]]:
        assert reader.last_observation["permission_denial_verified"] is False
        assert reader.last_observation["bridge_message_authenticated"] is False
        assert set(reader.collect()) == {"started_at", "observed_at", "context"}


def test_real_coordinator_and_issuer_collectors_use_the_concrete_context_readers(setup, tmp_path):
    a = setup["acquisition"]
    contexts = WriterHoldingContexts(setup["publisher"], setup["runner"])
    directory = tmp_path / "retained"
    directory.mkdir(mode=0o700)
    d = WriterAcquisitions(
        directory,
        a["s"]["binding"],
        a["s"]["publisher"],
        a["s"]["runner"],
        contexts.contexts,
        contexts,
        create=True,
        clock=a["issuer"].clock,
    )
    for kind in ["publisher", "runner"]:
        session, receipt = d.collect(kind, "old", a["acquire"](kind))
        assert d.held[kind] is session and receipt["permission_denial_verified"] is False
    assert len(a["issuer"].requests) == 3
    assert not a["s"]["p_api"].writes and not a["s"]["r_api"].writes


@pytest.mark.parametrize(
    "field",
    ["id", "run_attempt", "workflow_id", "path", "head_sha", "head_branch", "event", "status", "conclusion"],
)
def test_wrong_running_execution_refuses(setup, field):
    setup["gh"].run[field] = "different"
    with pytest.raises(Rejected):
        setup["publisher"].collect()
    assert setup["publisher"].last_observation is None


@pytest.mark.parametrize("key", ["repository", "head_repository"])
@pytest.mark.parametrize("field", ["id", "full_name", "owner"])
def test_repository_or_owner_replacement_refuses(setup, key, field):
    setup["gh"].run[key][field] = {"id": 123} if field == "owner" else "foreign"
    with pytest.raises(Rejected, match="repository_changed"):
        setup["publisher"].collect()


@pytest.mark.parametrize("field", ["id", "run_id", "head_sha", "name", "status", "labels"])
def test_wrong_holding_job_refuses(setup, field):
    setup["gh"].job[field] = "different"
    with pytest.raises(Rejected, match="job_changed"):
        setup["publisher"].collect()


@pytest.mark.parametrize(
    "fault", ["incomplete", "duplicate_hold", "setup_failed", "hold_completed", "later_running"]
)
def test_incomplete_job_or_inactive_holding_step_refuses(setup, fault):
    g = setup["gh"]
    if fault == "incomplete":
        g.total = 2
    elif fault == "duplicate_hold":
        g.job["steps"][2]["name"] = STEP
    elif fault == "setup_failed":
        g.job["steps"][0]["conclusion"] = "failure"
    elif fault == "hold_completed":
        g.job["steps"][1]["status"] = "completed"
    else:
        g.job["steps"][2]["status"] = "in_progress"
    with pytest.raises(Rejected):
        setup["publisher"].collect()


@pytest.mark.parametrize("status", ["queued", "pending"])
def test_unstarted_cleanup_steps_accept_the_two_provider_waiting_states(setup, status):
    setup["gh"].job["steps"][-1].update(status=status, started_at=None, completed_at=None)
    assert setup["publisher"].collect()["context"] == setup["acquisition"]["contexts"]["publisher"]


def test_diagnostic_cleanup_snapshot_with_number_gaps_is_accepted(setup):
    # Diagnostic run 41215579681 observed holding step 5 and pending cleanup 9/10.
    steps = setup["gh"].job["steps"]
    steps[1]["number"] = 5
    later = deepcopy(steps[-1])
    later.update(number=9, status="pending", started_at=None, completed_at=None)
    second = deepcopy(later)
    second.update(number=10, name="Post setup")
    setup["gh"].job["steps"] = [steps[0], steps[1], later, second]
    assert setup["publisher"].collect()["context"] == setup["acquisition"]["contexts"]["publisher"]


@pytest.mark.parametrize("status", ["queued", "pending"])
@pytest.mark.parametrize("timestamp", ["started_at", "completed_at"])
def test_cleanup_waiting_label_cannot_hide_process_progress(setup, status, timestamp):
    later = setup["gh"].job["steps"][-1]
    later.update(status=status, started_at=None, completed_at=None)
    later[timestamp] = setup["acquisition"]["issuer"].now.isoformat()
    with pytest.raises(Rejected, match="later_step_started"):
        setup["publisher"].collect()
    assert setup["publisher"].last_observation is None


@pytest.mark.parametrize("conclusion", ["success", "skipped"])
def test_pending_cleanup_cannot_already_have_an_outcome(setup, conclusion):
    setup["gh"].job["steps"][-1].update(status="pending", conclusion=conclusion)
    with pytest.raises(Rejected, match="later_step_started"):
        setup["publisher"].collect()


def test_endpoint_local_update_time_difference_does_not_mix_execution_identity(setup):
    g = setup["gh"]
    g.attempt["updated_at"] = (setup["acquisition"]["issuer"].now + timedelta(seconds=1)).isoformat()
    assert setup["publisher"].collect()["context"] == setup["acquisition"]["contexts"]["publisher"]
    assert g.run["updated_at"] != g.attempt["updated_at"]


@pytest.mark.parametrize("point", ["job", "attempt", "latest", "workflow"])
def test_drift_within_each_original_endpoint_refuses(setup, point):
    g = setup["gh"]
    counts = {}

    def change(path):
        counts[path] = counts.get(path, 0) + 1
        if counts[path] != 2:
            return
        if point == "job" and "/jobs?" in path:
            g.job["started_at"] = (setup["acquisition"]["issuer"].now - timedelta(seconds=1)).isoformat()
        elif point == "attempt" and "/attempts/" in path and "/jobs?" not in path:
            g.attempt["updated_at"] = (setup["acquisition"]["issuer"].now + timedelta(seconds=1)).isoformat()
        elif point == "latest" and path.endswith("/123"):
            g.run["updated_at"] = (setup["acquisition"]["issuer"].now + timedelta(seconds=1)).isoformat()
        elif point == "workflow" and "/workflows/" in path:
            g.workflow["state"] = "disabled_manually"

    g.hook = change
    with pytest.raises(Rejected):
        setup["publisher"].collect()


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_action_change_during_remote_reads_cannot_return_a_context(setup, kind):
    def change(*args):
        setup["acquisition"]["s"]["catalog"]["service"]["desired_state"] = "present"

    if kind == "publisher":
        setup["gh"].hook = change
    else:
        setup["kube_hook"] = change
    with pytest.raises(Rejected):
        setup[kind].collect()
    assert setup[kind].last_observation is None


@pytest.mark.parametrize("key", ["namespace", "service_account", "pod"])
def test_same_named_replacement_or_pending_deletion_refuses(setup, key):
    setup["objects"][key]["metadata"]["uid"] = str(uuid4())
    with pytest.raises(Rejected):
        setup["runner"].collect()


@pytest.mark.parametrize("key", ["namespace", "service_account", "pod"])
def test_deletion_timestamp_refuses(setup, key):
    setup["objects"][key]["metadata"]["deletionTimestamp"] = setup["acquisition"]["issuer"].now.isoformat()
    with pytest.raises(Rejected):
        setup["runner"].collect()


@pytest.mark.parametrize(
    "fault", ["pending", "not_ready", "restart", "digest", "container_id", "terminated", "missing_status"]
)
def test_inactive_or_changed_holder_process_refuses(setup, fault):
    pod = setup["objects"]["pod"]
    status = pod["status"]["containerStatuses"][0]
    if fault == "pending":
        pod["status"]["phase"] = "Pending"
    elif fault == "not_ready":
        status["ready"] = False
    elif fault == "restart":
        status["restartCount"] = 1
    elif fault == "digest":
        status["imageID"] = "sha256:" + "e" * 64
    elif fault == "container_id":
        status["containerID"] = "unexpected"
    elif fault == "terminated":
        status["state"] = {"terminated": {"exitCode": 0}}
    else:
        pod["status"]["containerStatuses"] = []
    with pytest.raises(Rejected):
        setup["runner"].collect()


def test_process_replacement_between_reads_cannot_pass_as_the_same_holder(setup):
    count = 0

    def change(key):
        nonlocal count
        if key == "pod":
            count += 1
            if count == 2:
                setup["objects"]["pod"]["status"]["containerStatuses"][0]["containerID"] = (
                    "containerd://" + "b" * 64
                )

    setup["kube_hook"] = change
    with pytest.raises(Rejected, match="process_changed_during_read"):
        setup["runner"].collect()


def test_server_resource_version_change_does_not_change_selected_definition(setup):
    def change(key):
        meta = setup["objects"][key]["metadata"]
        meta["resourceVersion"] = str(int(meta["resourceVersion"]) + 1)

    setup["kube_hook"] = change
    assert setup["runner"].collect()["context"] == setup["acquisition"]["contexts"]["runner"]


@pytest.mark.parametrize(
    "field,value", [("runAsUser", 0), ("runAsNonRoot", False), ("seccompProfile", {"type": "Unconfined"})]
)
def test_container_security_override_is_checked_even_in_a_selected_definition(setup, field, value):
    setup["objects"]["pod"]["spec"]["containers"][0]["securityContext"][field] = value
    _, reader = setup["readers"]()
    with pytest.raises(Rejected, match="pod_security"):
        reader.collect()


@pytest.mark.parametrize("status", [302, 403, 404, 500])
def test_unavailable_or_redirected_kubernetes_response_refuses_without_following(setup, status):
    setup["status"] = status
    with pytest.raises(Rejected, match="kubernetes_read"):
        setup["runner"].collect()
    assert setup["kube_calls"] == ["namespace"]


def test_kubernetes_response_from_another_origin_refuses(setup):
    a = setup["acquisition"]
    client = SimpleNamespace(
        base_url="https://eks.invalid",
        get=lambda path, **kwargs: httpx.Response(
            200,
            json=setup["objects"]["namespace"],
            request=httpx.Request("GET", "https://foreign.invalid" + path),
        ),
    )
    reader = PodHoldingReader(
        a["s"]["binding"], setup["selection"](), client, a["s"]["publisher"].guard, clock=a["issuer"].clock
    )
    with pytest.raises(Rejected, match="kubernetes_read"):
        reader.collect()


@pytest.mark.parametrize("kind", ["publisher", "runner"])
@pytest.mark.parametrize("offset", [-1, 31])
def test_clock_reversal_or_slow_total_observation_refuses(setup, kind, offset):
    a = setup["acquisition"]
    done = False

    def change(*args):
        nonlocal done
        if not done:
            a["issuer"].now += timedelta(seconds=offset)
            done = True

    if kind == "publisher":
        setup["gh"].hook = change
    else:
        setup["kube_hook"] = change
    with pytest.raises(Rejected):
        setup[kind].collect()


def test_changed_context_after_durable_dispatch_stops_before_issuer_io(setup, tmp_path, monkeypatch):
    a = setup["acquisition"]
    contexts = WriterHoldingContexts(setup["publisher"], setup["runner"])
    directory = tmp_path / "retained"
    directory.mkdir(mode=0o700)
    d = WriterAcquisitions(
        directory,
        a["s"]["binding"],
        a["s"]["publisher"],
        a["s"]["runner"],
        contexts.contexts,
        contexts,
        create=True,
        clock=a["issuer"].clock,
    )
    original = writer_acquisition.durable_save

    def save(path, record):
        original(path, record)
        setup["gh"].job["status"] = "completed"

    monkeypatch.setattr(writer_acquisition, "durable_save", save)
    with pytest.raises(Rejected):
        d.collect("publisher", "old", a["acquire"]("publisher"))
    assert (
        not a["issuer"].requests
        and json.loads(d.path.read_text())["slots"]["publisher:old"]["state"] == "dispatched"
    )


def test_readers_cannot_be_mixed_across_catalog_guards(setup):
    setup["runner"].guard = lambda _: deepcopy(setup["acquisition"]["s"]["catalog"])
    with pytest.raises(Rejected, match="share_original_action"):
        WriterHoldingContexts(setup["publisher"], setup["runner"])


def test_publisher_bootstrap_observation_does_not_renew_a_budget(setup):
    p = setup["publisher"]
    p.collect()
    budget = p.bootstrap_budget()
    original_deadline = budget.deadline
    p.collect()
    assert p.bootstrap_budget() is budget and budget.deadline == original_deadline
    p._bootstrap_deadline = None
    with pytest.raises(Rejected, match="bootstrap_budget_changed"):
        p.bootstrap_budget()
