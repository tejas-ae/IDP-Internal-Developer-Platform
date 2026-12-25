# ruff: noqa: F811
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest
from psycopg.errors import InsufficientPrivilege, RaiseException
from psycopg_pool import ConnectionPool
from test_build_catalog import builds, database, operation, selected  # noqa: F401

from platform_core.git_delivery import DeliveryCatalog, GitStore, branch_name, bundle, publish_desired

pytestmark = pytest.mark.integration
BRANCH = "delivery-check-0123456789ab"
IDENTITY = {"name": "Delivery test", "email": "delivery@example.invalid"}


@pytest.fixture
def delivery(database, selected, builds):
    builds.admit(selected["operation"], selected["proof"])
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("SELECT catalog.select_git_target(%s,%s)", (selected["operation"], BRANCH))
    with ConnectionPool(database.conninfo("git_publisher"), min_size=1, max_size=3) as pool:
        yield DeliveryCatalog(pool)


@pytest.fixture
def store(tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run(
        ["git", "init", "--bare", "--initial-branch=" + BRANCH, str(remote)], check=True, capture_output=True
    )
    store = GitStore(tmp_path / "cache", BRANCH, str(remote))
    with store.locked():
        tree = store.run("mktree", data="").stdout.strip()
        env = {
            "GIT_AUTHOR_NAME": IDENTITY["name"],
            "GIT_AUTHOR_EMAIL": IDENTITY["email"],
            "GIT_COMMITTER_NAME": IDENTITY["name"],
            "GIT_COMMITTER_EMAIL": IDENTITY["email"],
        }
        root = store.run("commit-tree", tree, data="Initialize delivery test\n", env=env).stdout.strip()
        store.run("push", str(remote), root + ":refs/heads/" + BRANCH)
    return store


def writer(database):
    with psycopg.connect(database.conninfo("owner")) as c:
        return c.execute("SELECT state FROM catalog.git_publications").fetchone()[0]


def test_a_slow_line_gets_more_time_than_a_local_step(tmp_path, monkeypatch):
    """A new cache fetches the whole history first. A deletion once stopped there after a minute."""
    allowed = {}

    def run(command, **options):
        allowed[command[6]] = options["timeout"]
        return subprocess.CompletedProcess(command, 0, "a" * 40, "")

    monkeypatch.setattr("platform_core.git_delivery.subprocess.run", run)
    assert GitStore(tmp_path, BRANCH).head() == "a" * 40
    assert allowed == {"fetch": 300, "rev-parse": 60}


def test_current_admitted_digest_is_published_once(database, selected, delivery, store):
    first = publish_desired(delivery, selected["operation"], store, IDENTITY)
    second = publish_desired(delivery, selected["operation"], store, IDENTITY)
    assert first == second
    assert first["state"] == "published"
    with store.locked():
        assert store.head() == first["candidate_commit"]
        release = json.loads(
            store.run(
                "show",
                first["candidate_commit"] + ":services/" + selected["proof"]["service_id"] + "/release.json",
            ).stdout
        )
        assert release["image_digest"] == selected["proof"]["image_digest"]
    with psycopg.connect(database.conninfo("owner")) as c:
        assert c.execute("SELECT count(*) FROM catalog.git_publications").fetchone() == (1,)
        assert c.execute("SELECT state FROM catalog.deployment_outbox").fetchone() == ("published",)
        assert c.execute("SELECT state FROM catalog.operations").fetchone() == ("accepted",)


@pytest.mark.parametrize("change", ["generation=2", "desired_state='absent'"])
def test_stale_intent_cannot_reserve_after_git_preparation(database, selected, delivery, store, change):
    original = store.prepare

    def change_intent(*args):
        candidate = original(*args)
        with psycopg.connect(database.conninfo("owner")) as c:
            c.execute("UPDATE catalog.services SET " + change)
        return candidate

    store.prepare = change_intent
    with pytest.raises(RaiseException, match="STALE_BUILD_OPERATION"):
        publish_desired(delivery, selected["operation"], store, IDENTITY)
    assert delivery.snapshot(selected["operation"])["publication"] is None


@pytest.mark.parametrize("change", ["generation=2", "desired_state='absent'"])
def test_unknown_write_blocks_new_intent_until_replay(database, selected, delivery, store, change):
    original = store.publish
    store.publish = lambda *_: None
    with pytest.raises(RuntimeError, match="git_writer_unresolved"):
        publish_desired(delivery, selected["operation"], store, IDENTITY)
    assert writer(database) == "writing"
    with (
        psycopg.connect(database.conninfo("owner")) as c,
        pytest.raises(RaiseException, match="GIT_WRITER_UNRESOLVED"),
    ):
        c.execute("UPDATE catalog.services SET " + change)
    store.publish = original
    assert publish_desired(delivery, selected["operation"], store, IDENTITY)["state"] == "published"
    with psycopg.connect(database.conninfo("owner")) as c:
        c.execute("UPDATE catalog.services SET " + change)


def test_accepted_push_lost_reply_adopts_original_candidate(database, selected, delivery, store):
    original = store.publish

    def accepted_then_lost(publication):
        original(publication)
        raise RuntimeError("injected_lost_reply")

    store.publish = accepted_then_lost
    with pytest.raises(RuntimeError, match="injected_lost_reply"):
        publish_desired(delivery, selected["operation"], store, IDENTITY)
    first = delivery.snapshot(selected["operation"])["publication"]
    assert first["state"] == "writing"
    store.publish = lambda *_: pytest.fail("Recovery must adopt without another write")
    recovered = publish_desired(delivery, selected["operation"], store, IDENTITY)
    assert recovered["candidate_commit"] == first["candidate_commit"]
    assert recovered["state"] == "published"


def test_competing_head_fences_delayed_old_push(database, selected, delivery, store):
    original = store.publish

    def advance_other_writer(publication):
        files = {"another-service.json": "{}\n"}
        commit = store.prepare(publication["expected_commit"], files, "Publish another service", IDENTITY)
        original(publication | {"candidate_commit": commit})

    store.publish = advance_other_writer
    result = publish_desired(delivery, selected["operation"], store, IDENTITY)
    assert result["state"] == "conflicted"
    with store.locked():
        before = store.head()
        original(result)
        assert store.head() == before
        assert not store.contains(result["candidate_commit"], before)


def test_lost_resolution_reply_and_concurrent_retries_do_not_republish(database, selected, delivery, store):
    original = delivery.resolve

    def committed_then_lost(*args):
        original(*args)
        raise RuntimeError("injected_resolution_lost")

    delivery.resolve = committed_then_lost
    with pytest.raises(RuntimeError, match="injected_resolution_lost"):
        publish_desired(delivery, selected["operation"], store, IDENTITY)
    delivery.resolve = original
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda _: publish_desired(delivery, selected["operation"], store, IDENTITY), range(2)
            )
        )
    assert results[0] == results[1]
    assert writer(database) == "published"


