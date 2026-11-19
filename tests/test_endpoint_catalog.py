# ruff: noqa: F811
import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg.errors import InsufficientPrivilege, RaiseException
from psycopg_pool import ConnectionPool
from test_application_delivery import api, apps, configured  # noqa: F401
from test_build_catalog import builds, database, operation, selected  # noqa: F401
from test_git_delivery import delivery, store  # noqa: F401

from platform_core.application_delivery import publish_application
from platform_core.endpoint_verification import EndpointCatalog, verify_release
from platform_core.workflow_catalog import WorkflowCatalog

pytestmark = pytest.mark.integration
ENDPOINT = "http://idp-check.us-east-1.elb.amazonaws.com/health/ready"


@pytest.fixture
def target(database, configured, apps, api, operation):
    write = publish_application(apps, configured["operation"], api)
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute(
            "SELECT catalog.select_endpoint_verification(%s,%s,'aws_http',%s)",
            (configured["operation"], write["id"], ENDPOINT),
        )
    with ConnectionPool(database.conninfo("cloud_worker")) as pool:
        WorkflowCatalog(pool).action(operation["ref"], "begin")
    return {
        "operation": configured["operation"],
        "write": write,
        "ref": operation["ref"],
        "application": api.value,
    }


@pytest.fixture
def verifier(database, target):
    with ConnectionPool(database.conninfo("endpoint_verifier"), min_size=1, max_size=2) as pool:
        yield EndpointCatalog(pool)


@pytest.fixture
def worker(database, target):
    with ConnectionPool(database.conninfo("cloud_worker")) as pool:
        yield WorkflowCatalog(pool)


def proof(snapshot):
    return {
        k: snapshot[k]
        for k in [
            "service_id",
            "generation",
            "source_commit",
            "image_digest",
            "git_commit",
            "application_write_id",
        ]
    } | {
        "application_uid": snapshot["anchor_uid"],
        "application_resource_version": "opaque-observed-version",
        "argo_revision": snapshot["git_commit"],
        "argo_health": "Healthy",
        "ready": {
            "service_id": snapshot["service_id"],
            "generation": snapshot["generation"],
            "status": "ready",
        },
        "version": {
            "service_id": snapshot["service_id"],
            "generation": snapshot["generation"],
            "version": "build-" + snapshot["source_commit"][:12],
        },
    }


def complete(worker, ref, target):
    return worker.action(
        ref,
        "complete",
        {
            "status": "verified",
            "environment": "aws",
            "service_id": target["service_id"],
            "generation": ref.operation.generation,
            "endpoint": target["endpoint"],
            "deployment_observation_id": target["deployment_observation_id"],
        },
    )


def test_proof_and_notification_commit_together_then_complete_exact_release(
    database, target, verifier, worker
):
    with pytest.raises(RaiseException, match="FRESH_ENDPOINT_PROOF_REQUIRED"):
        worker.action(target["ref"], "target")
    with pytest.raises(RaiseException, match="FRESH_ENDPOINT_PROOF_REQUIRED"):
        worker.action(target["ref"], "complete", {"status": "verified"})
    snapshot = verifier.snapshot(target["operation"])
    admitted = verifier.admit(target["operation"], proof(snapshot), datetime.now(UTC))
    pending = verifier.pending(target["ref"].namespace)
    assert len(pending) == 1 and pending[0]["observation_id"] == admitted["id"]
    observed = worker.action(target["ref"], "target")
    result = complete(worker, target["ref"], observed)
    assert result["state"] == "succeeded" and result["result"]["deployment_observation_id"] == admitted["id"]
    assert (
        result["result"]["image_digest"] == snapshot["image_digest"]
        and result["result"]["source_commit"] == snapshot["source_commit"]
    )
    assert worker.action(target["ref"], "target") == result
    verifier.acknowledge(admitted["id"])
    verifier.acknowledge(admitted["id"])
    assert verifier.pending(target["ref"].namespace) == []


