# ruff: noqa: F811
# Imported pytest fixtures keep their shared database lifecycle.
import json

import psycopg
import pytest
from psycopg.errors import InsufficientPrivilege, RaiseException
from psycopg_pool import ConnectionPool
from test_workflow_catalog import database, operation  # noqa: F401

from platform_core.runner_contract import digest
from platform_core.runner_jobs import job_manifest
from platform_worker.cloud import CloudCatalog

pytestmark = pytest.mark.integration


@pytest.fixture
def cloud(database, operation):
    ref = operation["ref"]
    with psycopg.connect(database.conninfo("owner")) as connection:
        connection.execute(
            "SELECT catalog.route_cloud_request(%s,%s,%s)",
            (ref.operation.operation_id, ref.namespace, "cloud-test"),
        )
    with ConnectionPool(database.conninfo("cloud_worker")) as pool:
        catalog = CloudCatalog(pool)
        catalog.action(ref, "begin")
        yield catalog


def approve(database, operation):
    accepted = operation["accepted"]
    sid = str(accepted["service_id"])
    ref = operation["ref"]
    job, _ = job_manifest(
        "idp-run-" + sid.replace("-", ""),
        "example@sha256:" + "0" * 64,
        {"service_id": sid, "operation_id": ref.operation.operation_id, "generation": 1},
        "a" * 64,
    )
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute(
            "SELECT catalog.select_runner_job(%s,%s::jsonb,%s,%s,clock_timestamp()+interval '30 minutes')",
            (ref.operation.operation_id, json.dumps(job), digest(job), "a" * 64),
        )


def test_worker_waits_for_operator_approval(cloud, operation):
    assert cloud.cloud(operation["ref"], "snapshot")["state"] == "waiting_approval"


def test_submission_attempt_survives_a_separate_connection(database, cloud, operation):
    approve(database, operation)
    ref = operation["ref"]
    assert cloud.cloud(ref, "start")["first_attempt"] is True
    assert cloud.cloud(ref, "start")["first_attempt"] is False
    cloud.cloud(ref, "uid", {"job_uid": "original"})
    with pytest.raises(RaiseException, match="RUNNER_UID_CONFLICT"):
        cloud.cloud(ref, "uid", {"job_uid": "replacement"})
    cloud.cloud(ref, "complete", {"job_uid": "original"})
    with psycopg.connect(database.conninfo("owner")) as c:
        assert c.execute(
            "SELECT state,execution_step FROM catalog.operations WHERE id=%s", (ref.operation.operation_id,)
        ).fetchone() == ("running", "waiting_deployment")
        assert (
            c.execute(
                "SELECT observed_health FROM catalog.services WHERE id=%s",
                (operation["accepted"]["service_id"],),
            ).fetchone()[0]
            == "unknown"
        )


def test_old_generation_cannot_submit(database, cloud, operation):
    approve(database, operation)
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("UPDATE catalog.services SET generation=2")
    with pytest.raises(RaiseException, match="STALE_OPERATION"):
        cloud.cloud(operation["ref"], "start")


@pytest.mark.parametrize(
    "role,statement",
    [
        ("cloud_worker", "UPDATE catalog.services SET generation=99"),
        ("cloud_worker", "UPDATE catalog.runner_selections SET job='{}'"),
        ("worker", "SELECT catalog.cloud_runner_action(gen_random_uuid(),1,'w','r','n','snapshot',NULL)"),
        ("cloud_worker", "SELECT catalog.route_cloud_request(gen_random_uuid(),'n','q')"),
        ("cloud_worker", "SELECT catalog.worker_action_impl(gen_random_uuid(),1,'w','r','n','begin',NULL)"),
    ],
)
def test_worker_permissions_are_separate(database, cloud, role, statement):
    with psycopg.connect(database.conninfo(role)) as c:
        with pytest.raises(InsufficientPrivilege):
            c.execute(statement)


def test_local_worker_cannot_claim_a_cloud_run(database, cloud, operation):
    ref = operation["ref"]
    with psycopg.connect(database.conninfo("worker")) as c:
        with pytest.raises(RaiseException, match="WRONG_EXECUTION_PROFILE"):
            c.execute(
                "SELECT catalog.worker_action(%s,1,%s,%s,%s,'begin',NULL)",
                (ref.operation.operation_id, ref.operation.workflow_id, ref.run_id, ref.namespace),
            )