@pytest.mark.parametrize("role", ["api", "worker", "cloud_worker", "build_verifier"])
def test_other_runtime_roles_cannot_reserve_git(database, selected, delivery, role):
    with psycopg.connect(database.conninfo(role)) as c, pytest.raises(InsufficientPrivilege):
        c.execute(
            "SELECT catalog.reserve_git_publication(%s,%s,%s,%s)",
            (selected["operation"], "1" * 40, "2" * 40, "3" * 64),
        )


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE catalog.git_targets SET branch='delivery-development'",
        "UPDATE catalog.operations SET state='succeeded'",
        "DELETE FROM catalog.build_results",
        "SELECT catalog.select_git_target(NULL,'delivery-development')",
    ],
)
def test_publisher_cannot_change_target_admission_or_completion(database, delivery, statement):
    with psycopg.connect(database.conninfo("git_publisher")) as c, pytest.raises(InsufficientPrivilege):
        c.execute(statement)


@pytest.mark.parametrize("terminal", ["succeeded", "failed", "cancelled"])
def test_terminal_operation_is_blocked_while_writer_unresolved(database, selected, delivery, store, terminal):
    store.publish = lambda *_: None
    with pytest.raises(RuntimeError, match="git_writer_unresolved"):
        publish_desired(delivery, selected["operation"], store, IDENTITY)
    with (
        psycopg.connect(database.conninfo("owner")) as c,
        pytest.raises(RaiseException, match="GIT_WRITER_UNRESOLVED"),
    ):
        if terminal == "succeeded":
            c.execute("UPDATE catalog.operations SET state='running'")
        c.execute("UPDATE catalog.operations SET state=%s,finished_at=clock_timestamp()", (terminal,))


@pytest.mark.parametrize("branch", ["main", "../main", "delivery-check-not-hex", "refs/heads/main"])
def test_code_branch_cannot_be_selected(branch):
    with pytest.raises(ValueError):
        branch_name(branch)


def test_bundle_has_digest_identity_and_no_registry_account(selected):
    files = bundle(selected["proof"])
    deployment = next(json.loads(v) for k, v in files.items() if k.endswith("/deployment.json"))
    container = deployment["spec"]["template"]["spec"]["containers"][0]
    assert container["image"] == "service-image@" + selected["proof"]["image_digest"]
    assert (
        deployment["spec"]["template"]["metadata"]["annotations"]["idp.local/operation-id"]
        == selected["operation"]
    )
    assert not any("dkr.ecr" in value for value in files.values())
