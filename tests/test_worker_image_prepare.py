"""Refuse unrelated probe cleanup and preserve the maintained worker allowlists."""

from copy import deepcopy

import pytest

from scripts import worker_image_prepare as prepare


@pytest.mark.parametrize("profile", prepare.PROFILES)
def test_existing_allowlists_keep_owner_and_operator_modules_out(profile):
    files = prepare.profile_files(profile)
    assert "src/platform_core/config.py" in files
    assert "src/platform_worker/" + profile + ".py" in files
    assert not set(files) & {
        "src/platform_core/admin.py",
        "src/platform_core/operator_terraform.py",
        "src/platform_core/operator_admission.py",
        "src/platform_core/shared_state_reservation.py",
        "src/platform_core/catalog_snapshot.py",
    }


def test_unknown_profile_refuses_before_loading_builder(monkeypatch):
    monkeypatch.setattr(prepare.runpy, "run_path", lambda _: pytest.fail("unselected builder loaded"))
    with pytest.raises(ValueError, match="unknown_worker_profile"):
        prepare.profile_files("publisher")


@pytest.mark.parametrize("path", ["../outside.py", "/tmp/outside.py", "src/platform_core/missing.py"])
def test_unreviewed_allowlist_path_refuses(monkeypatch, path):
    monkeypatch.setattr(prepare.runpy, "run_path", lambda _: {"FILES": [path]})
    with pytest.raises(ValueError, match="worker_allowlist_path"):
        prepare.profile_files("delete")


@pytest.fixture
def probe():
    return {
        "Id": "a" * 64,
        "Config": {"Image": prepare.POSTGRES, "Labels": {prepare.LABEL: "123456abcdef"}},
        "HostConfig": {"NetworkMode": "none"},
    }


@pytest.mark.parametrize("change", ["id", "label", "image", "network", "missing_label"])
def test_cleanup_refuses_changed_or_unrelated_probe(probe, change):
    altered = deepcopy(probe)
    if change == "id":
        altered["Id"] = "b" * 64
    elif change == "label":
        altered["Config"]["Labels"][prepare.LABEL] = "abcdef123456"
    elif change == "image":
        altered["Config"]["Image"] = "postgres:16"
    elif change == "network":
        altered["HostConfig"]["NetworkMode"] = "idp-local_default"
    else:
        altered["Config"]["Labels"] = {}
    with pytest.raises(RuntimeError, match="cleanup_identity_mismatch"):
        prepare.owned_probe(altered, "123456abcdef", "a" * 64)


def test_cleanup_accepts_only_exact_original_isolated_probe(probe):
    prepare.owned_probe(probe, "123456abcdef", "a" * 64)
    with pytest.raises(RuntimeError, match="cleanup_identity_mismatch"):
        prepare.owned_probe(probe, "123456abcdef", "a" * 12)
