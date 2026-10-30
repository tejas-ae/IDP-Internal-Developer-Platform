"""Carry unchanged holder TLS through four narrowly presigned S3 objects.

Objects are a stop-and-wait byte transport, never journals or authority. They
may be overwritten within the selected window. No credential issuance, signing,
bucket/access change, automatic request retry or object deletion occurs here.
"""

import errno
import hashlib
import logging
import os
import re
import select
import socket
import ssl
import stat
import struct
import threading
import time
from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from urllib.parse import parse_qsl, urlsplit

import certifi
from httpx import URL, Client, Limits

from platform_core.delete_guard import canonical_uuid, validate_binding
from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.writer_exchange import _canonical
from platform_core.writer_messages import _json, _stamp

MAGIC = b"idp-mailbox/1\x00\x00\x00"
HEADER = struct.Struct("!16s32sIBI32s")
CHUNK = 65536
FRAME_SIZE = HEADER.size + CHUNK
MAX_BLOCKS = 512
MAX_REQUESTS = 20000
PROFILE_LIMIT = 32768
POLL_SECONDS = 0.2
PUT_HEADERS = (
    "cache-control;content-length;content-type;host;x-amz-expected-bucket-owner;x-amz-server-side-encryption"
)
GET_HEADERS = "host;x-amz-expected-bucket-owner"


def quiet_http():
    # HTTP/SDK diagnostic logs can include bearer query strings or signatures.
    roots = ("httpx", "httpcore", "botocore.auth", "botocore.endpoint")
    names = set(roots)
    names.update(
        name
        for name in logging.Logger.manager.loggerDict
        if any(name.startswith(root + ".") for root in roots)
    )
    require(
        all(not logging.getLogger(name).isEnabledFor(logging.INFO) for name in names),
        "holder_mailbox_private_logging_required",
    )


