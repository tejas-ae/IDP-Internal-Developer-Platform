"""Charge local preparation to the publisher's existing bootstrap-fetch clock.

The verified holding-step start is a conservative origin: it precedes fetcher
startup. Re-observation cannot renew this clock. This grants no send authority.
"""

import time
from datetime import datetime, timedelta

from platform_core.deletion_inventory import checksum, require

PROFILE_FETCH_SECONDS = 120


class PublisherBootstrapDeadline:
    def __init__(self, selection_scope, started_at, clock, *, monotonic=None):
        self.selection_scope, self.started_at = selection_scope, started_at
        self.clock, self.monotonic = clock, monotonic or time.monotonic
        self.origin = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
        now, tick = clock(), self.monotonic()
        require(
            self.origin.tzinfo is not None
            and now.tzinfo is not None
            and self.origin <= now + timedelta(seconds=5),
            "publisher_bootstrap_clock",
        )
        remaining = min(
            PROFILE_FETCH_SECONDS,
            (self.origin + timedelta(seconds=PROFILE_FETCH_SECONDS) - now).total_seconds(),
        )
        self.deadline = tick + remaining
        self.last_wall, self.last_tick = now, tick
        self._original = (selection_scope, started_at, self.origin, clock, self.monotonic, self.deadline)
        self.scope = checksum(
            dict(selection_scope=selection_scope, started_at=started_at, seconds=PROFILE_FETCH_SECONDS)
        )
        self.remaining(selection_scope)

    def remaining(self, selection_scope):
        require(
            (self.selection_scope, self.started_at, self.origin, self.clock, self.monotonic, self.deadline)
            == self._original
            and selection_scope == self.selection_scope
            and self.scope
            == checksum(
                dict(
                    selection_scope=selection_scope, started_at=self.started_at, seconds=PROFILE_FETCH_SECONDS
                )
            ),
            "publisher_bootstrap_selection_changed",
        )
        now, tick = self.clock(), self.monotonic()
        require(now >= self.last_wall and tick >= self.last_tick, "publisher_bootstrap_clock")
        self.last_wall, self.last_tick = now, tick
        remaining = min(
            self.deadline - tick,
            (self.origin + timedelta(seconds=PROFILE_FETCH_SECONDS) - now).total_seconds(),
        )
        require(remaining > 0, "publisher_bootstrap_preparation_expired")
        return remaining
