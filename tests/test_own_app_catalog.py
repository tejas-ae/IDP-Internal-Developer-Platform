# ruff: noqa: F811
"""An app that a developer brings along, from its first build to its removal, with a real catalog.

The fixtures of the platform's own web service are used again. Only what is different is written here.
"""

import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

import psycopg
import pytest
from conftest import DEVELOPER
from psycopg.errors import InsufficientPrivilege, RaiseException
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from test_application_delivery import api, apps, configured  # noqa: F401
from test_build_catalog import builds, database, selected_case  # noqa: F401
from test_cloud_catalog import approve
from test_delete_execution import ownership
from test_endpoint_catalog import complete, verifier, worker  # noqa: F401
from test_git_delivery import BRANCH, delivery, store  # noqa: F401
from test_release_execution import close, owner, release_worker, request_change  # noqa: F401

from platform_core.application_delivery import publish_application, select_manifest
from platform_core.catalog import Catalog, Conflict
from platform_core.delete_execution import deletion_plan
from platform_core.git_delivery import publish_desired
from platform_core.operation_evidence import operation_evidence
from platform_core.publication import build_request
from platform_core.workflow_catalog import WorkflowCatalog
from platform_core.workflow_models import ActivityRef, OperationRef
from platform_worker.cloud import CloudCatalog

pytestmark = pytest.mark.integration
REPOSITORY = "tejas-ae/idp-example-app"
FIRST, SECOND, SOURCE = "1" * 40, "2" * 40, "a" * 40
IMAGE = "sha256:" + "c" * 64
INPUTS = {
    "repository": REPOSITORY,
    "branch": "main",
    "health_path": "/healthz",
    "memory": "512",
    "internet": False,
}
ENDPOINT = "http://idp-check.us-east-1.elb.amazonaws.com/healthz"


def record(database, operation, run="77", commit=FIRST, image=IMAGE, reason=None):
    owner(
        database,
        "SELECT catalog.record_app_build(%s,%s,%s,%s,%s,%s)",
        *(operation, run, commit, SOURCE, image, reason),
    )


@pytest.fixture
def asked(database):
    with ConnectionPool(database.conninfo(), kwargs={"row_factory": dict_row}) as pool:
        request = {"name": "sample", "team": "demo-team", "template": "own-app", "environment": "dev"}
        accepted = Catalog(pool).create(
            database.issuer, DEVELOPER, str(uuid4()), request | {"inputs": INPUTS}
        )
    ref = OperationRef(str(accepted["operation_id"]), 1, f"service-{accepted['service_id']}-generation-1")
    return {"accepted": accepted, "ref": ActivityRef(ref, str(uuid4()), "test-local")}


@pytest.fixture
def operation(database, asked):
    """The build failed once, then the developer corrected the app."""
    op = asked["ref"].operation.operation_id
    record(database, op, "76", "0" * 40, None, "GET /healthz answered 404. It has to answer 200.")
    record(database, op)
    return asked


@pytest.fixture
def selected(database, operation):
    case = selected_case(database, operation)
    case["proof"] |= {"app_repository": REPOSITORY, "app_commit": FIRST, "app_run_id": "77"}
    return case


@pytest.fixture
def target(database, configured, apps, api, operation):
    write = publish_application(apps, configured["operation"], api)
    owner(
        database,
        "SELECT catalog.select_endpoint_verification(%s,%s,'aws_app',%s)",
        *(configured["operation"], write["id"], ENDPOINT),
    )
    with ConnectionPool(database.conninfo("cloud_worker")) as pool:
        WorkflowCatalog(pool).action(operation["ref"], "begin")
    return {"operation": configured["operation"], "write": write, "ref": operation["ref"]}


def proof(snapshot, **changes):
    same = ("service_id", "generation", "source_commit", "image_digest", "git_commit", "application_write_id")
    return (
        {key: snapshot[key] for key in same}
        | {
            "application_uid": snapshot["anchor_uid"],
            "application_resource_version": "opaque-observed-version",
            "argo_revision": snapshot["git_commit"],
            "argo_health": "Healthy",
            "app_repository": snapshot["app"]["repository"],
            "app_commit": snapshot["app"]["commit"],
            "images": [snapshot["image_digest"]],
            "answer": {"path": "/healthz", "status": 200},
        }
        | changes
    )


