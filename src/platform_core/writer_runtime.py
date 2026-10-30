"""Keep original holder objects across explicitly selected TLS commands.

Idle time is bounded separately from each unchanged thirty-second operation.
No reconnect, credential export, policy action or listener installation occurs.
"""

import hashlib
import ipaddress
import socket
import ssl
import threading
import time
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime

from platform_core.deletion_inventory import checksum, require
from platform_core.runner_contract import Rejected
from platform_core.writer_acquisition_tls import _deadline
from platform_core.writer_exchange import (
    BODY_LIMIT,
    TOKEN_LIMIT,
    _bearer,
    _Budget,
    _canonical,
    _client_endpoint,
    _context,
    _receive,
    _send,
)
from platform_core.writer_messages import HolderObservationJournal, _hash, _stamp
from platform_core.writer_remote import HeldWriterAcquisitions, RemoteWriterAcquisitions, _body, remote_ready
from platform_core.writer_route import connect_route, validate_route
from platform_core.writer_startup import HolderStartupBudget

PROTOCOL = "idp-holder-runtime/1"
MAX_COMMANDS = 64
RUNNER_MAX_COMMANDS = 16


def _capacity(kind):
    return MAX_COMMANDS if kind == "publisher" else RUNNER_MAX_COMMANDS


class OperatorHolderListener:
    """Bind one explicit private/loopback address; consume each selected kind once.

    Original controller objects come from the trusted operator, never a profile
    file. The owner must approve the reachable private route before live hosting.
    This helper does not create that route, a firewall rule or a certificate.
    """

    def __init__(self, remote, journal, address, port, context, *, accept_seconds=60, seconds=900):
        require(
            isinstance(remote, RemoteWriterAcquisitions)
            and isinstance(journal, HolderObservationJournal)
            and remote.coordinator is journal.coordinator
            and remote.verifier is journal.verifier,
            "holder_listener_original_components",
        )
        require(isinstance(address, str), "holder_listener_address")
        try:
            selected = ipaddress.ip_address(address)
        except ValueError:
            raise Rejected("holder_listener_address") from None
        require(
            str(selected) == address
            and not selected.is_unspecified
            and not selected.is_multicast
            and not selected.is_link_local
            and (selected.is_loopback or selected.is_private),
            "holder_listener_private_address",
        )
        require(type(port) is int and 1024 <= port <= 65535, "holder_listener_port")
        require(type(accept_seconds) is int and 1 <= accept_seconds <= 120, "holder_listener_accept_window")
        require(type(seconds) is int and 1 <= seconds <= 1800, "holder_runtime_lifetime")
        _context(context, ssl.PROTOCOL_TLS_SERVER)
        self.remote, self.journal, self.context = remote, journal, context
        self.address, self.port = selected, port
        self.accept_seconds, self.seconds = accept_seconds, seconds
        self.socket, self.used, self.selected = None, False, set()
        self.connections, self.lock = [], threading.Lock()

    def __enter__(self):
        require(self.lock.acquire(blocking=False), "holder_listener_busy")
        try:
            require(not self.used, "holder_listener_already_used")
            self.used = True
            self.remote._components()
            self.journal._components()
            family = socket.AF_INET if self.address.version == 4 else socket.AF_INET6
            self.socket = socket.socket(family, socket.SOCK_STREAM)
            self.socket.bind((str(self.address), self.port))
            self.socket.listen(2)
            self.socket.settimeout(self.accept_seconds)
            return self
        except BaseException:
            self.close()
            raise
        finally:
            self.lock.release()

    def accept(self, kind):
        require(self.lock.acquire(blocking=False), "holder_listener_busy")
        try:
            require(
                self.socket is not None and kind in {"publisher", "runner"} and kind not in self.selected,
                "holder_listener_one_original_connection",
            )
            self.selected.add(kind)
            accepted, _ = self.socket.accept()
            try:
                connection = OperatorHolderConnection(
                    self.remote, self.journal, kind, accepted, self.context, seconds=self.seconds
                )
                self.connections.append(connection)
                return connection.open()
            except BaseException:
                accepted.close()
                raise
        finally:
            self.lock.release()

    def close(self):
        for connection in self.connections:
            connection.close()
        if self.socket is not None:
            self.socket.close()
            self.socket = None

    def __exit__(self, *_):
        self.close()


