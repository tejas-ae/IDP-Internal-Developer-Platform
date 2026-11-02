"""Shared-catalog pins checked through actual read-only disposable PostgreSQL pools."""

# ruff: noqa: F811
import json
from dataclasses import replace

import psycopg
import pytest
from psycopg_pool import ConnectionPool
from test_workflow_catalog import database  # noqa: F401
from test_writer_operator import files  # noqa: F401
from test_writer_operator_catalog import original, rows  # noqa: F401

from platform_core.runner_contract import Rejected
from platform_core.writer_operator import RetainedWriterSelection

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("autocommit", [False, True])
@pytest.mark.parametrize("changed_oid", [False, True])
def test_actual_initial_catalog_pin_and_readonly_inspection(
    database, original, files, autocommit, changed_oid
):
    with psycopg.connect(database.conninfo("owner")) as connection:
        oid = connection.execute("SELECT oid FROM pg_database WHERE datname=current_database()").fetchone()[0]
    release = files["release"]
    release.update(
        service_id=original["service_id"],
        operation_id=original["previous_operation_id"],
        create_operation_id=original["provisioning_operation_id"],
        database=database.database,
        existing_catalog={
            "host": database.host,
            "port": database.port,
            "database": database.database,
            "oid": oid + int(changed_oid),
        },
    )
    private = files["root"] / ".local/cloud"
    (private / "aws-release-fixture.json").write_text(json.dumps(release))
    selected = files["selected"]
    selected.update(
        service_id=original["service_id"],
        previous_operation_id=original["previous_operation_id"],
        provisioning_operation_id=original["provisioning_operation_id"],
    )
    files["selection_path"].write_text(json.dumps(selected))
    pointer = private / "aws-delete-preparation.json"
    pointer.write_bytes((private / "aws-delete-preparation-recovery.json").read_bytes())
    pointer.chmod(0o600)
    selection = RetainedWriterSelection(files["root"], preparation="initial")
    before = rows(database)
    with ConnectionPool(
        database.conninfo("owner"), min_size=1, max_size=1, kwargs={"autocommit": autocommit}
    ) as pool:
        reader = selection.catalog(pool, replace(database, root=files["root"]))
        if changed_oid:
            with pytest.raises(Rejected, match="catalog_incarnation"):
                reader.inspect()
        else:
            assert reader.inspect()["status"] == "deletion_request_required"
        assert reader.binding is None
    assert rows(database) == before
