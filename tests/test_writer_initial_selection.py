"""Explicit initial preparation and original shared-catalog incarnation checks."""

# ruff: noqa: F811
import json
from copy import deepcopy
from dataclasses import replace

import pytest
from test_delete_guard import case  # noqa: F401
from test_writer_connections import setup as credentials  # noqa: F401
from test_writer_operator import files, present, setup  # noqa: F401

from platform_core import writer_operator as operator
from platform_core.config import Settings
from platform_core.runner_contract import Rejected
from platform_core.writer_connections import RetainedAwsIdentity


def initial(files, *, database="platform_catalog"):
    private = files["root"] / ".local/cloud"
    identity = {"host": "127.0.0.1", "port": 65432, "database": database, "oid": 12345}
    files["release"].update(database=database, existing_catalog=identity)
    (private / "aws-release-fixture.json").write_text(json.dumps(files["release"]))
    pointer = private / "aws-delete-preparation.json"
    pointer.write_bytes((private / "aws-delete-preparation-recovery.json").read_bytes())
    pointer.chmod(0o600)
    return identity


def save_release(files):
    (files["root"] / ".local/cloud/aws-release-fixture.json").write_text(json.dumps(files["release"]))


def test_explicit_initial_selection_uses_the_maintained_type_without_creating_history(files):
    initial(files)
    (files["root"] / ".local/cloud/aws-delete-preparation-recovery.json").unlink()
    before = {p: p.read_bytes() for p in files["root"].rglob("*") if p.is_file()}
    selected = operator.RetainedWriterSelection(files["root"], preparation="initial")
    selected.current()
    assert selected.expected["database"] == "platform_catalog"
    assert selected.preparation_file.name == "aws-delete-preparation.json"
    assert before == {p: p.read_bytes() for p in files["root"].rglob("*") if p.is_file()}
    with pytest.raises(FileNotFoundError):
        operator.RetainedWriterSelection(files["root"])


def test_explicit_initial_selection_does_not_fall_back_to_recovery(files):
    with pytest.raises(FileNotFoundError):
        operator.RetainedWriterSelection(files["root"], preparation="initial")
    with pytest.raises(Rejected, match="preparation_kind"):
        operator.RetainedWriterSelection(files["root"], preparation="automatic")


def test_historical_recovery_scope_is_unchanged(files):
    selected = operator.RetainedWriterSelection(files["root"])
    assert selected.preparation_file.name == "aws-delete-preparation-recovery.json"
    assert set(selected.inputs) == {"retained_release", "original_preparation", "original_selection"}
    assert selected.scope == operator.checksum({"expected": selected.expected, "inputs": selected.inputs})


def test_changing_preparation_kind_cannot_keep_the_original_scope(files):
    initial(files)
    selected = operator.RetainedWriterSelection(files["root"], preparation="initial")
    selected.preparation = "recovery"
    with pytest.raises(Rejected, match="selectors_changed"):
        selected.current()


@pytest.mark.parametrize(
    "fault", ["missing", "null", "empty", "host", "port", "bool_port", "database", "oid", "bool_oid", "extra"]
)
def test_shared_database_requires_complete_original_identity(files, fault):
    identity = initial(files)
    if fault == "missing":
        del files["release"]["existing_catalog"]
    elif fault == "null":
        files["release"]["existing_catalog"] = None
    elif fault == "empty":
        files["release"]["existing_catalog"] = {}
    elif fault == "host":
        identity["host"] = "foreign.invalid"
    elif fault == "port":
        identity["port"] = 0
    elif fault == "bool_port":
        identity["port"] = True
    elif fault == "database":
        identity["database"] = "other_catalog"
    elif fault == "oid":
        identity["oid"] = 0
    elif fault == "bool_oid":
        identity["oid"] = True
    else:
        identity["extra"] = "ignored-authority"
    save_release(files)
    with pytest.raises(Rejected):
        operator.RetainedWriterSelection(files["root"], preparation="initial")


