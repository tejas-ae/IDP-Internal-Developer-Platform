"""Read-only exact-source compatibility review; no image or native operations."""

import argparse
import ast
import hashlib
import json
import subprocess
from copy import deepcopy
from pathlib import Path

IMAGE_SOURCE = "b2603494bf9424be972fce05e36bf9bde3b11bc3"
SOURCE = "06864447f1e7539d2328d0cf67e49160281c9997"
ACQUISITION = "src/platform_core/writer_acquisition.py"
PROBES = "src/platform_core/ecr_probe_journal.py"
STARTUP = "src/platform_core/writer_startup.py"


def dump(node):
    return ast.dump(node, include_attributes=False)


def statement(text):
    return ast.parse(text).body[0]


def legacy_tree(raw, kind):
    tree = ast.parse(raw)
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == kind]
    assert len(classes) == 1
    cls = classes[0]
    methods = {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)}
    assert len(methods) == sum(isinstance(n, ast.FunctionDef) for n in cls.body)
    if kind == "WriterAcquisitions":
        for name in ("_components_current", "_unacquired_preparation"):
            fn = methods[name]
            assert not fn.decorator_list and fn.returns is None and not fn.type_params
            assert dump(fn.args) == dump(statement("def f(self): pass").args)
        fn = methods["_current"]
        assert dump(fn.body[0]) == dump(statement("self._components_current()"))
        fn.body = deepcopy(methods["_components_current"].body) + fn.body[1:]
        cls.body = [
            n
            for n in cls.body
            if not isinstance(n, ast.FunctionDef)
            or n.name not in {"_components_current", "_unacquired_preparation"}
        ]
    else:
        fn = methods["__init__"]
        assert fn.args.kwonlyargs[-1].arg == "initialize_unacquired"
        assert fn.args.kwonlyargs[-1].annotation is None
        assert dump(fn.args.kw_defaults[-1]) == dump(ast.Constant(False))
        fn.args.kwonlyargs.pop()
        fn.args.kw_defaults.pop()
        guard = statement(
            'require(type(initialize_unacquired) is bool and (not initialize_unacquired or create is True), "ecr_probe_empty_initialization_mode")'
        )
        assert sum(dump(n) == dump(guard) for n in fn.body) == 1
        fn.body = [n for n in fn.body if dump(n) != dump(guard)]
        branch = statement(
            'if initialize_unacquired:\n coordinator._unacquired_preparation()\nelse:\n coordinator._current("publisher")'
        )

        class DefaultBranch(ast.NodeTransformer):
            count = 0

            def visit_If(self, node):
                if dump(node) == dump(branch):
                    self.count += 1
                    return node.orelse
                return self.generic_visit(node)

        transform = DefaultBranch()
        transform.visit(fn)
        assert transform.count == 1
    return tree


def compatible(old, new, kind):
    try:
        return dump(ast.parse(old)) == dump(legacy_tree(new, kind))
    except AssertionError, KeyError, IndexError, SyntaxError:
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-report", type=Path, required=True)
    parser.add_argument("--image-report-sha256", required=True)
    args = parser.parse_args()
    raw = args.image_report.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == args.image_report_sha256
    image = json.loads(raw)

    def blob(source, path):
        return subprocess.check_output(["git", "show", source + ":" + path], stderr=subprocess.DEVNULL)

    inputs = image["input_checksums"]
    assert len(inputs) == 49
    changed = {}
    for name, digest in inputs.items():
        assert hashlib.sha256(blob(IMAGE_SOURCE, name)).hexdigest() == digest
        current = hashlib.sha256(blob(SOURCE, name)).hexdigest()
        if current != digest:
            changed[name] = {"image": digest, "current": current}
    assert set(changed) == {STARTUP, ACQUISITION, PROBES}
    prior = json.loads(
        blob(
            "5a3b232970836e5e68fef636afd8ecc026b98cd5",
            "evidence/aws-rebuild/writer-startup/recovery-image-compatibility.json",
        )
    )
    assert prior["success"] and changed[STARTUP] == prior["changed_inputs"][STARTUP]
    cases = [(ACQUISITION, "WriterAcquisitions"), (PROBES, "EcrProbeJournal")]
    positives, negatives = {}, {}
    for path, kind in cases:
        old, new = blob(IMAGE_SOURCE, path), blob(SOURCE, path)
        assert compatible(old, new, kind)
        positives[path] = True
        modified = new.decode().replace("from copy import deepcopy", "from copy import copy as deepcopy", 1)
        assert modified != new.decode() and not compatible(old, modified, kind)
        negatives[path + ":import-change"] = True
    acq = blob(SOURCE, ACQUISITION).decode()
    altered = acq.replace(
        "self.publisher.read(), self.runner.read()", "self.runner.read(), self.runner.read()", 1
    )
    assert altered != acq and not compatible(blob(IMAGE_SOURCE, ACQUISITION), altered, "WriterAcquisitions")
    negatives["changed-native-policy-check"] = True
    altered = acq.replace(
        "    def _unacquired_preparation(self):",
        "    @staticmethod\n    def _unacquired_preparation(self):",
        1,
    )
    assert not compatible(blob(IMAGE_SOURCE, ACQUISITION), altered, "WriterAcquisitions")
    negatives["new-helper-definition-side-effect"] = True
    probes = blob(SOURCE, PROBES).decode()
    altered = probes.replace("initialize_unacquired=False", "initialize_unacquired=True", 1)
    assert altered != probes and not compatible(blob(IMAGE_SOURCE, PROBES), altered, "EcrProbeJournal")
    negatives["changed-default-mode"] = True
    altered = probes.replace(
        'role, publisher, runner = c._current("publisher")',
        'role, publisher, runner = c._current("runner")',
        1,
    )
    assert altered != probes and not compatible(blob(IMAGE_SOURCE, PROBES), altered, "EcrProbeJournal")
    negatives["changed-live-probe-context"] = True
    print(
        json.dumps(
            {
                "schema": 1,
                "classification": "Exact retained-source default-path AST comparison, not live startup or wire authentication proof",
                "image_source": IMAGE_SOURCE,
                "operator_source": SOURCE,
                "image_input_count": 49,
                "unchanged_inputs": 46,
                "changed_inputs": changed,
                "previous_startup_compatibility_unchanged": True,
                "legacy_module_ast_identical_after_explicit_default_path_expansion": positives,
                "negative_mutations_refused": negatives,
                "analysis_script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "image_rebuilt_or_uploaded": False,
                "native_changes": 0,
                "success": True,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
