"""Prepare operator pipes without releasing the holder's handshake clock."""

import os
import select
import socket
import threading
import time

from platform_core.deletion_inventory import require
from platform_core.writer_attach import KubectlHolderAttachment
from platform_core.writer_release import HolderReleaseGate
from platform_core.writer_stdio import StdioSocket


class PreparedOperatorStream(StdioSocket):
    """A separate one-use operator path; holder framing and defaults stay intact."""

    def __init__(self, input_fd, output_fd, *, seconds=900, startup):
        require(startup is not None, "prepared_stream_startup_required")
        super().__init__(input_fd, output_fd, side="operator", seconds=seconds, startup=startup)
        self.started = False
        self.prepared_at = None

    def __enter__(self):
        require(not self.used, "holder_stream_already_used")
        self.used = True
        try:
            require(self.startup is self._original_startup, "holder_stream_startup_changed")
            self.startup.remaining()
            self.deadline = time.monotonic() + self.seconds
            self.ready_deadline = time.monotonic() + self.ready_seconds
            self.prepared_at = time.monotonic()
            self.input_fd, self.output_fd = os.dup(self.source[0]), os.dup(self.source[1])
            for descriptor, identity in zip((self.input_fd, self.output_fd), self.identities, strict=True):
                metadata = os.fstat(descriptor)
                require(
                    (metadata.st_dev, metadata.st_ino, metadata.st_mode) == identity,
                    "holder_stream_descriptor_changed",
                )
            for descriptor in (self.input_fd, self.output_fd):
                self.flags.append((descriptor, os.get_blocking(descriptor)))
                os.set_blocking(descriptor, False)
            self.connection, self.peer = socket.socketpair()
            self.peer.setblocking(False)
            return self
        except BaseException:
            self.startup.fail()
            self.close()
            raise

    def start(self):
        require(self.used and not self.started and not self.stop.is_set(), "prepared_stream_already_started")
        self.started = True
        try:
            require(self.startup is self._original_startup, "holder_stream_startup_changed")
            self.startup.remaining()
            # No byte or EOF may be queued by another socket user before release.
            readable, _, _ = select.select([self.peer], [], [], 0)
            require(not readable, "prepared_stream_early_socket_use")
            for descriptor, identity in zip((self.input_fd, self.output_fd), self.identities, strict=True):
                metadata = os.fstat(descriptor)
                require(
                    (metadata.st_dev, metadata.st_ino, metadata.st_mode) == identity,
                    "holder_stream_descriptor_changed",
                )
            self._marker()
            self.startup.remaining()
            self.thread = threading.Thread(target=self._relay, daemon=True)
            self.thread.start()
        except BaseException:
            self.startup.fail()
            self.close()
            raise


class PreparedHolderAttachment(KubectlHolderAttachment):
    """Keep both fresh Pod reads and defer only the framing marker, never checks."""

    def __init__(self, *args, preparation_budget=None, **kwargs):
        from platform_core.writer_bootstrap_deadline import PublisherBootstrapDeadline

        require(
            preparation_budget is None or type(preparation_budget) is PublisherBootstrapDeadline,
            "prepared_attachment_publisher_budget",
        )
        self.preparation_budget = self._original_preparation_budget = preparation_budget
        super().__init__(*args, **kwargs)

    def _publisher_budget(self):
        require(
            self.preparation_budget is self._original_preparation_budget,
            "prepared_attachment_publisher_budget_changed",
        )
        if self.preparation_budget is not None:
            self.preparation_budget.remaining(self.preparation_budget.selection_scope)

    def _observe_release(self):
        """Enter directly after Secret release; attachment owns both full reads.

        Poll only the selected Pod here. The two complete namespace/account/Pod
        observations remain on either side of the actual attachment child.
        """
        client = self.reader.client
        release = getattr(client, "release", None)
        require(
            type(release) is HolderReleaseGate
            and release.startup is self.startup
            and client.startup is self.startup,
            "prepared_attachment_original_release",
        )
        context = self.reader.selected["context"]
        path = f"/api/v1/namespaces/{context['namespace']}/pods/{context['pod_name']}"
        while True:
            self._publisher_budget()
            release.remaining()
            # Reuse the reader's origin, HTTP method, object-pin and API checks.
            pod = self.reader._read("pod", path)
            self._publisher_budget()
            phase = pod.get("status", {}).get("phase")
            require(phase in {"Pending", "Running"}, "prepared_attachment_holder_exited")
            if phase == "Running":
                release.observe_running(pod)
                return
            time.sleep(min(0.5, release.remaining()))

    def __enter__(self):
        require(not self.used, "holder_attach_already_used")
        self.used = True
        try:
            require(self.startup is not None, "prepared_attachment_startup_required")
            if self.startup.state == "prepared":
                self._current()
                self._observe_release()
            self.startup.remaining()
            self._current()
            self.reader.collect()
            self._current()
            # Same fixed child, environment, original checks and timers as the
            # normal attachment. No marker/TLS bytes leave this context yet.
            import subprocess

            self.child = subprocess.Popen(
                self._command(),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=self._environment(),
                bufsize=0,
                close_fds=True,
                start_new_session=True,
            )
            self.startup_timer = threading.Timer(self.startup.remaining(), self._startup_expire)
            self.startup_timer.daemon = True
            self.startup_timer.start()
            self.timer = threading.Timer(self.seconds, self._expire)
            self.timer.daemon = True
            self.timer.start()
            self.stderr_thread = threading.Thread(target=self._stderr, daemon=True)
            self.stderr_thread.start()
            self.reader.collect()
            self._current()
            require(
                self.child.poll() is None and not self.expired and not self.stderr_error,
                "holder_attach_child_unavailable",
            )
            self.stream = PreparedOperatorStream(
                self.child.stdout.fileno(),
                self.child.stdin.fileno(),
                seconds=self.seconds,
                startup=self.startup,
            )
            self.stream.__enter__()
            self._current()
            require(not self.expired, "holder_attach_startup_expired")
            self.connection = self.stream.connection
            return self
        except BaseException:
            if self._original_startup is not None:
                self._original_startup.fail()
            self.close()
            raise
