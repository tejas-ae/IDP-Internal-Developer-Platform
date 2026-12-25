"""Retire a delivery branch on a real local Git server: the branch goes, its history stays."""

import subprocess

import pytest

from platform_core.git_delivery import GitStore

BRANCH = "delivery-check-0123456789ab"
ARCHIVE = "refs/tags/archive/" + BRANCH
AUTHOR = {
    "GIT_AUTHOR_NAME": "Delivery test",
    "GIT_AUTHOR_EMAIL": "delivery@example.invalid",
    "GIT_COMMITTER_NAME": "Delivery test",
    "GIT_COMMITTER_EMAIL": "delivery@example.invalid",
}


@pytest.fixture
def store(tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True)
    store = GitStore(tmp_path / "cache", BRANCH, str(remote))
    with store.locked():
        store.first = commit(store, "first")
        store.last = commit(store, "last", store.first)
        store.run("push", str(remote), store.last + ":refs/heads/" + BRANCH, store.first + ":refs/heads/main")
    # A later run starts with an empty cache.
    fresh = GitStore(tmp_path / "another-cache", BRANCH, str(remote))
    fresh.first, fresh.last, fresh.writer = store.first, store.last, store
    return fresh


def commit(store, message, *parents):
    tree = store.run("mktree", data="").stdout.strip()
    arguments = [part for parent in parents for part in ("-p", parent)]
    return store.run("commit-tree", tree, *arguments, data=message + "\n", env=AUTHOR).stdout.strip()


def refs(store):
    rows = store.run("ls-remote", store.remote).stdout.splitlines()
    return {name: value for value, name in (row.split("\t") for row in rows) if name != "HEAD"}


def test_the_branch_is_replaced_by_a_tag_with_the_whole_history(store):
    store.retire(store.last)
    assert store.retired_refs() == {"branch": None, "archive": store.last}
    assert refs(store) == {"refs/heads/main": store.first, ARCHIVE: store.last}
    store.run("fetch", store.remote, ARCHIVE)
    assert store.run("rev-list", "FETCH_HEAD").stdout.split() == [store.last, store.first]


def test_doing_it_again_changes_nothing(store):
    store.retire(store.last)
    before = refs(store)
    store.retire(store.last)
    assert refs(store) == before


def test_a_branch_that_moved_is_kept(store):
    with pytest.raises(RuntimeError, match="git_branch_or_archive_changed"):
        store.retire(store.first)
    assert refs(store) == {"refs/heads/main": store.first, "refs/heads/" + BRANCH: store.last}


def test_a_tag_for_another_commit_is_kept(store):
    store.writer.run("push", store.remote, store.first + ":" + ARCHIVE)
    before = refs(store)
    with pytest.raises(RuntimeError, match="git_branch_or_archive_changed"):
        store.retire(store.last)
    assert refs(store) == before


def test_a_missing_branch_without_an_archive_is_not_a_success(store):
    store.writer.run("push", store.remote, ":refs/heads/" + BRANCH)
    with pytest.raises(RuntimeError, match="git_branch_or_archive_changed"):
        store.retire(store.last)
    assert refs(store) == {"refs/heads/main": store.first}


@pytest.mark.parametrize("change", ["branch", "tag"])
def test_a_change_between_the_look_and_the_push_refuses_both_updates(store, change):
    look = store.head

    def moved():
        value = look()
        if change == "branch":
            newer = commit(store.writer, "newer", store.last)
            store.writer.run("push", store.remote, newer + ":refs/heads/" + BRANCH)
        else:
            store.writer.run("push", store.remote, store.first + ":" + ARCHIVE)
        return value

    store.head = moved
    store.retire(store.last)
    now = store.retired_refs()
    assert now["branch"] is not None
    assert now["archive"] == (None if change == "branch" else store.first)


def test_the_shared_delivery_branch_is_never_retired(tmp_path):
    shared = GitStore(tmp_path / "cache", "delivery-development", str(tmp_path / "remote.git"))
    with pytest.raises(ValueError, match="does not belong to one service"):
        shared.retire("a" * 40)
