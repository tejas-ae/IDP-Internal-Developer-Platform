"""Ask every web service for its health and remember the last answer.

The answers live in this process only. The catalog keeps what a finished request recorded, and a
short network problem must not rewrite that. Reading an address needs no cloud rights: it is part of
the result that the verifier admitted.
"""

import logging
import os
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
from psycopg import Error as DatabaseError
from psycopg_pool import PoolTimeout

from platform_core.endpoint_verification import (
    READY,
    EndpointRejected,
    answers,
    release_response,
    target_address,
)
from platform_core.telemetry import event
from platform_core.templates import OWN_APP

# One lost answer can be the network. Two in a row are worth telling.
MISSES = 2
TARGETS = """
    SELECT s.id::text AS id, s.template, verified.result->>'endpoint' AS endpoint, verified.generation
    FROM catalog.services s
    JOIN LATERAL (
        SELECT o.result, o.generation FROM catalog.operations o
        WHERE o.service_id = s.id AND o.state = 'succeeded' AND o.kind IN ('create', 'release')
        ORDER BY o.generation DESC LIMIT 1
    ) verified ON true
    WHERE s.desired_state = 'present' AND verified.result->>'endpoint' IS NOT NULL
    ORDER BY s.created_at, s.id
"""


def configured_seconds() -> int:
    """How often to ask. HEALTH_CHECK_SECONDS=0 turns the check off."""
    seconds = int(os.environ.get("HEALTH_CHECK_SECONDS", "30"))
    if seconds != 0 and not 5 <= seconds <= 3600:
        raise RuntimeError("HEALTH_CHECK_SECONDS must be 0 or between 5 and 3600")
    return seconds


class HealthMonitor:
    def __init__(self, pool, seconds, client=None, resolver=socket.getaddrinfo):
        self.pool, self.seconds, self.resolver = pool, seconds, resolver
        self.client = client or httpx.Client(trust_env=False, follow_redirects=False)
        # An address every few seconds does not belong in the log. Changes are logged as events.
        logging.getLogger("httpx").setLevel(logging.WARNING)
        self.answers, self.misses = {}, {}
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._run, name="health-monitor", daemon=True)

    def start(self):
        if self.seconds:
            self.thread.start()

    def stop(self):
        self.stopping.set()
        if self.thread.is_alive():
            self.thread.join(timeout=10)
        self.client.close()

    def state(self, service_id):
        """The last answer of this service, or None if it has no address or was not asked yet."""
        return self.answers.get(str(service_id))

    def _run(self):
        while not self.stopping.is_set():
            try:
                self.round()
            except DatabaseError, PoolTimeout:
                # The last answers stay. Each of them says when it was given.
                pass
            self.stopping.wait(self.seconds)

    def round(self):
        with self.pool.connection() as connection:
            targets = connection.execute(TARGETS).fetchall()
        with ThreadPoolExecutor(max_workers=8) as workers:
            generations = list(workers.map(self.ask, targets))
        now = datetime.now(UTC)
        answers = {}
        for target, generation in zip(targets, generations, strict=True):
            answer = self._judge(target["id"], generation, now)
            if answer:
                answers[target["id"]] = answer
        self.misses = {k: v for k, v in self.misses.items() if k in {t["id"] for t in targets}}
        self.answers = answers

    def ask(self, target):
        """The generation that answers, or None if this service does not answer as it should."""
        own = target["template"] == OWN_APP
        local = target["endpoint"].startswith("http://127.0.0.1:")
        profile = "aws_app" if own else "local_fixture" if local else "aws_http"
        try:
            base, host = target_address(target["endpoint"], profile, self.resolver)
            if own:
                # It does not tell which version it is. The newest proven one is the best that is known.
                path = urlsplit(target["endpoint"]).path
                ready = answers(self.client, base + path, host, time.monotonic() + 4)
                return target["generation"] if ready else None
            answer = release_response(self.client, base + READY, host, time.monotonic() + 4)
        except EndpointRejected, httpx.HTTPError, OSError:
            return None
        # Another service behind the same address is not this one.
        if answer.get("service_id") != target["id"] or answer.get("status") != "ready":
            return None
        return answer["generation"]

    def _judge(self, service_id, generation, now):
        previous = self.answers.get(service_id)
        self.misses[service_id] = 0 if generation is not None else self.misses.get(service_id, 0) + 1
        if generation is None and self.misses[service_id] < MISSES:
            return previous
        status = "healthy" if generation is not None else "unhealthy"
        changed = previous is None or previous["status"] != status
        if changed:
            event("api", "service_health_changed", service_id=service_id, status=status)
        return {
            "status": status,
            "checked_at": now,
            "since": now if changed else previous["since"],
            "generation": generation,
        }
