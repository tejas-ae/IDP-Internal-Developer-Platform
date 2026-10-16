import asyncio
from copy import deepcopy
from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from temporalio.client import WorkflowExecutionStatus

from platform_core.endpoint_verification import (
    EndpointRejected,
    check_application,
    notify_completions,
    probe_release,
    target_address,
)
from platform_core.workflow_models import ActivityRef, OperationRef
from platform_worker.activities import Activities
from platform_worker.cloud import CloudActivities


def snapshot():
    sid = str(uuid4())
    op = str(uuid4())
    write = str(uuid4())
    return {
        "service_id": sid,
        "operation_id": op,
        "generation": 1,
        "source_commit": "a" * 40,
        "image_digest": "sha256:" + "b" * 64,
        "git_commit": "c" * 40,
        "application_write_id": write,
        "anchor_uid": str(uuid4()),
        "profile": "aws_http",
        "endpoint": "http://idp-check.us-east-1.elb.amazonaws.com/health/ready",
        "manifest": {
            "metadata": {
                "name": "svc-" + sid.replace("-", ""),
                "annotations": {"idp.local/operation-id": op},
            },
            "spec": {"source": {"targetRevision": "c" * 40}},
        },
    }


def dns(*a, **k):
    return [(None, None, None, None, ("93.184.216.34", 80))]


@pytest.mark.parametrize(
    "endpoint,profile",
    [
        ("http://169.254.169.254/health/ready", "aws_http"),
        ("https://idp-check.us-east-1.elb.amazonaws.com/health/ready", "aws_http"),
        ("http://user:secret@idp-check.us-east-1.elb.amazonaws.com/health/ready", "aws_http"),
        ("http://idp-check.us-east-1.elb.amazonaws.com/health/ready?secret=x", "aws_http"),
        ("http://idp-check.us-east-1.elb.amazonaws.com:8080/health/ready", "aws_http"),
        ("http://localhost:8080/health/ready", "local_fixture"),
        ("http://127.0.0.1:65536/health/ready", "local_fixture"),
    ],
)
def test_unselected_or_unsafe_endpoint_is_rejected(endpoint, profile):
    with pytest.raises(EndpointRejected):
        target_address(endpoint, profile, dns)


@pytest.mark.parametrize("address", ["10.42.0.1", "169.254.169.254", "127.0.0.1", "::1", "64:ff9b::a2a:1"])
def test_any_nonpublic_or_non_ipv4_answer_rejects_resolution(address):
    def mixed(*a, **k):
        return dns() + [(None, None, None, None, (address, 80))]

    with pytest.raises(EndpointRejected):
        target_address(snapshot()["endpoint"], "aws_http", mixed)


def test_requests_use_one_validated_literal_and_preserve_host_without_credentials():
    selected = snapshot()
    requests = []

    def handle(request):
        requests.append(request)
        body = {"service_id": selected["service_id"], "generation": 1}
        body |= (
            {"status": "ready"} if request.url.path == "/health/ready" else {"version": "build-" + "a" * 12}
        )
        return httpx.Response(200, json=body)

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        probe_release(selected, client, dns)
    assert len(requests) == 2 and {x.url.host for x in requests} == {"93.184.216.34"}
    assert all(
        x.headers["host"] == "idp-check.us-east-1.elb.amazonaws.com" and "authorization" not in x.headers
        for x in requests
    )


@pytest.mark.parametrize(
    "fault",
    [
        "wrong_source",
        "wrong_generation",
        "boolean_generation",
        "redirect",
        "oversize",
        "duplicate_key",
        "not_json",
    ],
)
def test_bad_endpoint_content_cannot_become_release_evidence(fault):
    selected = snapshot()

    def handle(request):
        if fault == "redirect":
            return httpx.Response(302, headers={"Location": "http://169.254.169.254/"})
        if fault == "oversize":
            return httpx.Response(200, content=b"x" * 32769)
        if fault == "duplicate_key":
            return httpx.Response(200, content=b'{"generation":1,"generation":true}')
        if fault == "not_json":
            return httpx.Response(200, content=b"not json")
        body = {
            "service_id": selected["service_id"],
            "generation": True if fault == "boolean_generation" else 2 if fault == "wrong_generation" else 1,
        }
        body |= (
            {"status": "ready"}
            if request.url.path == "/health/ready"
            else {"version": "other" if fault == "wrong_source" else "build-" + "a" * 12}
        )
        return httpx.Response(200, json=body)

    with httpx.Client(transport=httpx.MockTransport(handle)) as client, pytest.raises(EndpointRejected):
        probe_release(selected, client, dns)


