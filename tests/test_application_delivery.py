# ruff: noqa: F811
import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from uuid import uuid4

import httpx
import psycopg
import pytest
from psycopg.errors import InsufficientPrivilege, RaiseException
from psycopg_pool import ConnectionPool
from test_build_catalog import builds, database, operation, selected  # noqa: F401
from test_git_delivery import delivery, store  # noqa: F401

from platform_core.application_delivery import (
    WRITE_ID,
    ApplicationApi,
    ApplicationCatalog,
    observation,
    publish_application,
    publish_until_applied,
    publisher_role,
    select_manifest,
    write_patch,
)
from platform_core.cloud_delivery import application
from platform_core.git_delivery import publish_desired

pytestmark = pytest.mark.integration


class Api:
    def __init__(self, anchor):
        self.value = deepcopy(anchor)
        self.name = anchor["metadata"]["name"]
        self.writes = 0

    def read(self):
        return deepcopy(self.value)

    def patch(self, patch):
        if self.value is None:
            return False
        metadata = self.value["metadata"]
        if [metadata["uid"], metadata["resourceVersion"]] != [x["value"] for x in patch[:2]]:
            return False
        self.value["metadata"]["annotations"] = deepcopy(patch[2]["value"])
        self.value["spec"] = deepcopy(patch[3]["value"])
        self.value["metadata"]["resourceVersion"] = "opaque-" + uuid4().hex
        self.writes += 1
        return True


@pytest.fixture
def configured(database, selected, delivery, store):
    publish_desired(
        delivery, selected["operation"], store, {"name": "Application test", "email": "test@example.invalid"}
    )
    snapshot = delivery.snapshot(selected["operation"])
    anchor = application(snapshot, "123456789012")
    anchor["spec"].pop("syncPolicy")
    anchor["metadata"].update(uid=str(uuid4()), resourceVersion="opaque-initial")
    uid, manifest = select_manifest(snapshot, "123456789012", anchor)
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute(
            "SELECT catalog.select_application(%s,%s,%s::jsonb)",
            (selected["operation"], uid, json.dumps(manifest)),
        )
    return {"operation": selected["operation"], "uid": uid, "manifest": manifest, "anchor": anchor}


@pytest.fixture
def apps(database, configured):
    with ConnectionPool(database.conninfo("app_publisher"), min_size=1, max_size=3) as pool:
        yield ApplicationCatalog(pool)


@pytest.fixture
def api(configured):
    return Api(configured["anchor"])


def test_one_pinned_write_and_duplicate_recovery(database, configured, apps, api):
    op = configured["operation"]
    first = publish_application(apps, op, api)
    second = publish_application(apps, op, api)
    assert first == second and first["state"] == "applied" and api.writes == 1
    assert (
        api.value["spec"]["source"]["targetRevision"]
        == configured["manifest"]["spec"]["source"]["targetRevision"]
    )
    assert len(api.value["spec"]["source"]["targetRevision"]) == 40
    with psycopg.connect(database.conninfo("owner")) as c:
        assert c.execute("SELECT count(*) FROM catalog.application_writes").fetchone() == (1,)
        assert c.execute("SELECT state FROM catalog.operations").fetchone() == ("accepted",)
        assert c.execute("SELECT observed_health FROM catalog.services").fetchone() == ("unknown",)


@pytest.mark.parametrize("times", [2, 5])
def test_a_write_next_to_argo_cd_starts_again_from_the_newer_object(configured, apps, api, times):
    """Argo CD notes the state of the application at the moment between our look and our write."""
    send, left = api.patch, [times]

    def patch(change):
        if left[0]:
            left[0] -= 1
            api.value["metadata"]["resourceVersion"] = "argo-" + uuid4().hex
        return send(change)

    api.patch = patch
    if times == 5:
        with pytest.raises(RuntimeError, match="reconcile_original_application_write"):
            publish_until_applied(apps, configured["operation"], api)
        assert api.writes == 0
    else:
        assert publish_until_applied(apps, configured["operation"], api)["state"] == "applied"
        assert api.writes == 1


