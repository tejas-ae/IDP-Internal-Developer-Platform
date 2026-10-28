"""Carry the existing end-to-end holder TLS over dedicated binary pipes.

The caller supplies an already reviewed pair of streams. This module starts no
process, installs no route and authenticates no holder. It forwards bytes once,
with bounded queues, transfer totals and lifetime; disconnects never reconnect.
"""

import os
import select
import socket
import stat
import threading
import time

from platform_core.deletion_inventory import require
from platform_core.runner_contract import Rejected
from platform_core.writer_startup import HolderStartupBudget

MAGIC = b"idp-holder-stream/1\n"
CHUNK = 65536
MAX_BYTES = 16 * 1024 * 1024


class StdioSocket:
    """One local socket pair over exclusive, non-terminal input/output pipes.

    Enter the operator side first. Its startup marker prevents a holder from
    sending its TLS ClientHello before the remote output is attached. The
    marker provides framing only; the unchanged TLS runtime supplies identity.
    The supplied streams must not be used concurrently by another reader/writer.
    Original descriptor blocking flags are restored; caller descriptors stay open.
    """

    def __init__(
        self, input_fd, output_fd, *, side, seconds=900, ready_seconds=60, max_bytes=MAX_BYTES, startup=None
    ):
        require(isinstance(side, str) and side in {"operator", "holder"}, "holder_stream_side")
        require(type(seconds) is int and 1 <= seconds <= 1800, "holder_stream_lifetime")
        require(type(ready_seconds) is int and 1 <= ready_seconds <= 120, "holder_stream_ready_window")
        require(type(max_bytes) is int and 1 <= max_bytes <= MAX_BYTES, "holder_stream_transfer_limit")
        require(
            startup is None or isinstance(startup, HolderStartupBudget) and side == "operator",
            "holder_stream_operator_startup",
        )
        self.startup = self._original_startup = startup
        require(
            type(input_fd) is int
            and type(output_fd) is int
            and input_fd >= 0
            and output_fd >= 0
            and input_fd != output_fd,
            "holder_stream_descriptors",
        )
        self.identities = []
        for descriptor in (input_fd, output_fd):
            metadata = os.fstat(descriptor)
            mode = metadata.st_mode
            require(
                not os.isatty(descriptor) and stat.S_ISFIFO(mode),
                "holder_stream_binary_pipe_required",
            )
            self.identities.append((metadata.st_dev, metadata.st_ino, metadata.st_mode))
        self.source = input_fd, output_fd
        self.side, self.seconds, self.ready_seconds, self.max_bytes = side, seconds, ready_seconds, max_bytes
        self.input_fd = self.output_fd = self.connection = self.peer = self.thread = None
        self.flags = []
        self.used = False
        self.stop = threading.Event()
        self.error = None
        self.counts = {"to_socket": 0, "to_stream": 0}

    def _remaining(self):
        left = self.deadline - time.monotonic()
        require(left > 0, "holder_stream_deadline")
        return left

    def _marker(self):
        pending = MAGIC
        while pending:
            remaining = min(self._remaining(), self.ready_deadline - time.monotonic())
            if self.startup is not None:
                remaining = min(remaining, self.startup.remaining())
            require(remaining > 0, "holder_stream_ready_deadline")
            if self.side == "holder":
                readable, _, _ = select.select([self.input_fd], [], [], remaining)
                require(bool(readable), "holder_stream_ready_deadline")
                try:
                    raw = os.read(self.input_fd, len(pending))
                except BlockingIOError:
                    continue
                require(bool(raw) and pending.startswith(raw), "holder_stream_start_marker")
                pending = pending[len(raw) :]
            else:
                _, writable, _ = select.select([], [self.output_fd], [], remaining)
                require(bool(writable), "holder_stream_ready_deadline")
                if self.startup is not None:
                    self.startup.remaining()
                try:
                    sent = os.write(self.output_fd, pending)
                except BlockingIOError:
                    continue
                require(sent > 0, "holder_stream_start_marker")
                pending = pending[sent:]

    def __enter__(self):
        require(not self.used, "holder_stream_already_used")
        self.used = True
        try:
            require(self.startup is self._original_startup, "holder_stream_startup_changed")
            if self.startup is not None:
                self.startup.remaining()
            self.deadline = time.monotonic() + self.seconds
            self.ready_deadline = time.monotonic() + self.ready_seconds
            self.input_fd = os.dup(self.source[0])
            self.output_fd = os.dup(self.source[1])
            for descriptor, identity in zip((self.input_fd, self.output_fd), self.identities, strict=True):
                metadata = os.fstat(descriptor)
                require(
                    (metadata.st_dev, metadata.st_ino, metadata.st_mode) == identity,
                    "holder_stream_descriptor_changed",
                )
            for descriptor in (self.input_fd, self.output_fd):
                self.flags.append((descriptor, os.get_blocking(descriptor)))
                os.set_blocking(descriptor, False)
            self._marker()
            if self.startup is not None:
                self.startup.remaining()
            self.connection, self.peer = socket.socketpair()
            self.peer.setblocking(False)
            self.thread = threading.Thread(target=self._relay, daemon=True)
            self.thread.start()
            return self
        except BaseException:
            if self._original_startup is not None:
                self._original_startup.fail()
            self.close()
            raise

    def _relay(self):
        incoming, outgoing = bytearray(), bytearray()
        read_input = read_peer = True
        input_closed = False
        try:
            while not self.stop.is_set():
                if not read_peer and not outgoing:
                    return
                if not read_input and not incoming and not input_closed:
                    self.peer.shutdown(socket.SHUT_WR)
                    input_closed = True
                readable = []
                if read_input and len(incoming) < CHUNK:
                    readable.append(self.input_fd)
                if read_peer and len(outgoing) < CHUNK:
                    readable.append(self.peer)
                writable = []
                if incoming:
                    writable.append(self.peer)
                if outgoing:
                    writable.append(self.output_fd)
                ready, writes, _ = select.select(readable, writable, [], min(self._remaining(), 0.1))
                for source in ready:
                    from_input = source == self.input_fd
                    try:
                        raw = (
                            os.read(source, CHUNK - len(incoming))
                            if from_input
                            else source.recv(CHUNK - len(outgoing))
                        )
                    except BlockingIOError:
                        continue
                    if not raw:
                        if from_input:
                            read_input = False
                        else:
                            read_peer = False
                        continue
                    direction = "to_socket" if from_input else "to_stream"
                    self.counts[direction] += len(raw)
                    require(self.counts[direction] <= self.max_bytes, "holder_stream_transfer_limit")
                    (incoming if from_input else outgoing).extend(raw)
                for destination in writes:
                    to_peer = destination is self.peer
                    try:
                        sent = self.peer.send(incoming) if to_peer else os.write(destination, outgoing)
                    except BlockingIOError:
                        continue
                    require(sent > 0, "holder_stream_short_write")
                    del (incoming if to_peer else outgoing)[:sent]
        except Exception:
            if not self.stop.is_set():
                self.error = "holder_stream_unresolved_no_retry"
        finally:
            self.peer.close()

    def close(self):
        self.stop.set()
        if self.connection is not None:
            self.connection.close()
        if self.thread is not None:
            self.thread.join(1)
            require(not self.thread.is_alive(), "holder_stream_thread_not_stopped")
        elif self.peer is not None:
            self.peer.close()
        for descriptor, blocking in self.flags:
            os.set_blocking(descriptor, blocking)
        self.flags.clear()
        for name in ("input_fd", "output_fd"):
            descriptor = getattr(self, name)
            if descriptor is not None:
                os.close(descriptor)
                setattr(self, name, None)

    def __exit__(self, error_type, *_):
        if error_type is None and self.thread is not None:
            self.connection.close()
            self.thread.join(1)
            if self.thread.is_alive():
                self.error = "holder_stream_unresolved_no_retry"
        self.close()
        if error_type is None and self.error:
            raise Rejected(self.error)