@pytest.mark.parametrize("fault", ["uid", "write", "spec", "revision", "health", "paused", "condition"])
def test_selected_application_must_be_current_healthy_and_exact(fault):
    selected = snapshot()
    m = selected["manifest"]
    value = {
        "apiVersion": "argoproj.io/v1alpha1",
        "kind": "Application",
        "metadata": {
            "name": m["metadata"]["name"],
            "namespace": "argocd",
            "uid": selected["anchor_uid"],
            "resourceVersion": "opaque",
            "labels": {"idp.local/owner": "aws-delivery"},
            "annotations": m["metadata"]["annotations"]
            | {"idp.local/application-write-id": selected["application_write_id"]},
        },
        "spec": deepcopy(m["spec"]),
        "status": {
            "sync": {"status": "Synced", "revision": selected["git_commit"]},
            "health": {"status": "Healthy"},
        },
    }
    assert check_application(selected, value) == "opaque"
    if fault == "uid":
        value["metadata"]["uid"] = str(uuid4())
    elif fault == "write":
        value["metadata"]["annotations"]["idp.local/application-write-id"] = str(uuid4())
    elif fault == "spec":
        value["spec"]["source"]["targetRevision"] = "d" * 40
    elif fault == "revision":
        value["status"]["sync"]["revision"] = "d" * 40
    elif fault == "health":
        value["status"]["health"]["status"] = "Progressing"
    elif fault == "paused":
        value["metadata"]["annotations"]["argocd.argoproj.io/skip-reconcile"] = "true"
    else:
        value["status"]["conditions"] = [{"type": "ComparisonError"}]
    with pytest.raises(EndpointRejected):
        check_application(selected, value)


class NoticeCatalog:
    def __init__(self):
        self.row = {
            "observation_id": str(uuid4()),
            "operation_id": str(uuid4()),
            "generation": 1,
            "workflow_id": "selected-workflow",
            "run_id": str(uuid4()),
            "namespace": "fixture",
            "workflow_type": "ServiceRequestWorkflowV1",
            "operation_state": "running",
        }
        self.acked = []

    def pending(self, namespace):
        return [] if self.acked else [self.row]

    def acknowledge(self, observation):
        self.acked.append(observation)


class TemporalClient:
    def __init__(self, catalog):
        self.row = catalog.row
        self.signals = []
        self.status = WorkflowExecutionStatus.RUNNING
        self.bad = False

    def get_workflow_handle(self, name, run_id):
        assert (name, run_id) == (self.row["workflow_id"], self.row["run_id"])
        return self

    async def describe(self, rpc_timeout):
        assert rpc_timeout == timedelta(seconds=3)
        return SimpleNamespace(
            workflow_type=self.row["workflow_type"],
            run_id=self.row["run_id"],
            memo=self.memo,
            status=self.status,
        )

    async def memo(self):
        return {
            "operation_id": "other" if self.bad else self.row["operation_id"],
            "generation": 1,
            "catalog": "fixture-db",
            "protocol": "service-request-v1",
        }

    async def signal(self, name, rpc_timeout):
        self.signals.append(name)


def test_signal_reply_uncertainty_keeps_notice_and_duplicate_delivery_is_safe():
    catalog = NoticeCatalog()
    client = TemporalClient(catalog)

    async def lost_reply(row):
        raise RuntimeError("injected signal reply loss")

    with pytest.raises(RuntimeError):
        asyncio.run(notify_completions(catalog, client, "fixture-db", "fixture", lost_reply))
    assert catalog.acked == [] and client.signals == ["deployment_ready"]
    assert asyncio.run(notify_completions(catalog, client, "fixture-db", "fixture")) == 1
    assert client.signals == ["deployment_ready", "deployment_ready"] and len(catalog.acked) == 1


def test_closed_original_workflow_with_recorded_result_recovers_lost_ack():
    catalog = NoticeCatalog()
    catalog.row["operation_state"] = "succeeded"
    client = TemporalClient(catalog)
    client.status = WorkflowExecutionStatus.COMPLETED
    assert asyncio.run(notify_completions(catalog, client, "fixture-db", "fixture")) == 1
    assert client.signals == []


def test_wrong_workflow_memo_cannot_receive_notification_or_ack():
    catalog = NoticeCatalog()
    client = TemporalClient(catalog)
    client.bad = True
    with pytest.raises(EndpointRejected):
        asyncio.run(notify_completions(catalog, client, "fixture-db", "fixture"))
    assert client.signals == [] and catalog.acked == []


@pytest.mark.parametrize("environment", ["local", "aws"])
def test_workers_consume_the_catalog_proof_without_repeating_unpinned_http(environment):
    ref = ActivityRef(OperationRef(str(uuid4()), 1, "selected-workflow"), str(uuid4()), "fixture")
    target = {
        "state": "running",
        "service_id": str(uuid4()),
        "endpoint": "http://unused.invalid/health/ready",
        "deployment_observation_id": str(uuid4()),
    }
    activities = Activities(None) if environment == "local" else CloudActivities(None, None)
    calls = []

    def action(reference, name, result=None):
        calls.append((name, result))
        return target if name == "target" else {"state": "succeeded", "result": result}

    activities.action = action
    answer = activities.verify(ref) if environment == "local" else activities.verify_cloud(ref)
    assert [x[0] for x in calls] == ["target", "complete"]
    assert answer["result"]["environment"] == environment
    assert answer["result"]["deployment_observation_id"] == target["deployment_observation_id"]
