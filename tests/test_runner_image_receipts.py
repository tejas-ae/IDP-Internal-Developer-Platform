import json
from copy import deepcopy

import pytest

from platform_core.runner_image import LEGACY_RECEIPT, receipt_path, selected_receipt


@pytest.fixture
def selection():
    return {
        "fixture_id": "123456abcdef",
        "source_commit": "a" * 40,
        "image_digest": "sha256:" + "b" * 64,
        "repository_name": "idp-check/123456abcdef",
        "receipt_file": "evidence/continuous-delivery/runner-images/123456abcdef.json",
    }


def test_new_selection_reads_its_own_receipt_and_preserves_legacy(tmp_path, selection):
    old = tmp_path / LEGACY_RECEIPT
    old.parent.mkdir(parents=True)
    old.write_text('{"previous":"retained"}')
    path = receipt_path(tmp_path, selection)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(selection | {"repository_removed": False}))
    assert selected_receipt(tmp_path, selection)["repository_removed"] is False
    assert old.read_text() == '{"previous":"retained"}'


@pytest.mark.parametrize(
    "path",
    [
        "../private.json",
        "/tmp/elsewhere.json",
        "evidence/continuous-delivery/runner-images/../../other.json",
        "evidence/continuous-delivery/runner-images/invalid.json",
        None,
        3,
    ],
)
def test_receipt_path_rejects_unreviewed_destinations(tmp_path, path):
    with pytest.raises(ValueError):
        receipt_path(tmp_path, {"receipt_file": path})


@pytest.mark.parametrize("field", ["fixture_id", "source_commit", "image_digest", "repository_name"])
def test_receipt_cannot_rebind_selected_identity(tmp_path, selection, field):
    path = receipt_path(tmp_path, selection)
    path.parent.mkdir(parents=True)
    report = deepcopy(selection)
    report[field] = "different"
    path.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="does not match"):
        selected_receipt(tmp_path, selection)


@pytest.mark.parametrize("value", [{}, [], {"fixture_id": "../other"}, {"source_commit": "main"}])
def test_incomplete_or_invalid_selection_is_rejected(tmp_path, value):
    with pytest.raises(ValueError, match="identity"):
        selected_receipt(tmp_path, value)


def test_legacy_selection_remains_readable(tmp_path, selection):
    selection.pop("receipt_file")
    path = receipt_path(tmp_path, selection)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(selection))
    assert path == tmp_path / LEGACY_RECEIPT
    assert selected_receipt(tmp_path, selection) == selection


def test_failed_push_receipt_can_be_reconciled_but_not_consumed(tmp_path, selection):
    selection.pop("image_digest")
    path = receipt_path(tmp_path, selection)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(selection | {"image_pushed": False}))
    with pytest.raises(ValueError, match="identity"):
        selected_receipt(tmp_path, selection)
    assert selected_receipt(tmp_path, selection, require_image=False)["image_pushed"] is False


def test_receipt_cannot_escape_through_parent_symlink(tmp_path, selection):
    outside = tmp_path.parent / (tmp_path.name + "-outside")
    outside.mkdir()
    target = tmp_path / "evidence"
    target.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="inside"):
        receipt_path(tmp_path, selection)
