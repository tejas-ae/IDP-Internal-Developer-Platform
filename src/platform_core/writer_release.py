"""Bound Kubernetes release latency separately from original holder authentication.

Only trusted operator code supplies authenticated native Pod observations. This
component creates no resource, issues no token and cannot restart an attempt.
"""

import math
import threading
from copy import deepcopy
from datetime import datetime, timedelta

from platform_core.delete_guard import validate_snapshot
from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.runner_contract import Rejected
from platform_core.writer_startup import HolderStartupBudget


class HolderReleaseGate:
    def __init__(self, startup, *, seconds=240):
        require(
            isinstance(startup, HolderStartupBudget) and startup.state == "prepared",
            "holder_release_prepared_original_startup",
        )
        require(type(seconds) is int and 60 <= seconds <= 300, "holder_release_bound")
        self.startup = self._original_startup = startup
        self.seconds = self._original_seconds = seconds
        self.binding, self.selected = deepcopy(startup.binding), deepcopy(startup.selected)
        self.scope = checksum({"startup": startup.scope, "seconds": seconds})
        self._scope = self.scope
        self._state = "prepared"
        self._wall = self._tick = self._last_wall = self._last_tick = None
        self._lock = threading.RLock()

    def __repr__(self):
        return f"HolderReleaseGate(state={self.state}, writes=0)"

    @property
    def state(self):
        with self._lock:
            if self.startup.state == "failed":
                return "failed"
            if self._state == "authenticating" and self.startup.state == "completed":
                return "completed"
            return self._state

    def _current(self):
        require(self._state != "failed", "holder_release_failed_no_retry")
        require(
            self.startup is self._original_startup
            and self.seconds == self._original_seconds
            and self.scope
            == self._scope
            == checksum({"startup": self.startup.scope, "seconds": self.seconds}),
            "holder_release_scope_changed",
        )
        self.startup.match(self.binding, self.selected)

    def _now(self):
        wall, tick = self.startup.clock(), self.startup.monotonic()
        require(
            isinstance(wall, datetime)
            and wall.tzinfo is not None
            and wall.utcoffset() is not None
            and type(tick) in {int, float}
            and math.isfinite(tick)
            and (self._last_wall is None or wall >= self._last_wall)
            and (self._last_tick is None or tick >= self._last_tick),
            "holder_release_clock",
        )
        self._last_wall, self._last_tick = wall, tick
        return wall, tick

    def _failed(self):
        self._state = "failed"
        self.startup.fail()

    def start(self):
        with self._lock:
            try:
                self._current()
                require(
                    self._state == "prepared" and self.startup.state == "prepared",
                    "holder_release_already_started",
                )
                self._state = "waiting"
                self._wall, self._tick = self._now()
                snapshot = self.startup.guard(deepcopy(self.binding))
                validate_snapshot(self.binding, snapshot, self.startup.clock())
                self.remaining()
                return self
            except BaseException:
                self._failed()
                raise

    def remaining(self):
        with self._lock:
            try:
                self._current()
                if self._state == "authenticating":
                    return self.startup.remaining()
                require(
                    self._state == "waiting" and self.startup.state == "prepared",
                    "holder_release_waiting_required",
                )
                wall, tick = self._now()
                left = min(
                    self.seconds - (wall - self._wall).total_seconds(), self.seconds - (tick - self._tick)
                )
                require(0 < left <= self.seconds, "holder_release_deadline")
                return left
            except BaseException:
                self._failed()
                raise

    def limit(self, seconds):
        with self._lock:
            try:
                self._current()
                require(
                    type(seconds) in {int, float} and math.isfinite(seconds) and seconds > 0,
                    "holder_release_wait_limit",
                )
                if self.state in {"prepared", "completed"}:
                    return self.startup.limit(seconds)
                return min(seconds, self.remaining())
            except BaseException:
                self._failed()
                raise

    def observe_running(self, pod):
        """Charge the authenticated kubelet start timestamp against the same Pod.

        The trusted API/node timestamp is part of this contract. Future, stale
        or changed native observations refuse; there is no clock-skew renewal.
        """
        with self._lock:
            try:
                self.remaining()
                require(self._state == "waiting", "holder_release_running_already_observed")
                selected = self.selected["pod"]
                require(
                    object_pin(pod, "Pod", selected["name"], selected["namespace"]) == selected
                    and pod.get("status", {}).get("phase") == "Running"
                    and not pod["status"].get("initContainerStatuses")
                    and not pod["status"].get("ephemeralContainerStatuses"),
                    "holder_release_original_running_pod",
                )
                statuses = pod["status"].get("containerStatuses", [])
                require(
                    len(statuses) == 1
                    and statuses[0].get("name") == "holder"
                    and statuses[0].get("restartCount") == 0
                    and type(statuses[0].get("restartCount")) is int
                    and not statuses[0].get("lastState")
                    and set(statuses[0].get("state", {})) == {"running"},
                    "holder_release_unrestarted_main_process",
                )
                raw = statuses[0]["state"]["running"].get("startedAt")
                require(isinstance(raw, str), "holder_release_start_time")
                try:
                    started = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                except ValueError:
                    raise Rejected("holder_release_start_time") from None
                wall, _ = self._now()
                require(
                    started.tzinfo is not None
                    and self._wall - timedelta(seconds=1) <= started <= wall
                    and wall - started < timedelta(seconds=60),
                    "holder_release_start_time_outside_attempt",
                )
                snapshot = self.startup.guard(deepcopy(self.binding))
                validate_snapshot(self.binding, snapshot, self.startup.clock())
                self.remaining()
                self.startup.start(started_at=started)
                self._state = "authenticating"
                return self
            except BaseException:
                self._failed()
                raise
