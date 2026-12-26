# ruff: noqa: F811
# Shared fixtures exercise real PostgreSQL while build and workload evidence are synthetic.
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import UUID, uuid4

import psycopg
import pytest
from conftest import DEVELOPER
from psycopg.errors import InsufficientPrivilege, RaiseException
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from test_application_delivery import api, apps, configured  # noqa: F401
from test_build_catalog import builds, database, operation, selected  # noqa: F401
from test_cloud_catalog import approve
from test_endpoint_catalog import complete, proof, target, verifier, worker  # noqa: F401
from test_git_delivery import BRANCH, delivery, store  # noqa: F401

from platform_core.application_delivery import publish_application, select_manifest
from platform_core.catalog import Catalog, Conflict
from platform_core.deletion_inventory import closed_builds
from platform_core.git_delivery import publish_desired
from platform_core.publication import build_request
from platform_core.release_execution import ReleaseCatalog
from platform_core.workflow_models import ActivityRef, OperationRef
from platform_core.writer_check import published_images
from platform_worker.cloud import CloudCatalog

pytestmark = pytest.mark.integration
SOURCE = "b" * 40


@pytest.fixture
def created(database, operation, target, verifier, worker):
    approve(database, operation)
    with ConnectionPool(database.conninfo("cloud_worker")) as pool:
        runner = CloudCatalog(pool)
        runner.cloud(operation["ref"], "start")
        runner.cloud(operation["ref"], "uid", {"job_uid": "original-synthetic-job"})
        runner.cloud(operation["ref"], "complete", {"job_uid": "original-synthetic-job"})
    snapshot = verifier.snapshot(target["operation"])
    verifier.admit(target["operation"], proof(snapshot), datetime.now(UTC))
    result = complete(worker, target["ref"], worker.action(target["ref"], "target"))
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute(
            "UPDATE catalog.outbox SET delivered_at=clock_timestamp() WHERE operation_id=%s",
            (target["operation"],),
        )
        original = c.execute(
            "SELECT to_jsonb(o) FROM catalog.operations o WHERE id=%s", (target["operation"],)
        ).fetchone()[0]
        runner = c.execute("SELECT to_jsonb(r) FROM catalog.runner_selections r").fetchone()[0]
    return {
        "operation": target["operation"],
        "service": result["result"]["service_id"],
        "original": original,
        "runner": runner,
        "ref": target["ref"],
    }


def request_change(database, service, kind="release", generation=1, source=SOURCE):
    with ConnectionPool(database.conninfo("api"), kwargs={"row_factory": dict_row}) as pool:
        return Catalog(pool).change(
            database.issuer,
            DEVELOPER,
            UUID(service),
            str(uuid4()),
            kind,
            generation,
            source if kind == "release" else None,
        )


def owner(database, statement, *values):
    with psycopg.connect(database.conninfo("owner"), row_factory=dict_row) as c:
        return c.execute(statement, values).fetchone()


def close(database, operation, reason="The build on GitHub failed."):
    return owner(database, "SELECT catalog.close_release(%s,%s) AS answer", operation, reason)["answer"]


@pytest.fixture
def requested(database, created):
    return request_change(database, created["service"])


def activate(database, operation):
    with psycopg.connect(database.conninfo("owner")) as c:
        return c.execute("SELECT catalog.activate_release(%s)", (operation,)).fetchone()[0]


@pytest.fixture
def activated(database, created, requested):
    record = activate(database, requested["operation_id"])
    ref = ActivityRef(
        OperationRef(requested["operation_id"], 2, f"service-{created['service']}-generation-2"),
        str(uuid4()),
        record["workflow_namespace"],
    )
    return {"record": record, "ref": ref, "operation": requested["operation_id"]}


@pytest.fixture
def release_worker(database):
    with ConnectionPool(database.conninfo("release_worker")) as pool:
        yield ReleaseCatalog(pool)