def _control(command, sequence, kind, binding, scope):
    return {
        "schema": 1,
        "command": command,
        "sequence": sequence,
        "kind": kind,
        "binding_sha256": checksum(binding),
        "holder_selection_sha256": scope,
    }


def _expected(value, command, sequence, kind, binding, scope):
    require(
        isinstance(value, dict)
        and type(value.get("schema")) is int
        and type(value.get("sequence")) is int
        and value == _control(command, sequence, kind, binding, scope),
        "holder_runtime_control_changed",
    )


class _Lifetime:
    """A bounded idle/connection lifetime, never an external-action lease."""

    def __init__(self, clock, monotonic, seconds):
        require(type(seconds) is int and 1 <= seconds <= 1800, "holder_runtime_lifetime")
        self.clock, self.monotonic, self.seconds = clock, monotonic, seconds
        self.wall = self.last_wall = clock()
        self.tick = self.last_tick = monotonic()
        self.remaining()

    def remaining(self):
        now, tick = self.clock(), self.monotonic()
        require(
            isinstance(now, datetime)
            and now.tzinfo is not None
            and isinstance(self.wall, datetime)
            and self.wall.tzinfo is not None
            and now >= self.last_wall
            and tick >= self.last_tick,
            "holder_runtime_clock",
        )
        self.last_wall, self.last_tick = now, tick
        left = min(self.seconds - (tick - self.tick), self.seconds - (now - self.wall).total_seconds())
        require(0 < left <= self.seconds, "holder_runtime_lifetime_expired")
        return left


class _OperationBudget(_Budget):
    """Every frame/action uses the shorter operation and connection deadline."""

    def __init__(self, clock, monotonic, life, startup=None):
        self.life, self.startup = life, startup
        super().__init__(clock, monotonic)

    def remaining(self):
        remaining = min(super().remaining(), self.life.remaining())
        return remaining if self.startup is None else self.startup.limit(remaining)


