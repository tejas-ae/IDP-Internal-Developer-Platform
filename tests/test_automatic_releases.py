# ruff: noqa: F811
"""Releases that start with a push, and the way back to a version that was good. With a real catalog.

GitHub, the cluster and the workflow are the usual stand-ins. The app is the one of test_own_app_catalog.
"""

import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

import psycopg
import pytest
from conftest import DEVELOPER, OUTSIDER, READER
from psycopg.errors import InsufficientPrivilege, RaiseException
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool
from test_application_delivery import api, apps, configured  # noqa: F401
from test_build_catalog import builds, database  # noqa: F401
from test_endpoint_catalog import complete, verifier, worker  # noqa: F401
from test_git_delivery import BRANCH, delivery, store  # noqa: F401
from test_own_app_catalog import (  # noqa: F401
    ENDPOINT,
    FIRST,
    SECOND,
    SOURCE,
    asked,
    created,
    operation,
    proof,
    record,
    selected,
    shown,
    target,
)
from test_release_execution import close, owner, release_worker, request_change  # noqa: F401

from platform_core.application_delivery import publish_application, select_manifest
from platform_core.catalog import Catalog, Conflict, Forbidden, NotFound
from platform_core.deletion_inventory import closed_builds
from platform_core.git_delivery import publish_desired
from platform_core.operation_evidence import operation_evidence
from platform_core.portal_requests import automatic, release_push, return_release
from platform_core.publication import build_request
from platform_core.workflow_models import ActivityRef, OperationRef
from platform_core.writer_check import published_images

pytestmark = pytest.mark.integration
THIRD = "3" * 40
BAD = "GET /healthz answered 500 in the cluster. It has to answer 200."


class Steps:
    """The parts of a release, one method each."""

    def __init__(self, **world):
        self.__dict__ |= world
        self.service, self.refs = self.created["service"], {}

    def sql(self, statement, *values):
        return owner(self.database, statement, *values)

    def begin(self, operation, commit=None):
        """A new commit is tested before anything else. An earlier version was tested long ago."""
        generation = self.sql("SELECT generation FROM catalog.operations WHERE id=%s", operation)[
            "generation"
        ]
        if commit:
            image = "sha256:" + f"{generation}" * 64
            record(self.database, operation, str(70 + generation), commit, image)
        source = SOURCE if commit else None
        chosen = self.sql("SELECT catalog.activate_release(%s,%s) AS r", operation, source)["r"]
        workflow = OperationRef(operation, generation, f"service-{self.service}-generation-{generation}")
        ref = self.refs[operation] = ActivityRef(workflow, str(uuid4()), chosen["workflow_namespace"])
        for action in ("begin", "prepare", "wait"):
            self.release_worker.action(ref, action)
        return chosen

    def build(self, operation, commit):
        generation = self.refs[operation].operation.generation
        run, image = str(400 + generation), "sha256:" + f"{generation}" * 64
        until = "clock_timestamp()+interval '20 minutes'"
        self.sql(
            f"SELECT catalog.select_build_request(%s,%s,'1417915690',%s,{until})", operation, SOURCE, "d" * 64
        )
        self.sql("SELECT catalog.bind_build_run(%s,%s,'1')", operation, run)
        receipt = build_request(self.service, operation, str(generation), SOURCE, run, "1")
        receipt.pop("repository_name")
        receipt |= {key: value for key, value in self.selected["proof"].items() if key not in receipt}
        receipt |= {"image_digest": image, "image_config_digest": image}
        self.builds.admit(operation, receipt | {"app_commit": commit, "app_run_id": str(70 + generation)})

    def deploy(self, operation):
        self.sql("SELECT catalog.select_git_target(%s,%s)", operation, BRANCH)
        who = {"name": "Test", "email": "test@example.invalid"}
        publish_desired(self.delivery, operation, self.store, who)
        uid, manifest = select_manifest(self.delivery.snapshot(operation), "111122223333", self.api.value)
        self.sql("SELECT catalog.select_application(%s,%s,%s::jsonb)", operation, uid, json.dumps(manifest))
        return publish_application(self.apps, operation, self.api)

    def prove(self, operation, write):
        self.sql("SELECT catalog.select_release_endpoint(%s,%s)", operation, write["id"])
        self.verifier.admit(operation, proof(self.verifier.snapshot(operation)), datetime.now(UTC))
        ref = self.refs[operation]
        return complete(self.release_worker, ref, self.release_worker.action(ref, "target"))["result"]

    def released(self, commit, generation):
        """A whole release of a new commit."""
        operation = request_change(self.database, self.service, generation=generation, source=None)[
            "operation_id"
        ]
        self.begin(operation, commit)
        self.build(operation, commit)
        return operation, self.prove(operation, self.deploy(operation))

    def owner(self):
        return ConnectionPool(self.database.conninfo("owner"), min_size=1, max_size=1)

    def api_catalog(self):
        return ConnectionPool(self.database.conninfo("api"), kwargs={"row_factory": dict_row})


