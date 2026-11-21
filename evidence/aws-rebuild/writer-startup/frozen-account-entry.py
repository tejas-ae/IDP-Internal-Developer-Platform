"""One explicitly approved entry; check mode is entirely offline.

Core execution remains in the unchanged, fully verified adapter. This operator
entry imports its account reconstructor only after exact approval, a one-use
entry record, source checks and immutable publication checks. It creates no
approval, new review, cache proposal or replacement scope.
"""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve()
ENTRY = "evidence/aws-rebuild/writer-startup/frozen-account-entry.py"
FRAME = "evidence/aws-rebuild/writer-startup/frozen-account-frame.py"
SPEC = "evidence/aws-rebuild/writer-startup/frozen-entry.json"
SOURCE = "d546ec2649c8fa6891e5b90c463c3e1675966f30"
SCOPE = "e0c8361c799484692cce76b847583ba52220d6f54766f225fbaf576b9e8cf120"
CONTROLLER = "1ae2c1d11d44e244665fe8776f01afe35fa4150a3c81b723e8e996887a0b22ed"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate_json_key")
    return result


def json_value(raw):
    result = json.loads(raw, object_pairs_hook=unique)
    require(type(result) is dict, "object_required")
    return result


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class Bundle:
    def __init__(self, project):
        self.project = Path(project)
        require(self.project.is_absolute() and self.project.resolve() == self.project, "original_project")
        self.pins = {}
        self.spec_raw = HERE.with_name("frozen-entry.json").read_bytes()
        self.spec = json_value(self.spec_raw)
        require(
            self.spec["schema"] == 1
            and self.spec["source"] == SOURCE
            and self.spec["scope_sha256"] == SCOPE
            and self.spec["controller_sha256"] == CONTROLLER,
            "original_frozen_specification",
        )
        self.code = self.project / self.spec["code_directory"]
        self.runtime = (self.project / self.spec["runtime_directory"]).resolve()
        require(
            self.runtime == self.project.parent / "account-runtimes/idp-new/IDP-Internal-Developer-Platform",
            "original_runtime",
        )
        self.ledger = self.project / ".local/accounts/idp-new"
        self.assembled = self.frozen("assembled")
        self.review_path = self.path("review")
        self.review_directory = self.review_path.parent
        directory = self.review_directory.stat()
        require(
            directory.st_uid == os.getuid() and stat.S_IMODE(directory.st_mode) == 0o700,
            "private_review_directory_required",
        )
        self.claim_path = self.review_directory / "bounded-entry.json"
        self.approval_path = self.review_directory / "window-approval.json"
        self.review = self.frozen("review")
        require(
            self.review["scope"] == self.assembled["scope"]
            and self.review["scope_sha256"] == self.assembled["scope_sha256"] == SCOPE
            and self.review["controller_sha256"] == self.assembled["controller_sha256"] == CONTROLLER
            and self.review["execution_authorized"] is False
            and sha(json.dumps(self.review["scope"], sort_keys=True, separators=(",", ":")).encode())
            == SCOPE,
            "original_frozen_review",
        )
        self.plan = self.assembled["recovery_plan"]
        plan_hash = sha(json.dumps(self.plan, sort_keys=True, separators=(",", ":")).encode())
        key = sha(
            json.dumps(
                {"scope": self.plan["consumed_scope_sha256"], **self.plan["parent_digests"]},
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        )
        require(
            self.review_directory.parent.parent == self.ledger / "writer-acknowledged-binding-reviews"
            and self.review_directory.name == SCOPE
            and self.review_directory.parent.name == key
            and plan_hash == self.review["scope"]["recovery_plan_sha256"]
            and Path(self.plan["paths"]["window_review"])
            == self.ledger / "writer-acknowledged-binding-windows" / key,
            "original_review_location",
        )
        self.inputs = self.frozen("source_inputs")
        self._selection = sha(self.spec_raw)
        self._paths = (
            self.project,
            self.code,
            self.runtime,
            self.ledger,
            self.review_path,
            self.review_directory,
            self.claim_path,
            self.approval_path,
        )
        self.supplement = {
            path: sha(path.read_bytes())
            for path in (HERE, HERE.with_name("frozen-account-frame.py"), HERE.with_name("frozen-entry.json"))
        }

    def path(self, name):
        relative = Path(self.spec["private_files"][name]["path"])
        require(not relative.is_absolute() and ".." not in relative.parts, "frozen_relative_path")
        return self.project / relative

    def private_raw(self, path, *, maximum=32 * 1024 * 1024):
        path = Path(path)
        require(path.is_absolute() and path.resolve() == path, "original_private_path")
        require(path.is_relative_to(self.project) or path.is_relative_to(self.runtime), "private_root")
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as handle:
            before = os.fstat(handle.fileno())
            require(
                stat.S_ISREG(before.st_mode)
                and before.st_uid == os.getuid()
                and before.st_nlink == 1
                and stat.S_IMODE(before.st_mode) in {0o400, 0o600}
                and 0 < before.st_size <= maximum,
                "private_file_required",
            )
            raw = handle.read(maximum + 1)
            after = os.fstat(handle.fileno())
        attrs = ("st_dev", "st_ino", "st_mode", "st_uid", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns")
        pin = tuple(getattr(before, name) for name in attrs)
        require(
            pin == tuple(getattr(after, name) for name in attrs)
            and len(raw) == before.st_size
            and self.pins.setdefault(path, pin) == pin,
            "private_file_changed",
        )
        return raw

    def private(self, path):
        return json_value(self.private_raw(path, maximum=2 * 1024 * 1024))

    def frozen(self, name):
        raw = self.private_raw(self.path(name))
        require(sha(raw) == self.spec["private_files"][name]["sha256"], "frozen_file_changed")
        return json_value(raw)

    def current(self):
        require(
            (
                self.project,
                self.code,
                self.runtime,
                self.ledger,
                self.review_path,
                self.review_directory,
                self.claim_path,
                self.approval_path,
            )
            == self._paths,
            "entry_selection_changed",
        )
        require(HERE.with_name("frozen-entry.json").read_bytes() == self.spec_raw, "entry_spec_changed")
        require(
            self.spec == json_value(self.spec_raw) and sha(self.spec_raw) == self._selection,
            "spec_selection_changed",
        )
        require(
            all(sha(p.read_bytes()) == digest for p, digest in self.supplement.items()), "supplement_changed"
        )
        for name, expected in self.spec["private_files"].items():
            require(sha(self.private_raw(self.path(name))) == expected["sha256"], "frozen_file_changed")
        require(self.frozen("review") == self.review, "review_changed")
        require(self.frozen("assembled") == self.assembled, "assembled_scope_changed")
        require(self.frozen("source_inputs") == self.inputs, "source_selection_changed")

    def unconsumed(self):
        for path in (
            self.claim_path,
            self.review_directory / "launch-entry.json",
            *(Path(p) for p in self.plan["paths"].values()),
            Path(self.review["scope"]["native"]["helper"]["canonical_child_directory"]),
            self.path("cache_review").parent / "approval.json",
            self.path("cache_review").parent / "execution.json",
        ):
            require(not path.exists() and not path.is_symlink(), "retained_entry_or_progress_exists")

    def approval(self, publication):
        require(type(publication) is str and re.fullmatch(r"[a-f0-9]{40}", publication), "publication_commit")
        raw = self.private_raw(self.approval_path, maximum=16384)
        row = json_value(raw)
        require(
            row
            == {
                "scope_sha256": SCOPE,
                "controller_sha256": CONTROLLER,
                "published_scope_commit": publication,
                "explicit_owner_approval": True,
            }
            and row["explicit_owner_approval"] is True,
            "explicit_exact_owner_approval_required",
        )
        return raw

    def git(self, args):
        result = subprocess.run(
            ["git", *args], cwd=self.project, capture_output=True, timeout=30, close_fds=True
        )
        require(result.returncode == 0, "published_git_input_unavailable")
        return result.stdout

    def check(self, publication):
        self.current()
        require(re.fullmatch(r"[a-f0-9]{40}", publication), "publication_commit")
        proof = self.frozen("source_receipt")
        require(
            proof["success"] is True
            and proof["source_commit"] == SOURCE
            and proof["python_counts"] == dict(tests=5080, failures=0, errors=0, skipped=0)
            and proof["terraform_mock_passed"] == 49
            and proof["application_container_checks"] == 6
            and proof["holder_container_checks"] == 22
            and proof["source_input_count"] == len(self.inputs) == 487
            and sha(self.private_raw(self.path("source_archive"))) == proof["source_archive_sha256"],
            "complete_verified_source_required",
        )
        require(self.code.resolve() == self.code, "original_code_path")
        for relative, digest in self.inputs.items():
            p = Path(relative)
            require(not p.is_absolute() and ".." not in p.parts, "source_relative_path")
            path = self.code / p
            require(path.resolve() == path and sha(path.read_bytes()) == digest, "verified_source_changed")
        require(self.git(["rev-parse", "refs/heads/main"]).decode().strip() == SOURCE, "main_source_changed")
        self.git(["merge-base", "--is-ancestor", self.spec["base_review_commit"], publication])
        for relative, path in (
            (ENTRY, HERE),
            (FRAME, HERE.with_name("frozen-account-frame.py")),
            (SPEC, HERE.with_name("frozen-entry.json")),
        ):
            require(
                self.git(["show", publication + ":" + relative]) == path.read_bytes(),
                "entry_publication_changed",
            )
        require(
            SCOPE.encode() in self.git(["show", publication + ":" + self.spec["scope_document"]]),
            "scope_not_published",
        )
        require(
            sha(self.git(["show", publication + ":src/platform_core/writer_acknowledged_window.py"]))
            == CONTROLLER,
            "controller_not_published",
        )
        self.current()


def exclusive_record(path, value):
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with os.fdopen(descriptor, "wb") as out:
        out.write(json.dumps(value, sort_keys=True).encode())
        out.flush()
        os.fsync(out.fileno())
    descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def save_record(path, value):
    # The claim is never removed, even if this one durable replacement fails.
    temporary = path.with_name(path.name + ".next")
    exclusive_record(temporary, value)
    os.replace(temporary, path)
    descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def open_frame(bundle, publication):
    require(
        not any(
            os.environ.get(key)
            for key in (
                "AWS_ACCESS_KEY_ID",
                "AWS_SECRET_ACCESS_KEY",
                "AWS_SESSION_TOKEN",
                "SSLKEYLOGFILE",
                "AWS_DATA_PATH",
            )
        ),
        "ambient_credentials_or_instrumentation",
    )
    for name, module in tuple(sys.modules.items()):
        if name.startswith("platform_core") or name == "aws_delete_prepare":
            origin = getattr(module, "__file__", None)
            require(
                origin is not None and Path(origin).resolve().is_relative_to(bundle.code),
                "foreign_core_import",
            )
    os.environ.update(
        IDP_WRITER_LEDGER=str(bundle.ledger),
        IDP_RETAINED_RUNTIME=str(bundle.runtime),
        IDP_VERIFIED_CODE=str(bundle.code),
        IDP_VERIFIED_SOURCE=SOURCE,
        AWS_PROFILE="idp-new",
        AWS_EC2_METADATA_DISABLED="true",
    )
    os.umask(0o077)
    sys.path[:0] = [str(bundle.code / "src"), str(bundle.code / "scripts")]
    path = HERE.with_name("frozen-account-frame.py")
    require(sha(path.read_bytes()) == bundle.supplement[path], "frame_changed_before_import")
    spec = importlib.util.spec_from_file_location("frozen_original_account_frame", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.open_frame(bundle, publication)


def execute(bundle, publication):
    require(sys.flags.optimize == 0, "assertions_required")
    bundle.current()
    bundle.unconsumed()
    approved = bundle.approval(publication)  # No account imports or claim without explicit approval.
    state = {"scope_sha256": SCOPE, "publication": publication, "state": "entered", "automatic_retry": False}
    exclusive_record(bundle.claim_path, state)
    try:
        bundle.check(publication)
        require(bundle.approval(publication) == approved, "approval_changed_before_intake")
        with open_frame(bundle, publication) as adapter:
            bundle.current()
            require(bundle.approval(publication) == approved, "approval_changed_after_entry")
            require(
                adapter.scope == bundle.review["scope"]
                and adapter.scope_sha256 == SCOPE
                and adapter.controller_sha256 == CONTROLLER
                and adapter.review_directory == bundle.review_directory,
                "reconstructed_scope_changed",
            )
            state["state"] = "adapter_entered"
            save_record(bundle.claim_path, state)
            result = adapter.execute()  # Exactly one call; native stages remain in the verified core.
            state.update(state="returned", native_writer_proof_claimed=False)
            save_record(bundle.claim_path, state)
            return result
    except BaseException:
        state["state"] = "stopped_requires_review"
        save_record(bundle.claim_path, state)
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check", "run"))
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--publication", required=True)
    args = parser.parse_args(argv)
    bundle = Bundle(args.project)
    if args.mode == "check":
        bundle.check(args.publication)
        bundle.unconsumed()
        print(
            json.dumps(
                {
                    "scope_sha256": SCOPE,
                    "offline_check": "passed",
                    "native_calls": 0,
                    "approval_granted": False,
                }
            )
        )
        return 0
    execute(bundle, args.publication)
    print(json.dumps({"scope_sha256": SCOPE, "entry": "returned", "native_writer_proof_claimed": False}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print("Entry refused or stopped; preserve the original records for review.", file=sys.stderr)
        raise SystemExit(1) from None
