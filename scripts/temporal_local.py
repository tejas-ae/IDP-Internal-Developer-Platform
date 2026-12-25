"""Run a loopback-only development server with persistent local execution history."""

import subprocess
from pathlib import Path

from platform_core.workflow_config import WorkflowSettings

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    folder = ROOT / ".local/temporal"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    settings = WorkflowSettings.load()
    subprocess.run(
        [
            "temporal",
            "server",
            "start-dev",
            "--ip",
            "127.0.0.1",
            "--ui-ip",
            "127.0.0.1",
            # The web page uses this port plus 1000.
            "--port",
            settings.address.rpartition(":")[2],
            "--namespace",
            settings.namespace,
            "--db-filename",
            str(folder / "history.sqlite"),
            "--ui-disable-news-fetch",
        ],
        check=True,
    )


if __name__ == "__main__":
    main()