class OperatorHolderConnection:
    """One accepted connection, one original holder, explicit acquire/observe only.

    The trusted caller constructs the original live controllers and selects each
    command. No metadata file or uploaded flag can substitute for those objects.
    """

    def __init__(
        self, remote, journal, kind, accepted_socket, context, *, seconds=900, monotonic=None, startup=None
    ):
        require(
            isinstance(remote, RemoteWriterAcquisitions)
            and isinstance(journal, HolderObservationJournal)
            and remote.coordinator is journal.coordinator
            and remote.verifier is journal.verifier
            and kind in {"publisher", "runner"},
            "holder_runtime_original_components",
        )
        require(
            isinstance(accepted_socket, socket.socket)
            and not isinstance(accepted_socket, ssl.SSLSocket)
            and accepted_socket.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) == socket.SOCK_STREAM,
            "holder_runtime_accepted_socket",
        )
        _context(context, ssl.PROTOCOL_TLS_SERVER)
        require(type(seconds) is int and 1 <= seconds <= 1800, "holder_runtime_lifetime")
        context.set_alpn_protocols([PROTOCOL])
        context.num_tickets = 0
        self.remote, self.journal, self.kind = remote, journal, kind
        self.binding, self.scope = deepcopy(remote.binding), remote.scope
        self.socket, self.context, self.seconds = accepted_socket, context, seconds
        self.monotonic = monotonic or time.monotonic
        self.channel, self.life = None, None
        self.sequence, self.used, self.poisoned, self.closed = 0, False, False, False
        self.lock = threading.Lock()
        self.startup = self._original_startup = startup
        if startup is not None:
            require(
                isinstance(startup, HolderStartupBudget)
                and kind == "runner"
                and getattr(remote.verifier.contexts.runner.client, "startup", None) is startup,
                "holder_runtime_original_startup",
            )
            startup.match(self.binding, remote.verifier.contexts.runner.selected)

    def _components(self):
        require(self.startup is self._original_startup, "holder_runtime_startup_changed")
        if self.startup is not None:
            self.startup.match(self.binding, self.remote.verifier.contexts.runner.selected)
            self.startup.limit(60)
        self.remote._components()
        self.journal._components()
        require(
            self.remote.binding == self.journal.binding == self.binding
            and self.remote.scope == self.journal.holder_scope == self.scope,
            "holder_runtime_selection_changed",
        )

    def _token(self, budget):
        token = _receive(self.channel, TOKEN_LIMIT, budget).decode("ascii")
        _bearer(token)
        authentication = self.remote.verifier.verify(self.kind, token)
        del token
        budget.remaining()
        return authentication

    def open(self):
        require(self.lock.acquire(blocking=False), "holder_runtime_busy")
        try:
            require(not self.used and not self.closed, "holder_runtime_already_opened")
            self.used = True
            if self.startup is not None:
                self.startup.remaining()
            self._components()
            _context(self.context, ssl.PROTOCOL_TLS_SERVER)
            self.life = _Lifetime(self.remote.clock, self.monotonic, self.seconds)
            budget = _OperationBudget(self.remote.clock, self.monotonic, self.life, self.startup)
            self.socket.settimeout(budget.remaining())
            self.channel = self.context.wrap_socket(self.socket, server_side=True)
            require(
                self.channel.version() == "TLSv1.3" and self.channel.selected_alpn_protocol() == PROTOCOL,
                "holder_runtime_tls_protocol",
            )
            self._token(budget)
            self._components()
            _send(
                self.channel,
                _canonical(_control("ready", 0, self.kind, self.binding, self.scope)),
                BODY_LIMIT,
                budget,
            )
            self.life.remaining()
            if self.startup is not None:
                self.startup.complete()
            return self
        except BaseException as error:
            self._fail()
            if not isinstance(error, Exception):
                raise
            raise Rejected("holder_runtime_open_unresolved_no_retry") from None
        finally:
            self.lock.release()

    def _fail(self):
        if self._original_startup is not None:
            self._original_startup.fail()
        self.poisoned = self.remote.poisoned = self.journal.poisoned = True
        self.close()

    def close(self):
        self.closed = True
        if self.channel is not None:
            self.channel.close()
        self.socket.close()

    @contextmanager
    def _operation(self):
        require(self.lock.acquire(blocking=False), "holder_runtime_busy")
        try:
            require(
                self.channel is not None and not self.closed and not self.poisoned, "holder_runtime_closed"
            )
            self._components()
            self.life.remaining()
            require(self.sequence < _capacity(self.kind), "holder_runtime_capacity")
            self.sequence += 1
            budget = _OperationBudget(self.remote.clock, self.monotonic, self.life)
            _send(
                self.channel,
                _canonical(_control("authenticate", self.sequence, self.kind, self.binding, self.scope)),
                BODY_LIMIT,
                budget,
            )
            self._token(budget)
            yield budget
            budget.remaining()
            self.life.remaining()
        except BaseException as error:
            self._fail()
            if not isinstance(error, Exception):
                raise
            raise Rejected("holder_runtime_operation_unresolved_no_retry") from None
        finally:
            self.lock.release()

    def _confirmation_ack(self, request, completion, budget):
        acknowledgement = _body(_receive(self.channel, BODY_LIMIT, budget))
        require(
            type(acknowledgement.get("schema")) is int
            and type(acknowledgement.get("sequence")) is int
            and acknowledgement
            == {
                "schema": 1,
                "sequence": self.sequence,
                "request_sha256": hashlib.sha256(request).hexdigest(),
                "completion_sha256": hashlib.sha256(completion).hexdigest(),
            },
            "holder_runtime_completion_acknowledgement",
        )

    def acquire(self, sample):
        require(sample in {"old", "later"}, "holder_runtime_sample")
        with self._operation() as budget:
            request = None

            def exchange(raw, begin):
                nonlocal request
                require(request is None, "holder_runtime_duplicate_exchange")
                request = raw
                envelope = _body(raw)
                require(envelope["kind"] == self.kind, "holder_runtime_kind")
                _deadline(budget, envelope)
                _send(self.channel, raw, BODY_LIMIT, budget)
                token = _receive(self.channel, TOKEN_LIMIT, budget).decode("ascii")
                intent = _receive(self.channel, BODY_LIMIT, budget)
                acknowledgement = begin(token, intent)
                del token
                _send(self.channel, acknowledgement, BODY_LIMIT, budget)
                token = _receive(self.channel, TOKEN_LIMIT, budget).decode("ascii")
                result = _receive(self.channel, BODY_LIMIT, budget)
                return token, result

            receipt = self.remote.collect(self.kind, sample, exchange)
            envelope = _body(request)
            coordinator = self.remote.coordinator
            with coordinator._lock():
                self.remote._current(envelope)
                remote_ready(coordinator)
                slot = self.kind + ":" + sample
                row = self.remote._load()["requests"][slot]
                acquisition = coordinator._load()["slots"][slot]
                require(
                    row["envelope"] == envelope
                    and row["receipt"] == receipt
                    and receipt["acquisition_sha256"] == checksum(acquisition)
                    and (_stamp(acquisition["session"]["expires_at"]) - self.remote.clock()).total_seconds()
                    > 30,
                    "holder_runtime_original_completion",
                )
                completion = _canonical(
                    {
                        "schema": 1,
                        "request_sha256": checksum(envelope),
                        "acquisition": acquisition,
                        "receipt_sha256": checksum(receipt),
                    }
                )
                _send(self.channel, completion, BODY_LIMIT, budget)
                self.remote._current(envelope)
            self._confirmation_ack(request, completion, budget)
            self.remote._current(envelope)
            return receipt

    def observe(self, sample):
        require(sample in {"old", "later"}, "holder_runtime_sample")
        with self._operation() as budget:
            envelope = self.journal.prepare(self.kind, sample)
            _deadline(budget, envelope)
            request = _canonical(envelope)

            def exchange(raw):
                require(raw == request, "holder_runtime_observation_changed")
                self.journal._unchanged(envelope)
                _send(self.channel, raw, BODY_LIMIT, budget)
                token = _receive(self.channel, TOKEN_LIMIT, budget).decode("ascii")
                result = _receive(self.channel, BODY_LIMIT, budget)
                self.journal._unchanged(envelope)
                return token, result

            receipt = self.journal.dispatch(envelope, exchange)
            completion = _canonical(
                {
                    "schema": 1,
                    "request_sha256": hashlib.sha256(request).hexdigest(),
                    "receipt_sha256": checksum(receipt),
                }
            )
            _send(self.channel, completion, BODY_LIMIT, budget)
            self._confirmation_ack(request, completion, budget)
            self.journal._unchanged(envelope)
            return receipt

    def finish(self):
        require(self.lock.acquire(blocking=False), "holder_runtime_busy")
        try:
            require(
                self.channel is not None and not self.poisoned and not self.closed, "holder_runtime_closed"
            )
            self.life.remaining()
            budget = _OperationBudget(self.remote.clock, self.monotonic, self.life)
            sequence = self.sequence + 1
            _send(
                self.channel,
                _canonical(_control("finish", sequence, self.kind, self.binding, self.scope)),
                BODY_LIMIT,
                budget,
            )
            value = _body(_receive(self.channel, BODY_LIMIT, budget))
            _expected(value, "finished", sequence, self.kind, self.binding, self.scope)
        except BaseException as error:
            self._fail()
            if not isinstance(error, Exception):
                raise
            raise Rejected("holder_runtime_finish_unresolved_no_retry") from None
        finally:
            self.close()
            self.lock.release()


