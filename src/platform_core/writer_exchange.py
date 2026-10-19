"""One observation over a holder-initiated, authenticated operator TLS connection.

No listener, certificate provisioning or credential acquisition is installed here.
The caller supplies the accepted operator socket and original bootstrap metadata.
"""

import hashlib
import ipaddress
import json
import socket
import ssl
import threading
import time
from copy import deepcopy
from datetime import UTC, datetime

from platform_core.delete_guard import validate_binding
from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.writer_messages import (
    SESSION,
    HolderObservationJournal,
    _hash,
    _json,
    _key,
    _stamp,
    observation_envelope,
)
from platform_core.writer_session import WriterSession

BODY_LIMIT = 16384
TOKEN_LIMIT = 32768
PROTOCOL = "idp-holder/1"


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


class _Budget:
    def __init__(self, clock, monotonic):
        self.clock, self.monotonic = clock, monotonic
        self.started = clock()
        self.last_wall = self.started
        self.tick = self.last_tick = monotonic()
        self.end = self.tick + 30
        self.expiry = None
        self.remaining()

    def remaining(self):
        now, tick = self.clock(), self.monotonic()
        require(
            isinstance(now, datetime)
            and now.tzinfo is not None
            and isinstance(self.started, datetime)
            and self.started.tzinfo is not None
            and now >= self.last_wall
            and tick >= self.last_tick,
            "holder_exchange_clock",
        )
        self.last_tick = tick
        self.last_wall = now
        remaining = min(self.end - tick, 30 - (now - self.started).total_seconds())
        if self.expiry is not None:
            remaining = min(remaining, (self.expiry - now).total_seconds())
        require(0 < remaining <= 30, "holder_exchange_deadline")
        return remaining

    def request(self, envelope):
        now = self.clock()
        require(
            _stamp(envelope["created_at"]) <= now < _stamp(envelope["expires_at"])
            and (_stamp(envelope["session"]["expires_at"]) - now).total_seconds() > 30,
            "holder_exchange_request_time",
        )
        self.expiry = _stamp(envelope["expires_at"])
        self.remaining()


def _read(sock, size, budget):
    data = bytearray()
    while len(data) < size:
        sock.settimeout(budget.remaining())
        chunk = sock.recv(size - len(data))
        require(bool(chunk), "holder_exchange_truncated")
        data.extend(chunk)
    budget.remaining()
    return bytes(data)


def _receive(sock, limit, budget):
    size = int.from_bytes(_read(sock, 4, budget), "big")
    require(0 < size <= limit, "holder_exchange_frame_size")
    return _read(sock, size, budget)


def _send(sock, data, limit, budget):
    require(isinstance(data, bytes) and 0 < len(data) <= limit, "holder_exchange_frame_size")
    sock.settimeout(budget.remaining())
    sock.sendall(len(data).to_bytes(4, "big") + data)
    budget.remaining()


def _bearer(value):
    require(isinstance(value, str), "holder_exchange_token")
    raw = value.encode("ascii")
    require(0 < len(raw) <= TOKEN_LIMIT and all(32 < b < 127 for b in raw), "holder_exchange_token")
    return raw


def _context(context, protocol):
    require(
        isinstance(context, ssl.SSLContext)
        and context.protocol == protocol
        and context.minimum_version == ssl.TLSVersion.TLSv1_3
        and context.keylog_filename is None
        and context.sni_callback is None,
        "holder_exchange_tls_context",
    )
    if protocol == ssl.PROTOCOL_TLS_CLIENT:
        require(
            context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED, "holder_exchange_tls_peer"
        )