def test_lost_database_reply_keeps_evidence_and_notification_on_new_connection(database, target, verifier):
    snapshot = verifier.snapshot(target["operation"])
    verifier.admit(target["operation"], proof(snapshot), datetime.now(UTC))
    with ConnectionPool(database.conninfo("endpoint_verifier")) as pool:
        recovered = EndpointCatalog(pool).pending(target["ref"].namespace)
        assert len(recovered) == 1 and recovered[0]["operation_id"] == target["operation"]
    with psycopg.connect(database.conninfo("owner")) as c:
        assert c.execute("SELECT count(*) FROM catalog.endpoint_observations").fetchone() == (1,)
        assert c.execute("SELECT count(*) FROM catalog.completion_notifications").fetchone() == (1,)
        assert c.execute("SELECT state FROM catalog.operations").fetchone() == ("running",)


def test_failed_notification_insert_rolls_back_observation(database, target, verifier):
    snapshot = verifier.snapshot(target["operation"])
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute(
            "ALTER TABLE catalog.completion_notifications ADD CONSTRAINT injected_notice_failure CHECK(false) NOT VALID"
        )
    with pytest.raises(psycopg.errors.CheckViolation):
        verifier.admit(target["operation"], proof(snapshot), datetime.now(UTC))
    with psycopg.connect(database.conninfo("owner")) as c:
        assert c.execute("SELECT count(*) FROM catalog.endpoint_observations").fetchone() == (0,)


@pytest.mark.parametrize(
    "field,value",
    [
        ("source_commit", "b" * 40),
        ("image_digest", "sha256:" + "c" * 64),
        ("application_write_id", str(uuid4())),
        ("application_uid", str(uuid4())),
        ("argo_revision", "d" * 40),
        ("argo_health", "Progressing"),
        ("generation", True),
        ("ready", {}),
        ("version", {}),
        ("extra", "unexpected"),
    ],
    ids=[
        "source",
        "image",
        "write",
        "application",
        "revision",
        "health",
        "generation",
        "ready",
        "version",
        "extra",
    ],
)
def test_wrong_or_ambiguous_release_proof_is_rejected(target, verifier, field, value):
    snapshot = verifier.snapshot(target["operation"])
    value = proof(snapshot) | {field: value}
    with pytest.raises(RaiseException, match="INVALID_ENDPOINT_PROOF"):
        verifier.admit(target["operation"], value, datetime.now(UTC))
    assert verifier.pending(target["ref"].namespace) == []


@pytest.mark.parametrize("seconds", [-20, 5])
def test_stale_or_future_readback_time_is_rejected(target, verifier, seconds):
    snapshot = verifier.snapshot(target["operation"])
    with pytest.raises(RaiseException, match="STALE_ENDPOINT_OBSERVATION"):
        verifier.admit(target["operation"], proof(snapshot), datetime.now(UTC) + timedelta(seconds=seconds))


@pytest.mark.parametrize("change", ["generation=2", "desired_state='absent'", "terminal"])
def test_newer_intent_or_terminal_request_cannot_admit_old_network_read(database, target, verifier, change):
    snapshot = verifier.snapshot(target["operation"])
    with psycopg.connect(database.conninfo("owner")) as c:
        if change == "terminal":
            c.execute("UPDATE catalog.operations SET state='failed',finished_at=clock_timestamp()")
        else:
            c.execute("UPDATE catalog.services SET " + change)
    with pytest.raises(RaiseException, match="STALE_ENDPOINT_OPERATION"):
        verifier.admit(target["operation"], proof(snapshot), datetime.now(UTC))


@pytest.mark.parametrize("change", ["generation=2", "desired_state='absent'"])
def test_completion_rechecks_intent_after_a_valid_proof(database, target, verifier, worker, change):
    snapshot = verifier.snapshot(target["operation"])
    verifier.admit(target["operation"], proof(snapshot), datetime.now(UTC))
    observed = worker.action(target["ref"], "target")
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("UPDATE catalog.services SET " + change)
    with pytest.raises(RaiseException, match="STALE_ENDPOINT_OPERATION"):
        complete(worker, target["ref"], observed)