def test_accepted_patch_with_lost_reply_adopts_without_another_write(configured, apps, api):
    send = api.patch

    def lost_reply(patch):
        assert send(patch)
        raise httpx.ReadTimeout("injected reply loss")

    api.patch = lost_reply
    with pytest.raises(httpx.ReadTimeout):
        publish_application(apps, configured["operation"], api)
    original = apps.snapshot(configured["operation"])["write"]
    assert original["state"] == "writing"
    api.patch = lambda *_: pytest.fail("Readback must adopt the accepted write")
    recovered = publish_application(apps, configured["operation"], api)
    assert recovered["id"] == original["id"] and recovered["state"] == "applied" and api.writes == 1


@pytest.mark.parametrize("change", ["generation=2", "desired_state='absent'"])
def test_uncertain_absence_of_write_blocks_intent_until_retry(database, configured, apps, api, change):
    send = api.patch
    api.patch = lambda *_: None
    with pytest.raises(RaiseException, match="APPLICATION_WRITER_UNRESOLVED"):
        publish_application(apps, configured["operation"], api)
    with (
        psycopg.connect(database.conninfo("owner")) as c,
        pytest.raises(RaiseException, match="APPLICATION_WRITER_UNRESOLVED"),
    ):
        c.execute("UPDATE catalog.services SET " + change)
    api.patch = send
    assert publish_application(apps, configured["operation"], api)["state"] == "applied"
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("UPDATE catalog.services SET " + change)


@pytest.mark.parametrize("terminal", ["succeeded", "failed", "cancelled"])
def test_unresolved_write_blocks_terminal_transition(database, configured, apps, api, terminal):
    apps.reserve(configured["operation"], configured["uid"], "opaque-initial")
    with (
        psycopg.connect(database.conninfo("owner")) as c,
        pytest.raises(RaiseException, match="APPLICATION_WRITER_UNRESOLVED"),
    ):
        if terminal == "succeeded":
            c.execute("UPDATE catalog.operations SET state='running'")
        c.execute("UPDATE catalog.operations SET state=%s,finished_at=clock_timestamp()", (terminal,))


@pytest.mark.parametrize("change", ["generation=2", "desired_state='absent'", "terminal"])
def test_current_intent_is_rechecked_after_network_read(database, configured, apps, api, change):
    read = api.read

    def change_intent():
        value = read()
        with psycopg.connect(database.conninfo("owner")) as c:
            if change == "terminal":
                c.execute("UPDATE catalog.operations SET state='failed',finished_at=clock_timestamp()")
            else:
                c.execute("UPDATE catalog.services SET " + change)
        return value

    api.read = change_intent
    with pytest.raises(RaiseException, match="STALE_BUILD_OPERATION"):
        publish_application(apps, configured["operation"], api)
    assert api.writes == 0 and apps.snapshot(configured["operation"])["write"] is None


def test_changed_version_fences_delayed_patch_and_allows_a_new_attempt(configured, apps, api):
    op = configured["operation"]
    original = apps.reserve(op, configured["uid"], "opaque-initial")
    delayed = write_patch(apps.snapshot(op), original)
    api.value["metadata"]["resourceVersion"] = "opaque-competing-status"
    conflict = publish_application(apps, op, api)
    assert conflict["state"] == "conflicted" and api.writes == 0
    assert api.patch(delayed) is False
    current = publish_application(apps, op, api)
    assert current["state"] == "applied" and current["id"] != original["id"]
    assert api.patch(delayed) is False and api.writes == 1


@pytest.mark.parametrize("replacement", [False, True])
def test_deleted_anchor_or_reused_name_cannot_receive_delayed_patch(
    database, configured, apps, api, replacement
):
    op = configured["operation"]
    original = apps.reserve(op, configured["uid"], "opaque-initial")
    delayed = write_patch(apps.snapshot(op), original)
    if replacement:
        api.value["metadata"]["uid"] = str(uuid4())
        # Even an equal version string cannot bypass the old UID condition.
    else:
        api.value = None
    assert publish_application(apps, op, api)["state"] == "conflicted"
    assert api.patch(delayed) is False and api.writes == 0
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("UPDATE catalog.services SET desired_state='absent'")


def test_resolution_reply_loss_is_safe_for_concurrent_replays(configured, apps, api):
    resolve = apps.resolve

    def committed_then_lost(*args):
        resolve(*args)
        raise RuntimeError("injected committed resolution reply loss")

    apps.resolve = committed_then_lost
    with pytest.raises(RuntimeError, match="injected committed"):
        publish_application(apps, configured["operation"], api)
    apps.resolve = resolve
    with ThreadPoolExecutor(max_workers=3) as executor:
        results = list(
            executor.map(lambda _: publish_application(apps, configured["operation"], api), range(3))
        )
    assert results[0] == results[1] == results[2] and api.writes == 1