class HolderSessionExecutor:
    """Observe the actual frozen session object; never accept a remote credential.

    Bootstrap comes from the original observed acquisition through a separately
    reviewed handoff. Replay refusal here lasts for this object, not across host
    restart. The original operator journal supplies durable dispatch exclusion.
    """

    def __init__(self, binding, holder_selection_sha256, kind, sample, acquisition, session, *, clock=None):
        validate_binding(binding)
        require(
            binding["evidence_mode"] == "aws"
            and binding["step"] == "writers_fenced"
            and _hash(holder_selection_sha256)
            and kind in {"publisher", "runner"}
            and sample in {"old", "later"}
            and isinstance(session, WriterSession),
            "holder_executor_original_components",
        )
        require(
            isinstance(acquisition, dict)
            and set(acquisition) == {"state", "intent", "intent_sha256", "session"}
            and acquisition["state"] == "observed"
            and acquisition["intent_sha256"] == checksum(acquisition["intent"])
            and acquisition["intent"]["kind"] == kind
            and acquisition["intent"]["service_id"] == binding["service_id"]
            and isinstance(acquisition["session"], dict)
            and set(acquisition["session"]) == SESSION | {"observed_at"}
            and acquisition["session"]["kind"] == kind
            and (acquisition["intent"]["previous_session_sha256"] is None) == (sample == "old"),
            "holder_executor_original_acquisition",
        )
        self.binding = checksum(binding)
        self.scope, self.kind, self.sample = holder_selection_sha256, kind, sample
        self.acquisition = checksum(acquisition)
        self.expected = {key: deepcopy(acquisition["session"][key]) for key in SESSION}
        self.session = session
        self.clock = clock or (lambda: datetime.now(UTC))
        self.used, self.identifiers, self.challenges = set(), set(), set()
        self.lock = threading.Lock()

    def execute(self, raw, *, budget=None):
        require(self.lock.acquire(blocking=False), "holder_executor_busy")
        try:
            return self._execute(raw, budget=budget)
        finally:
            self.lock.release()

    def _execute(self, raw, *, budget=None):
        try:
            require(isinstance(raw, bytes) and 0 < len(raw) <= BODY_LIMIT, "holder_executor_request_size")
            envelope = _json(raw)
            observation_envelope(envelope, self.binding, self.scope)
            require(raw == _canonical(envelope), "holder_executor_canonical_request")
            require(
                envelope["kind"] == self.kind
                and envelope["sample"] == self.sample
                and envelope["acquisition_sha256"] == self.acquisition
                and envelope["session"] == self.expected,
                "holder_executor_original_session",
            )
            budget = budget or _Budget(self.clock, time.monotonic)
            budget.request(envelope)
            key = _key(envelope)
            require(
                len(self.used) < 16
                and key not in self.used
                and envelope["command_id"] not in self.identifiers
                and envelope["challenge"] not in self.challenges,
                "holder_executor_replay_or_capacity",
            )
            # Consume before the identity read; a lost result is never retried.
            self.used.add(key)
            self.identifiers.add(envelope["command_id"])
            self.challenges.add(envelope["challenge"])
            result = self.session.verify()
            budget.request(envelope)
            require(
                all(result[key] == value for key, value in self.expected.items())
                and result["permission_denial_verified"] is False,
                "holder_executor_session_changed",
            )
            reply = {
                "schema": 1,
                "command_id": envelope["command_id"],
                "challenge": envelope["challenge"],
                "request_sha256": hashlib.sha256(raw).hexdigest(),
                "session": {
                    key: result[key]
                    for key in SESSION | {"started_at", "observed_at", "permission_denial_verified"}
                },
            }
            body = _canonical(reply)
            require(len(body) <= BODY_LIMIT, "holder_executor_reply_size")
            budget.remaining()
            return body
        except Exception:
            raise Rejected("holder_executor_unresolved_no_retry") from None


class TlsObservationSender:
    """One accepted socket, owned here, used once by the original journal.

    The holder connects out to the authenticated operator endpoint. Authenticate
    its purpose token before releasing the command; the journal reauthenticates
    the reply. This component neither binds nor accepts a listening socket.
    """

    def __init__(self, journal, accepted_socket, server_context, *, monotonic=None):
        require(isinstance(journal, HolderObservationJournal), "holder_exchange_original_journal")
        require(
            isinstance(accepted_socket, socket.socket)
            and not isinstance(accepted_socket, ssl.SSLSocket)
            and accepted_socket.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) == socket.SOCK_STREAM,
            "holder_exchange_accepted_socket",
        )
        _context(server_context, ssl.PROTOCOL_TLS_SERVER)
        server_context.set_alpn_protocols([PROTOCOL])
        server_context.num_tickets = 0
        self.journal, self.socket, self.context = journal, accepted_socket, server_context
        self.monotonic = monotonic or time.monotonic
        self.used = False

    def __call__(self, raw):
        require(not self.used, "holder_exchange_already_used")
        self.used = True
        try:
            _context(self.context, ssl.PROTOCOL_TLS_SERVER)
            require(isinstance(raw, bytes) and 0 < len(raw) <= BODY_LIMIT, "holder_exchange_request_size")
            envelope = _json(raw)
            self.journal._envelope(envelope)
            require(raw == _canonical(envelope), "holder_exchange_canonical_request")
            budget = _Budget(self.journal.clock, self.monotonic)
            budget.request(envelope)
            self.journal._unchanged(envelope)
            self.socket.settimeout(budget.remaining())
            with self.context.wrap_socket(self.socket, server_side=True) as channel:
                require(
                    channel.version() == "TLSv1.3" and channel.selected_alpn_protocol() == PROTOCOL,
                    "holder_exchange_tls_version_or_protocol",
                )
                token = _receive(channel, TOKEN_LIMIT, budget).decode("ascii")
                _bearer(token)
                self.journal.verifier.verify(envelope["kind"], token)
                del token
                self.journal._unchanged(envelope)
                _send(channel, raw, BODY_LIMIT, budget)
                token = _receive(channel, TOKEN_LIMIT, budget).decode("ascii")
                _bearer(token)
                reply = _receive(channel, BODY_LIMIT, budget)
                self.journal._unchanged(envelope)
                budget.remaining()
                return token, reply
        except Exception:
            raise Rejected("holder_exchange_unresolved_no_retry") from None
        finally:
            self.socket.close()