@pytest.fixture
def release_built(database, created, activated, release_worker, selected, builds):
    op = activated["operation"]
    release_worker.action(activated["ref"], "begin")
    release_worker.action(activated["ref"], "prepare")
    release_worker.action(activated["ref"], "wait")
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute(
            "SELECT catalog.select_build_request(%s,%s,'1417915690',%s,clock_timestamp()+interval '20 minutes')",
            (op, SOURCE, "d" * 64),
        )
        c.execute("SELECT catalog.bind_build_run(%s,'456','1')", (op,))
    receipt = build_request(created["service"], op, "2", SOURCE, "456", "1")
    receipt.pop("repository_name")
    receipt.update({k: v for k, v in selected["proof"].items() if k not in receipt})
    receipt["image_digest"] = "sha256:" + "e" * 64
    builds.admit(op, receipt)
    return {"operation": op, "ref": activated["ref"]}


@pytest.fixture
def release_published(database, release_built, delivery, store, api):
    op = release_built["operation"]
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("SELECT catalog.select_git_target(%s,%s)", (op, BRANCH))
    published = publish_desired(
        delivery, op, store, {"name": "Release test", "email": "release@example.invalid"}
    )
    snapshot = delivery.snapshot(op)
    uid, manifest = select_manifest(snapshot, "123456789012", api.value)
    return {
        "operation": op,
        "ref": release_built["ref"],
        "published": published,
        "uid": uid,
        "manifest": manifest,
    }


@pytest.fixture
def release_target(database, release_published, apps, api):
    op = release_published["operation"]
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute(
            "SELECT catalog.select_application(%s,%s,%s::jsonb)",
            (op, release_published["uid"], json.dumps(release_published["manifest"])),
        )
    applied = publish_application(apps, op, api)
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("SELECT catalog.select_release_endpoint(%s,%s)", (op, applied["id"]))
    return {**release_published, "applied": applied}


def test_activation_is_idempotent_and_reuses_catalog_owned_infrastructure(database, created, activated):
    again = activate(database, activated["operation"])
    assert again == activated["record"]
    assert again["provisioning_operation_id"] == created["operation"]
    assert again["previous_operation_id"] == created["operation"]
    assert again["task_queue"] == "release-" + created["service"].replace("-", "")
    with psycopg.connect(database.conninfo("owner")) as c:
        assert c.execute(
            "SELECT dispatch_state,attempts FROM catalog.outbox WHERE operation_id=%s",
            (activated["operation"],),
        ).fetchone() == ("ready", 0)
        assert c.execute("SELECT count(*) FROM catalog.runner_selections").fetchone()[0] == 1


def test_matching_release_proof_completes_generation_two_and_preserves_create(
    database,
    created,
    release_target,
    verifier,
    release_worker,
    worker,
):
    snapshot = verifier.snapshot(release_target["operation"])
    admitted = verifier.admit(release_target["operation"], proof(snapshot), datetime.now(UTC))
    result = complete(
        release_worker, release_target["ref"], release_worker.action(release_target["ref"], "target")
    )
    assert result["result"]["generation"] == 2 and result["result"]["source_commit"] == SOURCE
    assert result["result"]["deployment_observation_id"] == admitted["id"]
    assert release_worker.action(release_target["ref"], "target") == result
    assert worker.action(created["ref"], "target")["result"] == created["original"]["result"]
    with psycopg.connect(database.conninfo("owner")) as c:
        assert (
            c.execute(
                "SELECT to_jsonb(o) FROM catalog.operations o WHERE id=%s", (created["operation"],)
            ).fetchone()[0]
            == created["original"]
        )
        assert (
            c.execute("SELECT to_jsonb(r) FROM catalog.runner_selections r").fetchone()[0]
            == created["runner"]
        )
        assert c.execute("SELECT count(*) FROM catalog.prepared_requests").fetchone()[0] == 2
        assert c.execute("SELECT generation,observed_health FROM catalog.services").fetchone() == (
            2,
            "healthy",
        )


def test_third_generation_keeps_the_original_provisioning_binding(
    database,
    created,
    release_target,
    verifier,
    release_worker,
):
    snapshot = verifier.snapshot(release_target["operation"])
    verifier.admit(release_target["operation"], proof(snapshot), datetime.now(UTC))
    complete(release_worker, release_target["ref"], release_worker.action(release_target["ref"], "target"))
    third = request_change(database, created["service"], generation=2, source="c" * 40)
    binding = activate(database, third["operation_id"])
    assert binding["generation"] == 3 and binding["previous_operation_id"] == release_target["operation"]
    assert (
        binding["provisioning_operation_id"] == created["operation"] and binding["source_commit"] == "c" * 40
    )