@pytest.fixture
def steps(database, created, selected, builds, delivery, store, apps, api, verifier, release_worker, worker):  # noqa: F811
    return Steps(**locals())


@pytest.fixture
def unhealthy(steps):
    """The second version is in Git and in the cluster, and its checks fail there."""
    operation = request_change(steps.database, steps.service, source=None)["operation_id"]
    steps.begin(operation, SECOND)
    steps.build(operation, SECOND)
    steps.deploy(operation)
    return operation


def go_back(steps, operation, reason=BAD):
    return steps.sql("SELECT catalog.return_release(%s,%s) AS r", operation, reason)["r"]


def test_a_version_that_is_not_healthy_is_taken_back(steps, unhealthy):
    back = go_back(steps, unhealthy)
    failed, asked = shown(steps.database, unhealthy), shown(steps.database, back["operation_id"])
    first = steps.created["operation"]
    assert (failed["state"], failed["went_back"]) == ("failed", True)
    assert failed["result"] == {"status": "returned", "reason": BAD, "running_operation_id": first}
    # Its workflow hears about it and can end.
    told = steps.release_worker.action(steps.refs[unhealthy], "target")
    assert told == {"state": "failed", "result": failed["result"]}
    assert (asked["generation"], asked["state"], asked["went_back"]) == (3, "accepted", False)
    assert (asked["trigger"], asked["version_of"], asked["because"]) == ("return", first, BAD)
    assert asked["requested_source_commit"] == FIRST
    for request in (failed, asked):
        assert {r["label"]: r["value"] for r in operation_evidence(request)["records"]}["Reason"] == BAD

    # The way back is a release like every other one. Only its image exists already.
    chosen = steps.begin(back["operation_id"])
    assert (chosen["previous_operation_id"], chosen["source_commit"]) == (first, SOURCE)
    image = steps.sql("SELECT catalog.reuse_build(%s) AS r", back["operation_id"])["r"]
    assert (image["image_digest"], image["app"]["commit"]) == (steps.created["result"]["image_digest"], FIRST)
    assert steps.sql("SELECT catalog.reuse_build(%s) AS r", back["operation_id"])["r"] == image
    write = steps.deploy(back["operation_id"])
    notes = steps.api.value["metadata"]["annotations"]
    assert (notes["idp.local/app-commit"], notes["idp.local/generation"]) == (FIRST, "3")
    result = steps.prove(back["operation_id"], write)
    assert (result["app_commit"], result["generation"], result["endpoint"]) == (FIRST, 3, ENDPOINT)
    service = steps.sql("SELECT generation,observed_health FROM catalog.services WHERE id=%s", steps.service)
    assert service == {"generation": 3, "observed_health": "healthy"}

    # Whoever compares the registry with the catalog finds the image of the bad version, and nothing twice.
    with steps.owner() as pool:
        assert list(published_images(pool, steps.service)) == [image["image_digest"]]
        assert published_images(pool, steps.service)[image["image_digest"]] == [image["image_tag"]]
        with pool.connection() as c:
            assert closed_builds(c, steps.service) == {(2, "402")}
    # From here on it goes on as always, with the version that runs now.
    _, third = steps.released(THIRD, 3)
    assert (third["app_commit"], third["generation"]) == (THIRD, 4)