def _client_endpoint(endpoint, ca_pem):
    require(
        isinstance(endpoint, dict)
        and set(endpoint) == {"address", "port", "server_name", "certificate_sha256"}
        and type(endpoint["port"]) is int
        and 0 < endpoint["port"] <= 65535
        and isinstance(endpoint["server_name"], str)
        and 0 < len(endpoint["server_name"]) <= 253
        and all(32 < ord(c) < 127 for c in endpoint["server_name"])
        and _hash(endpoint["certificate_sha256"])
        and isinstance(ca_pem, str)
        and 0 < len(ca_pem) <= 65536,
        "holder_client_endpoint",
    )
    address = ipaddress.ip_address(endpoint["address"])
    require(not address.is_unspecified and not address.is_multicast, "holder_client_address")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.set_alpn_protocols([PROTOCOL])
    context.verify_flags |= ssl.VERIFY_X509_STRICT
    context.load_verify_locations(cadata=ca_pem)
    _context(context, ssl.PROTOCOL_TLS_CLIENT)
    return address, context


class HolderTlsClient:
    """Connect once to an explicit IP, verified hostname, private CA and leaf pin.

    There is no DNS fallback, proxy, HTTP redirect, reconnect or automatic retry.
    token_provider(audience) supplies only the purpose-specific holder token.
    """

    def __init__(self, executor, endpoint, ca_pem, token_provider, *, monotonic=None):
        require(
            isinstance(executor, HolderSessionExecutor) and callable(token_provider),
            "holder_client_components",
        )
        self.address, self.context = _client_endpoint(endpoint, ca_pem)
        self.endpoint, self.executor = deepcopy(endpoint), executor
        self.tokens = token_provider
        self.monotonic, self.used = monotonic or time.monotonic, False

    def run(self):
        require(not self.used, "holder_client_already_used")
        self.used = True
        try:
            _context(self.context, ssl.PROTOCOL_TLS_CLIENT)
            budget = _Budget(self.executor.clock, self.monotonic)
            family = socket.AF_INET if self.address.version == 4 else socket.AF_INET6
            with socket.socket(family, socket.SOCK_STREAM) as connection:
                connection.settimeout(budget.remaining())
                connection.connect((str(self.address), self.endpoint["port"]))
                connection.settimeout(budget.remaining())
                with self.context.wrap_socket(
                    connection, server_hostname=self.endpoint["server_name"]
                ) as channel:
                    require(
                        channel.version() == "TLSv1.3"
                        and channel.selected_alpn_protocol() == PROTOCOL
                        and hashlib.sha256(channel.getpeercert(binary_form=True)).hexdigest()
                        == self.endpoint["certificate_sha256"],
                        "holder_client_operator_certificate",
                    )
                    audience = "urn:idp:writer-holder:" + self.executor.binding
                    token = self.tokens(audience)
                    _send(channel, _bearer(token), TOKEN_LIMIT, budget)
                    del token
                    request = _receive(channel, BODY_LIMIT, budget)
                    reply = self.executor.execute(request, budget=budget)
                    token = self.tokens(audience)
                    _send(channel, _bearer(token), TOKEN_LIMIT, budget)
                    del token
                    _send(channel, reply, BODY_LIMIT, budget)
                    budget.remaining()
                    return {"reply_sent": True, "operator_receipt_confirmed": False}
        except Exception:
            raise Rejected("holder_client_unresolved_no_retry") from None
