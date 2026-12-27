"""The build job for a developer's app, with real images and containers. Nothing here needs the cloud."""

import hashlib
import subprocess
import sys
import tarfile
from pathlib import Path
from uuid import uuid4

import pytest

from platform_core.templates import OWN_APP, check_inputs, load_templates

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_own_app as job  # noqa: E402

pytestmark = pytest.mark.integration
SERVE = """
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response({status})
        self.end_headers()
        self.wfile.write(b"hello")
HTTPServer(("{address}", int(os.environ["PORT"])), Handler).serve_forever()
"""
GOOD = SERVE.format(status="200 if self.path == '/ready' else 404", address="0.0.0.0")


@pytest.fixture
def repository(tmp_path, monkeypatch):
    """A repository on this disk stands for the one on GitHub."""
    folder = tmp_path / "repository.git"
    folder.mkdir()

    def git(*arguments):
        return subprocess.run(
            [
                "git",
                "-C",
                str(folder),
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                *arguments,
            ],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    git("init", "--quiet")
    monkeypatch.setattr(job, "source_url", lambda name: str(folder.with_suffix("")))

    def commit(app, recipe='FROM {base}\nCOPY app.py /app.py\nCMD ["python", "-u", "/app.py"]\n'):
        (folder / "app.py").write_text(app)
        if recipe is not None:
            (folder / "Dockerfile").write_text(recipe.format(base=job.helper_image()))
        git("add", "--all")
        git("commit", "--quiet", "--message", "Change the app")
        return git("rev-parse", "HEAD")

    commit.folder = folder
    return commit


def build(commit, folder, wait=30, database=False, **inputs):
    settings = check_inputs(
        load_templates(job.ROOT)[OWN_APP],
        {"repository": "tejas-ae/idp-example-app", "health_path": "/ready"} | inputs,
    )
    settings["database"] = database
    report = {"service_id": str(uuid4()), "operation_id": str(uuid4()), "generation": 1, "passed": False}
    return job.attempt(report, settings, commit, folder, wait)


def test_an_app_that_answers_becomes_an_image(repository, tmp_path):
    report = build(repository(GOOD), tmp_path)
    assert report["passed"] is True and report["reason"] is None
    archive = tmp_path / "app-image.tar.gz"
    assert report["archive_sha256"] == "sha256:" + hashlib.sha256(archive.read_bytes()).hexdigest()
    with tarfile.open(archive) as files:
        digest = report["image_config_digest"].removeprefix("sha256:")
        assert any(digest in name for name in files.getnames())


@pytest.mark.parametrize(
    "app,reason",
    [
        (SERVE.format(status=200, address="127.0.0.1"), "Nothing answered on port 8080 within 6 seconds."),
        (SERVE.format(status=404, address="0.0.0.0"), "GET /ready answered 404. It has to answer 200."),
        ("open('/data.txt', 'w')", "Read-only file system: '/data.txt'"),
        ("import sys; sys.exit('no database')", "The app ended with exit code 1."),
        ("x = b'x' * 400_000_000", "The app needed more than 256 MB of memory."),
    ],
    ids=["only on localhost", "wrong path", "writes to its disk", "ends at once", "too much memory"],
)
def test_the_developer_reads_why_an_app_was_not_accepted(repository, tmp_path, app, reason):
    report = build(repository(app), tmp_path, wait=6)
    assert report["passed"] is False and reason in report["reason"]
    assert not (tmp_path / "app-image.tar.gz").exists()


@pytest.mark.parametrize(
    "recipe,reason",
    [
        (None, "There is no Dockerfile at the top of the repository."),
        ("FROM {base}\nRUN exit 7\n", "The image was not built. ERROR: failed to"),
        ("FROM scratch\nCOPY app.py /app.py\n", "The container did not start."),
    ],
    ids=["no Dockerfile", "a step fails", "nothing to start"],
)
def test_a_broken_recipe_is_explained_too(repository, tmp_path, recipe, reason):
    report = build(repository(GOOD, recipe), tmp_path, wait=6)
    assert report["passed"] is False and report["reason"].startswith(reason)


def test_a_dockerfile_that_points_elsewhere_is_not_read(repository, tmp_path):
    (repository.folder / "Dockerfile").symlink_to("/etc/hosts")
    assert "no Dockerfile" in build(repository(GOOD, None), tmp_path)["reason"]


def test_an_unknown_commit_is_not_replaced_by_another_one(repository, tmp_path):
    repository(GOOD)
    assert "could not be read" in build("a" * 40, tmp_path)["reason"]


def test_the_app_reaches_the_internet_only_with_the_switch(repository, tmp_path):
    ask = """
import json, os, socket
from http.server import BaseHTTPRequestHandler, HTTPServer
try:
    socket.create_connection(("1.1.1.1", 443), timeout=3)
    status = 200
except OSError:
    status = 503
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(status)
        self.end_headers()
HTTPServer(("0.0.0.0", int(os.environ["PORT"])), Handler).serve_forever()
"""
    commit = repository(ask)
    assert "answered 503" in build(commit, tmp_path, wait=8)["reason"]
    assert build(commit, tmp_path, internet=True)["passed"] is True


# An app in a few lines of shell. The image of PostgreSQL has everything that it needs.
SHELL = (
    "FROM "
    + job.POSTGRES
    + """
COPY app.py /app.sh
ENTRYPOINT ["sh", "-eu", "/app.sh"]
"""
)
STORES = """
store() { psql -qtAX -v ON_ERROR_STOP=1 "$DATABASE_URL" -c "$1"; }
if [ "${1:-}" = answer ]; then
  read -r request
  store "INSERT INTO visits VALUES (now())" && status="200 OK" || status="503 Unavailable"
  printf 'HTTP/1.1 %s\\r\\nConnection: close\\r\\n\\r\\n' "$status"
  exit
fi
store "CREATE TABLE visits (at timestamptz)"
exec nc -lk -p "$PORT" -e sh -eu /app.sh answer
"""
TRIES = """
[ "${1:-}" = answer ] && { read -r request; printf 'HTTP/1.1 200 OK\\r\\n\\r\\n'; exit; }
psql -qX "$DATABASE_URL" -c "SELECT 1" > /dev/null
psql -qX -c "SELECT 1" > /dev/null
refused() { if "$@" > /dev/null 2>&1; then echo "it was possible: $*"; exit 1; fi; }
sql() { psql -qX -v ON_ERROR_STOP=1 "$DATABASE_URL" -c "$1"; }
refused env PGSSLMODE=disable psql -c "SELECT 1"
refused env PGSSLROOTCERT=/etc/ssl/cert.pem psql -c "SELECT 1"
refused env PGDATABASE=app psql -c "SELECT 1"
refused env PGPASSWORD=wrong psql -c "SELECT 1"
refused sql "CREATE DATABASE another"
refused sql "CREATE ROLE somebody"
refused sql "COPY (SELECT 1) TO PROGRAM 'id'"
refused sh -c 'echo x > /etc/platform/database-ca.pem'
exec nc -lk -p "$PORT" -e sh -eu /app.sh answer
"""


def test_an_app_that_needs_a_database_finds_an_empty_one(repository, tmp_path):
    commit = repository(STORES, SHELL)
    assert build(commit, tmp_path, database=True)["reason"] is None
    reason = build(commit, tmp_path, wait=6)["reason"]
    assert reason.startswith("The app ended with exit code") and "DATABASE_URL" in reason


def test_the_database_of_the_test_allows_no_more_than_the_later_one(repository, tmp_path):
    assert build(repository(TRIES, SHELL), tmp_path, database=True)["reason"] is None


def test_nothing_is_left_on_the_machine_and_the_log_gives_no_orders(
    repository, tmp_path, capsys, monkeypatch
):
    mine = uuid4().hex
    monkeypatch.setattr(job.secrets, "token_hex", lambda size: mine)
    app = "print('::error::from the app'); raise SystemExit(1)"
    build(repository(app), tmp_path, wait=6, database=True)
    for kind in (["ps", "-a"], ["network", "ls"], ["image", "ls"]):
        listed = subprocess.run(["docker", *kind], check=True, capture_output=True, text=True).stdout
        assert mine not in listed
    log = capsys.readouterr().out
    order = log.rindex("::error::from the app")
    assert log.rindex("::stop-commands::" + mine) < order < log.rindex(f"::{mine}::")
