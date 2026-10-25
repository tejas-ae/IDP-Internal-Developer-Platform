"""Import selection and cleanup scope; actual container checks run separately."""

from copy import deepcopy

import pytest

from platform_core.holder_image import LABEL, checksums, dependency_paths, owned_container, stage
from platform_core.runner_contract import Rejected


def put(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


@pytest.fixture
def source(tmp_path):
    values = {
        "scripts/writer_holder.py": "from platform_core.child import value\nimport os\n",
        "src/platform_core/__init__.py": "",
        "src/platform_core/child.py": "from . import leaf\nvalue=1\n",
        "src/platform_core/leaf.py": "value=2\n",
        "src/platform_core/unrelated.py": "raise RuntimeError('must not execute')\n",
        "deploy/ci/trust.json": "{}",
    }
    for p, raw in values.items():
        put(tmp_path, p, raw)
    return tmp_path, values


def test_static_closure_keeps_relative_imports_and_ignores_unrelated_source(source):
    root, values = source
    selected = dependency_paths(root, values)
    assert set(selected) == set(values) - {"src/platform_core/unrelated.py"}


def test_missing_entrypoint_cannot_select_another_program(source):
    root, values = source
    with pytest.raises(Rejected, match="entrypoint_missing"):
        dependency_paths(root, [p for p in values if p != "scripts/writer_holder.py"])


@pytest.mark.parametrize("path", ["../outside.py", "/tmp/outside.py", ".local/private.py"])
def test_import_candidates_cannot_select_host_files(source, path):
    root, values = source
    with pytest.raises(Rejected):
        dependency_paths(root, [*values, path])


def test_symlink_source_is_rejected_before_it_is_read(source):
    root, values = source
    path = root / "src/platform_core/leaf.py"
    path.unlink()
    path.symlink_to(root / "src/platform_core/unrelated.py")
    with pytest.raises(Rejected, match="regular_source"):
        dependency_paths(root, values)


def test_changed_source_cannot_be_copied_under_an_old_hash(source, tmp_path):
    root, values = source
    selected = dependency_paths(root, values)
    before = checksums(root, selected)
    put(root, "src/platform_core/leaf.py", "changed=3\n")
    context = tmp_path / "context"
    context.mkdir()
    with pytest.raises(Rejected, match="source_changed"):
        stage(root, context, selected, before)


def test_only_selected_public_files_enter_the_image_context(source, tmp_path):
    root, values = source
    selected = dependency_paths(root, values)
    put(root, ".local/cloud/context.json", '{"private":"never-copy"}')
    context = tmp_path / "context"
    context.mkdir()
    stage(root, context, selected, checksums(root, selected))
    assert {str(p.relative_to(context)) for p in context.rglob("*") if p.is_file()} == set(selected)
    assert all(p.stat().st_mode & 0o444 == 0o444 for p in context.rglob("*") if p.is_file())


@pytest.fixture
def container():
    return {
        "Id": "a" * 64,
        "Name": "/probe",
        "Image": "sha256:" + "b" * 64,
        "Config": {"Labels": {LABEL: "c" * 32}},
        "HostConfig": {"NetworkMode": "none", "ReadonlyRootfs": True},
    }


@pytest.mark.parametrize("field", ["id", "name", "image", "label", "network", "rootfs"])
def test_cleanup_refuses_unrelated_or_changed_containers(container, field):
    value = deepcopy(container)
    if field == "id":
        value["Id"] = "d" * 64
    elif field == "name":
        value["Name"] = "/retained-worker"
    elif field == "image":
        value["Image"] = "sha256:" + "e" * 64
    elif field == "label":
        value["Config"]["Labels"][LABEL] = "f" * 32
    elif field == "network":
        value["HostConfig"]["NetworkMode"] = "idp-shared"
    else:
        value["HostConfig"]["ReadonlyRootfs"] = False
    with pytest.raises(Rejected, match="cleanup_scope_changed"):
        owned_container(value, "c" * 32, "probe", "sha256:" + "b" * 64, "a" * 64)


def test_cleanup_accepts_only_exact_owned_isolated_container(container):
    owned_container(container, "c" * 32, "probe", "sha256:" + "b" * 64, "a" * 64)