def test_concurrent_reservations_share_one_unresolved_write(configured, apps):
    with ThreadPoolExecutor(max_workers=3) as executor:
        results = list(
            executor.map(
                lambda _: apps.reserve(configured["operation"], configured["uid"], "opaque-initial"), range(3)
            )
        )
    assert results[0] == results[1] == results[2]


@pytest.mark.parametrize("bad", [{}, {"metadata": {}}, "unavailable", False])
def test_malformed_read_is_not_absence_or_fencing(configured, apps, bad):
    write = apps.reserve(configured["operation"], configured["uid"], "opaque-initial")
    with pytest.raises(RaiseException, match="INVALID_APPLICATION_OBSERVATION"):
        apps.resolve(write["id"], bad)
    assert apps.snapshot(configured["operation"])["write"]["state"] == "writing"


@pytest.mark.parametrize("field", ["spec", "marker", "owner", "deleting", "release"])
def test_changed_object_without_exact_release_is_conflicted(configured, apps, api, field):
    op = configured["operation"]
    pending = apps.reserve(op, configured["uid"], "opaque-initial")
    assert api.patch(write_patch(apps.snapshot(op), pending))
    if field == "spec":
        api.value["spec"]["source"]["targetRevision"] = "a" * 40
    elif field == "marker":
        api.value["metadata"]["annotations"][WRITE_ID] = str(uuid4())
    elif field == "owner":
        api.value["metadata"]["labels"]["idp.local/owner"] = "other"
    elif field == "deleting":
        api.value["metadata"]["deletionTimestamp"] = "2026-10-16T00:00:00Z"
    else:
        api.value["metadata"]["annotations"]["idp.local/generation"] = "2"
    assert publish_application(apps, op, api)["state"] == "conflicted"


@pytest.mark.parametrize(
    "role", ["api", "dispatcher", "worker", "cloud_worker", "build_verifier", "git_publisher"]
)
def test_other_roles_cannot_reserve_or_resolve(database, configured, role):
    for statement, params in [
        (
            "SELECT catalog.reserve_application_write(%s,%s,%s)",
            (configured["operation"], configured["uid"], "v"),
        ),
        ("SELECT catalog.resolve_application_write(%s,'null')", (str(uuid4()),)),
    ]:
        with psycopg.connect(database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
            c.execute(statement, params)


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE catalog.services SET generation=2",
        "UPDATE catalog.operations SET state='succeeded'",
        "DELETE FROM catalog.application_writes",
        "UPDATE catalog.application_selections SET anchor_uid='other'",
        "SELECT catalog.select_application(NULL,'uid','{}')",
    ],
)
def test_publisher_cannot_change_intent_selection_history_or_completion(database, configured, statement):
    with psycopg.connect(database.conninfo("app_publisher")) as c, pytest.raises(InsufficientPrivilege):
        c.execute(statement)


def test_publisher_rbac_has_only_named_read_and_patch(configured):
    role, binding = publisher_role(configured["manifest"]["metadata"]["name"][4:], "idp-app-test")
    assert role["rules"] == [
        {
            "apiGroups": ["argoproj.io"],
            "resources": ["applications"],
            "resourceNames": [configured["manifest"]["metadata"]["name"]],
            "verbs": ["get", "patch"],
        }
    ]
    assert binding["subjects"][0]["namespace"] == "argocd"


@pytest.mark.parametrize("status", [401, 403, 500, 302])
def test_http_read_failure_does_not_mean_missing_anchor(configured, status):
    with httpx.Client(
        base_url="https://kube.example.invalid",
        transport=httpx.MockTransport(lambda _: httpx.Response(status)),
    ) as client:
        api = ApplicationApi(client, configured["manifest"]["metadata"]["name"][4:])
        with pytest.raises(RuntimeError, match="keep_writer_blocked"):
            api.read()


def test_status_and_private_diagnostics_are_not_catalog_observations(configured):
    value = configured["anchor"] | {"status": {"errors": ["private-error-marker"]}}
    value["metadata"]["managedFields"] = [{"private-marker": "ignored"}]
    recorded = observation(value, value["metadata"]["name"])
    assert "private" not in json.dumps(recorded)
