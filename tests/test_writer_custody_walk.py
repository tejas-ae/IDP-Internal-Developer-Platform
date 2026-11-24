"""Offline graph cost/freshness checks; no account, process or live journal."""

import contextvars
import hashlib
import threading
from collections import Counter

import pytest

from platform_core import writer_custody_walk as walk
from platform_core.runner_contract import Rejected


class Node:
    def __init__(self, name, parents, calls, tick, path=None):
        self.name, self.parents, self.calls, self.tick = name, parents, calls, tick
        self.path = path
        self.pin = None if path is None else (path.stat().st_ino, hashlib.sha256(path.read_bytes()).digest())
        self.after = None

    @walk.custody_check
    def current(self):
        self.calls[self.name] += 1
        self.tick[0] += 0.25
        if self.path is not None:
            assert self.pin == (self.path.stat().st_ino, hashlib.sha256(self.path.read_bytes()).digest())
        for parent in self.parents:
            parent.current()
        if self.after:
            self.after()
        return {"name": self.name}


def graph(depth, monkeypatch, tmp_path=None):
    calls, tick = Counter(), [0.0]
    monkeypatch.setattr(walk.time, "monotonic", lambda: tick[0])
    path = None
    if tmp_path is not None:
        path = tmp_path / "retained.json"
        path.write_bytes(b"original retained bytes")
    nodes = [Node("root", [], calls, tick, path)]
    for i in range(depth):
        # Preparation, replacement and acknowledgment each reach the same owner.
        nodes.append(Node(str(i), [nodes[-1]] * 3, calls, tick))
    return nodes, calls, tick


def test_seven_level_shared_ancestry_is_linear_in_checks_not_routes(monkeypatch):
    nodes, calls, tick = graph(7, monkeypatch)
    result = nodes[-1].current()
    assert result == {"name": "6"}
    assert len(calls) == 8 and set(calls.values()) == {2}
    assert tick[0] == 4.0 < walk.MAX_SECONDS
    # The old uncached call graph expands 3 branches per level: 3,280 visits.
    assert sum(3**i for i in range(8)) * 0.25 == 820.0
    calls.clear()
    nodes[-1].current()
    assert set(calls.values()) == {2}  # A separate call has two fresh walks again.


@pytest.mark.parametrize("fault", ["bytes", "same_byte_replacement", "closed_owner"])
def test_mutation_after_first_walk_is_rejected_before_return(monkeypatch, tmp_path, fault):
    nodes, calls, tick = graph(7, monkeypatch, tmp_path)
    original = nodes[0].path

    def changed():
        nodes[-1].after = None
        if fault == "bytes":
            original.write_bytes(b"changed retained bytes")
        elif fault == "same_byte_replacement":
            replacement = original.with_suffix(".next")
            replacement.write_bytes(original.read_bytes())
            replacement.replace(original)
        else:
            nodes[0].pin = None

    nodes[-1].after = changed
    with pytest.raises(AssertionError):
        nodes[-1].current()
    assert walk._ACTIVE.get() is None


def test_changed_file_on_next_call_cannot_reuse_a_previous_observation(monkeypatch, tmp_path):
    nodes, _, _ = graph(7, monkeypatch, tmp_path)
    nodes[-1].current()
    nodes[0].path.write_bytes(b"later change")
    with pytest.raises(AssertionError):
        nodes[-1].current()


def test_cycle_refuses_and_does_not_leave_a_validation_context(monkeypatch):
    nodes, _, _ = graph(1, monkeypatch)
    nodes[0].parents = [nodes[-1]]
    with pytest.raises(Rejected, match="custody_cycle"):
        nodes[-1].current()
    assert walk._ACTIVE.get() is None


def test_original_deadline_is_not_renewed_for_second_walk(monkeypatch):
    nodes, _, tick = graph(7, monkeypatch)
    nodes[-1].after = lambda: tick.__setitem__(0, tick[0] + 12)
    with pytest.raises(Rejected, match="deadline_or_thread"):
        nodes[-1].current()
    assert walk._ACTIVE.get() is None


