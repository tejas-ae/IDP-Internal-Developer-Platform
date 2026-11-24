"""Validate shared retained ancestry without expanding every route to a parent.

Only synchronous, read-only custody checks use this decorator. Each outer call
performs two fresh graph walks. Shared checks run once per walk; nothing survives
the call, and no context may be held across a send, write or native observation.
This is validation work, never an execution lease or a source of authority.
"""

import threading
import time
from contextvars import ContextVar
from copy import deepcopy
from functools import wraps

from platform_core.deletion_inventory import require

_ACTIVE = ContextVar("writer_custody_walk", default=None)
MAX_SECONDS = 15
MAX_NODES = 4096
MAX_DEPTH = 256


class _Walk:
    def __init__(self, started):
        self.started = started
        self.thread = threading.get_ident()
        self.closed = False
        self.values = {}
        self.pending = set()
        self.owners = []

    def budget(self):
        elapsed = time.monotonic() - self.started
        require(
            not self.closed and threading.get_ident() == self.thread and 0 <= elapsed <= MAX_SECONDS,
            "writer_custody_walk_deadline_or_thread",
        )

    def check(self, function, owner, args, kwargs):
        self.budget()
        key = function, id(owner), tuple(map(id, args)), tuple(sorted((k, id(v)) for k, v in kwargs.items()))
        require(key not in self.pending, "writer_custody_cycle")
        if key in self.values:
            return deepcopy(self.values[key])
        require(
            len(self.values) + len(self.pending) < MAX_NODES and len(self.pending) < MAX_DEPTH,
            "writer_custody_walk_bound",
        )
        # Strong references prevent object-id reuse while this walk is active.
        self.owners.append((owner, args, kwargs))
        self.pending.add(key)
        try:
            result = function(owner, *args, **kwargs)
            self.budget()
            self.values[key] = deepcopy(result)
            return result
        finally:
            self.pending.remove(key)


def custody_read(function):
    """Share a local read only inside a caller's fresh custody walk."""

    @wraps(function)
    def checked(owner, *args, **kwargs):
        active = _ACTIVE.get()
        if active is None:
            return function(owner, *args, **kwargs)
        return active.check(function, owner, args, kwargs)

    return checked


def custody_check(function):
    """Coalesce repeated pure checks, then validate the graph afresh on return."""

    @wraps(function)
    def checked(owner, *args, **kwargs):
        active = _ACTIVE.get()
        if active is not None:
            return active.check(function, owner, args, kwargs)
        started = time.monotonic()
        first = _Walk(started)
        second = None
        token = _ACTIVE.set(first)
        try:
            first.check(function, owner, args, kwargs)
            first.closed = True
            second = _Walk(started)  # Same deadline; neither the clock nor any authority is renewed.
            _ACTIVE.set(second)
            result = second.check(function, owner, args, kwargs)
            require(set(first.values) == set(second.values), "writer_custody_graph_changed")
            require(first.values == second.values, "writer_custody_result_changed")
            second.budget()
            return result
        finally:
            first.closed = True
            if second is not None:
                second.closed = True
            _ACTIVE.reset(token)

    return checked
