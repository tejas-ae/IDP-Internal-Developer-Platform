"""Small HTTP service with deployment identity and a baked application version."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import UUID


def configuration():
    service_id = str(UUID(os.environ["SERVICE_ID"]))
    generation = int(os.environ["SERVICE_GENERATION"])
    if generation < 1:
        raise ValueError("Service generation must be positive")
    return service_id, generation, os.environ.get("APP_VERSION", "development")


def handler(service_id, generation, version):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path in {"/health/live", "/health/ready"}:
                payload = {"service_id": service_id, "generation": generation, "status": "ready"}
                status = 200
            elif self.path in {"/", "/version"}:
                payload = {"service_id": service_id, "generation": generation, "version": version}
                status = 200
            else:
                payload, status = {"error": "not_found"}, 404
            data = json.dumps(payload, sort_keys=True).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass  # Request paths can contain sensitive caller input.

    return Handler


if __name__ == "__main__":
    service_id, generation, version = configuration()
    ThreadingHTTPServer(
        ("0.0.0.0", int(os.environ.get("PORT", "8080"))), handler(service_id, generation, version)
    ).serve_forever()