def test_the_way_back_can_only_be_finished(steps, unhealthy):
    back = go_back(steps, unhealthy)["operation_id"]
    # It never starts a way back of its own, and nothing is built for it.
    with pytest.raises(RaiseException, match="APP_VERSION_ALREADY_CHOSEN"):
        record(steps.database, back, "99", THIRD)
    for _ in range(2):
        with pytest.raises(RaiseException, match="RELEASE_ALREADY_WRITTEN"):
            close(steps.database, back)
        with pytest.raises(Conflict, match="must succeed before another change"):
            request_change(steps.database, steps.service, kind="delete", generation=3)
        if back not in steps.refs:
            steps.begin(back)
    with pytest.raises(RaiseException, match="NOT_AN_OPEN_RELEASE"):
        go_back(steps, back)
    with pytest.raises(RaiseException, match="EARLIER_VERSION_IS_BUILT"):
        steps.sql(
            "SELECT catalog.select_build_request(%s,%s,'1417915690',%s,clock_timestamp()+interval '9 minutes')",
            *(back, SOURCE, "d" * 64),
        )


def test_only_a_version_that_the_cluster_got_is_taken_back(steps):
    release = request_change(steps.database, steps.service, source=None)["operation_id"]
    with pytest.raises(RaiseException, match="NOT_AN_OPEN_RELEASE"):
        go_back(steps, release)
    steps.begin(release, SECOND)
    steps.build(release, SECOND)
    with steps.owner() as pool:
        assert return_release(pool, release, BAD) is False
        steps.api.patch = lambda patch: None
        # The write to Argo CD has no clear end, so nobody knows what the cluster got.
        with pytest.raises(RaiseException, match="APPLICATION_WRITER_UNRESOLVED"):
            steps.deploy(release)
        assert return_release(pool, release, BAD) is False
    assert shown(steps.database, release)["state"] == "running"


@pytest.mark.parametrize("reason", [None, "", " a ", "x" * 301])
def test_the_developer_always_reads_a_reason(steps, unhealthy, reason):
    with pytest.raises(RaiseException, match="REASON_REQUIRED"):
        go_back(steps, unhealthy, reason)


def earlier(steps, version, generation):
    with steps.api_catalog() as pool:
        return Catalog(pool).earlier_version(
            steps.database.issuer, DEVELOPER, UUID(steps.service), str(uuid4()), generation, UUID(version)
        )


def test_somebody_can_ask_for_an_earlier_version(steps):
    first = steps.created["operation"]
    with pytest.raises(Conflict, match="is not online now"):
        earlier(steps, first, 1)
    second, _ = steps.released(SECOND, 1)
    for wrong in (second, str(uuid4())):
        with pytest.raises(Conflict, match="is not online now"):
            earlier(steps, wrong, 2)
    asked = earlier(steps, first, 2)
    assert (asked["kind"], asked["generation"], asked["dispatch_state"]) == ("release", 3, "held")
    seen = shown(steps.database, asked["operation_id"])
    assert (seen["version_of"], seen["trigger"], seen["requested_source_commit"]) == (first, None, FIRST)
    steps.begin(asked["operation_id"])
    steps.sql("SELECT catalog.reuse_build(%s)", asked["operation_id"])
    result = steps.prove(asked["operation_id"], steps.deploy(asked["operation_id"]))
    assert (result["app_commit"], result["generation"]) == (FIRST, 3)
    # The same version is online now, and a return is no version of its own.
    for wrong in (first, asked["operation_id"]):
        with pytest.raises(Conflict, match="is not online now"):
            earlier(steps, wrong, 3)
    assert earlier(steps, second, 3)["generation"] == 4


def test_an_earlier_version_that_is_not_healthy_gives_way_to_the_one_before_it(steps):
    second, _ = steps.released(SECOND, 1)
    asked = earlier(steps, steps.created["operation"], 2)["operation_id"]
    steps.begin(asked)
    steps.sql("SELECT catalog.reuse_build(%s)", asked)
    steps.deploy(asked)
    back = shown(steps.database, go_back(steps, asked)["operation_id"])
    assert (back["version_of"], back["trigger"], back["requested_source_commit"]) == (
        second,
        "return",
        SECOND,
    )


def switch(steps, enabled=True, who=DEVELOPER, service=None):
    with steps.api_catalog() as pool:
        return Catalog(pool).release_every_push(
            steps.database.issuer, who, UUID(service or steps.service), enabled
        )


def every_push(steps):
    with steps.api_catalog() as pool:
        return Catalog(pool).service(steps.database.issuer, DEVELOPER, UUID(steps.service))["every_push"]


def push(steps, commit):
    with steps.owner() as pool:
        return release_push(pool, steps.service, commit)


