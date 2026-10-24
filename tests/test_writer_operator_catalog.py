# ruff: noqa: F811
"""Real read-only PostgreSQL transactions over synthetic rows in disposable databases."""

from uuid import uuid4

import psycopg
import pytest
from psycopg.errors import ReadOnlySqlTransaction
from psycopg_pool import ConnectionPool
from test_workflow_catalog import database  # noqa: F401

from platform_core import writer_operator as operator
from platform_core.runner_contract import Rejected

pytestmark = pytest.mark.integration


@pytest.fixture
def original(database):
    sid, create, release = [str(uuid4()) for _ in range(3)]
    with psycopg.connect(database.conninfo("owner")) as c:
        team = c.execute("SELECT id FROM catalog.teams ORDER BY slug LIMIT 1").fetchone()[0]
        c.execute(
            "INSERT INTO catalog.services(id,team_id,name,template,environment,generation) VALUES(%s,%s,%s,'python-http','dev',2)",
            (sid, team, "writer-" + uuid4().hex[:10]),
        )
        for op, kind, generation in [(create, "create", 1), (release, "release", 2)]:
            c.execute(
                """INSERT INTO catalog.operations(id,service_id,team_id,issuer,subject,idempotency_key,request_hash,
                       request,kind,generation,state,finished_at,result,workflow_id)
                       VALUES(%s,%s,%s,'https://fixture.invalid','fixture',%s,%s,'{}'::jsonb,%s,%s,
                       'succeeded',clock_timestamp(),'{"status":"verified"}'::jsonb,%s)""",
                (op, sid, team, str(uuid4()), "a" * 64, kind, generation, "fixture-" + uuid4().hex),
            )
    return {
        "service_id": sid,
        "previous_operation_id": release,
        "provisioning_operation_id": create,
        "database": database.database,
    }


def rows(database):
    with psycopg.connect(database.conninfo("owner")) as c:
        return c.execute(
            "SELECT (SELECT jsonb_agg(to_jsonb(s)) FROM catalog.services s),"
            "(SELECT jsonb_agg(to_jsonb(o) ORDER BY generation) FROM catalog.operations o),"
            "(SELECT count(*) FROM catalog.delete_actions),"
            "(SELECT count(*) FROM catalog.delete_executions)"
        ).fetchone()


@pytest.mark.parametrize("autocommit", [False, True])
def test_real_query_leaves_catalog_rows_and_action_counts_unchanged(database, original, autocommit):
    before = rows(database)
    with ConnectionPool(
        database.conninfo("owner"), min_size=1, max_size=1, kwargs={"autocommit": autocommit}
    ) as pool:
        reader = operator.WriterOperatorCatalog(pool, original, check_selection=lambda: None)
        result = reader.inspect()
        assert result["status"] == "deletion_request_required" and reader.binding is None
        assert result["runtime_ready"] is False and result["reserved_actions"] == 0
    assert rows(database) == before


@pytest.mark.parametrize("autocommit", [False, True])
def test_database_refuses_injected_write_in_the_inspection_transaction(
    database, original, autocommit, monkeypatch
):
    before = rows(database)
    monkeypatch.setattr(
        operator,
        "QUERY",
        "UPDATE catalog.services SET observed_health='unhealthy' WHERE id=%s RETURNING to_jsonb(services)",
    )
    with ConnectionPool(
        database.conninfo("owner"), min_size=1, max_size=1, kwargs={"autocommit": autocommit}
    ) as pool:
        reader = operator.WriterOperatorCatalog(pool, original, check_selection=lambda: None)
        with pytest.raises(ReadOnlySqlTransaction):
            reader.inspect()
        assert reader.binding is None
    assert rows(database) == before


def test_actual_foreign_database_is_not_accepted_for_original_selection(database, original):
    expected = original | {"database": "idp_other_original"}
    with ConnectionPool(database.conninfo("owner"), min_size=1, max_size=1) as pool:
        reader = operator.WriterOperatorCatalog(pool, expected, check_selection=lambda: None)
        with pytest.raises(Rejected, match="original_catalog"):
            reader.inspect()
        assert reader.binding is None