@pytest.mark.parametrize("action", ["target", "complete"])
def test_release_cannot_fall_back_to_unproven_endpoint(database, activated, release_worker, action):
    release_worker.action(activated["ref"], "begin")
    with pytest.raises(RaiseException, match="FRESH_ENDPOINT_PROOF_REQUIRED"):
        release_worker.action(activated["ref"], action, {"environment": "aws", "generation": 2})


@pytest.mark.parametrize("field,value", [("source", "c" * 40), ("repository", "1"), ("principal", "e" * 64)])
def test_release_build_must_match_requested_source_and_existing_publisher(database, activated, field, value):
    source, repository, principal = SOURCE, "1417915690", "d" * 64
    source = value if field == "source" else source
    repository = value if field == "repository" else repository
    principal = value if field == "principal" else principal
    with (
        psycopg.connect(database.conninfo("owner")) as c,
        pytest.raises(RaiseException, match="RELEASE_BUILD_SELECTION_MISMATCH"),
    ):
        c.execute(
            "SELECT catalog.select_build_request(%s,%s,%s,%s,clock_timestamp()+interval '20 minutes')",
            (activated["operation"], source, repository, principal),
        )


def test_held_release_cannot_select_a_build_or_begin(database, requested, created, release_worker):
    ref = ActivityRef(
        OperationRef(requested["operation_id"], 2, f"service-{created['service']}-generation-2"),
        str(uuid4()),
        "test-local",
    )
    with pytest.raises(RaiseException, match="WRONG_RELEASE_PROFILE"):
        release_worker.action(ref, "begin")
    with (
        psycopg.connect(database.conninfo("owner")) as c,
        pytest.raises(RaiseException, match="STALE_RELEASE_OPERATION"),
    ):
        c.execute(
            "SELECT catalog.select_build_request(%s,%s,'1417915690',%s,clock_timestamp()+interval '20 minutes')",
            (requested["operation_id"], SOURCE, "d" * 64),
        )