def test_clock_reversal_refuses(monkeypatch):
    nodes, _, tick = graph(1, monkeypatch)
    nodes[-1].after = lambda: tick.__setitem__(0, -1)
    with pytest.raises(Rejected, match="deadline_or_thread"):
        nodes[-1].current()


def test_context_copied_to_another_thread_cannot_reuse_validation(monkeypatch):
    nodes, _, _ = graph(1, monkeypatch)
    failures = []

    def cross_thread():
        context = contextvars.copy_context()

        def run():
            try:
                context.run(nodes[0].current)
            except Rejected as error:
                failures.append(str(error))

        thread = threading.Thread(target=run)
        thread.start()
        thread.join(2)
        assert not thread.is_alive()

    nodes[-1].after = cross_thread
    nodes[-1].current()
    assert failures == ["writer_custody_walk_deadline_or_thread"] * 2


def test_same_thread_copied_context_cannot_outlive_its_walk(monkeypatch):
    nodes, _, _ = graph(1, monkeypatch)
    contexts = []
    nodes[-1].after = lambda: contexts.append(contextvars.copy_context())
    nodes[-1].current()

    for context in contexts:
        with pytest.raises(Rejected, match="deadline_or_thread"):
            context.run(nodes[0].current)


def test_changed_graph_between_walks_is_rejected(monkeypatch):
    nodes, _, _ = graph(2, monkeypatch)
    nodes[-1].after = lambda: nodes[-1].parents.clear()
    with pytest.raises(Rejected, match="graph_changed"):
        nodes[-1].current()


def test_callers_cannot_mutate_a_shared_cached_result(monkeypatch):
    tick = [0.0]
    monkeypatch.setattr(walk.time, "monotonic", lambda: tick[0])

    class Review:
        @walk.custody_check
        def parent(self):
            return {"original": True}

        @walk.custody_check
        def current(self):
            row = self.parent()
            row["original"] = False
            assert self.parent() == {"original": True}

    Review().current()


def test_bounded_graph_refuses_before_unbounded_validation(monkeypatch):
    nodes, _, _ = graph(3, monkeypatch)
    monkeypatch.setattr(walk, "MAX_NODES", 2)
    with pytest.raises(Rejected, match="walk_bound"):
        nodes[-1].current()


def test_local_reads_are_shared_only_within_each_fresh_walk(tmp_path):
    file = tmp_path / "claim.json"
    file.write_text("original")
    calls = []

    class Review:
        @walk.custody_read
        def record(self):
            calls.append(file.read_text())
            return {"claim": calls[-1]}

        @walk.custody_check
        def snapshot(self):
            first = self.record()
            first["claim"] = "caller change"
            return self.record()

    review = Review()
    assert review.snapshot() == {"claim": "original"}
    assert calls == ["original", "original"]
    file.write_text("changed")
    assert review.record() == {"claim": "changed"}
    assert review.snapshot() == {"claim": "changed"}
    assert calls == ["original", "original", "changed", "changed", "changed"]


@pytest.mark.parametrize("change", ["same_size_bytes", "same_bytes_new_inode", "parent_alias"])
def test_held_file_walk_revalidates_content_and_canonical_name(tmp_path, change):
    from platform_core.writer_unsent_recovery import UnsentBindingRecoveryReview

    root = tmp_path.resolve()
    folder = root / "history"
    folder.mkdir(mode=0o700)
    path = folder / "claim.json"
    original = b'{"claim":"consumed"}'
    path.write_bytes(original)
    path.chmod(0o600)
    review = UnsentBindingRecoveryReview(root, root, "a" * 64)
    try:
        review._open(path, review._pin(path.lstat(), original))
        review._read_held_files()
        assert review._json(path) == {"claim": "consumed"}
        if change == "same_size_bytes":
            path.write_bytes(b'{"claim":"replaced"}')
        elif change == "same_bytes_new_inode":
            replacement = folder / "next.json"
            replacement.write_bytes(original)
            replacement.chmod(0o600)
            replacement.replace(path)
        else:
            moved = folder.with_name("moved")
            folder.rename(moved)
            folder.symlink_to(moved, target_is_directory=True)
        with pytest.raises(Rejected, match=r"unsent_recovery_(file_changed|canonical_path|regular_file)"):
            review._read_held_files()
    finally:
        review.close()