def private_mailbox(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(descriptor, "rb") as handle:
        before = os.fstat(handle.fileno())
        require(
            stat.S_ISREG(before.st_mode)
            and before.st_uid in {0, os.getuid()}
            and before.st_nlink == 1
            and stat.S_IMODE(before.st_mode) in {0o400, 0o600}
            and 0 < before.st_size <= PROFILE_LIMIT,
            "holder_mailbox_private_file",
        )
        raw = handle.read(PROFILE_LIMIT + 1)
        after = os.fstat(handle.fileno())
    attrs = (
        "st_dev",
        "st_ino",
        "st_mode",
        "st_uid",
        "st_gid",
        "st_nlink",
        "st_size",
        "st_mtime_ns",
        "st_ctime_ns",
    )
    require(
        all(getattr(before, k) == getattr(after, k) for k in attrs) and len(raw) == after.st_size,
        "holder_mailbox_file_changed",
    )
    value = _json(raw)
    require(_canonical(value) == raw, "holder_mailbox_canonical_file")
    return value


class MailboxPlan:
    """Private bearer URLs bound to routing, not a substitute for holder identity."""

    __slots__ = (
        "binding",
        "bucket",
        "owner",
        "stream_id",
        "side",
        "created",
        "expires",
        "urls",
        "clock",
        "_sealed",
    )

    def __setattr__(self, name, value):
        require(not getattr(self, "_sealed", False), "holder_mailbox_plan_immutable")
        object.__setattr__(self, name, value)

    def __init__(self, value, binding, side, *, clock=None):
        validate_binding(binding)
        require(
            binding["evidence_mode"] == "aws"
            and binding["step"] == "writers_fenced"
            and side in {"operator", "holder"},
            "holder_mailbox_original_action",
        )
        require(
            isinstance(value, dict)
            and set(value)
            == {
                "schema",
                "binding_sha256",
                "kind",
                "bucket",
                "owner",
                "stream_id",
                "side",
                "created_at",
                "expires_at",
                "urls",
            }
            and type(value["schema"]) is int
            and value["schema"] == 1
            and value["binding_sha256"] == checksum(binding)
            and value["kind"] == "publisher"
            and value["side"] == side
            and canonical_uuid(value["stream_id"])
            and isinstance(value["bucket"], str)
            and re.fullmatch(r"idp-state-[a-z0-9]{12,40}", value["bucket"])
            and isinstance(value["owner"], str)
            and re.fullmatch(r"[0-9]{12}", value["owner"])
            and isinstance(value["urls"], dict)
            and set(value["urls"]) == {"put_data", "get_data", "put_ack", "get_ack"},
            "holder_mailbox_profile",
        )
        self.binding, self.bucket, self.owner = value["binding_sha256"], value["bucket"], value["owner"]
        self.stream_id, self.side = value["stream_id"], side
        self.created, self.expires = _stamp(value["created_at"]), _stamp(value["expires_at"])
        require(30 <= (self.expires - self.created).total_seconds() <= 900, "holder_mailbox_window")
        self.urls = MappingProxyType(dict(value["urls"]))
        self.clock = clock or (lambda: datetime.now(UTC))
        credentials = set()
        for name, url in self.urls.items():
            credentials.add(self._url(name, url))
        require(len(credentials) == 1, "holder_mailbox_signer_changed")
        self.remaining()
        require(len(_canonical(value)) <= PROFILE_LIMIT, "holder_mailbox_profile_size")
        self._sealed = True

    def __repr__(self):
        return f"MailboxPlan(side={self.side!r}, private_urls=4)"

    @property
    def prefix(self):
        return f"holder-mailbox/{self.binding}/{self.stream_id}/publisher/"

    def _url(self, name, raw):
        require(
            isinstance(raw, str) and 0 < len(raw) <= 8192 and all(32 < ord(c) < 127 for c in raw),
            "holder_mailbox_private_url",
        )
        parsed = urlsplit(raw)
        peer = "holder" if self.side == "operator" else "operator"
        object_side = self.side if name.startswith("put_") else peer
        require(
            parsed.scheme == "https"
            and parsed.netloc == f"{self.bucket}.s3.us-east-1.amazonaws.com"
            and not parsed.username
            and not parsed.password
            and not parsed.fragment
            and parsed.path == "/" + self.prefix + object_side + "-" + name.split("_")[1],
            "holder_mailbox_exact_object",
        )
        pairs = parse_qsl(parsed.query, keep_blank_values=True, max_num_fields=8, strict_parsing=True)
        q = dict(pairs)
        require(
            len(q) == len(pairs)
            and set(q) - {"X-Amz-Security-Token"}
            == {
                "X-Amz-Algorithm",
                "X-Amz-Credential",
                "X-Amz-Date",
                "X-Amz-Expires",
                "X-Amz-SignedHeaders",
                "X-Amz-Signature",
            }
            and q["X-Amz-Algorithm"] == "AWS4-HMAC-SHA256"
            and re.fullmatch(r"[a-f0-9]{64}", q["X-Amz-Signature"])
            and q["X-Amz-SignedHeaders"] == (PUT_HEADERS if name.startswith("put_") else GET_HEADERS)
            and re.fullmatch(r"[1-9][0-9]{1,2}", q["X-Amz-Expires"])
            and 30 <= int(q["X-Amz-Expires"]) <= 900,
            "holder_mailbox_sigv4_shape",
        )
        issued = datetime.strptime(q["X-Amz-Date"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        require(
            self.created <= issued <= self.created.replace(microsecond=0) + timedelta(seconds=5)
            and self.expires.timestamp() <= issued.timestamp() + int(q["X-Amz-Expires"]),
            "holder_mailbox_signature_window",
        )
        match = re.fullmatch(
            r"((?:AKIA|ASIA)[A-Z0-9]{16})/([0-9]{8})/us-east-1/s3/aws4_request", q["X-Amz-Credential"]
        )
        require(
            match is not None
            and match[2] == issued.strftime("%Y%m%d")
            and (
                (match[1].startswith("ASIA") and bool(q.get("X-Amz-Security-Token")))
                or (match[1].startswith("AKIA") and "X-Amz-Security-Token" not in q)
            ),
            "holder_mailbox_signature_scope",
        )
        return q["X-Amz-Credential"], q.get("X-Amz-Security-Token")

    def remaining(self):
        now = self.clock()
        require(
            isinstance(now, datetime)
            and now.tzinfo is not None
            and self.created.timestamp() <= now.timestamp() + 5
            and now < self.expires,
            "holder_mailbox_expired",
        )
        return (self.expires - now).total_seconds()

    def channel(self, sending):
        sender = self.side if sending else ("holder" if self.side == "operator" else "operator")
        return bytes.fromhex(checksum({"binding": self.binding, "stream": self.stream_id, "sender": sender}))


def frame(plan, sequence, kind, payload, *, sending=True):
    require(
        type(sequence) is int
        and 0 <= sequence < MAX_BLOCKS
        and kind in {65, 68, 70}
        and isinstance(payload, bytes)
        and (
            (kind == 65 and len(payload) == 32)
            or (kind == 68 and 0 < len(payload) <= CHUNK)
            or (kind == 70 and not payload)
        ),
        "holder_mailbox_frame",
    )
    return (
        HEADER.pack(
            MAGIC, plan.channel(sending), sequence, kind, len(payload), hashlib.sha256(payload).digest()
        )
        + payload
        + bytes(CHUNK - len(payload))
    )


def unpack(plan, raw, *, sending=False):
    require(isinstance(raw, bytes) and len(raw) == FRAME_SIZE, "holder_mailbox_frame_size")
    magic, channel, sequence, kind, size, digest = HEADER.unpack(raw[: HEADER.size])
    require(
        magic == MAGIC and channel == plan.channel(sending) and size <= CHUNK, "holder_mailbox_frame_scope"
    )
    payload = raw[HEADER.size : HEADER.size + size]
    require(
        frame(plan, sequence, kind, payload, sending=sending) == raw
        and hashlib.sha256(payload).digest() == digest,
        "holder_mailbox_frame_changed",
    )
    return sequence, kind, payload


class _Http:
    def __init__(self, plan, remaining):
        quiet_http()
        self.plan, self.remaining, self.requests = plan, remaining, 0
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_verify_locations(cafile=certifi.where())
        self.client = Client(
            verify=context,
            follow_redirects=False,
            trust_env=False,
            timeout=2,
            limits=Limits(max_connections=1, max_keepalive_connections=1),
        )

    def call(self, name, body=None):
        quiet_http()
        self.requests += 1
        require(self.requests <= MAX_REQUESTS, "holder_mailbox_request_limit")
        deadline = time.monotonic() + min(5, self.remaining())

        def current():
            require(time.monotonic() < deadline, "holder_mailbox_request_deadline")
            self.remaining()

        current()
        url = self.plan.urls[name]
        headers = {"x-amz-expected-bucket-owner": self.plan.owner, "Accept-Encoding": "identity"}
        method = "GET" if name.startswith("get_") else "PUT"
        if method == "PUT":
            require(isinstance(body, bytes) and len(body) == FRAME_SIZE, "holder_mailbox_put_size")
            headers.update(
                {
                    "Content-Length": str(FRAME_SIZE),
                    "Content-Type": "application/octet-stream",
                    "Cache-Control": "no-store",
                    "x-amz-server-side-encryption": "AES256",
                }
            )
        try:
            with self.client.stream(
                method, url, headers=headers, content=body, timeout=min(2, self.remaining())
            ) as response:
                current()
                require(
                    response.request.method == method
                    and response.request.url == URL(url)
                    and response.headers.get("content-encoding", "identity") == "identity",
                    "holder_mailbox_http_target",
                )
                if method == "GET" and response.status_code == 404:
                    require("x-amz-delete-marker" not in response.headers, "holder_mailbox_deleted_object")
                    return None
                require(
                    response.status_code == 200
                    and response.headers.get("x-amz-server-side-encryption") == "AES256",
                    "holder_mailbox_http_response",
                )
                expected = FRAME_SIZE if method == "GET" else 0
                require(response.headers.get("content-length") == str(expected), "holder_mailbox_http_size")
                if method == "GET":
                    require(
                        response.headers.get("content-type") == "application/octet-stream",
                        "holder_mailbox_http_type",
                    )
                data = bytearray()
                for block in response.iter_raw(chunk_size=4096):
                    current()
                    require(len(data) + len(block) <= expected, "holder_mailbox_http_size")
                    data.extend(block)
                require(len(data) == expected, "holder_mailbox_http_truncated")
            current()
            return bytes(data)
        except Exception:
            raise Rejected("holder_mailbox_http_unresolved_no_retry") from None

    def close(self):
        self.client.close()


class S3MailboxSocket:
    """Single-use local socket pair; use only with the unchanged pinned TLS runtime."""

    def __init__(self, plan, *, seconds=900):
        require(
            isinstance(plan, MailboxPlan) and type(seconds) is int and 1 <= seconds <= 900,
            "holder_mailbox_socket_profile",
        )
        self.plan, self.seconds = plan, seconds
        self.used = False
        self.stop = threading.Event()
        self.connection = self.peer = self.thread = None
        self.error = None
        self.counts = {"sent_bytes": 0, "received_bytes": 0, "requests": 0}

    def _remaining(self):
        now, tick = self.plan.clock(), time.monotonic()
        require(now >= self.last_wall and tick >= self.last_tick, "holder_mailbox_clock")
        self.last_wall, self.last_tick = now, tick
        left = min(
            self.seconds - (now - self.wall).total_seconds(), self.deadline - tick, self.plan.remaining()
        )
        require(left > 0, "holder_mailbox_deadline")
        return left

    def __enter__(self):
        require(not self.used, "holder_mailbox_already_used")
        self.used = True
        self.wall = self.last_wall = self.plan.clock()
        self.last_tick = time.monotonic()
        self.deadline = self.last_tick + self.seconds
        self._remaining()
        quiet_http()
        try:
            self.connection, self.peer = socket.socketpair()
            self.peer.setblocking(False)
            self.thread = threading.Thread(target=self._relay, daemon=True)
            self.thread.start()
            return self
        except BaseException:
            self.close()
            raise

    def _relay(self):
        http = None
        sent = received = 0
        pending = last_sent = last_received = incoming = None
        own_eof = peer_eof = False
        try:
            http = _Http(self.plan, self._remaining)
            while not self.stop.is_set():
                self._remaining()
                activity = False
                if incoming is not None:
                    sequence, kind, payload, raw = incoming
                    if payload:
                        _, writable, _ = select.select([], [self.peer], [], 0)
                        if writable:
                            try:
                                size = self.peer.send(payload)
                            except BlockingIOError:
                                pass
                            else:
                                require(size > 0, "holder_mailbox_socket_write")
                                incoming = (sequence, kind, payload[size:], raw)
                                activity = True
                    if not incoming[2]:
                        if kind == 70:
                            try:
                                self.peer.shutdown(socket.SHUT_WR)
                            except OSError as error:
                                require(
                                    error.errno in {errno.EPIPE, errno.ENOTCONN}, "holder_mailbox_socket_eof"
                                )
                            peer_eof = True
                        http.call(
                            "put_ack",
                            frame(self.plan, sequence, 65, hashlib.sha256(raw).digest(), sending=False),
                        )
                        received += 1
                        last_received = (sequence, hashlib.sha256(raw).digest())
                        incoming = None
                        activity = True
                if pending is not None:
                    raw = http.call("get_ack")
                    if raw is not None:
                        sequence, kind, payload = unpack(self.plan, raw, sending=True)
                        require(kind == 65, "holder_mailbox_ack_kind")
                        if sequence == sent:
                            require(payload == pending[0], "holder_mailbox_ack_changed")
                            last_sent = (sent, payload)
                            sent += 1
                            own_eof = pending[1]
                            pending = None
                            activity = True
                        else:
                            require(last_sent == (sequence, payload), "holder_mailbox_ack_sequence")
                if pending is None and not own_eof:
                    readable, _, _ = select.select([self.peer], [], [], 0)
                    if readable:
                        try:
                            payload = self.peer.recv(CHUNK)
                        except BlockingIOError:
                            pass
                        else:
                            require(sent < MAX_BLOCKS - (1 if payload else 0), "holder_mailbox_block_limit")
                            raw = frame(self.plan, sent, 68 if payload else 70, payload)
                            http.call("put_data", raw)
                            self.counts["sent_bytes"] += len(payload)
                            pending = (hashlib.sha256(raw).digest(), not payload)
                            activity = True
                if incoming is None and not peer_eof:
                    raw = http.call("get_data")
                    if raw is not None:
                        sequence, kind, payload = unpack(self.plan, raw)
                        require(kind in {68, 70}, "holder_mailbox_data_kind")
                        if sequence == received:
                            incoming = (sequence, kind, payload, raw)
                            self.counts["received_bytes"] += len(payload)
                            activity = True
                        else:
                            require(
                                last_received == (sequence, hashlib.sha256(raw).digest()),
                                "holder_mailbox_data_sequence",
                            )
                self.counts["requests"] = http.requests
                if own_eof and peer_eof and incoming is None:
                    return
                self.stop.wait(0.01 if activity else POLL_SECONDS)
        except Exception:
            if not self.stop.is_set():
                self.error = "holder_mailbox_unresolved_no_retry"
        finally:
            if http is not None:
                self.counts["requests"] = http.requests
                try:
                    http.close()
                except Exception:
                    self.error = "holder_mailbox_unresolved_no_retry"
            self.peer.close()

    def close(self):
        self.stop.set()
        if self.connection is not None:
            self.connection.close()
        if self.thread is not None and self.thread.ident is not None:
            self.thread.join(8)
            require(not self.thread.is_alive(), "holder_mailbox_thread_unresolved")
        elif self.peer is not None:
            self.peer.close()

    def __exit__(self, error_type, *_):
        try:
            if error_type is None and self.thread is not None:
                self.connection.close()
                self.thread.join(8)
                if self.thread.is_alive():
                    self.error = "holder_mailbox_drain_unresolved_no_retry"
        finally:
            self.close()
        if error_type is None:
            require(self.error is None, self.error or "holder_mailbox_unresolved_no_retry")
