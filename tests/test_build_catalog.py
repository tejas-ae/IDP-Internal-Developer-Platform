# ruff: noqa: F811
# Shared fixtures own and remove their isolated database.
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from queue import Queue

import psycopg
import pytest
from psycopg.errors import CheckViolation, InsufficientPrivilege, RaiseException
from psycopg_pool import ConnectionPool
from test_workflow_catalog import database, operation  # noqa: F401

from platform_core.build_admission import BuildCatalog
from platform_core.publication import build_request

pytestmark = pytest.mark.integration


@pytest.fixture
def selected(database, operation):
    return selected_case(database, operation)


def selected_case(database, operation, publisher_fingerprint="d" * 64):
    op = operation["ref"].operation.operation_id
    expiry = datetime.now(UTC) + timedelta(minutes=20)
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("SELECT catalog.route_cloud_request(%s,%s,%s)", (op, "test-local", "build-test"))
        c.execute(
            "SELECT catalog.select_build_request(%s,%s,%s,%s,%s)",
            (op, "a" * 40, "1417915690", publisher_fingerprint, expiry),
        )
        c.execute("SELECT catalog.bind_build_run(%s,%s,%s)", (op, "123", "1"))
    request = build_request(str(operation["accepted"]["service_id"]), op, "1", "a" * 40, "123", "1")
    request.pop("repository_name")
    proof = request | {
        "repository_id": "1417915690",
        "publisher_principal_sha256": publisher_fingerprint,
        "image_digest": "sha256:" + "b" * 64,
        "image_config_digest": "sha256:" + "c" * 64,
        "artifact_id": "987",
        "archive_sha256": "sha256:" + "e" * 64,
        "receipt_sha256": "f" * 64,
        "workflow_path": ".github/workflows/publish.yml",
        "ref": "refs/heads/main",
    }
    return {"operation": op, "proof": proof, "expiry": expiry}


@pytest.fixture
def builds(database, selected):
    with ConnectionPool(database.conninfo("build_verifier"), min_size=1, max_size=3) as pool:
        yield BuildCatalog(pool)


def counts(database):
    with psycopg.connect(database.conninfo("owner")) as c:
        return c.execute(
            "SELECT (SELECT count(*) FROM catalog.build_results),(SELECT count(*) FROM catalog.deployment_outbox)"
        ).fetchone()


def test_lost_reply_replays_one_result_and_one_handoff(database, selected, builds):
    builds.admit(selected["operation"], selected["proof"])
    replay = builds.admit(selected["operation"], selected["proof"])
    assert replay == {"image_digest": selected["proof"]["image_digest"], "duplicate": True}
    assert counts(database) == (1, 1)
    with psycopg.connect(database.conninfo("owner")) as c:
        assert c.execute(
            "SELECT o.state,s.observed_health FROM catalog.operations o JOIN catalog.services s ON s.id=o.service_id"
        ).fetchone() == ("accepted", "unknown")


def test_simultaneous_deliveries_create_one_handoff(database, selected, builds):
    with ThreadPoolExecutor(max_workers=3) as executor:
        results = list(
            executor.map(lambda _: builds.admit(selected["operation"], selected["proof"]), range(3))
        )
    assert sum(not r["duplicate"] for r in results) == 1
    assert counts(database) == (1, 1)


@pytest.mark.parametrize(
    "field,value",
    [
        ("source_commit", "b" * 40),
        ("run_id", "124"),
        ("run_attempt", "2"),
        ("publisher_principal_sha256", "c" * 64),
        ("generation", True),
        ("repository_id", "1"),
        ("workflow_path", "other.yml"),
        ("image_digest", None),
        ("extra", "unexpected"),
    ],
)
def test_proof_cannot_change_selection_or_shape(database, selected, builds, field, value):
    proof = selected["proof"] | {field: value}
    with pytest.raises(RaiseException, match="INVALID_BUILD_PROOF"):
        builds.admit(selected["operation"], proof)
    assert counts(database) == (0, 0)


def test_conflicting_replay_preserves_first_digest(database, selected, builds):
    builds.admit(selected["operation"], selected["proof"])
    with pytest.raises(RaiseException, match="BUILD_RESULT_CONFLICT"):
        builds.admit(selected["operation"], selected["proof"] | {"image_digest": "sha256:" + "0" * 64})
    assert counts(database) == (1, 1)


