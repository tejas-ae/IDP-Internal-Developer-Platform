"""Keep restore-copy writes and cleanup away from original databases."""

import pytest

from platform_core.catalog_objects import REVIEWED_CHANGES, require_original_objects
from platform_core.catalog_snapshot import CatalogChanged
from scripts.retained_catalog_restore import require_owned_database, restore_target


@pytest.mark.parametrize("label", ["local", "aws"])
def test_only_selected_restore_name_is_accepted(label):
    restore_target("idp_restore_" + label + "_123456abcdef", "123456abcdef", label, {"original"})


@pytest.mark.parametrize(
    "name,fixture,label,sources",
    [
        ("original", "123456abcdef", "local", {"original"}),
        ("idp_restore_local_123456abcdef", "123456abcdef", "local", {"idp_restore_local_123456abcdef"}),
        ("idp_restore_local_123456abcdef", "abcdef123456", "local", {"original"}),
        ("idp_restore_local_123456abcdef", "123456abcdef", "other", {"original"}),
        ("idp_restore_local_bad", "bad", "local", {"original"}),
    ],
)
def test_unselected_or_original_database_is_refused(name, fixture, label, sources):
    with pytest.raises(RuntimeError, match="unselected_restore_database"):
        restore_target(name, fixture, label, sources)


@pytest.mark.parametrize(
    "observed",
    [None, (43, "admin", "selected"), (42, "other", "selected"), (42, "admin", "replacement")],
)
def test_reused_name_or_changed_database_owner_marker_is_refused(observed):
    with pytest.raises(RuntimeError, match="identity_changed"):
        require_owned_database(observed, (42, "admin", "selected"))


def test_original_database_identity_is_accepted():
    require_owned_database((42, "admin", "selected"), (42, "admin", "selected"))


@pytest.mark.parametrize(
    "current",
    [
        {"functions": {}},
        {"functions": {"original": ["different owner", "original body"]}},
        {"functions": {"original": ["owner", "changed body"]}},
    ],
)
def test_changed_original_function_or_ownership_is_refused(current):
    with pytest.raises(CatalogChanged, match="original_catalog_object_changed"):
        require_original_objects({"functions": {"original": ["owner", "original body"]}}, current)


def test_additive_objects_preserve_all_originals():
    original = {"functions": {"original": ["owner", "body"]}}
    require_original_objects(
        original, {"functions": {"original": ["owner", "body"], "new": ["owner", "new body"]}}
    )


@pytest.mark.parametrize("name", [name for kind, name in REVIEWED_CHANGES if kind == "functions"])
def test_a_reviewed_change_covers_the_definition_and_nothing_else(name):
    original = {"functions": {name: ["owner", ["api=X/owner"], "old body"]}}
    require_original_objects(original, {"functions": {name: ["owner", ["api=X/owner"], "new body"]}})
    for changed in (["other", ["api=X/owner"], "new body"], ["owner", ["=X/owner"], "new body"]):
        with pytest.raises(CatalogChanged, match="original_catalog_object_changed"):
            require_original_objects(original, {"functions": {name: changed}})
    with pytest.raises(CatalogChanged, match="original_catalog_object_changed"):
        require_original_objects(original, {"functions": {}})


def test_missing_object_inventory_group_is_refused():
    with pytest.raises(CatalogChanged, match="object_groups_changed"):
        require_original_objects({"functions": {}}, {})


@pytest.fixture
def prepared_selection(tmp_path, monkeypatch):
    import hashlib
    import json

    from scripts import retained_catalog_restore as restore

    monkeypatch.setattr(restore, "ROOT", tmp_path)
    source = tmp_path / "source.py"
    source.write_text("original source")
    directory = tmp_path / "evidence/service-deletions/worker-preparations"
    directory.mkdir(parents=True)
    path = directory / "123456abcdef.json"
    profile = {
        "image_id": "sha256:" + "a" * 64,
        "platform": "linux/amd64",
        "offline_checks": {"check_" + str(i): True for i in range(12)},
        "revision_cases": [
            {"case": c, "catalog_revision": restore.CATALOG_REVISION, "accepted": c == "target"}
            for c in ["target", "retained", "older", "empty"]
        ],
    }
    from copy import deepcopy

    report = {
        "success": True,
        "catalog_revision": restore.CATALOG_REVISION,
        "fixture_id": "123456abcdef",
        "source_commit": "a" * 40,
        "profiles": {p: deepcopy(profile) for p in restore.PROFILES},
        "owned_probe_removed": True,
        "retained_container_identity_image_start_unchanged": True,
        "retained_image_selections_unchanged": True,
        "input_checksums": {"source.py": hashlib.sha256(source.read_bytes()).hexdigest()},
    }

    def save():
        path.write_text(json.dumps(report))

    save()
    return restore, path, report, save


def test_fresh_explicit_image_report_is_selected(prepared_selection):
    restore, path, report, _ = prepared_selection
    assert restore.selected_images(path) == (path, report)


@pytest.mark.parametrize("change", ["outside", "old_name", "symlink_escape"])
def test_unselected_image_report_path_refuses_before_reading(prepared_selection, tmp_path, change):
    restore, path, report, save = prepared_selection
    if change == "outside":
        path = tmp_path / "123456abcdef.json"
    elif change == "old_name":
        path = path.with_name("latest.json")
    else:
        outside = tmp_path / "outside.json"
        outside.write_text("{}")
        path.unlink()
        path.symlink_to(outside)
    with pytest.raises(RuntimeError, match="explicit_prepared_report_required"):
        restore.selected_images(path)


@pytest.mark.parametrize(
    "change",
    [
        "old_revision",
        "failed",
        "wrong_fixture",
        "missing_profile",
        "missing_cleanup",
        "changed_runtime",
        "bad_image",
        "false_offline",
        "missing_marker",
        "old_accepted",
        "source_changed",
        "source_escape",
        "empty_source",
    ],
)
def test_stale_incomplete_or_unbound_prepared_images_refuse(prepared_selection, change):
    restore, path, report, save = prepared_selection
    if change == "old_revision":
        report["catalog_revision"] = "catalog_state_reservations"
    elif change == "failed":
        report["success"] = False
    elif change == "wrong_fixture":
        report["fixture_id"] = "abcdef123456"
    elif change == "missing_profile":
        report["profiles"].pop("delete")
    elif change == "missing_cleanup":
        report["owned_probe_removed"] = False
    elif change == "changed_runtime":
        report["retained_container_identity_image_start_unchanged"] = False
    elif change == "bad_image":
        report["profiles"]["cloud"]["image_id"] = "latest"
    elif change == "false_offline":
        report["profiles"]["release"]["offline_checks"]["check_0"] = False
    elif change == "missing_marker":
        report["profiles"]["delete"]["revision_cases"].pop()
    elif change == "old_accepted":
        report["profiles"]["cloud"]["revision_cases"][1]["accepted"] = True
    elif change == "source_changed":
        (restore.ROOT / "source.py").write_text("changed source")
    elif change == "source_escape":
        report["input_checksums"] = {"../outside.py": "a" * 64}
    elif change == "empty_source":
        report["input_checksums"] = {}
    save()
    with pytest.raises(RuntimeError):
        restore.selected_images(path)