@pytest.fixture
def created(database, operation, target, verifier, worker):
    approve(database, operation)
    with ConnectionPool(database.conninfo("cloud_worker")) as pool:
        for action, value in (("start", None), ("uid", {"job_uid": "job"}), ("complete", {"job_uid": "job"})):
            CloudCatalog(pool).cloud(operation["ref"], action, value)
    verifier.admit(target["operation"], proof(verifier.snapshot(target["operation"])), datetime.now(UTC))
    result = complete(worker, target["ref"], worker.action(target["ref"], "target"))["result"]
    owner(
        database,
        "UPDATE catalog.outbox SET delivered_at=clock_timestamp() WHERE operation_id=%s RETURNING operation_id",
        target["operation"],
    )
    return {"operation": target["operation"], "service": result["service_id"], "result": result}


def shown(database, operation):
    """What the API tells the developer about a request."""
    with ConnectionPool(database.conninfo("api"), kwargs={"row_factory": dict_row}) as pool:
        return Catalog(pool).operation(database.issuer, DEVELOPER, UUID(operation))


def test_an_app_is_recorded_with_the_commit_of_its_own_repository(database, created, delivery):
    result = created["result"]
    assert (result["app_repository"], result["app_commit"]) == (REPOSITORY, FIRST)
    assert result["source_commit"] == SOURCE and result["endpoint"] == ENDPOINT
    notes = delivery.snapshot(created["operation"])["app"]
    assert (notes["commit"], notes["health_path"], notes["memory"]) == (FIRST, "/healthz", "512")
    request = shown(database, created["operation"])
    assert request["requested_source_commit"] == FIRST and request["build_error"] is None
    records = {r["label"]: r for r in operation_evidence(request)["records"]}
    assert records["Commit of your app"]["href"] == f"https://github.com/{REPOSITORY}/commit/{FIRST}"
    assert records["Address"]["value"] == "http://idp-check.us-east-1.elb.amazonaws.com"


def test_the_developer_reads_why_a_build_failed(database, asked):
    op = asked["ref"].operation.operation_id
    reason = "There is no Dockerfile at the top of the repository."
    record(database, op, image=None, reason=reason)
    request = shown(database, op)
    assert (request["build_error"], request["requested_source_commit"]) == (reason, FIRST)
    assert request["source"] == {"repository": REPOSITORY, "branch": "main"}
    record(database, op, "78", SECOND)
    assert shown(database, op)["build_error"] is None


def test_nothing_is_published_before_an_app_answered_in_its_test_run(database, asked):
    op = asked["ref"].operation.operation_id
    record(database, op, image=None, reason="The image was not built.")
    with pytest.raises(RaiseException, match="TESTED_APP_REQUIRED"):
        selected_case(database, asked)


@pytest.mark.parametrize(
    "field,value",
    [
        ("app_repository", "tejas-ae/another-app"),
        ("app_commit", SECOND),
        ("app_run_id", "76"),
        ("image_config_digest", "sha256:" + "0" * 64),
        ("app_commit", None),
    ],
)
def test_only_the_tested_image_is_accepted(selected, builds, field, value):
    with pytest.raises(RaiseException, match="INVALID_BUILD_PROOF"):
        builds.admit(selected["operation"], selected["proof"] | {field: value})


def test_a_proof_without_the_app_is_refused(selected, builds):
    plain = {key: value for key, value in selected["proof"].items() if not key.startswith("app_")}
    with pytest.raises(RaiseException, match="INVALID_BUILD_PROOF"):
        builds.admit(selected["operation"], plain)


def test_a_build_is_recorded_once_and_the_choice_is_final(database, operation, selected):
    op = selected["operation"]
    record(database, op)
    with pytest.raises(RaiseException, match="IMMUTABLE_APP_BUILD"):
        record(database, op, commit=SECOND)
    with pytest.raises(RaiseException, match="APP_VERSION_ALREADY_CHOSEN"):
        record(database, op, "78", SECOND)
    with pytest.raises(RaiseException, match="IMMUTABLE_APP_BUILD"):
        owner(database, "UPDATE catalog.app_builds SET app_commit=%s RETURNING run_id", SECOND)