class HolderRuntime:
    """Connect once; retain actual old/later objects while awaiting fixed commands.

    Every operation reauthenticates through a fresh purpose-token read. An idle
    connection supplies no authority and never refreshes an AWS credential.
    """

    def __init__(
        self,
        holder,
        endpoint,
        ca_pem,
        token_provider,
        *,
        seconds=900,
        monotonic=None,
        userspace_proxy=None,
        connected_socket=None,
        publisher_api=None,
        runner_state_api=None,
    ):
        require(
            isinstance(holder, HeldWriterAcquisitions) and callable(token_provider), "holder_runtime_holder"
        )
        require(type(seconds) is int and 1 <= seconds <= 1800, "holder_runtime_lifetime")
        self.address, self.context = _client_endpoint(endpoint, ca_pem)
        validate_route(userspace_proxy, self.address)
        if connected_socket is not None:
            require(
                isinstance(connected_socket, socket.socket)
                and not isinstance(connected_socket, ssl.SSLSocket)
                and connected_socket.family == socket.AF_UNIX
                and connected_socket.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) == socket.SOCK_STREAM
                and self.address.is_loopback
                and userspace_proxy is None,
                "holder_runtime_local_stream_required",
            )
            connected_socket.getpeername()
        self.connected_socket = connected_socket
        self.route = deepcopy(userspace_proxy)
        self.context.set_alpn_protocols([PROTOCOL])
        self.holder, self.endpoint, self.tokens = holder, deepcopy(endpoint), token_provider
        self.seconds, self.monotonic = seconds, monotonic or time.monotonic
        self.used = False
        self.lock = threading.Lock()
        require(publisher_api is None or callable(publisher_api), "holder_runtime_publisher_api")
        self.publisher_api = publisher_api
        self.publisher_probes = None
        require(runner_state_api is None or callable(runner_state_api), "holder_runtime_runner_state_api")
        self.runner_state_api = runner_state_api
        self.runner_state_probe = None
        self.results = []

    @contextmanager
    def _transport(self, budget):
        if self.connected_socket is not None:
            with self.connected_socket as connection:
                connection.settimeout(budget.remaining())
                yield connection
        else:
            family = socket.AF_INET if self.address.version == 4 else socket.AF_INET6
            with socket.socket(family, socket.SOCK_STREAM) as connection:
                connection.settimeout(budget.remaining())
                connect_route(connection, self.address, self.endpoint["port"], self.route, budget)
                yield connection

    def _token(self, channel, budget):
        budget.remaining()
        token = self.tokens("urn:idp:writer-holder:" + checksum(self.holder.binding))
        _send(channel, _bearer(token), TOKEN_LIMIT, budget)
        del token

    def _complete(self, channel, request, completion, sequence, budget):
        acknowledgement = _canonical(
            {
                "schema": 1,
                "sequence": sequence,
                "request_sha256": hashlib.sha256(request).hexdigest(),
                "completion_sha256": hashlib.sha256(completion).hexdigest(),
            }
        )
        _send(channel, acknowledgement, BODY_LIMIT, budget)

    def _execute(self, channel, request, sequence, budget):
        holder = self.holder
        envelope = _body(request)
        _deadline(budget, envelope)
        if envelope.get("command") == "acquire_session":

            def begin(intent):
                self._token(channel, budget)
                _send(channel, intent, BODY_LIMIT, budget)
                return _receive(channel, BODY_LIMIT, budget)

            reply = holder.collect(request, begin)
            self._token(channel, budget)
            _send(channel, reply, BODY_LIMIT, budget)
            completion = _receive(channel, BODY_LIMIT, budget)
            holder.confirm(envelope["sample"], completion)
        elif envelope.get("command") == "runner_state_read":
            require(holder.kind == "runner", "holder_runtime_runner_only")
            from platform_core.runner_state_probe import HeldRunnerStateProbe

            if self.runner_state_probe is None:
                self.runner_state_probe = HeldRunnerStateProbe(holder, self.runner_state_api)
            completion = self.runner_state_probe.execute(self, channel, request, budget)
        elif envelope.get("command") == "publisher_probe":
            from platform_core.publisher_probe_handoff import HeldPublisherProbes

            require(holder.kind == "publisher", "holder_runtime_publisher_only")
            if self.publisher_probes is None:
                self.publisher_probes = HeldPublisherProbes(holder, self.publisher_api)
            completion = self.publisher_probes.execute(self, channel, request, budget)
        else:
            require(
                envelope.get("command") == "observe_session"
                and envelope.get("kind") == holder.kind
                and envelope.get("sample") in holder.confirmed
                and envelope.get("sample") in holder.executors,
                "holder_runtime_confirmed_executor_required",
            )
            executor = holder.executors[envelope["sample"]]
            reply = executor.execute(request, budget=budget)
            self._token(channel, budget)
            _send(channel, reply, BODY_LIMIT, budget)
            completion = _receive(channel, BODY_LIMIT, budget)
            value = _body(completion)
            require(
                set(value) == {"schema", "request_sha256", "receipt_sha256"}
                and type(value["schema"]) is int
                and value["schema"] == 1
                and value["request_sha256"] == hashlib.sha256(request).hexdigest()
                and _hash(value["receipt_sha256"]),
                "holder_runtime_observation_completion",
            )
        self._complete(channel, request, completion, sequence, budget)
        budget.remaining()
        self.results.append(
            {"command": envelope["command"], "sample": envelope["sample"], "operator_receipt_confirmed": True}
        )

    def run(self):
        require(self.lock.acquire(blocking=False), "holder_runtime_busy")
        holder = self.holder
        try:
            require(not self.used and not holder.poisoned, "holder_runtime_already_used")
            self.used = True
            _context(self.context, ssl.PROTOCOL_TLS_CLIENT)
            life = _Lifetime(holder.clock, self.monotonic, self.seconds)
            budget = _OperationBudget(holder.clock, self.monotonic, life)
            with self._transport(budget) as connection:
                with self.context.wrap_socket(
                    connection, server_hostname=self.endpoint["server_name"]
                ) as channel:
                    require(
                        channel.version() == "TLSv1.3"
                        and channel.selected_alpn_protocol() == PROTOCOL
                        and hashlib.sha256(channel.getpeercert(binary_form=True)).hexdigest()
                        == self.endpoint["certificate_sha256"],
                        "holder_runtime_operator_certificate",
                    )
                    self._token(channel, budget)
                    ready = _body(_receive(channel, BODY_LIMIT, budget))
                    _expected(ready, "ready", 0, holder.kind, holder.binding, holder.scope)
                    for sequence in range(1, _capacity(holder.kind) + 2):
                        prompt = _body(_receive(channel, BODY_LIMIT, life))
                        if prompt.get("command") == "finish":
                            _expected(prompt, "finish", sequence, holder.kind, holder.binding, holder.scope)
                            budget = _OperationBudget(holder.clock, self.monotonic, life)
                            _send(
                                channel,
                                _canonical(
                                    _control("finished", sequence, holder.kind, holder.binding, holder.scope)
                                ),
                                BODY_LIMIT,
                                budget,
                            )
                            life.remaining()
                            return {
                                "commands_completed": len(self.results),
                                "permission_denial_verified": False,
                            }
                        require(sequence <= _capacity(holder.kind), "holder_runtime_capacity")
                        _expected(prompt, "authenticate", sequence, holder.kind, holder.binding, holder.scope)
                        budget = _OperationBudget(holder.clock, self.monotonic, life)
                        self._token(channel, budget)
                        request = _receive(channel, BODY_LIMIT, budget)
                        self._execute(channel, request, sequence, budget)
                        life.remaining()
        except BaseException as error:
            holder.poisoned = True
            if not isinstance(error, Exception):
                raise
            raise Rejected("holder_runtime_unresolved_no_reconnect") from None
        finally:
            self.lock.release()
