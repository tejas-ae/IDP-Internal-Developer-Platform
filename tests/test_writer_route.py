# ruff: noqa: F401, F811
"""Fixed local SOCKS5 framing and real tunneled TLS; no real private VPN."""

import ipaddress
import select
import socket
import threading
from copy import deepcopy
from datetime import UTC, datetime

import pytest
from test_writer_runtime import (
    acquisition_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    case,
    certificates,
    context_case,
    issuer_case,
    policy_case,
    publication_case,
    remote_case,
)
from test_writer_runtime import setup as runtime_case

from platform_core.runner_contract import Rejected
from platform_core.writer_exchange import _Budget
from platform_core.writer_route import connect_route, validate_route
from platform_core.writer_runtime import HolderRuntime

TARGET = ipaddress.ip_address("100.81.0.2")
ROUTE = {"address": "127.0.0.1", "port": 1055}


class Stream:
    family = socket.AF_INET

    def __init__(self, response):
        self.response, self.sent, self.connections = response, [], []

    def settimeout(self, value):
        assert 0 < value <= 30

    def connect(self, target):
        self.connections.append(target)

    def sendall(self, raw):
        self.sent.append(raw)

    def recv(self, size):
        part, self.response = self.response[: min(size, 2)], self.response[min(size, 2) :]
        return part


@pytest.mark.parametrize("atyp,body", [(1, bytes(6)), (4, bytes(18))])
def test_route_uses_only_explicit_local_proxy_and_literal_target(atyp, body):
    stream = Stream(b"\x05\x00\x05\x00\x00" + bytes([atyp]) + body)
    connect_route(stream, TARGET, 5444, ROUTE, _Budget(lambda: datetime.now(UTC), lambda: 0))
    assert stream.connections == [("127.0.0.1", 1055)]
    assert stream.sent == [b"\x05\x01\x00", b"\x05\x01\x00\x01" + TARGET.packed + (5444).to_bytes(2, "big")]


@pytest.mark.parametrize(
    "response",
    [
        b"\x05\xff",
        b"\x05\x02",
        b"\x04\x00",
        b"\x05\x00\x05\x05\x00\x01",
        b"\x05\x00\x05\x00\x01\x01",
        b"\x05\x00\x05\x00\x00\x03",
        b"\x05",
    ],
)
def test_proxy_refusal_or_ambiguous_reply_never_falls_back(response):
    stream = Stream(response)
    with pytest.raises(Rejected):
        connect_route(stream, TARGET, 5444, ROUTE, _Budget(lambda: datetime.now(UTC), lambda: 0))
    assert len(stream.connections) == 1


@pytest.mark.parametrize(
    "target,route",
    [
        ("8.8.8.8", ROUTE),
        ("127.0.0.1", ROUTE),
        ("100.100.100.100", ROUTE),
        ("100.100.0.2", ROUTE),
        ("100.115.92.2", ROUTE),
        ("fd7a:115c:a1e0::2", ROUTE),
        ("100.81.0.2", {"address": "localhost", "port": 1055}),
        ("100.81.0.2", {"address": "10.0.0.1", "port": 1055}),
        ("100.81.0.2", {"address": "127.0.0.1", "port": True}),
        ("100.81.0.2", {"address": "127.0.0.1", "port": 80}),
        ("100.81.0.2", {**ROUTE, "password": "unused"}),
    ],
)
def test_explicit_route_refuses_public_reserved_or_foreign_configuration(target, route):
    with pytest.raises(Rejected, match="exact_local_overlay"):
        validate_route(route, ipaddress.ip_address(target))


def test_route_deadline_refuses_before_connecting():
    tick = 0
    budget = _Budget(lambda: datetime.now(UTC), lambda: tick)
    tick = 31
    stream = Stream(b"")
    with pytest.raises(Rejected, match="deadline"):
        connect_route(stream, TARGET, 5444, ROUTE, budget)
    assert not stream.connections


@pytest.mark.parametrize("wrong_pin", [False, True])
def test_real_tls_preserves_endpoint_identity_and_original_objects_through_local_proxy(
    runtime_case, certificates, wrong_pin
):
    s = runtime_case
    errors, wire, requests = [], bytearray(), []

    def exact(connection, size):
        result = b""
        while len(result) < size:
            part = connection.recv(size - len(result))
            assert part
            result += part
        return result

    with socket.socket() as proxy:
        proxy.bind(("127.0.0.1", 0))
        proxy.listen(1)
        proxy.settimeout(3)

        def factory(kind, endpoint, tokens):
            selected = deepcopy(endpoint)
            selected["address"] = str(TARGET)
            if wrong_pin:
                selected["certificate_sha256"] = "0" * 64

            def forward():
                try:
                    incoming, _ = proxy.accept()
                    with incoming:
                        incoming.settimeout(3)
                        assert exact(incoming, 3) == b"\x05\x01\x00"
                        incoming.sendall(b"\x05\x00")
                        request = exact(incoming, 10)
                        requests.append(request)
                        assert request == b"\x05\x01\x00\x01" + TARGET.packed + endpoint["port"].to_bytes(
                            2, "big"
                        )
                        with socket.create_connection(("127.0.0.1", endpoint["port"]), timeout=3) as outgoing:
                            incoming.sendall(b"\x05\x00\x00\x01" + bytes(6))
                            while True:
                                readable, _, _ = select.select([incoming, outgoing], [], [], 3)
                                assert readable
                                for source in readable:
                                    raw = source.recv(65536)
                                    if not raw:
                                        return
                                    wire.extend(raw)
                                    (outgoing if source is incoming else incoming).sendall(raw)
                except Exception as error:
                    errors.append(error)

            s["proxy_thread"] = threading.Thread(target=forward, daemon=True)
            s["proxy_thread"].start()
            return HolderRuntime(
                s["holders"][kind],
                selected,
                certificates["ca"],
                tokens,
                userspace_proxy={"address": "127.0.0.1", "port": proxy.getsockname()[1]},
            )

        with s["connection"](client_factory=factory) as (operator, record):
            if wrong_pin:
                with pytest.raises(Rejected):
                    operator.open()
            else:
                operator.open()
                operator.acquire("old")
                operator.observe("old")
                operator.finish()
        s["proxy_thread"].join(3)
        assert not s["proxy_thread"].is_alive()
    assert len(requests) == 1
    assert s["sign"]("publisher").encode() not in wire and b"fixture-secret" not in wire
    if wrong_pin:
        assert record["errors"] and not record["tokens"] and not s["issuer"].requests
    else:
        assert not errors and not record["errors"]
        assert record["results"] == [{"commands_completed": 2, "permission_denial_verified": False}]
