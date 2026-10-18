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


def test_restrictive_host_permissions_do_not_make_image_inputs_unreadable(tmp_path):
    import stat

    fixture = tmp_path / "private-fixture"
    fixture.mkdir(mode=0o700)
    private = fixture / "credentials.env"
    private.write_text("private fixture value")
    private.chmod(0o600)
    context = fixture / "cloud"
    context.mkdir(mode=0o700)
    source = context / "src/package"
    source.mkdir(parents=True, mode=0o700)
    source.parent.chmod(0o700)
    for p in [context / "build.json", context / "requirements.txt", source / "worker.py"]:
        p.write_text("allowlisted input")
        p.chmod(0o600)
    prepare.readable_build_context(context)
    for p in context.rglob("*"):
        mode = stat.S_IMODE(p.stat().st_mode)
        assert mode == (0o755 if p.is_dir() else 0o644)
        assert mode & stat.S_IROTH
        assert not mode & stat.S_IWOTH
    assert stat.S_IMODE(context.stat().st_mode) == 0o700
    assert stat.S_IMODE(fixture.stat().st_mode) == 0o700
    assert stat.S_IMODE(private.stat().st_mode) == 0o600


def test_build_context_symlink_cannot_change_a_private_file_mode(tmp_path):
    import stat

    context = tmp_path / "context"
    context.mkdir(mode=0o700)
    private = tmp_path / "private.env"
    private.write_text("private fixture value")
    private.chmod(0o600)
    (context / "unexpected").symlink_to(private)
    with pytest.raises(RuntimeError, match="worker_context_special_file"):
        prepare.readable_build_context(context)
    assert stat.S_IMODE(private.stat().st_mode) == 0o600
