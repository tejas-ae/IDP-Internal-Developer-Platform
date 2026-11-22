"""Operator-only startup ordering and bounded, non-secret open diagnostics."""

import math
import ssl
from copy import deepcopy

from platform_core.deletion_inventory import require
from platform_core.runner_contract import Rejected
from platform_core.writer_exchange import (
    BODY_LIMIT,
    TOKEN_LIMIT,
    _bearer,
    _canonical,
    _context,
    _receive,
    _send,
)
from platform_core.writer_prepared_stream import PreparedOperatorStream
from platform_core.writer_runtime import (
    PROTOCOL,
    OperatorHolderConnection,
    _control,
    _Lifetime,
    _OperationBudget,
)

REASONS = frozenset(
    {
        "holder_startup_deadline",
        "holder_exchange_deadline",
        "holder_runtime_tls_protocol",
        "prepared_stream_early_socket_use",
        "holder_stream_ready_deadline",
        "holder_stream_deadline",
    }
)


class StartupHolderConnection(OperatorHolderConnection):
    def __init__(self, *args, stream=None, **kwargs):
        super().__init__(*args, **kwargs)
        require(self.startup is not None and self.kind == "runner", "startup_connection_runner_required")
        if stream is not None:
            require(
                type(stream) is PreparedOperatorStream
                and stream.startup is self.startup
                and stream.connection is self.socket
                and stream.used
                and not stream.started,
                "startup_connection_original_stream",
            )
        self.stream = self._original_stream = stream
        self._open_diagnostic = None

    @property
    def open_diagnostic(self):
        return deepcopy(self._open_diagnostic)

    def _checkpoint(self, stage):
        elapsed = self.monotonic() - self._open_started
        require(
            math.isfinite(elapsed)
            and elapsed >= 0
            and (
                not self._open_diagnostic["checkpoints"]
                or elapsed >= self._open_diagnostic["checkpoints"][-1]["elapsed_seconds"]
            ),
            "startup_connection_clock",
        )
        self._open_diagnostic["stage"] = stage
        self._open_diagnostic["checkpoints"].append({"stage": stage, "elapsed_seconds": elapsed})

    def _token(self, budget):
        self._checkpoint("token_receive")
        token = _receive(self.channel, TOKEN_LIMIT, budget).decode("ascii")
        _bearer(token)
        self._checkpoint("token_verify")
        authentication = self.remote.verifier.verify(self.kind, token)
        del token
        budget.remaining()
        return authentication

    def open(self):
        require(self.lock.acquire(blocking=False), "holder_runtime_busy")
        try:
            require(not self.used and not self.closed, "holder_runtime_already_opened")
            self.used = True
            self._open_started = self.monotonic()
            self._open_diagnostic = {"outcome": "in_progress", "stage": "preflight", "checkpoints": []}
            self._checkpoint("preflight")
            self.startup.remaining()
            self._components()
            require(self.stream is self._original_stream, "startup_connection_original_stream")
            _context(self.context, ssl.PROTOCOL_TLS_SERVER)
            self.life = _Lifetime(self.remote.clock, self.monotonic, self.seconds)
            # Operator preflight is outside the peer's handshake operation.
            # The original native process deadline still covers all preparation.
            self._checkpoint("stream_release")
            if self.stream is not None:
                require(
                    self.stream.connection is self.socket and self.stream.startup is self.startup,
                    "startup_connection_original_stream",
                )
                self.stream.start()
            budget = _OperationBudget(self.remote.clock, self.monotonic, self.life, self.startup)
            self._checkpoint("tls_handshake")
            self.socket.settimeout(budget.remaining())
            self.channel = self.context.wrap_socket(self.socket, server_side=True)
            self._checkpoint("tls_protocol")
            require(
                self.channel.version() == "TLSv1.3" and self.channel.selected_alpn_protocol() == PROTOCOL,
                "holder_runtime_tls_protocol",
            )
            self._token(budget)
            self._checkpoint("post_auth_checks")
            self._components()
            self._checkpoint("ready_send")
            _send(
                self.channel,
                _canonical(_control("ready", 0, self.kind, self.binding, self.scope)),
                BODY_LIMIT,
                budget,
            )
            self.life.remaining()
            self.startup.complete()
            self._checkpoint("complete")
            self._open_diagnostic["outcome"] = "complete"
            return self
        except BaseException as error:
            if self._open_diagnostic is not None:
                category = (
                    "timeout"
                    if isinstance(error, TimeoutError)
                    else "tls_error"
                    if isinstance(error, ssl.SSLError)
                    else "guard_rejected"
                    if isinstance(error, Rejected)
                    else "transport_error"
                    if isinstance(error, OSError)
                    else "unexpected_error"
                    if isinstance(error, Exception)
                    else "interrupted"
                )
                self._open_diagnostic.update(outcome="failed", category=category)
                if (
                    isinstance(error, Rejected)
                    and error.args
                    and isinstance(error.args[0], str)
                    and error.args[0] in REASONS
                ):
                    self._open_diagnostic["reason"] = error.args[0]
            self._fail()
            if not isinstance(error, Exception):
                raise
            raise Rejected("holder_runtime_open_unresolved_no_retry") from None
        finally:
            self.lock.release()


def _matches_operator_reader(remote, journal, attachment, operator):
    from platform_core.writer_bootstrap import OriginalWriterOperator

    runner = remote.verifier.contexts.runner
    if operator is None:
        return attachment.reader is runner
    return (
        type(operator) is OriginalWriterOperator
        and operator.remote is remote
        and operator.observations is journal
        and operator.contexts.runner is runner
        and operator.sources.runner_holder is attachment.reader
        and operator.startup is attachment.startup
        and operator.pre_release is not None
        and operator.pre_release._operator is operator
        and operator.pre_release._phase == "released"
        and runner.guard == operator.guard
        and runner.client is attachment.reader.client
        and runner.selected == attachment.reader.selected
        and runner.scope == attachment.reader.scope
    )


def prepared_runner_connection(remote, journal, attachment, context, *, monotonic=None, operator=None):
    """Compose original components without sending a marker or opening TLS.

    The caller must explicitly open the returned one-use connection and retain
    the attachment context. No metadata loader can substitute for these objects.
    """
    from platform_core.writer_prepared_stream import PreparedHolderAttachment
    from platform_core.writer_remote import RemoteWriterAcquisitions

    require(
        isinstance(remote, RemoteWriterAcquisitions)
        and type(attachment) is PreparedHolderAttachment
        and attachment.used
        and not hasattr(attachment, "_startup_connection_claim")
        and _matches_operator_reader(remote, journal, attachment, operator)
        and attachment.startup is attachment.reader.client.startup
        and attachment.connection is not None
        and type(attachment.stream) is PreparedOperatorStream
        and attachment.stream.connection is attachment.connection
        and attachment.stream.startup is attachment.startup
        and not attachment.stream.started
        and attachment.child.poll() is None
        and not attachment.expired
        and not attachment.stderr_error,
        "startup_connection_original_attachment",
    )
    attachment._current()
    attachment._startup_connection_claim = object()
    try:
        return StartupHolderConnection(
            remote,
            journal,
            "runner",
            attachment.connection,
            context,
            seconds=attachment.seconds,
            startup=attachment.startup,
            stream=attachment.stream,
            monotonic=monotonic,
        )
    except BaseException:
        attachment.startup.fail()
        raise