@pytest.mark.parametrize("role", ["api", "worker", "cloud_worker", "build_verifier", "git_publisher"])
def test_only_the_operator_records_builds(database, asked, role):
    with psycopg.connect(database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
        c.execute(
            "SELECT catalog.record_app_build(%s,'77',%s,%s,%s,NULL)",
            (asked["ref"].operation.operation_id, FIRST, SOURCE, IMAGE),
        )


@pytest.mark.parametrize(
    "profile,endpoint",
    [
        ("aws_http", "http://idp-check.us-east-1.elb.amazonaws.com/health/ready"),
        ("aws_app", "http://idp-check.us-east-1.elb.amazonaws.com/"),
        ("aws_app", "http://idp-check.us-east-1.elb.amazonaws.com:8080/healthz"),
        ("aws_app", "http://example.com/healthz"),
    ],
)
def test_the_proof_is_taken_only_where_the_app_answers(database, configured, apps, api, profile, endpoint):
    write = publish_application(apps, configured["operation"], api)
    with pytest.raises(RaiseException, match="INVALID_ENDPOINT_SELECTION"):
        owner(
            database,
            "SELECT catalog.select_endpoint_verification(%s,%s,%s,%s)",
            *(configured["operation"], write["id"], profile, endpoint),
        )


@pytest.mark.parametrize(
    "change",
    [
        {"images": ["sha256:" + "0" * 64]},
        {"images": []},
        {"app_commit": SECOND},
        {"answer": {"path": "/healthz", "status": 503}},
        {"answer": {"path": "/", "status": 200}},
        {"ready": {"status": "ready"}},
    ],
)
def test_an_app_is_online_only_with_its_own_image_and_a_good_answer(target, verifier, change):
    snapshot = verifier.snapshot(target["operation"])
    with pytest.raises(RaiseException, match="INVALID_ENDPOINT_PROOF"):
        verifier.admit(target["operation"], proof(snapshot, **change), datetime.now(UTC))


def test_a_release_takes_the_next_commit_and_keeps_the_address(
    database, created, selected, builds, delivery, store, apps, api, verifier, release_worker
):
    # The version of an app is its own commit. A commit of the platform would mean something else.
    with pytest.raises(Conflict, match="does not support that change"):
        request_change(database, created["service"], source=SOURCE)
    release = request_change(database, created["service"], source=None)["operation_id"]
    record(database, release, "78", SECOND, "sha256:" + "d" * 64)
    chosen = owner(database, "SELECT catalog.activate_release(%s,%s) AS r", release, SOURCE)["r"]
    ref = ActivityRef(
        OperationRef(release, 2, f"service-{created['service']}-generation-2"),
        str(uuid4()),
        chosen["workflow_namespace"],
    )
    for action in ("begin", "prepare", "wait"):
        release_worker.action(ref, action)
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute(
            "SELECT catalog.select_build_request(%s,%s,'1417915690',%s,clock_timestamp()+interval '20 minutes')",
            (release, SOURCE, "d" * 64),
        )
        c.execute("SELECT catalog.bind_build_run(%s,'456','1')", (release,))
    receipt = build_request(created["service"], release, "2", SOURCE, "456", "1")
    receipt.pop("repository_name")
    receipt |= {key: value for key, value in selected["proof"].items() if key not in receipt}
    receipt |= {"image_digest": "sha256:" + "e" * 64, "image_config_digest": "sha256:" + "d" * 64}
    builds.admit(release, receipt | {"app_commit": SECOND, "app_run_id": "78"})
    owner(database, "SELECT catalog.select_git_target(%s,%s)", release, BRANCH)
    publish_desired(delivery, release, store, {"name": "Test", "email": "test@example.invalid"})
    uid, manifest = select_manifest(delivery.snapshot(release), "111122223333", api.value)
    assert manifest["metadata"]["annotations"]["idp.local/app-commit"] == SECOND
    owner(database, "SELECT catalog.select_application(%s,%s,%s::jsonb)", release, uid, json.dumps(manifest))
    applied = publish_application(apps, release, api)
    owner(database, "SELECT catalog.select_release_endpoint(%s,%s)", release, applied["id"])
    snapshot = verifier.snapshot(release)
    assert (snapshot["profile"], snapshot["endpoint"]) == ("aws_app", ENDPOINT)
    verifier.admit(release, proof(snapshot), datetime.now(UTC))
    result = complete(release_worker, ref, release_worker.action(ref, "target"))["result"]
    assert (result["app_commit"], result["generation"], result["endpoint"]) == (SECOND, 2, ENDPOINT)
    assert shown(database, created["operation"])["requested_source_commit"] == FIRST


def test_a_broken_release_changes_nothing(database, created):
    release = request_change(database, created["service"], source=None)["operation_id"]
    reason = "Nothing answered on port 8080 within 90 seconds."
    record(database, release, "78", SECOND, None, reason)
    assert close(database, release, reason)["running_operation_id"] == created["operation"]
    request = shown(database, release)
    assert (request["state"], request["build_error"]) == ("failed", reason)
    with pytest.raises(RaiseException, match="NOT_AN_OPEN_APP_REQUEST"):
        record(database, release, "79", SECOND)
    request_change(database, created["service"], generation=2, source=None)


def test_an_app_can_be_removed_like_every_web_service(database, created):
    deletion = request_change(database, created["service"], kind="delete")
    first = created["operation"]
    owned = ownership(database, {"operation": first, "original": {"result": created["result"]}})
    plan = deletion_plan(created["service"], 2, first, first, owned, "synthetic")
    activated = owner(
        database,
        "SELECT catalog.activate_deletion(%s,%s::jsonb) AS r",
        *(deletion["operation_id"], json.dumps(plan)),
    )["r"]
    assert activated["plan"]["ownership"]["endpoint"] == ENDPOINT


def test_the_platforms_own_web_service_has_no_app(database):
    with ConnectionPool(database.conninfo(), kwargs={"row_factory": dict_row}) as pool:
        request = {"name": "plain", "team": "demo-team", "template": "python-http", "environment": "dev"}
        accepted = Catalog(pool).create(database.issuer, DEVELOPER, str(uuid4()), request)
    op = str(accepted["operation_id"])
    with pytest.raises(RaiseException, match="NOT_AN_OPEN_APP_REQUEST"):
        record(database, op)
    plain = "SELECT catalog.own_app(%s) AS inputs, catalog.app_version(%s) AS version"
    assert owner(database, plain, accepted["service_id"], op) == {"inputs": None, "version": {}}
    request = shown(database, op)
    assert (request["source"], request["build_error"]) == (None, None)


def test_a_request_that_nobody_started_can_be_cancelled(database, asked):
    service, op = str(asked["accepted"]["service_id"]), asked["ref"].operation.operation_id
    owner(database, "UPDATE catalog.operations SET execution_step='building' WHERE id=%s RETURNING id", op)
    # Somebody works on it right now.
    with pytest.raises(Conflict):
        request_change(database, service, kind="delete")
    owner(database, "UPDATE catalog.operations SET execution_step='accepted' WHERE id=%s RETURNING id", op)
    answer = request_change(database, service, kind="delete")
    assert (answer["operation_id"], answer["state"], answer["generation"]) == (op, "cancelled", 1)
    request = shown(database, op)
    assert request["result"] == {"status": "refused", "reason": "Cancelled before anything was created."}
    left = owner(database, "SELECT desired_state,observed_health FROM catalog.services WHERE id=%s", service)
    assert left == {"desired_state": "absent", "observed_health": "absent"}
    with pytest.raises(Conflict, match="already requested"):
        request_change(database, service, kind="delete")
    with pytest.raises(RaiseException, match="NOT_AN_OPEN_APP_REQUEST"):
        record(database, op)


def test_a_service_that_exists_is_never_just_cancelled(database, created):
    answer = request_change(database, created["service"], kind="delete")
    assert (answer["kind"], answer["state"], answer["generation"]) == ("delete", "accepted", 2)
