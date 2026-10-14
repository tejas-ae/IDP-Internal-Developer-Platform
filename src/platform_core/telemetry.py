"""Structured operation logs without request bodies, credentials, or raw exceptions."""

import json
import logging
from datetime import datetime, timezone


def event(component: str, name: str, **fields) -> None:
    logging.getLogger("platform.operations").info(
        json.dumps(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "component": component,
                "event": name,
                **fields,
            },
            sort_keys=True,
        )
    )


def configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