def test_expired_proof_cannot_wake_or_complete_a_running_request(database, target, verifier, worker):
    snapshot = verifier.snapshot(target["operation"])
    with psycopg.connect(database.conninfo("owner")) as c:
        row = c.execute(
            "INSERT INTO catalog.endpoint_observations(operation_id,proof,observed_at,valid_until) VALUES(%s,%s::jsonb,clock_timestamp()-interval '60 seconds',clock_timestamp()-interval '30 seconds') RETURNING id",
            (target["operation"], json.dumps(proof(snapshot))),
        ).fetchone()
        c.execute("INSERT INTO catalog.completion_notifications(observation_id) VALUES(%s)", row)
    assert verifier.pending(target["ref"].namespace) == []
    with pytest.raises(RaiseException, match="FRESH_ENDPOINT_PROOF_REQUIRED"):
        worker.action(target["ref"], "target")


@pytest.mark.parametrize(
    "role",
    ["api", "dispatcher", "worker", "cloud_worker", "build_verifier", "git_publisher", "app_publisher"],
)
def test_other_roles_cannot_admit_endpoint_evidence(database, target, role):
    with psycopg.connect(database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
        c.execute(
            "SELECT catalog.admit_endpoint_observation(%s,'{}',clock_timestamp())", (target["operation"],)
        )


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE catalog.operations SET state='succeeded'",
        "UPDATE catalog.services SET generation=2",
        "DELETE FROM catalog.endpoint_observations",
        "UPDATE catalog.deployment_targets SET endpoint='untrusted'",
        "SELECT catalog.select_endpoint_verification(NULL,NULL,'aws_http','untrusted')",
        "SELECT catalog.worker_action(NULL,1,'w','r','n','complete','{}')",
    ],
)
def test_verifier_cannot_select_change_intent_or_complete_operations(database, target, statement):
    with psycopg.connect(database.conninfo("endpoint_verifier")) as c, pytest.raises(InsufficientPrivilege):
        c.execute(statement)


def test_selected_target_and_recorded_evidence_cannot_be_rewritten(database, target, verifier):
    snapshot = verifier.snapshot(target["operation"])
    verifier.admit(target["operation"], proof(snapshot), datetime.now(UTC))
    for statement in [
        "UPDATE catalog.endpoint_observations SET proof='{}'",
        "DELETE FROM catalog.endpoint_selections",
        "UPDATE catalog.deployment_targets SET endpoint='untrusted'",
    ]:
        with (
            psycopg.connect(database.conninfo("owner")) as c,
            pytest.raises(RaiseException, match="IMMUTABLE_ENDPOINT"),
        ):
            c.execute(statement)


def test_network_observations_are_rechecked_at_database_commit(database, target, verifier):
    snapshot = verifier.snapshot(target["operation"])
    app = deepcopy(target["application"])
    app["status"] = {
        "sync": {"status": "Synced", "revision": snapshot["git_commit"]},
        "health": {"status": "Healthy"},
    }

    class Observer:
        name = app["metadata"]["name"]
        calls = 0

        def read(self):
            self.calls += 1
            if self.calls == 2:
                with psycopg.connect(database.conninfo("owner")) as c:
                    c.execute("UPDATE catalog.services SET generation=2")
            return app

    def respond(request):
        return httpx.Response(
            200, json=proof(snapshot)["ready" if request.url.path == "/health/ready" else "version"]
        )

    with (
        httpx.Client(transport=httpx.MockTransport(respond)) as client,
        pytest.raises(RaiseException, match="STALE_ENDPOINT_OPERATION"),
    ):
        verify_release(
            verifier,
            target["operation"],
            Observer(),
            client,
            lambda *a, **k: [(None, None, None, None, ("93.184.216.34", 80))],
        )
