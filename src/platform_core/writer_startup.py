"""One conservative startup window for one original holder identity.

Legacy orchestration starts this window before dispatching the required Secret.
Explicit release-gate orchestration instead charges an authenticated native
process-start timestamp, including time already spent running. It never starts
a holder, creates an action or interrupts arbitrary blocking code; callers must
clamp their own waits and check again after each operation. The later session
lifetime is separate.
"""

import math
import re
import threading
import time
from contextlib import contextmanager
from copy import deepcopy
from datetime import UTC, datetime

from platform_core.delete_guard import canonical_uuid, validate_binding, validate_snapshot
from platform_core.deletion_inventory import checksum, require


def _positive(value):
    return type(value) in {int, float} and math.isfinite(value) and value > 0


class HolderStartupBudget:
    """A single attempt, bound to the original action and selected Pod pins.

    Preparing the object grants no authority. Start only after the real Pending
    Pod has been independently selected, before its required Secret can release
    the process. Completion belongs after the runner's TLS/token authentication,
    not merely after writing a startup marker into the local pipe.
    Expiry, a changed selection or an invalid transition permanently refuses.
    """

    def __init__(self, binding, selected, guard, *, clock=None, monotonic=None, preserved_replacement=None):
        validate_binding(binding)
        require(
            binding["evidence_mode"] == "aws" and binding["step"] == "writers_fenced",
            "holder_startup_original_action",
        )
        require(callable(guard), "holder_startup_original_guard")
        self.binding, self.selected = deepcopy(binding), deepcopy(selected)
        self.guard = self._original_guard = guard
        self.preserved_replacement = self._original_preserved_replacement = preserved_replacement
        self.clock = self._original_clock = clock or (lambda: datetime.now(UTC))
        self.monotonic = self._original_monotonic = monotonic or time.monotonic
        require(callable(self.clock) and callable(self.monotonic), "holder_startup_clock_sources")
        self._selection()
        self.scope = self._original_scope = checksum({"binding": self.binding, "selected": self.selected})
        self._lock = threading.RLock()
        self._state = "prepared"
        self._wall = self._tick = self._last_wall = self._last_tick = None

    def __repr__(self):
        return f"HolderStartupBudget(state={self.state}, seconds=60, grants=0)"

    @property
    def state(self):
        with self._lock:
            return self._state

    @property
    def seconds(self):
        return 60

    def _selection(self):
        s = self.selected
        require(
            isinstance(s, dict) and set(s) == {"context", "namespace", "service_account", "pod"},
            "holder_startup_original_selection",
        )
        context = s["context"]
        namespace = "idp-run-" + self.binding["service_id"].replace("-", "")
        pod_name = "writer-holder-" + self.binding["action_id"]
        if self.preserved_replacement is not None:
            from platform_core.holder_acknowledged_replacement import AcknowledgedSuccessorReplacement

            replacement = self.preserved_replacement
            require(
                type(replacement) is AcknowledgedSuccessorReplacement
                and replacement.parent.binding == self.binding
                and replacement.parent.plan.catalog.guard == self.guard,
                "holder_startup_distinct_recovery_lineage",
            )
            pod_name, _ = replacement.distinct_names()
        require(
            isinstance(context, dict)
            and set(context) == {"issuer", "namespace", "service_account_uid", "pod_name", "pod_uid"}
            and context["namespace"] == namespace
            and context["pod_name"] == pod_name
            and isinstance(context["issuer"], str)
            and re.fullmatch(
                r"https://oidc\.eks\.us-east-1\.amazonaws\.com/id/[A-Za-z0-9]{32}", context["issuer"]
            ),
            "holder_startup_original_context",
        )
        for key, kind, name, ns in (
            ("namespace", "Namespace", namespace, None),
            ("service_account", "ServiceAccount", "terraform", namespace),
            ("pod", "Pod", pod_name, namespace),
        ):
            pin = s[key]
            require(
                isinstance(pin, dict)
                and set(pin) == {"kind", "name", "namespace", "uid", "definition_sha256"}
                and pin["kind"] == kind
                and pin["name"] == name
                and pin["namespace"] == ns
                and canonical_uuid(pin["uid"])
                and isinstance(pin["definition_sha256"], str)
                and re.fullmatch(r"[a-f0-9]{64}", pin["definition_sha256"]),
                "holder_startup_original_pin",
            )
        require(
            context["pod_uid"] == s["pod"]["uid"]
            and context["service_account_uid"] == s["service_account"]["uid"],
            "holder_startup_consistent_identity",
        )

    def _current(self):
        require(
            self.scope
            == self._original_scope
            == checksum({"binding": self.binding, "selected": self.selected})
            and self.preserved_replacement is self._original_preserved_replacement
            and self.guard is self._original_guard
            and self.clock is self._original_clock
            and self.monotonic is self._original_monotonic,
            "holder_startup_selection_changed",
        )

    @contextmanager
    def _attempt(self):
        with self._lock:
            try:
                require(self.state != "failed", "holder_startup_failed_no_retry")
                self._current()
                yield
            except BaseException:
                self.fail()
                raise

    def _now(self):
        now, tick = self.clock(), self.monotonic()
        require(
            isinstance(now, datetime)
            and now.tzinfo is not None
            and now.utcoffset() is not None
            and type(tick) in {int, float}
            and math.isfinite(tick)
            and (self._last_wall is None or now >= self._last_wall)
            and (self._last_tick is None or tick >= self._last_tick),
            "holder_startup_clock",
        )
        self._last_wall, self._last_tick = now, tick
        return now, tick

    def start(self, *, started_at=None):
        with self._attempt():
            require(self.state == "prepared", "holder_startup_already_started")
            self._state = "active"
            # Include the guard's own read time rather than releasing a new window
            # after it. Legacy callers dispatch the required Secret afterward;
            # explicit release callers supply the already-observed process start.
            self._wall, self._tick = self._now()
            if started_at is not None:
                require(
                    isinstance(started_at, datetime)
                    and started_at.tzinfo is not None
                    and started_at.utcoffset() is not None,
                    "holder_startup_observed_start_time",
                )
                elapsed = (self._wall - started_at).total_seconds()
                require(0 <= elapsed < 60, "holder_startup_observed_start_expired_or_future")
                # Charge time already spent running; observation grants no new minute.
                self._wall = started_at
                self._tick -= elapsed
            snapshot = self.guard(deepcopy(self.binding))
            now, _ = self._now()
            validate_snapshot(self.binding, snapshot, now)
            self.remaining()
            return self

    def remaining(self):
        with self._attempt():
            require(self.state == "active", "holder_startup_active_window_required")
            now, tick = self._now()
            left = min(60 - (now - self._wall).total_seconds(), 60 - (tick - self._tick))
            require(0 < left <= 60, "holder_startup_deadline")
            return left

    def limit(self, seconds):
        with self._attempt():
            require(_positive(seconds), "holder_startup_wait_limit")
            require(self.state in {"prepared", "active", "completed"}, "holder_startup_state")
            return min(seconds, self.remaining()) if self.state == "active" else seconds

    def match(self, binding, selected):
        with self._attempt():
            require(binding == self.binding and selected == self.selected, "holder_startup_scope_mismatch")
            return self

    def complete(self):
        with self._attempt():
            self.remaining()
            self._state = "completed"
            return self

    def fail(self):
        with self._lock:
            self._state = "failed"

    def expire(self):
        """Atomically expire an active attempt; a completed startup stays complete."""
        with self._lock:
            if self._state != "active":
                return False
            self._state = "failed"
            return True