@pytest.mark.parametrize("change", ["generation=2", "desired_state='absent'"])
def test_stale_result_creates_no_handoff(database, selected, builds, change):
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("UPDATE catalog.services SET " + change)
    with pytest.raises(RaiseException, match="STALE_BUILD_OPERATION"):
        builds.admit(selected["operation"], selected["proof"])
    assert counts(database) == (0, 0)


def test_expired_selection_cannot_admit(database, selected, builds):
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("UPDATE catalog.build_requests SET expires_at=clock_timestamp()-interval '1 second'")
    with pytest.raises(RaiseException, match="BUILD_SELECTION_UNAVAILABLE"):
        builds.admit(selected["operation"], selected["proof"])
    assert counts(database) == (0, 0)


def test_result_rolls_back_when_handoff_insert_fails(database, selected, builds):
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute(
            "ALTER TABLE catalog.deployment_outbox ADD CONSTRAINT injected_handoff_failure CHECK(false) NOT VALID"
        )
    with pytest.raises(CheckViolation):
        builds.admit(selected["operation"], selected["proof"])
    assert counts(database) == (0, 0)
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("ALTER TABLE catalog.deployment_outbox DROP CONSTRAINT injected_handoff_failure")
    assert builds.admit(selected["operation"], selected["proof"])["duplicate"] is False
    assert counts(database) == (1, 1)


def test_generation_change_commits_before_waiting_admission(database, selected):
    pid = Queue()

    def waiting_admission():
        with psycopg.connect(database.conninfo("build_verifier")) as c:
            pid.put(c.execute("SELECT pg_backend_pid()").fetchone()[0])
            try:
                c.execute(
                    "SELECT catalog.admit_build_result(%s,%s::jsonb)",
                    (selected["operation"], json.dumps(selected["proof"])),
                )
            except RaiseException as e:
                return e.diag.message_primary
            return "unexpected_acceptance"

    with psycopg.connect(database.conninfo("owner")) as held, ThreadPoolExecutor(max_workers=1) as executor:
        held.execute("SELECT id FROM catalog.services FOR UPDATE")
        future = executor.submit(waiting_admission)
        backend = pid.get(timeout=2)
        with psycopg.connect(database.conninfo("admin"), autocommit=True) as admin:
            deadline = time.monotonic() + 2
            while (
                admin.execute(
                    "SELECT wait_event_type FROM pg_stat_activity WHERE pid=%s", (backend,)
                ).fetchone()[0]
                != "Lock"
            ):
                assert time.monotonic() < deadline
                time.sleep(0.02)
        held.execute("UPDATE catalog.services SET generation=2")
        held.commit()
        assert future.result(timeout=2) == "STALE_BUILD_OPERATION"
    assert counts(database) == (0, 0)


@pytest.mark.parametrize(
    "role,statement",
    [
        ("api", "SELECT catalog.admit_build_result(%s,%s::jsonb)"),
        ("worker", "SELECT catalog.admit_build_result(%s,%s::jsonb)"),
        ("cloud_worker", "SELECT catalog.admit_build_result(%s,%s::jsonb)"),
        ("build_verifier", "UPDATE catalog.operations SET result=%s::jsonb WHERE id=%s"),
        ("build_verifier", "UPDATE catalog.build_requests SET run_id=%s WHERE operation_id=%s"),
    ],
)
def test_runtime_authority_cannot_bypass_verifier_or_selection(database, selected, role, statement):
    args = (
        (selected["operation"], json.dumps(selected["proof"]))
        if statement.startswith("SELECT")
        else ("{}", selected["operation"])
    )
    with psycopg.connect(database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
        c.execute(statement, args)


def test_existing_result_is_immutable_even_to_accidental_future_grants(database, selected, builds):
    builds.admit(selected["operation"], selected["proof"])
    with (
        psycopg.connect(database.conninfo("owner")) as c,
        pytest.raises(RaiseException, match="IMMUTABLE_BUILD_RESULT"),
    ):
        c.execute("DELETE FROM catalog.build_results")


def test_owner_cannot_rebind_via_selection_functions(database, selected):
    with (
        psycopg.connect(database.conninfo("owner")) as c,
        pytest.raises(RaiseException, match="IMMUTABLE_BUILD_RUN"),
    ):
        c.execute("SELECT catalog.bind_build_run(%s,%s,%s)", (selected["operation"], "124", "1"))