@pytest.mark.parametrize(
    "role",
    [
        "api",
        "worker",
        "cloud_worker",
        "release_worker",
        "dispatcher",
        "build_verifier",
        "git_publisher",
        "app_publisher",
        "endpoint_verifier",
    ],
)
def test_only_operator_can_activate_or_change_release_ownership(database, requested, role):
    with psycopg.connect(database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
        c.execute("SELECT catalog.activate_release(%s)", (requested["operation_id"],))


@pytest.mark.parametrize(
    "role,function,error",
    [
        ("worker", "worker_action", RaiseException),
        ("cloud_worker", "worker_action", RaiseException),
        ("cloud_worker", "cloud_runner_action", RaiseException),
        ("release_worker", "worker_action", InsufficientPrivilege),
        ("release_worker", "cloud_runner_action", InsufficientPrivilege),
    ],
)
def test_release_cannot_use_create_or_runner_profiles(database, activated, role, function, error):
    ref = activated["ref"]
    with psycopg.connect(database.conninfo(role)) as c, pytest.raises(error):
        c.execute(
            f"SELECT catalog.{function}(%s,2,%s,%s,%s,%s,NULL)",
            (activated["operation"], ref.operation.workflow_id, ref.run_id, ref.namespace, "snapshot"),
        )


@pytest.mark.parametrize("role", ["worker", "cloud_worker", "api", "dispatcher"])
def test_other_profiles_cannot_call_release_actions(database, activated, role):
    ref = activated["ref"]
    with psycopg.connect(database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
        c.execute(
            "SELECT catalog.release_worker_action(%s,2,%s,%s,%s,'begin',NULL)",
            (activated["operation"], ref.operation.workflow_id, ref.run_id, ref.namespace),
        )


def test_delete_stays_held_and_cannot_be_activated_as_release(database, created):
    deletion = request_change(database, created["service"], kind="delete")
    with pytest.raises(RaiseException, match="RELEASE_NOT_ACTIVATABLE"):
        activate(database, deletion["operation_id"])


@pytest.mark.parametrize("change", ["generation=3", "desired_state='absent'"])
def test_newer_intent_fences_release_worker_and_verifier(
    database, release_target, verifier, release_worker, change
):
    snapshot = verifier.snapshot(release_target["operation"])
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("UPDATE catalog.services SET " + change)
    with pytest.raises(RaiseException, match="STALE_RELEASE_OPERATION"):
        release_worker.action(release_target["ref"], "target")
    with pytest.raises(RaiseException, match="STALE_ENDPOINT_OPERATION"):
        verifier.admit(release_target["operation"], proof(snapshot), datetime.now(UTC))


def test_concurrent_completions_recover_the_same_result(release_target, verifier, release_worker):
    snapshot = verifier.snapshot(release_target["operation"])
    verifier.admit(release_target["operation"], proof(snapshot), datetime.now(UTC))
    current = release_worker.action(release_target["ref"], "target")
    with ThreadPoolExecutor(max_workers=2) as threads:
        results = list(
            threads.map(lambda _: complete(release_worker, release_target["ref"], current), range(2))
        )
    assert results[0] == results[1]


def test_replaced_application_uid_is_refused_before_first_selection(database, release_published):
    with (
        psycopg.connect(database.conninfo("owner")) as c,
        pytest.raises(RaiseException, match="RELEASE_ANCHOR_CHANGED"),
    ):
        c.execute(
            "SELECT catalog.select_application(%s,%s,%s::jsonb)",
            (release_published["operation"], str(uuid4()), json.dumps(release_published["manifest"])),
        )


def test_release_endpoint_is_the_previous_selected_route(database, release_target, activated, verifier):
    assert verifier.snapshot(release_target["operation"])["endpoint"] == activated["record"]["endpoint"]
    with (
        psycopg.connect(database.conninfo("owner")) as c,
        pytest.raises(RaiseException, match="INVALID_ENDPOINT_SELECTION"),
    ):
        c.execute(
            "SELECT catalog.select_endpoint_verification(%s,%s,'aws_http',%s)",
            (
                release_target["operation"],
                release_target["applied"]["id"],
                "http://other.us-east-1.elb.amazonaws.com/health/ready",
            ),
        )


def test_activation_requires_provisioned_original_repository(database, requested):
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("UPDATE catalog.runner_selections SET state='reconciliation_required'")
    with pytest.raises(RaiseException, match="PROVISIONED_SERVICE_REQUIRED"):
        activate(database, requested["operation_id"])


def test_release_role_cannot_change_catalog_intent(database, activated):
    with psycopg.connect(database.conninfo("release_worker")) as c, pytest.raises(InsufficientPrivilege):
        c.execute("UPDATE catalog.services SET desired_state='absent'")


def test_release_cannot_switch_delivery_branch(database, release_built):
    with (
        psycopg.connect(database.conninfo("owner")) as c,
        pytest.raises(RaiseException, match="RELEASE_GIT_TARGET_CHANGED"),
    ):
        c.execute(
            "SELECT catalog.select_git_target(%s,'delivery-check-ffffffffffff')",
            (release_built["operation"],),
        )


def test_activation_history_is_immutable(database, activated):
    with (
        psycopg.connect(database.conninfo("owner")) as c,
        pytest.raises(RaiseException, match="IMMUTABLE_RELEASE_EXECUTION"),
    ):
        c.execute("UPDATE catalog.release_executions SET source_commit=%s", ("c" * 40,))


@pytest.fixture
def newest(database, created):
    """A release that names no commit: the newest checked version at the moment it starts."""
    return request_change(database, created["service"], source=None)


def test_a_release_without_a_commit_takes_the_one_that_the_operator_names(database, newest):
    operation = newest["operation_id"]
    for wrong in (None, "main", "B" * 40):
        with pytest.raises(RaiseException, match="RELEASE_NOT_ACTIVATABLE"):
            owner(database, "SELECT catalog.activate_release(%s,%s)", operation, wrong)
    chosen = owner(database, "SELECT catalog.activate_release(%s,%s) AS r", operation, SOURCE)["r"]
    assert chosen["source_commit"] == SOURCE and chosen["generation"] == 2
    # Asking again, even for another commit, gives the record that already exists.
    again = owner(database, "SELECT catalog.activate_release(%s,%s) AS r", operation, "c" * 40)["r"]
    assert again == chosen
    with pytest.raises(RaiseException, match="RELEASE_BUILD_SELECTION_MISMATCH"):
        owner(
            database,
            "SELECT catalog.select_build_request(%s,%s,'1417915690',%s,clock_timestamp()+interval '20 minutes')",
            operation,
            "c" * 40,
            "d" * 64,
        )


def test_a_commit_that_the_developer_named_is_never_replaced(database, requested):
    with pytest.raises(RaiseException, match="RELEASE_NOT_ACTIVATABLE"):
        owner(database, "SELECT catalog.activate_release(%s,%s)", requested["operation_id"], "c" * 40)
    record = owner(
        database, "SELECT catalog.activate_release(%s,%s) AS r", requested["operation_id"], SOURCE
    )["r"]
    assert record["source_commit"] == SOURCE


def test_a_closed_release_leaves_the_running_version_as_it_was(database, created, activated, release_worker):
    release_worker.action(activated["ref"], "begin")
    answer = close(database, activated["operation"])
    assert answer == {
        "status": "unchanged",
        "reason": "The build on GitHub failed.",
        "running_operation_id": created["operation"],
    }
    # The waiting workflow hears about it and can end.
    assert release_worker.action(activated["ref"], "target") == {"state": "failed", "result": answer}
    service = owner(database, "SELECT * FROM catalog.services WHERE id=%s", created["service"])
    assert service["observed_health"] == "healthy" and service["generation"] == 2
    assert service["observed_at"] == datetime.fromisoformat(created["original"]["finished_at"])
    with pytest.raises(RaiseException, match="NOT_AN_OPEN_RELEASE"):
        close(database, activated["operation"])


def test_after_a_closed_release_the_service_can_be_released_again(database, created, requested):
    close(database, requested["operation_id"])
    # It was never sent to a workflow, and no dispatcher may do that later.
    held = "SELECT dispatch_state FROM catalog.outbox WHERE operation_id=%s"
    assert owner(database, held, requested["operation_id"])["dispatch_state"] == "held"
    second = request_change(database, created["service"], generation=2, source=None)
    record = owner(database, "SELECT catalog.activate_release(%s,%s) AS r", second["operation_id"], "c" * 40)[
        "r"
    ]
    assert (record["generation"], record["previous_operation_id"]) == (3, created["operation"])
    assert record["provisioning_operation_id"] == created["operation"]
    # The open release is in the way again.
    with pytest.raises(Conflict):
        request_change(database, created["service"], kind="delete", generation=3)


def test_after_a_closed_release_the_service_can_be_deleted(database, created, activated):
    close(database, activated["operation"])
    deletion = request_change(database, created["service"], kind="delete", generation=2)
    assert deletion["generation"] == 3 and deletion["dispatch_state"] == "held"
    before = "SELECT id::text FROM catalog.version_before(%s,3)"
    assert owner(database, before, created["service"])["id"] == created["operation"]


def test_a_release_that_was_written_to_git_can_only_be_finished(database, created, release_published):
    with pytest.raises(RaiseException, match="RELEASE_ALREADY_WRITTEN"):
        close(database, release_published["operation"])
    before = "SELECT id::text FROM catalog.version_before(%s,3)"
    assert owner(database, before, created["service"])["id"] == release_published["operation"]


@pytest.mark.parametrize("reason", [None, "", "  a ", "x" * 301])
def test_closing_a_release_needs_a_reason(database, activated, reason):
    with pytest.raises(RaiseException, match="REASON_REQUIRED"):
        close(database, activated["operation"], reason)


@pytest.mark.parametrize("role", ["api", "worker", "release_worker", "dispatcher", "git_publisher"])
def test_only_the_operator_closes_a_release_or_chooses_its_commit(database, newest, role):
    for statement in (
        "SELECT catalog.close_release(%s,'because')",
        "SELECT catalog.activate_release(%s,'" + SOURCE + "')",
    ):
        with psycopg.connect(database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
            c.execute(statement, (newest["operation_id"],))


def test_the_builds_of_closed_releases_are_told_apart(database, created, release_built):
    service, first = (
        created["service"],
        "SELECT image_digest FROM catalog.build_results WHERE operation_id=%s",
    )
    running = owner(database, first, created["operation"])["image_digest"]
    with ConnectionPool(database.conninfo("owner"), min_size=1, max_size=1) as pool:

        def known():
            with pool.connection() as c:
                closed = closed_builds(c, service)
            return set(published_images(pool, service)), closed

        assert known() == ({running, "sha256:" + "e" * 64}, set())
        # Its image is in the registry and accepted, but it never went online.
        close(database, release_built["operation"])
        assert known() == ({running}, {(2, "456")})
