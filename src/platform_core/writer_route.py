"""Explicit local userspace route to one literal overlay endpoint.

TLS still authenticates the original remote operator before any token. No
ambient proxy, DNS, fallback, daemon or network configuration is used here.
"""

import ipaddress
import socket

from platform_core.deletion_inventory import require
from platform_core.writer_exchange import _read

OVERLAY = ipaddress.ip_network("100.64.0.0/10")
RESERVED = tuple(ipaddress.ip_network(n) for n in ["100.100.0.0/24", "100.100.100.0/24", "100.115.92.0/23"])


def validate_route(route, address):
    if route is None:
        return
    require(
        isinstance(route, dict)
        and set(route) == {"address", "port"}
        and route["address"] == "127.0.0.1"
        and type(route["port"]) is int
        and 1024 <= route["port"] <= 65535
        and isinstance(address, ipaddress.IPv4Address)
        and address in OVERLAY
        and all(address not in network for network in RESERVED),
        "writer_route_exact_local_overlay_required",
    )


def connect_route(connection, address, port, route, budget):
    """SOCKS5 CONNECT to a literal IPv4; no authentication/DNS/fallback modes."""
    validate_route(route, address)
    require(type(port) is int and 1 <= port <= 65535, "writer_route_destination_port")
    connection.settimeout(budget.remaining())
    if route is None:
        connection.connect((str(address), port))
        budget.remaining()
        return
    require(connection.family == socket.AF_INET, "writer_route_ipv4_socket")
    connection.connect((route["address"], route["port"]))
    connection.settimeout(budget.remaining())
    connection.sendall(b"\x05\x01\x00")
    require(_read(connection, 2, budget) == b"\x05\x00", "writer_route_method_refused")
    connection.settimeout(budget.remaining())
    connection.sendall(b"\x05\x01\x00\x01" + address.packed + port.to_bytes(2, "big"))
    reply = _read(connection, 4, budget)
    require(reply[:3] == b"\x05\x00\x00" and reply[3] in {1, 4}, "writer_route_connect_refused")
    _read(connection, (4 if reply[3] == 1 else 16) + 2, budget)
    budget.remaining()
