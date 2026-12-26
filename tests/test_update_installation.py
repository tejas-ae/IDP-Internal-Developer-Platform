"""Bringing an installation up to date, with a real catalog of the version before."""

import json
import sys
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from psycopg import sql

from platform_core.admin import seed_local
from platform_core.config import CATALOG_REVISION

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import update_installation as module  # noqa: E402

pytestmark = pytest.mark.integration
BEFORE = "catalog_portal_releases"


@pytest.fixture
def installation(catalog_settings, tmp_path, monkeypatch):
    """A catalog one version behind, with one request in it. Building an image is only a note here."""
    settings = replace(catalog_settings, database="idp_update_" + uuid4().hex)
    name = sql.Identifier(settings.database)
    with psycopg.connect(catalog_settings.conninfo("admin"), autocommit=True) as c:
        c.execute(sql.SQL("CREATE DATABASE {}").format(name))
    try:
        with psycopg.connect(settings.conninfo("admin")) as c:
            c.execute("CREATE SCHEMA catalog AUTHORIZATION idp_catalog_owner")
        config = Config(str(ROOT / "alembic.ini"))
        config.attributes["settings"] = settings
        command.upgrade(config, BEFORE)
        seed_local(settings)
        with psycopg.connect(settings.conninfo("owner")) as c:
            team = c.execute("SELECT id FROM catalog.teams WHERE slug='demo-team'").fetchone()[0]
            service, operation = uuid4(), uuid4()
            c.execute(
                "INSERT INTO catalog.services(id,team_id,name,template,environment) VALUES(%s,%s,'shop','python-http','dev')",
                (service, team),
            )
            c.execute(
                "INSERT INTO catalog.operations(id,service_id,team_id,issuer,subject,idempotency_key,request_hash,"
                "request,workflow_id) VALUES(%s,%s,%s,'i','s','12345678',%s,'{}',%s)",
                (operation, service, team, "a" * 64, str(uuid4())),
            )
        monkeypatch.setattr(module, "PRIVATE", tmp_path)
        built = []

        def image(kind):
            def make():
                built.append(kind)
                (tmp_path / f"{kind}.json").write_text(
                    json.dumps({"input_checksums": {"x": "new"}, "image_id": "i"})
                )

            return (f"{kind}.json", lambda: {"x": "new"}, make)

        images = {kind: image(kind) for kind in ("create worker", "release worker")}
        monkeypatch.setattr(module, "IMAGES", images)
        monkeypatch.setattr(module.subprocess, "run", lambda *_, **__: type("Found", (), {"returncode": 0}))
        yield settings, built, lambda settings, name: tmp_path / f"before-{name}.dump"
    finally:
        with psycopg.connect(catalog_settings.conninfo("admin"), autocommit=True) as c:
            c.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(name))


def test_the_catalog_and_every_old_image_become_current_once(installation, capsys):
    settings, built, save = installation
    assert module.behind(settings) == ["catalog", "create worker", "release worker"]
    module.update(settings, save)
    assert module.revision(settings) == CATALOG_REVISION and built == ["create worker", "release worker"]
    said = capsys.readouterr().out
    assert "rows unchanged" in said and "Start the portal API" in said
    assert module.behind(settings) == []
    module.update(settings, lambda *_: pytest.fail("There is nothing to save"))
    assert built == ["create worker", "release worker"]


@pytest.mark.parametrize("state,step", [("running", "preparing"), ("accepted", "reconciliation_required")])
def test_nothing_is_touched_while_a_service_is_at_work(installation, state, step):
    settings, built, save = installation
    with psycopg.connect(settings.conninfo("owner")) as c:
        c.execute("UPDATE catalog.operations SET state=%s,execution_step=%s", (state, step))
    with pytest.raises(module.NotNow, match=r"shop \(create\)"):
        module.update(settings, save)
    assert module.revision(settings) == BEFORE and built == []


def test_a_migration_that_changes_old_rows_is_noticed_before_anything_is_built(installation, monkeypatch):
    settings, built, save = installation
    real = module.initialize

    def careless(settings):
        real(settings)
        with psycopg.connect(settings.conninfo("owner")) as c:
            c.execute("UPDATE catalog.services SET observed_health='healthy'")

    monkeypatch.setattr(module, "initialize", careless)
    with pytest.raises(RuntimeError, match="the_migration_changed_rows_of_services"):
        module.update(settings, save)
    assert built == []


def test_the_reports_of_an_older_image_are_kept(tmp_path, monkeypatch):
    report = tmp_path / "aws-create-worker-image.json"
    report.write_text("old")
    monkeypatch.setattr(module, "REPORTS", (report, tmp_path / "missing.json"))
    monkeypatch.setattr(module, "PRIVATE", tmp_path / "private")
    monkeypatch.setattr(module.release, "images", lambda: report.write_text("new"))
    module.build(module.release.images)
    [kept] = (tmp_path / "private/earlier-image-reports").glob("*/*.json")
    assert (kept.read_text(), report.read_text()) == ("old", "new")
