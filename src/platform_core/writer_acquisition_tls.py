"""One holder-initiated acquisition exchange on an authenticated TLS connection.

No listener, endpoint, certificate, workflow or Pod is installed. The caller owns
the concrete original selections and supplies one already accepted operator socket.
"""

import hashlib
import socket
import ssl
import threading
import time
from copy import deepcopy

from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.writer_exchange import (
    BODY_LIMIT,
    PROTOCOL,
    TOKEN_LIMIT,
    _bearer,
    _Budget,
    _canonical,
    _client_endpoint,
    _context,
    _receive,
    _send,
)
from platform_core.writer_messages import _stamp
from platform_core.writer_remote import (
    HeldWriterAcquisitions,
    RemoteWriterAcquisitions,
    _body,
    _envelope,
    remote_ready,
)


def _deadline(budget, envelope):
    budget.expiry = _stamp(envelope["expires_at"])
    budget.remaining()


class TlsAcquisitionOperator:
    """Own one accepted socket; dispatch only through the original coordinator.

    Completion is sent after both original files have been durably read back.
    A failure is not retried, even if a historical observed result exists.
    """

    def __init__(self, remote, accepted_socket, server_context, *, monotonic=None):
        require(isinstance(remote, RemoteWriterAcquisitions), "acquisition_tls_original_coordinator")
        require(
            isinstance(accepted_socket, socket.socket)
            and not isinstance(accepted_socket, ssl.SSLSocket)
            and accepted_socket.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) == socket.SOCK_STREAM,
            "acquisition_tls_accepted_socket",
        )
        _context(server_context, ssl.PROTOCOL_TLS_SERVER)
        server_context.set_alpn_protocols([PROTOCOL])
        server_context.num_tickets = 0
        self.remote, self.socket, self.context = remote, accepted_socket, server_context
        self.monotonic, self.used = monotonic or time.monotonic, False
        self.lock = threading.Lock()
        self.channel, self.budget, self.envelope = None, None, None

    def collect(self, kind, sample):
        require(self.lock.acquire(blocking=False), "acquisition_tls_busy")
        try:
            require(not self.used, "acquisition_tls_already_used")
            self.used = True
            _context(self.context, ssl.PROTOCOL_TLS_SERVER)
            self.budget = _Budget(self.remote.clock, self.monotonic)
            self.socket.settimeout(self.budget.remaining())
            with self.context.wrap_socket(self.socket, server_side=True) as channel:
                self.channel = channel
                require(
                    channel.version() == "TLSv1.3" and channel.selected_alpn_protocol() == PROTOCOL,
                    "acquisition_tls_protocol",
                )
                receipt = self.remote.collect(kind, sample, self._exchange)
                self._complete(receipt)
                return receipt
        except Exception:
            raise Rejected("acquisition_tls_operator_unresolved_no_retry") from None
        finally:
            self.channel = None
            self.socket.close()
            self.lock.release()

    def _exchange(self, raw, begin):
        require(self.channel is not None and self.envelope is None, "acquisition_tls_dispatch_required")
        e = _body(raw)
        _envelope(e, self.remote.binding, self.remote.scope)
        self.envelope = deepcopy(e)
        budget, channel = self.budget, self.channel
        _deadline(budget, e)
        token = _receive(channel, TOKEN_LIMIT, budget).decode("ascii")
        _bearer(token)
        self.remote.verifier.verify(e["kind"], token)
        del token
        self.remote._current(e)
        _send(channel, raw, BODY_LIMIT, budget)
        token = _receive(channel, TOKEN_LIMIT, budget).decode("ascii")
        _bearer(token)
        intent = _receive(channel, BODY_LIMIT, budget)
        ack = begin(token, intent)
        del token
        _send(channel, ack, BODY_LIMIT, budget)
        token = _receive(channel, TOKEN_LIMIT, budget).decode("ascii")
        _bearer(token)
        reply = _receive(channel, BODY_LIMIT, budget)
        self.remote._current(e)
        budget.remaining()
        return token, reply

    def _complete(self, receipt):
        r, e = self.remote, self.envelope
        c = r.coordinator
        with c._lock():
            r._current(e)
            remote_ready(c)
            row = r._load()["requests"][e["kind"] + ":" + e["sample"]]
            acquisition = c._load()["slots"][e["kind"] + ":" + e["sample"]]
            require(
                row["envelope"] == e
                and row["receipt"] == receipt
                and receipt["acquisition_sha256"] == checksum(acquisition)
                and (_stamp(acquisition["session"]["expires_at"]) - r.clock()).total_seconds() > 30,
                "acquisition_tls_original_completion",
            )
            completion = {
                "schema": 1,
                "request_sha256": checksum(e),
                "acquisition": acquisition,
                "receipt_sha256": checksum(receipt),
            }
            _send(self.channel, _canonical(completion), BODY_LIMIT, self.budget)
            r._current(e)
            self.budget.remaining()


class HolderAcquisitionTlsClient:
    """Keep real objects in the holder and accept one exact completion message.

    Certificate chain, hostname, leaf pin and protocol are checked before tokens.
    No reconnect, provider refresh, fallback, automatic retry or credential export.
    """

    def __init__(self, holder, endpoint, ca_pem, token_provider, *, monotonic=None):
        require(
            isinstance(holder, HeldWriterAcquisitions) and callable(token_provider),
            "acquisition_tls_holder_components",
        )
        self.address, self.context = _client_endpoint(endpoint, ca_pem)
        self.holder, self.endpoint, self.tokens = holder, deepcopy(endpoint), token_provider
        self.monotonic, self.used = monotonic or time.monotonic, False
        self.lock, self.executor = threading.Lock(), None

    def run(self):
        require(self.lock.acquire(blocking=False), "acquisition_tls_holder_busy")
        try:
            require(not self.used and not self.holder.poisoned, "acquisition_tls_holder_already_used")
            self.used = True
            _context(self.context, ssl.PROTOCOL_TLS_CLIENT)
            budget = _Budget(self.holder.clock, self.monotonic)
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
                        "acquisition_tls_operator_certificate",
                    )
                    audience = "urn:idp:writer-holder:" + checksum(self.holder.binding)
                    self._token(channel, audience, budget)
                    request = _receive(channel, BODY_LIMIT, budget)
                    e = _body(request)
                    _envelope(e, self.holder.binding, self.holder.scope)
                    _deadline(budget, e)

                    def begin(intent):
                        self._token(channel, audience, budget)
                        _send(channel, intent, BODY_LIMIT, budget)
                        return _receive(channel, BODY_LIMIT, budget)

                    reply = self.holder.collect(request, begin)
                    budget.remaining()
                    self._token(channel, audience, budget)
                    _send(channel, reply, BODY_LIMIT, budget)
                    raw = _receive(channel, BODY_LIMIT, budget)
                    executor = self.holder.confirm(e["sample"], raw)
                    budget.remaining()
                    self.executor = executor
                    return {
                        "reply_sent": True,
                        "operator_receipt_confirmed": True,
                        "acquisition_sha256": executor.acquisition,
                    }
        except Exception:
            self.holder.poisoned = True
            self.executor = None
            raise Rejected("acquisition_tls_holder_unresolved_no_retry") from None
        finally:
            self.lock.release()

    def _token(self, channel, audience, budget):
        token = self.tokens(audience)
        _send(channel, _bearer(token), TOKEN_LIMIT, budget)