def test_every_push_is_released_once(steps):
    assert push(steps, SECOND) is None and every_push(steps) is False
    assert switch(steps) == switch(steps) == {"service_id": steps.service, "enabled": True}
    assert every_push(steps) is True
    # This commit is online already.
    assert push(steps, FIRST) is None
    asked = push(steps, SECOND)
    seen = shown(steps.database, asked["operation_id"])
    assert (seen["trigger"], seen["version_of"], seen["generation"]) == ("push", None, 2)
    row = steps.sql("SELECT issuer,subject FROM catalog.operations WHERE id=%s", asked["operation_id"])
    assert row == {"issuer": steps.database.issuer, "subject": DEVELOPER}
    with steps.owner() as pool:
        # It is under way, so nobody has to look at the branch. A newer push waits until it is finished.
        assert automatic(pool) == [] and push(steps, THIRD) is None
        close(steps.database, asked["operation_id"])
        [waiting] = automatic(pool)
    assert (waiting["repository"], waiting["branch"]) == ("tejas-ae/idp-example-app", "main")
    assert (waiting["seen_commit"], waiting["built_commit"]) == (SECOND, FIRST)
    # GitHub had no result for it. The same push is not tried again and again.
    assert push(steps, SECOND) is None
    assert push(steps, THIRD)["generation"] == 3


def test_a_commit_that_failed_its_test_run_is_not_tried_again(steps):
    release = request_change(steps.database, steps.service, source=None)["operation_id"]
    record(steps.database, release, "78", SECOND, None, BAD)
    close(steps.database, release, BAD)
    switch(steps)
    assert push(steps, SECOND) is None
    # An older commit that is pushed again is a new wish.
    assert push(steps, FIRST)["generation"] == 3


def test_after_the_way_back_the_bad_push_is_left_alone(steps):
    switch(steps)
    bad = push(steps, SECOND)["operation_id"]
    steps.begin(bad, SECOND)
    steps.build(bad, SECOND)
    steps.deploy(bad)
    back = go_back(steps, bad)["operation_id"]
    steps.begin(back)
    steps.sql("SELECT catalog.reuse_build(%s)", back)
    steps.prove(back, steps.deploy(back))
    assert push(steps, SECOND) is None
    assert push(steps, THIRD)["generation"] == 4


def test_the_automatic_releases_can_be_switched_off(steps):
    switch(steps)
    assert switch(steps, False)["enabled"] is False
    assert push(steps, SECOND) is None and every_push(steps) is False
    switch(steps)
    assert push(steps, SECOND)["generation"] == 2


def test_only_the_team_can_switch_them(steps):
    with pytest.raises(NotFound):
        switch(steps, who=OUTSIDER)
    with pytest.raises(Forbidden):
        switch(steps, who=READER)
    with steps.api_catalog() as pool:
        request = {"name": "plain", "team": "demo-team", "template": "python-http", "environment": "dev"}
        plain = Catalog(pool).create(steps.database.issuer, DEVELOPER, str(uuid4()), request)
    # The web service of the platform has no branch of its own.
    with pytest.raises(Conflict, match="does not support that change"):
        switch(steps, service=str(plain["service_id"]))
    request_change(steps.database, steps.service, kind="delete")
    with pytest.raises(Conflict, match="removal was already requested"):
        switch(steps)


def test_they_end_when_the_person_may_not_release_any_more(steps):
    switch(steps)
    steps.sql("UPDATE catalog.memberships SET role='reader' WHERE subject=%s RETURNING role", DEVELOPER)
    assert push(steps, SECOND) is None and every_push(steps) is False
    generation = steps.sql("SELECT generation FROM catalog.services WHERE id=%s", steps.service)
    assert generation == {"generation": 1}


@pytest.mark.parametrize("role", ["api", "worker", "release_worker", "dispatcher", "git_publisher"])
def test_only_the_operator_can_take_a_version_back(steps, unhealthy, role):
    for statement, values in [
        ("SELECT catalog.return_release(%s,'because')", [unhealthy]),
        ("SELECT catalog.reuse_build(%s)", [unhealthy]),
        ("SELECT catalog.release_push(%s,%s)", [steps.service, THIRD]),
        ("UPDATE catalog.automatic_releases SET enabled=%s", [True]),
        (
            "SELECT catalog.accept_service_change('a','b',%s,'12345678','release',1,NULL,'{}')",
            [steps.service],
        ),
    ]:
        with psycopg.connect(steps.database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
            c.execute(statement, values)
