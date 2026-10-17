"""Keep restore-copy writes and cleanup away from original databases."""

import pytest

from platform_core.catalog_objects import require_original_objects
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


def test_missing_object_inventory_group_is_refused():
    with pytest.raises(CatalogChanged, match="object_groups_changed"):
        require_original_objects({"functions": {}}, {})
