"""Local Temporal connectivity. Remote hosting needs an authenticated profile."""

import os
import re
from dataclasses import dataclass

from dotenv import dotenv_values


def local_docker_network() -> str:
    """Select an explicitly named project bridge, preserving the existing default."""
    values = {**dotenv_values(".env"), **os.environ}
    project = values.get("COMPOSE_PROJECT_NAME") or "idp-local"
    network = values.get("IDP_DOCKER_NETWORK", project + "_default")
    if not isinstance(network, str) or not re.fullmatch(r"idp-[a-z0-9][a-z0-9_.-]{0,100}", network):
        raise ValueError("Use a named idp- Docker network, not a host or container network mode")
    return network


@dataclass(frozen=True)
class WorkflowSettings:
    address: str = "127.0.0.1:7233"
    namespace: str = "idp-local"
    task_queue: str = "idp-requests-v1"
    lease_seconds: int = 10

    @classmethod
    def load(cls):
        values = {**dotenv_values(".env"), **os.environ}
        address = values.get("TEMPORAL_ADDRESS", "127.0.0.1:7233")
        host, separator, port = address.rpartition(":")
        if separator != ":" or host not in {"127.0.0.1", "localhost"} or not port.isdigit():
            raise ValueError("The current Temporal profile permits loopback addresses only")
        if not 1 <= int(port) <= 65535:
            raise ValueError("Invalid Temporal port")
        return cls(
            address=address,
            namespace=values.get("TEMPORAL_NAMESPACE", "idp-local"),
            task_queue=values.get("TEMPORAL_TASK_QUEUE", "idp-requests-v1"),
        )
