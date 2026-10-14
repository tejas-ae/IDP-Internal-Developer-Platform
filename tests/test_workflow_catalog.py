from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from uuid import uuid4

import psycopg
import pytest
from conftest import DEVELOPER, ROOT
from psycopg import sql
from psycopg.errors import InsufficientPrivilege, RaiseException
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from platform_core.admin import initialize, seed_local
from platform_core.catalog import Catalog
from platform_core.config import Settings
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_models import ActivityRef, OperationRef

pytestmark = pytest.mark.integration


@pytest.fixture
def database():
    base = Settings.load(ROOT)
    name = "idp_workflow_test_" + uuid4().hex
    with psycopg.connect(base.conninfo("admin"), autocommit=True) as connection:
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    settings = replace(base, database=name)
    try:
        initialize(settings)
        seed_local(settings)
        yield settings
    finally:
        with psycopg.connect(base.conninfo("admin"), autocommit=True) as connection:
            connection.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def operation(database):
    with ConnectionPool(database.conninfo(), kwargs={"row_factory": dict_row}) as pool:
        accepted = Catalog(pool).create(
            database.issuer,
            DEVELOPER,
            str(uuid4()),
            {"name": "sample", "team": "demo-team", "template": "python-http", "environment": "dev"},
        )
    ref = OperationRef(str(accepted["operation_id"]), 1, f"service-{accepted['service_id']}-generation-1")
    return {"accepted": accepted, "ref": ActivityRef(ref, str(uuid4()), "test-local")}


@pytest.fixture
def worker(database):
    with ConnectionPool(database.conninfo("worker")) as pool:
        yield WorkflowCatalog(pool)


@pytest.fixture
def dispatcher(database):
    with ConnectionPool(database.conninfo("dispatcher")) as pool:
        yield WorkflowCatalog(pool)


def test_only_one_dispatcher_claims_a_pending_request(dispatcher, operation):
    with ThreadPoolExecutor(max_workers=4) as threads:
        messages = list(
            threads.map(lambda _: dispatcher.claim(str(uuid4()), "test-local", "queue-v1", 10), range(4))
        )
    assert sum(message is not None for message in messages) == 1


def test_expired_lease_cannot_acknowledge_new_owner(database, dispatcher, operation):
    first = dispatcher.claim(str(uuid4()), "test-local", "queue-v1", 10)
    with psycopg.connect(database.conninfo("owner")) as connection:
        connection.execute("UPDATE catalog.outbox SET lease_expires_at = now() - interval '1 second'")
    second = dispatcher.claim(str(uuid4()), "test-local", "queue-v1", 10)
    assert not dispatcher.acknowledge(first, operation["ref"].run_id)
    assert dispatcher.acknowledge(second, operation["ref"].run_id)


def test_route_is_pinned_when_first_claimed(dispatcher, operation):
    message = dispatcher.claim(str(uuid4()), "test-local", "queue-v1", 10)
    dispatcher.reject(message, "TEMPORAL_UNAVAILABLE", False)
    assert dispatcher.claim(str(uuid4()), "different-namespace", "queue-v1", 10) is None


def test_preparation_receipt_is_safe_to_repeat(database, worker, operation):
    worker.action(operation["ref"], "begin")
    first = worker.action(operation["ref"], "prepare")
    assert worker.action(operation["ref"], "prepare") == first
    with psycopg.connect(database.conninfo("owner")) as connection:
        assert connection.execute("SELECT count(*) FROM catalog.prepared_requests").fetchone()[0] == 1


def test_other_run_cannot_take_over(worker, operation):
    worker.action(operation["ref"], "begin")
    other = replace(operation["ref"], run_id=str(uuid4()))
    with pytest.raises(RaiseException, match="STALE_RUN"):
        worker.action(other, "begin")


def test_old_generation_cannot_prepare_or_complete(database, worker, operation):
    worker.action(operation["ref"], "begin")
    with psycopg.connect(database.conninfo("owner")) as connection:
        connection.execute("UPDATE catalog.services SET generation = 2")
    for action in ("prepare", "target", "complete"):
        with pytest.raises(RaiseException, match="STALE_OPERATION"):
            worker.action(operation["ref"], action, {})


def test_finished_result_cannot_be_rewritten(database, worker, operation):
    ref = operation["ref"]
    worker.action(ref, "begin")
    original = worker.action(ref, "fail", {"error_code": "EXPECTED_FAILURE"})
    assert worker.action(ref, "fail", {"error_code": "DIFFERENT_FAILURE"}) == original
    with psycopg.connect(database.conninfo("owner")) as connection:
        with pytest.raises(RaiseException, match="IMMUTABLE_RESULT"):
            connection.execute("UPDATE catalog.operations SET result = '{}'::jsonb")


@pytest.mark.parametrize(
    "role, statement",
    [
        ("worker", "UPDATE catalog.memberships SET role = 'writer'"),
        ("worker", "INSERT INTO catalog.deployment_targets VALUES (gen_random_uuid(), 1, 'untrusted')"),
        ("worker", "UPDATE catalog.services SET generation = 99"),
        ("dispatcher", "UPDATE catalog.operations SET state = 'succeeded'"),
        (
            "dispatcher",
            "SELECT catalog.worker_action(gen_random_uuid(), 1, 'wf', 'run', 'ns', 'begin', NULL)",
        ),
        ("api", "SELECT catalog.claim_delivery(gen_random_uuid(), 'ns', 'queue', 10)"),
        ("api", "SELECT lease_token FROM catalog.outbox"),
    ],
)
def test_runtime_profiles_cannot_cross_permission_boundaries(database, role, statement):
    with psycopg.connect(database.conninfo(role)) as connection:
        with pytest.raises(InsufficientPrivilege):
            connection.execute(statement)
