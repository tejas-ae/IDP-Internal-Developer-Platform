"""Select holder source dependencies without copying an operator workspace."""

import ast
import hashlib
import re
import stat
from pathlib import Path

from platform_core.deletion_inventory import require
from platform_core.writer_attach import HOLDER_COMMAND

LABEL = "idp.local/holder-image-check"
COMMAND = HOLDER_COMMAND
DATA = "deploy/ci/trust.json"


def _source(root, name):
    path = Path(name)
    require(
        not path.is_absolute() and ".." not in path.parts and path.parts[0] in {"src", "scripts", "deploy"},
        "holder_image_source_path",
    )
    actual = root / path
    require(
        actual.resolve() == actual
        and stat.S_ISREG(actual.lstat().st_mode)
        and actual.stat().st_size <= 262144,
        "holder_image_regular_source",
    )
    return actual.read_bytes()


def dependency_paths(root, candidates):
    """Static import closure plus explicit runtime data; no module is executed."""
    root = Path(root).resolve()
    modules = {}
    for name in sorted(candidates):
        path = Path(name)
        if path.suffix != ".py":
            continue
        require(not path.is_absolute() and ".." not in path.parts, "holder_image_source_path")
        parts = list(path.with_suffix("").parts)
        if parts[0] == "src":
            parts = parts[1:]
            if parts[-1] == "__init__":
                parts = parts[:-1]
            key = ".".join(parts)
        else:
            require(parts[0] == "scripts" and len(parts) == 2, "holder_image_source_path")
            key = path.stem
        require(key and key not in modules, "holder_image_ambiguous_module")
        modules[key] = name
    require("writer_holder" in modules, "holder_image_entrypoint_missing")
    pending, selected = ["writer_holder"], set()
    while pending:
        name = pending.pop()
        if name in selected or name not in modules:
            continue
        selected.add(name)
        require(len(selected) <= 128, "holder_image_dependency_bound")
        path = Path(modules[name])
        tree = ast.parse(_source(root, modules[name]))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                pending.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                package = name if path.name == "__init__.py" else name.rpartition(".")[0]
                parts = package.split(".")
                require(node.level <= len(parts) + 1, "holder_image_relative_import")
                prefix = ".".join(parts[: len(parts) - node.level + 1]) if node.level else ""
                module = ".".join(p for p in (prefix, node.module or "") if p)
                pending.append(module)
                pending.extend(module + "." + alias.name for alias in node.names)
        pending.extend(".".join(name.split(".")[:i]) for i in range(1, len(name.split("."))))
    result = sorted({modules[name] for name in selected} | {DATA})
    for name in result:
        _source(root, name)
    return result


def checksums(root, paths):
    return {name: hashlib.sha256((Path(root) / name).read_bytes()).hexdigest() for name in paths}


def stage(root, context, runtime, expected):
    require(context.is_dir() and not any(context.iterdir()), "holder_image_empty_context")
    for name in runtime:
        raw = _source(Path(root).resolve(), name)
        require(hashlib.sha256(raw).hexdigest() == expected[name], "holder_image_source_changed")
        target = context / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    # Context contains public committed source only; its enclosing run stays private.
    for path in context.rglob("*"):
        path.chmod(0o755 if path.is_dir() else 0o644)


def owned_container(value, fixture, name, image, container_id=None):
    require(
        re.fullmatch(r"[a-f0-9]{32}", fixture)
        and re.fullmatch(r"sha256:[a-f0-9]{64}", image)
        and isinstance(value.get("Id"), str)
        and re.fullmatch(r"[a-f0-9]{64}", value["Id"])
        and (container_id is None or value["Id"] == container_id)
        and value.get("Name") == "/" + name
        and value.get("Image") == image
        and value.get("Config", {}).get("Labels", {}).get(LABEL) == fixture
        and value.get("HostConfig", {}).get("NetworkMode") == "none"
        and value.get("HostConfig", {}).get("ReadonlyRootfs") is True,
        "holder_image_cleanup_scope_changed",
    )