@pytest.fixture
def catalog(files, setup):
    identity = initial(files)
    selected = operator.RetainedWriterSelection(files["root"], preparation="initial")
    present(setup)
    value = setup["value"]
    value["database"] = identity["database"]
    value["service"]["id"] = selected.expected["service_id"]
    for row, key in zip(value["operations"], ["provisioning_operation_id", "previous_operation_id"]):
        row.update(id=selected.expected[key], service_id=selected.expected["service_id"])
    pool = setup["pool"]
    execute = pool.execute
    state = {
        "identity_rows": [
            (identity["database"], "idp_catalog_owner", identity["oid"], operator.CATALOG_REVISION)
        ],
        "identity_reads": 0,
    }

    def dispatch(query, args=None):
        if query.startswith("SELECT current_database(),current_user,d.oid"):
            state["identity_reads"] += 1
            return pool
        return execute(query, args)

    pool.execute = dispatch
    pool.fetchall = lambda: deepcopy(state["identity_rows"])
    settings = replace(Settings.load(files["root"]), **{k: identity[k] for k in ["host", "port", "database"]})
    return {"selection": selected, "pool": pool, "settings": settings, "state": state, "value": value}


def test_catalog_identity_is_rechecked_before_and_after_inspection(catalog):
    c = catalog
    reader = c["selection"].catalog(c["pool"], c["settings"])
    assert reader.inspect()["status"] == "deletion_request_required"
    assert c["state"]["identity_reads"] == 2
    c["state"]["identity_rows"][0] = (
        "platform_catalog",
        "idp_catalog_owner",
        12346,
        operator.CATALOG_REVISION,
    )
    with pytest.raises(Rejected, match="catalog_incarnation"):
        reader.inspect()
    assert reader.binding is None


@pytest.mark.parametrize("field,value", [("host", "localhost"), ("port", 65433), ("database", "idp_other")])
def test_wrong_destination_cannot_read_catalog_inventory(catalog, field, value):
    c = catalog
    with pytest.raises(Rejected, match="catalog_destination"):
        reader = c["selection"].catalog(c["pool"], replace(c["settings"], **{field: value}))
        reader.inspect()
    assert c["pool"].calls == []


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [("platform_catalog", "foreign_owner", 12345, operator.CATALOG_REVISION)],
        [("foreign", "idp_catalog_owner", 12345, operator.CATALOG_REVISION)],
        [("platform_catalog", "idp_catalog_owner", 12345, "old_revision")],
    ],
)
def test_foreign_native_identity_refuses_before_inventory(catalog, rows):
    c = catalog
    c["state"]["identity_rows"] = rows
    reader = c["selection"].catalog(c["pool"], c["settings"])
    with pytest.raises(Rejected, match="catalog_incarnation"):
        reader.inspect()
    assert not any(q == operator.QUERY for q, _ in c["pool"].calls)


def test_metadata_drift_during_inspection_cannot_return_a_success(catalog):
    c = catalog

    def changed():
        row = ("platform_catalog", "idp_catalog_owner", 12345, operator.CATALOG_REVISION)
        return [row if c["state"]["identity_reads"] == 1 else (row[0], row[1], row[2] + 1, row[3])]

    c["pool"].fetchall = changed
    reader = c["selection"].catalog(c["pool"], c["settings"])
    with pytest.raises(Rejected, match="catalog_incarnation"):
        reader.inspect()
    assert reader.binding is None


def test_real_identity_component_accepts_explicit_initial_selection_without_type_bypass(credentials):
    initial(credentials["files"])
    selected = operator.RetainedWriterSelection(credentials["files"]["root"], preparation="initial")
    identity = RetainedAwsIdentity(selected)
    identity.current()
    assert identity.selection is selected and isinstance(identity.selection, operator.RetainedWriterSelection)
    assert "platform_catalog" not in repr(identity)
