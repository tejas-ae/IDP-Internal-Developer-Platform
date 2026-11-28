"""Review or execute one separately approved binding-recovery verification window.

The original runtime stays untouched. Code and runtime data roots are explicit;
all parent histories remain retained. Review makes no persistent cloud change.
"""

import argparse
import hashlib
import importlib.util
import io
import json
import math
import os
import re
import shutil
import ssl
import stat
import subprocess
import sys
import tarfile
import time
import tomllib
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath

if sys.flags.optimize:
    raise RuntimeError("binding_window_requires_assertion_checks")

import httpx
import psycopg
from psycopg_pool import ConnectionPool

from platform_core.build_admission import GithubReader
from platform_core.cloud_bootstrap import write_private
from platform_core.config import Settings
from platform_core.delete_guard import fresh
from platform_core.deletion_inventory import checksum, object_pin
from platform_core.ecr_write_probes import MEDIA
from platform_core.holder_acknowledged_replacement import AcknowledgedSuccessorReplacement
from platform_core.holder_creation import HolderCreationJournal, HolderReplacementReview
from platform_core.local_manifests import service_name
from platform_core.publication_closure import PublicationRunReader
from platform_core.publication_fence import durable_save, policies
from platform_core.publisher_probe_handoff import OperatorPublisherProbes
from platform_core.runner_drain import RunnerDrainReader
from platform_core.runner_fence import runner_policy
from platform_core.runner_state_probe import OperatorRunnerStateProbe, RunnerStateControl
from platform_core.runner_state_sources import OriginalRunnerStateReader
from platform_core.unstarted_pod_custody import UnstartedPodCustody
from platform_core.unstarted_secret_reservation import UnstartedSecretReservation
from platform_core.writer_attach import PodStdioHoldingReader
from platform_core.writer_binding_controller import prepare_binding_delivery, prepare_binding_holder
from platform_core.writer_binding_delivery import BindingPublisherDelivery
from platform_core.writer_binding_successor import BindingPreparationSuccessor
from platform_core.writer_connections import OriginalAwsReads, RetainedAwsIdentity
from platform_core.writer_context import REPOSITORY, REPOSITORY_ID, GithubHoldingReader
from platform_core.writer_delivery import PrivateGithubDelivery
from platform_core.writer_installation import RetainedHolderInstallation
from platform_core.writer_kubernetes import OriginalKubernetesClient
from platform_core.writer_mailbox import MailboxPlan, S3MailboxSocket
from platform_core.writer_mailbox_signing import prepare_mailboxes
from platform_core.writer_mount_custody import ReviewedMountCustody
from platform_core.writer_operator import RetainedWriterSelection, _private_json
from platform_core.writer_pod import RunnerHolderPod, validate_pending_holder
from platform_core.writer_preparation_continuation import _runner_identity
from platform_core.writer_readers import DeploymentWriterReader
from platform_core.writer_release import HolderReleaseGate
from platform_core.writer_resource_reads import ConnectedWriterResources, OriginalWriterReadPool
from platform_core.writer_runtime import OperatorHolderConnection
from platform_core.writer_startup import HolderStartupBudget
from platform_core.writer_startup_connection import StartupHolderConnection, prepared_runner_connection
from platform_core.writer_successor_secret_review import SuccessorSecretAcknowledgment
from platform_core.writer_unsent_binding import UnsentBindingRecovery
from platform_core.writer_unsent_recovery import UnsentBindingRecoveryReview

LEDGER = Path(os.environ["IDP_WRITER_LEDGER"])
RUNTIME = Path(os.environ["IDP_RETAINED_RUNTIME"])
CODE = Path(os.environ["IDP_VERIFIED_CODE"])
VERIFIED_SOURCE = os.environ.get("IDP_VERIFIED_SOURCE", "")
FOLDER = LEDGER / "writer-binding-helper-window"
CACHE = LEDGER / "writer-binding-helper-cache"
CONNECTION = LEDGER / "writer-connection-preparation-5"
HERE = Path(__file__).resolve()
BASE_SOURCE = "cb1ff500de599f551095fcb5d7efc511a675ceba"
ACTIVE_SOURCE = "5a3b232970836e5e68fef636afd8ecc026b98cd5"
RETAINED_STOP_SCOPE = "e165048de28e08ce4cdc14701b2375d4228fad3a33e214ecd932968ed4c7751e"
BINDING_INTAKE_FILE_SHA256 = "264395fb9e3fccf62da94f14076e0727dad0d3571a4e978d713647a035a715e6"
RETAINED_HISTORY_MANIFEST_SHA256 = "2b4a0705ef9060296b688eb3d7f7ac151c876afe78efddacf6a30809f88038cc"


BOUNDS = {
    "cache_response_timeout_seconds": 30,
    "cache_process_timeout_seconds": 720,
    "helper_secret_deletions": 0,
    "failed_helper_pod_deletions": 0,
    "helper_pods": 0,
    "operator_child_initializations": 1,
    "secret_send_reservations": 1,
    "empty_pre_release_assemblies": 1,
    "credential_agent_updates": 2,
    "workflow_dispatches": 1,
    "github_fetch_secrets": 1,
    "holder_secrets": 1,
    "bootstrap_objects": 1,
    "transport_objects": 4,
    "credential_samples": 4,
    "role_policy_installs": 2,
    "repository_policy_installs": 1,
    "publisher_denial_results": 16,
    "runner_state_denial_results": 2,
    "startup_seconds": 60,
    "release_wait_seconds": 240,
    "session_seconds": 900,
    "proof_admissions": 0,
    "application_resource_deletions": 0,
    "shared_teardown": False,
    "native_request_seconds": 15,
    "operator_handshake_seconds": 30,
}


def stamp():
    return datetime.now(UTC).isoformat()


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read(name):
    return _private_json(FOLDER / name)[0]


def private_directory(path):
    assert path.is_absolute() and path.resolve() == path
    info = path.lstat()
    assert stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
    assert stat.S_IMODE(info.st_mode) == 0o700


def committed(commit, path):
    return subprocess.check_output(["git", "show", commit + ":" + path], cwd=LEDGER.parents[2])


def verify_retained_history(history):
    assert type(history) is dict and len(history) == 84
    assert checksum(history) == RETAINED_HISTORY_MANIFEST_SHA256
    assert all(digest(Path(name)) == value for name, value in history.items())


def selected_source_receipt():
    """Select one immutable receipt location, never discover or replace latest."""
    assert re.fullmatch(r"[0-9a-f]{40}", VERIFIED_SOURCE), "verified_source_commit_required"
    parent = LEDGER / "verified-sources"
    folder = parent / VERIFIED_SOURCE
    private_directory(parent)
    private_directory(folder)
    proof, proof_digest = _private_json(folder / "verification.json")
    inputs, inputs_digest = _private_json(folder / "input-hashes.json")
    assert proof["success"] is True and proof["source_commit"] == VERIFIED_SOURCE
    assert type(inputs) is dict and inputs
    assert type(proof["source_input_count"]) is int and len(inputs) == proof["source_input_count"]
    counts = proof["python_counts"]
    assert type(counts["tests"]) is int and counts["tests"] > 0
    assert all(type(counts[k]) is int and counts[k] == 0 for k in ("failures", "errors", "skipped"))
    validate_source_inputs(inputs)
    archive = folder / "source.tar.gz"
    info = archive.lstat()
    assert (
        archive.resolve() == archive
        and stat.S_ISREG(info.st_mode)
        and info.st_uid == os.getuid()
        and info.st_nlink == 1
        and stat.S_IMODE(info.st_mode) in {0o400, 0o600}
        and 0 < info.st_size <= 32 * 1024 * 1024
        and digest(archive) == proof["source_archive_sha256"]
    )
    return (
        proof,
        inputs,
        {
            "directory": str(folder.relative_to(LEDGER)),
            "verification_receipt_sha256": proof_digest,
            "input_manifest_sha256": inputs_digest,
        },
    )


def validate_source_inputs(inputs):
    assert type(inputs) is dict and inputs
    for name, value in inputs.items():
        assert type(name) is str and type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value)
        path = PurePosixPath(name)
        assert name and not path.is_absolute() and str(path) == name and ".." not in path.parts


def committed_inputs(commit, inputs):
    """Hash one literal Git archive without extracting files or invoking hooks."""
    assert re.fullmatch(r"[0-9a-f]{40}", commit)
    validate_source_inputs(inputs)
    raw = subprocess.check_output(
        ["git", "--literal-pathspecs", "archive", "--format=tar", commit, "--", *sorted(inputs)],
        cwd=LEDGER.parents[2],
        timeout=30,
    )
    assert len(raw) <= 32 * 1024 * 1024
    hashes = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as archive:
        for member in archive:
            if member.isdir():
                continue
            assert member.isfile() and member.name in inputs and member.name not in hashes
            assert 0 <= member.size <= 2 * 1024 * 1024
            hashes[member.name] = hashlib.sha256(archive.extractfile(member).read()).hexdigest()
    assert hashes == inputs, "verified_source_inputs_changed"


def source_proof(head):
    proof, inputs, receipt_selection = selected_source_receipt()
    committed_inputs(proof["source_commit"], inputs)
    if head != proof["source_commit"]:
        committed_inputs(head, inputs)
    assert all(digest(CODE / name) == value for name, value in inputs.items())
    for name, module in tuple(sys.modules.items()):
        if name.startswith("platform_core.") and getattr(module, "__file__", None):
            path = Path(module.__file__).resolve()
            assert path.is_relative_to(CODE), "operator_import_outside_verified_code"
            relative = str(path.relative_to(CODE))
            assert relative in inputs and digest(path) == inputs[relative]
    active, _ = _private_json(LEDGER / "creation-boundary-source/input-hashes.json")
    assert len(active) == 418 and all(digest(RUNTIME / name) == value for name, value in active.items())
    auxiliary = [
        "evidence/aws-rebuild/writer-startup/binding-helper-window.py",
        "evidence/aws-rebuild/writer-startup/replace-pending.py",
        "evidence/aws-rebuild/writer-startup/bounded-cache-window.py",
    ]
    for name in auxiliary:
        expected = hashlib.sha256(committed(proof["source_commit"], name)).hexdigest()
        assert digest(CODE / name) == expected == hashlib.sha256(committed(head, name)).hexdigest()
    assert digest(HERE) == digest(CODE / auxiliary[0])
    # The existing holder remains compatible; operator-only code is outside its closure.
    publication, _ = _private_json(LEDGER / "holder-publication-proposal/proposal.json")
    report_path = Path(publication["image_report"])
    assert digest(report_path) == publication["image_report_sha256"]
    image = json.loads(report_path.read_text())
    changed = {
        name: {"image": value, "current": digest(CODE / name)}
        for name, value in image["input_checksums"].items()
        if digest(CODE / name) != value
    }
    compatibility = verify_retained_compatibility(image, changed, proof["source_commit"], head)
    return {
        "source_commit": proof["source_commit"],
        "receipt_selection": receipt_selection,
        "source_inputs_sha256": checksum(inputs),
        "source_input_count": len(inputs),
        "source_archive_sha256": proof["source_archive_sha256"],
        "runtime_source": ACTIVE_SOURCE,
        "runtime_inputs_unchanged": len(active),
        "retained_image_compatibility": compatibility,
    }


def verify_retained_compatibility(image, changed, source_commit, head):
    metadata = {"pyproject.toml", "uv.lock"}
    parallel_ci = bool(metadata & changed.keys())
    if parallel_ci:
        assert metadata | {".github/workflows/verify.yml"} <= changed.keys()
        before, after = {}, {}
        for name in metadata:
            before[name] = committed(image["source_commit"], name)
            after[name] = committed(source_commit, name)
            assert after[name] == committed(head, name)
            assert hashlib.sha256(before[name]).hexdigest() == image["input_checksums"][name]
            assert changed[name] == {
                "image": hashlib.sha256(before[name]).hexdigest(),
                "current": hashlib.sha256(after[name]).hexdigest(),
            }
        verify_parallel_ci_metadata(before, after)
    path = ".github/workflows/verify.yml"
    if path not in changed:
        return _verify_retained_runtime_compatibility(image, changed, source_commit, head)
    delta = changed[path]
    assert type(delta) is dict and set(delta) == {"image", "current"}
    original = committed(image["source_commit"], path)
    current = committed(source_commit, path)
    assert hashlib.sha256(original).hexdigest() == image["input_checksums"][path] == delta["image"]
    assert hashlib.sha256(current).hexdigest() == delta["current"]
    assert current == committed(head, path)
    before = b"    timeout-minutes: 20\n"
    expected = original
    if parallel_ci:
        old_command = b"run: uv run --locked python -m pytest --junitxml=.local/ci/tests.xml"
        new_command = b"run: uv run --locked python scripts/ci_python_check.py"
        assert original.count(old_command) == 1
        expected = original.replace(old_command, new_command, 1)
    allowances = [
        minutes
        for minutes in (45, 60)
        if current == expected.replace(before, f"    timeout-minutes: {minutes}\n".encode(), 1)
    ]
    assert original.count(before) == 1 and len(allowances) == 1
    runtime_changes = {
        name: value
        for name, value in changed.items()
        if name != path and (not parallel_ci or name not in metadata)
    }
    runtime = _verify_retained_runtime_compatibility(image, runtime_changes, source_commit, head)
    return {
        "review": "existing-runtime-review-and-exact-verification-time-allowance",
        "runtime_compatibility": runtime,
        "verification_workflow": {
            "path": path,
            "image_sha256": delta["image"],
            "operator_sha256": delta["current"],
            "change": (
                "exact parallel-unit/serial-database test command and reviewed development-only dependencies"
                if parallel_ci
                else f"only timeout-minutes changes from 20 to {allowances[0]}"
            ),
            "verification_allowance_minutes": allowances[0],
            "holder_runtime_changed": False,
        },
        "changed_inputs_sha256": checksum(changed),
    }


def verify_parallel_ci_metadata(before, after):
    old_project, project = (tomllib.loads(v["pyproject.toml"].decode()) for v in (before, after))
    project["dependency-groups"]["dev"].remove("pytest-xdist>=3.8.0")
    assert project == old_project
    old_lock, lock = (tomllib.loads(v["uv.lock"].decode()) for v in (before, after))
    approved = {
        "execnet": "92f18f8230c957922dcf2b1fe6cb19b3a704183368a1b427d32ded111bc1fe1c",
        "pytest-xdist": "a98ae8d40baa06f32d913f170b932c8dcff24e9fce9214c444420626138a3459",
    }
    additions = [p for p in lock["package"] if p["name"] in approved]
    assert len(additions) == 2 and {p["name"]: checksum(p) for p in additions} == approved
    lock["package"] = [p for p in lock["package"] if p["name"] not in approved]
    roots = [p for p in lock["package"] if p["name"] == "internal-developer-platform"]
    assert len(roots) == 1
    roots[0]["dev-dependencies"]["dev"].remove({"name": "pytest-xdist"})
    roots[0]["metadata"]["requires-dev"]["dev"].remove({"name": "pytest-xdist", "specifier": ">=3.8.0"})
    assert lock == old_lock


def _verify_retained_runtime_compatibility(image, changed, source_commit, head):
    prior = json.loads(
        committed(ACTIVE_SOURCE, "evidence/aws-rebuild/writer-startup/recovery-image-compatibility.json")
    )
    assert prior["success"]
    if changed == prior["changed_inputs"]:
        assert set(changed) == {"src/platform_core/writer_startup.py"}
        return {"review": "original-startup-exception", "changed_inputs_sha256": checksum(changed)}
    path = "evidence/aws-rebuild/writer-startup/empty-probe-image-compatibility.json"
    script = "evidence/aws-rebuild/writer-startup/empty-probe-image-compatibility.py"
    raw = committed(source_commit, path)
    reviewed = json.loads(raw)
    assert raw == committed(head, path)
    script_bytes = committed(source_commit, script)
    assert script_bytes == committed(head, script)
    assert hashlib.sha256(script_bytes).hexdigest() == reviewed["analysis_script_sha256"]
    assert reviewed["success"] is True and reviewed["previous_startup_compatibility_unchanged"] is True
    assert reviewed["image_source"] == image["source_commit"]
    assert reviewed["image_input_count"] == len(image["input_checksums"]) == 49
    assert type(reviewed["image_input_count"]) is int and type(reviewed["unchanged_inputs"]) is int
    assert reviewed["unchanged_inputs"] == 46
    assert changed == reviewed["changed_inputs"]
    assert set(changed) == {
        "src/platform_core/writer_startup.py",
        "src/platform_core/writer_acquisition.py",
        "src/platform_core/ecr_probe_journal.py",
    }
    assert (
        changed["src/platform_core/writer_startup.py"]
        == prior["changed_inputs"]["src/platform_core/writer_startup.py"]
    )
    assert reviewed["legacy_module_ast_identical_after_explicit_default_path_expansion"] == {
        "src/platform_core/writer_acquisition.py": True,
        "src/platform_core/ecr_probe_journal.py": True,
    }
    assert all(
        value is True
        for value in reviewed["legacy_module_ast_identical_after_explicit_default_path_expansion"].values()
    )
    assert set(reviewed["negative_mutations_refused"]) == {
        "src/platform_core/writer_acquisition.py:import-change",
        "src/platform_core/ecr_probe_journal.py:import-change",
        "changed-native-policy-check",
        "new-helper-definition-side-effect",
        "changed-default-mode",
        "changed-live-probe-context",
    }
    assert all(value is True for value in reviewed["negative_mutations_refused"].values())
    assert (
        reviewed["image_rebuilt_or_uploaded"] is False
        and type(reviewed["native_changes"]) is int
        and reviewed["native_changes"] == 0
    )
    return {
        "review": "exact-empty-probe-default-paths",
        "review_sha256": hashlib.sha256(raw).hexdigest(),
        "analysis_script_sha256": reviewed["analysis_script_sha256"],
        "changed_inputs_sha256": checksum(changed),
    }


def load_helper():
    path = CODE / "evidence/aws-rebuild/writer-startup/replace-pending.py"
    assert path.read_bytes() == committed(
        BASE_SOURCE, "evidence/aws-rebuild/writer-startup/replace-pending.py"
    )
    spec = importlib.util.spec_from_file_location("retained_replacement_helpers", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def target_identity(value):
    result = deepcopy(value)
    result["runner"] = _runner_identity(result["runner"])
    return result


def collect_sources(live, publisher, runner, deployed, deployment, *, previous=None):
    if previous is not None:
        live["budget"].remaining()
    resources = ConnectedWriterResources(
        live["identity"],
        live["catalog"],
        live["tools"]["aws"],
        live["installed"]["aws_binary_sha256"],
        read_pool=live["read_pool"],
    )
    scope = live["scope"].get("native", live["scope"])
    assert checksum(target_identity(resources.select())) == checksum(scope["resource_targets"])
    sources = resources.sources(
        publisher,
        runner,
        live["publications"],
        RunnerDrainReader(live["client"]),
        deployed,
        deployment.collect,
    )
    if previous is not None:
        assert checksum(sources.publisher_selected) == checksum(previous.publisher_selected)
        assert checksum(_runner_identity(sources.runner_selected)) == checksum(
            _runner_identity(previous.runner_selected)
        )
        assert checksum(sources.deployment_selection) == checksum(previous.deployment_selection)
        for name in ("publisher_holder", "runner_holder"):
            assert getattr(sources, name).selected == getattr(previous, name).selected
        live["budget"].remaining()
    fresh(sources.runner_selected["selected_at"], live["catalog"].clock())
    fresh(sources.runner_selected["state_observation"]["started_at"], live["catalog"].clock())
    fresh(sources.runner_selected["state_observation"]["observed_at"], live["catalog"].clock())
    return resources, sources


def retained_startup_stop(binding):
    """The latest consumed attempt remains evidence, never execution authority."""
    folder = LEDGER / "writer-unused-successor-window"
    reviewed, _ = _private_json(folder / "window-review.json")
    assert reviewed["scope_sha256"] == checksum(reviewed["scope"]) == RETAINED_STOP_SCOPE
    assert reviewed["scope"]["binding"] == binding
    execution, _ = _private_json(folder / "window-execution.json")
    assert execution["state"] == "stopped_requires_review"
    assert execution["scope_sha256"] == reviewed["scope_sha256"]
    assert execution["proofs_admitted"] == execution["application_resource_deletions"] == 0
    assert execution["shared_teardown"] is False
    assert not (folder / "runner-authenticated.json").exists()
    assert not (folder / "window-result.json").exists()
    return reviewed


def delivery_history(binding):
    h = checksum(binding)
    original = RUNTIME / ".local/cloud/writer-delivery" / h / "delivery.json"
    first = RUNTIME / ".local/cloud/writer-delivery-recovery" / h / "delivery.json"
    _, original_sha = _private_json(original)
    _, first_sha = _private_json(first)
    previous = RUNTIME / ".local/cloud/writer-delivery-continuations" / h / first_sha / "delivery.json"
    _, latest_sha = _private_json(previous)
    frozen = _private_json(LEDGER / "writer-fresh-source-window/window-review.json")[0]
    assert frozen["scope"]["delivery_directory"] == str(previous.parent)
    for directory in ("writer-live-window", "writer-successor-window", "writer-fresh-source-window"):
        record, _ = _private_json(LEDGER / directory / "window-execution.json")
        assert record["state"] == "stopped_requires_review"
        assert not (LEDGER / directory / "runner-authenticated.json").exists()
    consumed, _ = _private_json(LEDGER / "writer-preparation-continuation-window/window-review.json")
    assert (
        consumed["scope_sha256"]
        == checksum(consumed["scope"])
        == "fccf895f1cd23bb246f6cf34905f3096d685f2050b8250fc4ee7680aed56d804"
    )
    assert consumed["scope"]["binding"] == binding
    previous = Path(consumed["scope"]["delivery_directory"]) / "delivery.json"
    assert previous.parent == RUNTIME / ".local/cloud/writer-delivery-continuations" / h / latest_sha
    record = _private_json(LEDGER / "writer-preparation-continuation-window/window-execution.json")[0]
    assert record["state"] == "stopped_requires_review" and record["scope_sha256"] == consumed["scope_sha256"]
    assert not (LEDGER / "writer-preparation-continuation-window/runner-authenticated.json").exists()
    assert not (LEDGER / "writer-preparation-continuation-window/window-result.json").exists()
    delivery, combined_sha = _private_json(previous)
    assert "publish" not in delivery["steps"]
    stopped = retained_startup_stop(binding)
    previous = Path(stopped["scope"]["delivery_directory"]) / "delivery.json"
    assert previous.parent == RUNTIME / ".local/cloud/writer-delivery-continuations" / h / combined_sha
    delivery, partial_sha = _private_json(previous)
    assert "publish" not in delivery["steps"]
    chain = [first_sha, latest_sha, combined_sha, partial_sha]
    prior = partial_sha
    for folder, expected_scope, run in (
        (
            "writer-startup-recovery-window",
            "c70612c1ec4b84d2575bbcbca0fc986587883e52172a9e873fad952b1289a97b",
            42939626816,
        ),
        (
            "writer-unstarted-recovery-window",
            "559d4def6a0e8b4a9c63fb10adadee2ff258cacb2d68f00ddd7a5aee20226fee",
            43031879415,
        ),
        (
            "writer-prepared-recovery-window",
            "18a3eec018acec60c39808b9a630261e92a04e9d1cff5603b00acda4db6a0cd5",
            43083742741,
        ),
    ):
        consumed = _private_json(LEDGER / folder / "window-review.json")[0]
        assert consumed["scope_sha256"] == checksum(consumed["scope"]) == expected_scope
        assert consumed["scope"]["binding"] == binding
        state = _private_json(LEDGER / folder / "window-execution.json")[0]
        assert state["state"] == "stopped_requires_review" and state["scope_sha256"] == expected_scope
        path = Path(consumed["scope"]["delivery_directory"]) / "delivery.json"
        assert path.parent == RUNTIME / ".local/cloud/writer-delivery-continuations" / h / prior
        row, prior = _private_json(path)
        assert set(row["steps"]) == {"secret", "dispatch"}
        assert row["steps"]["dispatch"]["response"]["workflow_run_id"] == run
        assert not (LEDGER / folder / "runner-authenticated.json").exists()
        chain.append(prior)
    return original_sha, tuple(chain)


def retained_binding_inputs():
    """Read a distinct intake; never repin the consumed predecessor."""
    path = LEDGER / "binding-recovery-intake/files.json"
    assert digest(path) == BINDING_INTAKE_FILE_SHA256
    value, _ = _private_json(path)
    assert type(value["schema"]) is int and value["schema"] == 1
    assert type(value["native_changes"]) is int and value["native_changes"] == 0
    assert value["retry_authorized"] is value["teardown_authorized"] is False
    assert value["actual_successor_initialized"] is value["actual_send_reserved"] is False
    assert len(value["retained_files"]) == 116
    for name, pin in value["retained_files"].items():
        original = Path(name)
        assert original.is_absolute() and original.resolve() == original
        assert original.is_relative_to(RUNTIME) or original.is_relative_to(LEDGER)
        assert set(pin) == {"device", "inode", "size", "mode", "owner", "sha256"}
        assert all(type(pin[k]) is int for k in ("device", "inode", "size", "mode", "owner"))
        assert 0 <= pin["size"] <= 32 * 1024 * 1024 and re.fullmatch("[a-f0-9]{64}", pin["sha256"])
        fd = os.open(original, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as handle:
            info = os.fstat(handle.fileno())
            assert stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid()
            assert stat.S_IMODE(info.st_mode) in {0o400, 0o600}
            raw = handle.read(pin["size"] + 1)
            after = os.fstat(handle.fileno())
        attrs = ("st_dev", "st_ino", "st_mode", "st_uid", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns")
        named = original.lstat()
        assert all(getattr(info, k) == getattr(after, k) == getattr(named, k) for k in attrs)
        assert len(raw) == info.st_size
        assert {
            "device": info.st_dev,
            "inode": info.st_ino,
            "size": info.st_size,
            "mode": stat.S_IMODE(info.st_mode),
            "owner": info.st_uid,
            "sha256": hashlib.sha256(raw).hexdigest(),
        } == pin
    return value


def retained_binding_stop():
    """Observe the consumed claim and restoration, without reopening either."""
    intake = retained_binding_inputs()
    folder = LEDGER / "writer-pending-helper-window-2"
    review, _ = _private_json(folder / "window-review.json")
    state, state_sha = _private_json(folder / "window-execution.json")
    assert review["scope_sha256"] == checksum(review["scope"]) == intake["predecessor_scope_sha256"]
    assert state_sha == intake["predecessor_execution_sha256"]
    assert state["scope_sha256"] == review["scope_sha256"]
    assert state["state"] == "stopped_requires_review" and state["stage"] == "verify_writers"
    assert state["proofs_admitted"] == state["application_resource_deletions"] == 0
    assert state["shared_teardown"] is False
    cache, _ = _private_json(LEDGER / "writer-pending-helper-cache-2/execution.json")
    assert cache["stages"]["apply"]["result"] == cache["stages"]["restore"]["result"] == "verified"
    assert cache["stages"]["restore"]["generation"] == 21
    assert not (folder / "runner-authenticated.json").exists()
    assert not (folder / "window-result.json").exists()
    return {"scope_sha256": review["scope_sha256"], "execution_sha256": state_sha}


def make_delivery(live, *, create, creation=None):
    from platform_core.writer_acknowledged_delivery import AcknowledgedPublisherDelivery
    from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor

    if type(live["preparation"]) is AcknowledgedPreparationSuccessor:
        return AcknowledgedPublisherDelivery(
            live["selection"],
            live["catalog"],
            live["github"],
            live["reads"].clients["s3"],
            live["identity"].foundation["state_bucket_name"],
            live["identity"].context["account_id"],
            live["source"],
            live["tls"]["endpoint"],
            (CONNECTION / "tls/ca.pem").read_text(),
            preparation=live["preparation"],
            creation=creation or live["creation"],
            create=create,
        )
    candidate = live["binding_candidate"]
    factory = prepare_binding_delivery if "recovery" in live else BindingPublisherDelivery
    options = {"recovery": live["recovery"]} if "recovery" in live else {}
    return factory(
        live["selection"],
        live["catalog"],
        live["github"],
        live["reads"].clients["s3"],
        live["identity"].foundation["state_bucket_name"],
        live["identity"].context["account_id"],
        live["source"],
        live["tls"]["endpoint"],
        (CONNECTION / "tls/ca.pem").read_text(),
        original_creation=creation or live["retained_creation"],
        parent_sha256=live["scope"]["delivery_parent_sha256"],
        recovery_chain=tuple(live["scope"]["delivery_recovery_chain"]),
        unissued_sha256=candidate["unissued_delivery_record_sha256"],
        failed_branch_sha256=candidate["failed_branch_sha256"],
        unstarted_custody=live["custody"],
        writer_preparation=live["preparation"],
        create=create,
        **options,
    )


def verify_retained_delivery_history(report, parent_sha, chain):
    """Match the actual inventory to the selected chain, without a second count."""
    assert type(report) is dict and set(report) == {"parents", "creation_authorized"}
    assert report["creation_authorized"] is False
    assert type(chain) is tuple and 0 < len(chain) <= 8
    assert type(report["parents"]) is list
    assert all(
        type(row) is dict
        and set(row) == {"sha256", "run_id"}
        and type(row["run_id"]) is int
        and row["run_id"] > 0
        for row in report["parents"]
    )
    assert [row["sha256"] for row in report["parents"]] == [parent_sha, *chain]


def cache_current(reads, native, *, recover_unsent=False):
    reviewed, _ = _private_json(CACHE / "review.json")
    assert reviewed["scope_sha256"] == checksum(reviewed["scope"])
    assert reviewed["controller_sha256"] == digest(CACHE / "cache-window.py")
    assert (CACHE / "cache-window.py").read_bytes() == (
        CODE / "evidence/aws-rebuild/writer-startup/bounded-cache-window.py"
    ).read_bytes()
    previous = "writer-binding-helper-cache" if recover_unsent else "writer-pending-helper-cache-2"
    prior = _private_json(LEDGER / previous / "execution.json")[0]["stages"]["restore"]
    assert prior["result"] == "verified" and prior["generation"] == (23 if recover_unsent else 21)
    assert not (CACHE / "approval.json").exists() and not (CACHE / "execution.json").exists()
    addon = reads.clients["eks"].describe_addon(
        clusterName="idp-development", addonName="eks-pod-identity-agent"
    )["addon"]
    assert addon["status"] == "ACTIVE" and not addon.get("health", {}).get("issues")
    assert json.loads(addon.get("configurationValues") or "{}") == {}
    route = "/apis/apps/v1/namespaces/kube-system/daemonsets/eks-pod-identity-agent"
    native.paths["credential_agent"] = route
    ds = native.get(route)
    scope = reviewed["scope"]
    assert addon["addonArn"] == scope["addon_arn"] and addon["addonVersion"] == scope["addon_version"]
    assert ds["metadata"]["uid"] == scope["daemonset_uid"] and ds["spec"] == scope["original_daemonset_spec"]
    assert ds["metadata"]["generation"] == ds["status"]["observedGeneration"] == scope["original_generation"]
    assert (
        ds["status"]["desiredNumberScheduled"]
        == ds["status"]["numberReady"]
        == ds["status"]["numberAvailable"]
        == ds["status"]["updatedNumberScheduled"]
        == 1
    )
    return {
        "scope_sha256": reviewed["scope_sha256"],
        "controller_sha256": reviewed["controller_sha256"],
        "generation": ds["metadata"]["generation"],
    }


def fixture(resources):
    rows = resources._execute(
        [
            "ecr",
            "describe-images",
            "--registry-id",
            resources.account,
            "--repository-name",
            resources.repository,
        ]
    )
    assert not rows.get("nextToken")
    candidates = sorted(
        {
            v["imageDigest"]
            for v in rows["imageDetails"]
            if v.get("imageManifestMediaType") in MEDIA
            and v.get("artifactMediaType")
            in {
                None,
                "application/vnd.oci.image.config.v1+json",
                "application/vnd.docker.container.image.v1+json",
            }
        }
    )
    assert candidates and all(re.fullmatch("sha256:[a-f0-9]{64}", v) for v in candidates)
    reply = resources._execute(
        [
            "ecr",
            "batch-get-image",
            "--registry-id",
            resources.account,
            "--repository-name",
            resources.repository,
            "--image-ids",
            "imageDigest=" + candidates[0],
        ]
    )
    assert not reply.get("failures") and len(reply["images"]) == 1
    image = reply["images"][0]
    assert image["registryId"] == resources.account and image["repositoryName"] == resources.repository
    assert image["imageId"]["imageDigest"] == candidates[0] and image["imageManifestMediaType"] in MEDIA
    assert hashlib.sha256(image["imageManifest"].encode()).hexdigest() == candidates[0].split(":")[1]
    manifest = json.loads(image["imageManifest"])
    assert type(manifest["schemaVersion"]) is int and manifest["schemaVersion"] == 2
    assert 0 < len(manifest["layers"]) <= 128
    assert all(
        re.fullmatch("sha256:[a-f0-9]{64}", d["digest"]) and type(d["size"]) is int and d["size"] > 0
        for d in [manifest["config"], *manifest["layers"]]
    )
    return {"digest": candidates[0], "media_type": image["imageManifestMediaType"]}


def server_context():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.maximum_version = ssl.TLSVersion.TLSv1_3
    context.load_cert_chain(CONNECTION / "tls/server.pem", CONNECTION / "tls/server.key")
    assert context.keylog_filename is None
    return context


def wait_for_job(catalog, reader, run_id, workflow_id, source):
    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        catalog.guard(catalog.binding)
        run = reader.read(f"actions/runs/{run_id}")
        assert run["head_sha"] == source and run["run_attempt"] == 1
        assert run["status"] in {"queued", "in_progress"}, "holding_workflow_ended_before_ready"
        jobs = reader.read(f"actions/runs/{run_id}/attempts/1/jobs?per_page=100&page=1")
        assert jobs["total_count"] <= 1 and len(jobs["jobs"]) == jobs["total_count"]
        if jobs["jobs"]:
            job = jobs["jobs"][0]
            holds = [v for v in job.get("steps", []) if v.get("name") == "Hold the original writer session"]
            if holds and holds[0].get("status") == "in_progress":
                holder = GithubHoldingReader(
                    catalog.binding,
                    {
                        "context": {"source": source, "run_id": str(run_id), "attempt": "1"},
                        "workflow_id": workflow_id,
                        "job_id": job["id"],
                    },
                    reader,
                    catalog.guard,
                    clock=catalog.clock,
                )
                holder.collect()
                return holder
        time.sleep(2)
    raise RuntimeError("holding_workflow_not_ready_no_redispatch")


STARTUP_MILESTONES = (
    "publisher_ready",
    "deployment_observed",
    "sources_prepared",
    "operator_assembled",
    "resources_bound_before_release",
    "secret_created",
    "runner_observed_running",
    "attachment_opened",
    "runner_authenticated",
)


def startup_checkpoint(live, name):
    trace = live.get("startup_diagnostics")
    if trace is None:
        return
    assert name in STARTUP_MILESTONES
    index = STARTUP_MILESTONES.index(name)
    assert len(trace["checkpoints"]) == index
    elapsed = time.perf_counter() - trace["started"]
    assert math.isfinite(elapsed) and elapsed >= 0
    assert not trace["checkpoints"] or elapsed >= trace["checkpoints"][-1]["elapsed_seconds"]
    trace["checkpoints"].append({"milestone": name, "elapsed_seconds": elapsed})


def safe_request_diagnostic(value):
    # Validate before persistence even though the client currently emits only
    # fixed labels. A future incompatible client must not leak arbitrary fields.
    stages = {
        "validation",
        "operator_token",
        "request_budget",
        "http_headers",
        "response_body",
        "final_budget",
        "complete",
    }
    categories = {"token_timeout", "http_timeout", "transport_error", "guard_rejected", "unexpected_error"}
    assert type(value) is dict and value.get("outcome") in {"complete", "failed"}
    expected = {"outcome", "stage", "checkpoints"}
    if value["outcome"] == "failed":
        expected.add("category")
        assert value.get("category") in categories
    assert set(value) == expected and value["stage"] in stages
    assert type(value["checkpoints"]) is list and 1 <= len(value["checkpoints"]) <= 6
    previous = 0
    for item in value["checkpoints"]:
        assert type(item) is dict and set(item) == {"stage", "elapsed_seconds"}
        elapsed = item["elapsed_seconds"]
        assert item["stage"] in stages and type(elapsed) in {int, float}
        assert math.isfinite(elapsed) and elapsed >= previous
        previous = elapsed
    return deepcopy(value)


def verify_with_diagnostics(live, folder, verify):
    assert "startup_diagnostics" not in live
    trace = {"started": time.perf_counter(), "checkpoints": []}
    live["startup_diagnostics"] = trace
    outcome = "stopped"
    try:
        result = verify(live)
        outcome = "complete"
        return result
    finally:
        report = {
            "schema": 1,
            "outcome": outcome,
            "timing_origin": "verify_writers_entry_not_native_process_start",
            "checkpoints": deepcopy(trace["checkpoints"]),
            "last_request_is_not_necessarily_failure_cause": True,
            "request_diagnostic_status": "unavailable",
        }
        try:
            report["last_request"] = safe_request_diagnostic(live["client"].last_request_diagnostic)
            report["request_diagnostic_status"] = "available"
        except Exception:
            # Neither an invalid diagnostic nor its exception text is persisted.
            pass
        connection = live.get("runner_connection")
        if type(connection) is StartupHolderConnection:
            report["connection_open"] = connection.open_diagnostic
        durable_save(folder / "startup-diagnostics.json", report)


def prepare_and_release_holder(live, sources, secret):
    from platform_core.writer_acknowledged_controller import prepare_acknowledged_holder
    from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor

    if type(live["preparation"]) is AcknowledgedPreparationSuccessor:
        result = prepare_acknowledged_holder(
            stack=live["stack"],
            client=live["client"],
            preparation=live["preparation"],
            resources=live["resources"],
            sources=sources,
            configuration=secret,
            attachment_options={
                "kubectl": live["tools"]["kubectl"],
                "aws": live["tools"]["aws"],
                "kubectl_sha256": live["installed"]["kubectl_binary_sha256"],
                "aws_sha256": live["installed"]["aws_binary_sha256"],
                "kubeconfig": Path(live["installed"]["attach_kubeconfig"]),
                "kubeconfig_sha256": live["installed"]["kubeconfig_sha256"],
            },
            tls_context=server_context(),
            checkpoint=lambda name: startup_checkpoint(live, name),
        )
        live["prepared_attachment"], live["runner_tls_context"] = result.attachment, result.tls_context
        live["secret_handoff"] = result.handoff
        live["publisher_bootstrap_budget"] = result.preparation_budget
        startup_checkpoint(live, "secret_created")
        return result.operator
    result = prepare_binding_holder(
        stack=live["stack"],
        client=live["client"],
        custody=live["custody"],
        preparation=live["preparation"],
        resources=live["resources"],
        sources=sources,
        configuration=secret,
        expected_reservation_directory=Path(live["scope"]["secret_reservation_directory"]),
        attachment_options={
            "kubectl": live["tools"]["kubectl"],
            "aws": live["tools"]["aws"],
            "kubectl_sha256": live["installed"]["kubectl_binary_sha256"],
            "aws_sha256": live["installed"]["aws_binary_sha256"],
            "kubeconfig": Path(live["installed"]["attach_kubeconfig"]),
            "kubeconfig_sha256": live["installed"]["kubeconfig_sha256"],
        },
        tls_context=server_context(),
        checkpoint=lambda name: startup_checkpoint(live, name),
        **({"recovery": live["recovery"]} if "recovery" in live else {}),
    )
    live["secret_reservation"] = result.reservation
    live["prepared_attachment"] = result.attachment
    live["runner_tls_context"] = result.tls_context
    startup_checkpoint(live, "secret_created")
    return result.operator


def open_prepared_runner(live, operator):
    stack = live["stack"]
    assert live["budget"].state == "prepared" and live["release"].state == "waiting"
    attachment = stack.enter_context(live["prepared_attachment"])
    startup_checkpoint(live, "runner_observed_running")
    startup_checkpoint(live, "attachment_opened")
    runner_connection = prepared_runner_connection(
        operator.remote,
        operator.observations,
        attachment,
        live["runner_tls_context"],
        **({"operator": operator} if "publisher_bootstrap_budget" in live else {}),
    )
    live["runner_connection"] = runner_connection
    stack.callback(runner_connection.close)
    runner_connection.open()
    startup_checkpoint(live, "runner_authenticated")
    return runner_connection


def verify_writers(live):
    from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor

    c, stack = live["catalog"], live["stack"]
    scope, delivery = live["scope"], live["delivery"]
    native_scope = scope.get("native", scope)
    ca = (CONNECTION / "tls/ca.pem").read_text()
    delivery.prepare_grant()
    acknowledged = type(live["preparation"]) is AcknowledgedPreparationSuccessor
    pair = None
    if acknowledged:
        # The reviewed signer can prepare these capabilities without S3 writes
        # or starting the publisher's clock.
        identity = live["identity"]
        pair = prepare_mailboxes(
            c.binding,
            identity.foundation["state_bucket_name"],
            identity.context["account_id"],
            c.guard,
            delivery.s3,
            clock=c.clock,
        )
    delivery.install_secret()
    dispatched = delivery.dispatch()
    reader = live["publications"].reader
    publisher = wait_for_job(
        c, reader, dispatched["workflow_run_id"], native_scope["workflow_id"], live["source"]
    )
    startup_checkpoint(live, "publisher_ready")
    runner = PodStdioHoldingReader(c.binding, live["active"].selected, live["client"], c.guard, clock=c.clock)
    ownership = c.guard(c.binding)["execution"]["plan"]["ownership"]
    name = service_name(c.binding["service_id"])
    response = live["client"].get(f"/apis/argoproj.io/v1alpha1/namespaces/argocd/applications/{name}")
    assert response.status_code == 200
    app = object_pin(response.json(), "Application", name, "argocd")
    ref = "refs/heads/" + ownership["branch"]
    git_env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "TF_", "GIT_"))}
    git_env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null", GIT_TERMINAL_PROMPT="0")
    result = subprocess.run(
        [
            "git",
            "-c",
            "credential.helper=",
            "-c",
            "credential.helper=!gh auth git-credential",
            "ls-remote",
            "--exit-code",
            "--refs",
            "https://github.com/" + REPOSITORY + ".git",
            ref,
        ],
        capture_output=True,
        text=True,
        timeout=30,
        env=git_env,
    )
    assert result.returncode == 0 and re.fullmatch("[a-f0-9]{40}\\t" + re.escape(ref) + "\\n", result.stdout)
    deployed = {"branch": ownership["branch"], "head": result.stdout[:40], "application": app}
    deployment = DeploymentWriterReader(c.binding, deployed, live["client"], c.guard)
    deployment.collect()
    startup_checkpoint(live, "deployment_observed")
    # Git/deployment work belongs before the thirty-second resource observation.
    resources, sources = collect_sources(live, publisher, runner, deployed, deployment)
    if "native" in scope:
        secret = live["creation"].prepare_secret(sources, live["tls"]["endpoint"], ca)
    else:
        secret = live["creation"].active_plan().configuration(sources, live["tls"]["endpoint"], ca)
    durable_save(
        FOLDER / "startup-profile-review.json",
        {
            "created_at": stamp(),
            "secret_body_sha256": checksum(secret),
            "selected": live["active"].selected,
            "run_id": dispatched["workflow_run_id"],
            "job_id": publisher.selected["job_id"],
            "source": live["source"],
            "scope_sha256": checksum(scope),
        },
    )
    startup_checkpoint(live, "sources_prepared")
    live["resources"] = resources
    operator = prepare_and_release_holder(live, sources, secret)
    del secret
    if acknowledged:
        budget = live["publisher_bootstrap_budget"]
        delivery.publish(operator, pair.holder, preparation_budget=budget)
    runner_connection = open_prepared_runner(live, operator)
    durable_save(
        FOLDER / "runner-authenticated.json",
        {
            "observed_at": stamp(),
            "startup_state": live["budget"].state,
            "selected": live["active"].selected,
        },
    )
    if not acknowledged:
        pair = prepare_mailboxes(
            c.binding,
            resources.backend["bucket"],
            resources.account,
            operator.guard,
            live["reads"].clients["s3"],
            clock=c.clock,
        )
        delivery.publish(operator, pair.holder)
    relay = stack.enter_context(
        S3MailboxSocket(MailboxPlan(pair.operator, c.binding, "operator", clock=c.clock))
    )
    publisher_connection = OperatorHolderConnection(
        operator.remote, operator.observations, "publisher", relay.connection, server_context()
    )
    stack.callback(publisher_connection.close)
    publisher_connection.open()
    publisher_connection.acquire("old")
    runner_connection.acquire("old")
    state = OperatorRunnerStateProbe(
        runner_connection,
        RunnerStateControl(operator.observations, OriginalRunnerStateReader(resources)),
    )
    state.baseline()
    probes = OperatorPublisherProbes(publisher_connection, operator.probes)
    probes.prepare_layer("baseline", stage_part=True, complete=True)
    probes.prepare_manifest("baseline", native_scope["fixture_manifest_digest"])
    probes.publish_baseline_manifest("baseline")
    for barrier in ("identity", "repository"):
        for sample in ("old", "later"):
            prefix = barrier + "-" + sample
            probes.prepare_layer(prefix + "-part")
            probes.prepare_layer(prefix + "-complete", stage_part=True)
            probes.prepare_manifest(prefix + "-manifest", native_scope["fixture_manifest_digest"])
    assert operator.publisher.install("identity") is True
    time.sleep(10)
    publisher_connection.acquire("later")
    for barrier in ("identity", "repository"):
        if barrier == "repository":
            assert operator.publisher.install("repository") is True
            time.sleep(10)
        for sample in ("old", "later"):
            prefix = barrier + "-" + sample
            for operation, suffix in (
                ("InitiateLayerUpload", "begin"),
                ("UploadLayerPart", "part"),
                ("CompleteLayerUpload", "complete"),
                ("PutImage", "manifest"),
            ):
                probes.deny(operation, prefix + "-" + suffix, sample=sample)
    assert operator.runner.install() is True
    time.sleep(10)
    runner_connection.acquire("later")
    state.deny("old")
    state.deny("later")
    for connection in (publisher_connection, runner_connection):
        connection.observe("old")
        connection.observe("later")
    observation = operator.barriers.observe()
    for connection in (publisher_connection, runner_connection):
        connection.finish()
    durable_save(
        FOLDER / "window-result.json",
        {
            "observed_at": stamp(),
            "scope_sha256": checksum(scope),
            "barriers": observation,
            "holding_run_id": dispatched["workflow_run_id"],
            "acquisitions": operator.remote.read(),
            "observations": operator.observations._load(),
            "publisher_probes": operator.probes._load(),
            "proofs_admitted": 0,
            "resource_deletions": 0,
            "shared_teardown": False,
        },
    )


def review_retained_holder(parent, pod, secret, preparation):
    """Reopen creation ancestry without requesting new-creation authority."""
    return HolderReplacementReview(parent, pod, secret, writer_preparation=preparation, existing_only=True)


def reconstruct_helper(live, pin, native):
    maintained = load_helper()
    preparation = live["preparation"].retained_preparation

    class ReviewedHelper(maintained.NativeReplacement):
        def __init__(self):
            self.ledger, self.output, self.stack = LEDGER, FOLDER, live["stack"]
            self.selection, self.catalog, self.identity = live["selection"], live["catalog"], live["identity"]
            self.reads, self.tools, self.pin = live["reads"], live["tools"], pin
            self.client, self.approved_commit = native, None
            self.plan = RunnerHolderPod(self.catalog, pin["image"])
            routes = RetainedHolderInstallation(self.selection).paths()
            self.paths = {
                "namespace": routes["namespace"],
                "account": routes["service_account"],
                "policy": routes["policy"],
                "binding": routes["binding"],
                "pod": f"/api/v1/namespaces/{self.plan.namespace}/pods/{self.plan.name}",
                "secret": f"/api/v1/namespaces/{self.plan.namespace}/secrets/{self.plan.secret_name}",
            }
            self.http = self.stack.enter_context(
                httpx.Client(
                    base_url=native.selected_base_url,
                    transport=httpx.HTTPTransport(verify=native.tls, retries=0, trust_env=False),
                    trust_env=False,
                    follow_redirects=False,
                    timeout=8,
                )
            )
            self.originals = {
                key: self.get(path) for key, path in self.paths.items() if key not in {"pod", "secret"}
            }
            historical_folder = LEDGER / "writer-observed-recovery-window"
            self.originals.update(
                {
                    key: _private_json(historical_folder / ("original-" + key + ".json"))[0]
                    for key in ("pod", "secret")
                }
            )
            saved = _private_json(LEDGER / "holder-replacement-window-2/successor-selection.json")[0]
            historical_pending = _private_json(LEDGER / "holder-replacement-window-2/successor-pod.json")[0]
            assert (
                self.plan.select(
                    self.originals["namespace"],
                    self.originals["account"],
                    historical_pending,
                    saved["selected"]["context"]["issuer"],
                    reviewed_pod_pin=saved["selected"]["pod"],
                )
                == saved["selected"]
            )
            first = _private_json(LEDGER / "holder-installation-execution/approved-window/selection.json")[0]
            old_pending = _private_json(
                LEDGER / "holder-installation-execution/approved-window/response-024.json"
            )[0]
            root_plan = RunnerHolderPod(self.catalog, self.plan.image)
            assert (
                root_plan.select(
                    self.originals["namespace"],
                    self.originals["account"],
                    old_pending,
                    first["selected"]["context"]["issuer"],
                    reviewed_pod_pin=first["selected"]["pod"],
                )
                == first["selected"]
            )
            root_creation = self.stack.enter_context(HolderCreationJournal(self.selection, root_plan))
            old_failed = _private_json(LEDGER / "holder-replacement-window-2/original-pod.json")[0]
            old_secret = _private_json(LEDGER / "holder-replacement-window-2/original-secret.json")[0]
            custody = HolderReplacementReview(root_creation, old_failed, old_secret, existing_only=True)
            old_scope = _private_json(LEDGER / "holder-replacement-window-2/proposal.json")[0]["scope"]
            assert custody.review == old_scope["predecessor_review"]
            self.parent = self.stack.enter_context(
                HolderCreationJournal(self.selection, self.plan, replacement=custody)
            )
            assert str(self.parent.directory) == old_scope["canonical_child_directory"]
            consumed_folder = LEDGER / "writer-preparation-continuation-window"
            previous = _private_json(consumed_folder / "successor-selection.json")[0]
            pending = _private_json(consumed_folder / "successor-pod.json")[0]
            plan = RunnerHolderPod(self.catalog, self.plan.image)
            assert (
                plan.select(
                    self.originals["namespace"],
                    self.originals["account"],
                    pending,
                    previous["selected"]["context"]["issuer"],
                    reviewed_pod_pin=previous["selected"]["pod"],
                )
                == previous["selected"]
            )
            historical = HolderReplacementReview(
                self.parent,
                _private_json(consumed_folder / "original-pod.json")[0],
                _private_json(consumed_folder / "original-secret.json")[0],
                writer_preparation=preparation.retained_preparation.retained_preparation.retained_preparation.retained_preparation,
                existing_only=True,
            )
            historical_scope = _private_json(consumed_folder / "window-review.json")[0]["scope"]["helper"]
            assert historical.review == historical_scope["predecessor_review"]
            self.parent = self.stack.enter_context(
                HolderCreationJournal(self.selection, plan, replacement=historical)
            )
            assert str(self.parent.directory) == historical_scope["canonical_child_directory"]
            consumed_folder = LEDGER / "writer-unused-successor-window"
            stopped = retained_startup_stop(self.catalog.binding)
            assert (
                stopped["scope"]["preparation_scope_sha256"]
                == preparation.retained_preparation.retained_preparation.retained_preparation.scope
            )
            previous = _private_json(consumed_folder / "successor-selection.json")[0]
            pending = _private_json(consumed_folder / "successor-pod.json")[0]
            plan = RunnerHolderPod(self.catalog, self.plan.image)
            assert (
                plan.select(
                    self.originals["namespace"],
                    self.originals["account"],
                    pending,
                    previous["selected"]["context"]["issuer"],
                    reviewed_pod_pin=previous["selected"]["pod"],
                )
                == previous["selected"]
            )
            historical = HolderReplacementReview(
                self.parent,
                _private_json(consumed_folder / "original-pod.json")[0],
                _private_json(consumed_folder / "original-secret.json")[0],
                writer_preparation=preparation.retained_preparation.retained_preparation.retained_preparation,
                existing_only=True,
            )
            historical_scope = stopped["scope"]["helper"]
            assert historical.review == historical_scope["predecessor_review"]
            self.parent = self.stack.enter_context(
                HolderCreationJournal(self.selection, plan, replacement=historical)
            )
            assert str(self.parent.directory) == historical_scope["canonical_child_directory"]
            consumed_folder = LEDGER / "writer-startup-recovery-window"
            previous = _private_json(consumed_folder / "successor-selection.json")[0]
            pending = _private_json(consumed_folder / "successor-pod.json")[0]
            plan = RunnerHolderPod(self.catalog, self.plan.image)
            assert (
                plan.select(
                    self.originals["namespace"],
                    self.originals["account"],
                    pending,
                    previous["selected"]["context"]["issuer"],
                    reviewed_pod_pin=previous["selected"]["pod"],
                )
                == previous["selected"]
            )
            historical = HolderReplacementReview(
                self.parent,
                _private_json(consumed_folder / "original-pod.json")[0],
                _private_json(consumed_folder / "original-secret.json")[0],
                writer_preparation=preparation.retained_preparation.retained_preparation,
                existing_only=True,
            )
            historical_scope = _private_json(consumed_folder / "window-review.json")[0]["scope"]["helper"]
            assert historical.review == historical_scope["predecessor_review"]
            self.parent = self.stack.enter_context(
                HolderCreationJournal(self.selection, plan, replacement=historical)
            )
            assert str(self.parent.directory) == historical_scope["canonical_child_directory"]
            self.plan = plan
            latest = _private_json(LEDGER / "writer-unstarted-recovery-window/window-review.json")[0]
            assert latest["scope"]["helper"]["original_selected"] == self.plan.selected
            hashes = _private_json(LEDGER / "failed-helper-review-intake/history-hashes.json")[0]
            assert len(hashes) == 64 and all(digest(Path(n)) == v for n, v in hashes.items())
            record = Path(latest["scope"]["secret_reservation_directory"]) / "reservation.json"
            body_review = _private_json(
                LEDGER / "writer-unstarted-recovery-window/startup-profile-review.json"
            )[0]
            acknowledgment = SuccessorSecretAcknowledgment(
                self.parent,
                parent_record_sha256=hashes[str(self.parent.directory / "creation.json")],
                reservation_sha256=hashes[str(record)],
                body_sha256=body_review["secret_body_sha256"],
            )
            previous_folder = LEDGER / "writer-prepared-recovery-window"
            retained_review = AcknowledgedSuccessorReplacement(
                acknowledgment,
                _private_json(previous_folder / "original-pod.json")[0],
                _private_json(previous_folder / "original-secret.json")[0],
                writer_preparation=preparation,
                existing_only=True,
            )
            previous_scope = _private_json(previous_folder / "window-review.json")[0]["scope"]["helper"]
            assert retained_review.review == previous_scope["predecessor_review"]
            previous = _private_json(previous_folder / "successor-selection.json")[0]
            pending = _private_json(previous_folder / "successor-pod.json")[0]
            plan = RunnerHolderPod(self.catalog, self.plan.image)
            assert (
                plan.select(
                    self.originals["namespace"],
                    self.originals["account"],
                    pending,
                    previous["selected"]["context"]["issuer"],
                    reviewed_pod_pin=previous["selected"]["pod"],
                )
                == previous["selected"]
            )
            self.parent = self.stack.enter_context(
                HolderCreationJournal(self.selection, plan, replacement=retained_review)
            )
            assert str(self.parent.directory) == previous_scope["canonical_child_directory"]
            self.plan = plan
            assert self.parent.replacement.writer_preparation is preparation
            assert live["preparation"].retained_preparation is preparation
            self.review = review_retained_holder(
                self.parent,
                self.originals["pod"],
                self.originals["secret"],
                live["preparation"],
            )
            executed = _private_json(LEDGER / "holder-installation-execution/approved-window/state.json")[0]
            policy = self.originals["policy"]
            assert policy["metadata"]["uid"] == executed["policy_uid"]
            assert (
                policy["metadata"]["generation"]
                == policy["status"]["observedGeneration"]
                == executed["policy_generation"]
            )
            assert checksum(policy["spec"]) == pin["policy_spec_sha256"] and not policy["status"][
                "typeChecking"
            ].get("expressionWarnings")
            installation = RetainedHolderInstallation(self.selection)
            assert (
                object_pin(self.originals["binding"], *installation.definitions()["binding"])
                == pin["reviewed_current_pins"]["binding"]
            )
            self.node_path = "/api/v1/nodes/" + self.originals["pod"]["spec"]["nodeName"]
            self.paths["node"] = self.node_path
            self.originals["node"] = self.get(self.node_path)
            self.ready_node(self.originals["node"])
            self.checks = self.access_reviews()
            self.child = self.stack.enter_context(
                HolderCreationJournal(
                    self.selection, RunnerHolderPod(self.catalog, self.plan.image), replacement=self.review
                )
            )
            old_scope = _private_json(historical_folder / "window-review.json")[0]["scope"]
            assert self.review.review == old_scope["helper"]["predecessor_review"]
            assert str(self.child.directory) == old_scope["helper"]["canonical_child_directory"]
            selected = _private_json(historical_folder / "successor-selection.json")[0]["selected"]
            current = self.get(self.paths["pod"])
            validate_pending_holder(current)
            self.plan = self.child.plan
            assert (
                self.plan.select(
                    self.originals["namespace"],
                    self.originals["account"],
                    current,
                    selected["context"]["issuer"],
                    reviewed_pod_pin=selected["pod"],
                )
                == selected
            )
            record = self.child._read()
            assert (
                record["slots"]["secret"] is not None
                and record["slots"]["secret"]["dispatched"] is True
                and record["slots"]["secret"]["send_claimed"] is True
                and record["slots"]["secret"]["acknowledged"] is None
            )
            assert record["slots"]["pod"]["acknowledged"]["uid"] == selected["pod"]["uid"]
            assert self.child.pinned.digest == live["binding_candidate"]["current_creation_record_sha256"]
            self.parent = self.child
            self.originals["pod"] = current
            del self.originals["secret"]
            self.scope = {
                "binding": deepcopy(self.catalog.binding),
                "original_selected": selected,
                "creation_directory": str(self.child.directory),
                "creation_record_sha256": self.child.pinned.digest,
                "new_pod_manifest": self.child.plan.manifest(),
                "surrounding_pins": {
                    key: self.object_pin(key, self.originals[key])
                    for key in ("namespace", "account", "policy", "binding", "node")
                },
                "access_reviews": self.checks,
            }
            self.guard()

        def review_bodies(self):
            return [
                {
                    "apiVersion": "authorization.k8s.io/v1",
                    "kind": "SelfSubjectAccessReview",
                    "spec": {
                        "resourceAttributes": {
                            "namespace": self.plan.namespace,
                            "verb": "create",
                            "resource": "secrets",
                        }
                    },
                }
            ]

        def request(self, method, path, body=None):
            assert method == "GET" or (
                method == "POST"
                and path == "/apis/authorization.k8s.io/v1/selfsubjectaccessreviews"
                and body in self.review_bodies()
            )
            return super().request(method, path, body)

        def guard(self):
            live["preparation"].current()
            record = self.child._read()
            assert self.child.pinned.digest == self.scope["creation_record_sha256"] and (
                record["slots"]["secret"] is not None
                and record["slots"]["secret"]["dispatched"] is True
                and record["slots"]["secret"]["send_claimed"] is True
                and record["slots"]["secret"]["acknowledged"] is None
            )
            for key in ("namespace", "account", "policy", "binding", "node"):
                value = self.get(self.paths[key])
                assert self.object_pin(key, value) == self.scope["surrounding_pins"][key]
                if key == "node":
                    self.ready_node(value)
                if key == "policy":
                    assert value["metadata"]["generation"] == value["status"]["observedGeneration"]
                    assert not value["status"]["typeChecking"].get("expressionWarnings")
            value = self.get(self.paths["pod"])
            validate_pending_holder(value)
            assert self.object_pin("pod", value) == self.scope["original_selected"]["pod"]
            maintained.missing(*self.request("GET", self.paths["secret"]))

        def delete(self, *args):
            raise RuntimeError("pending_helper_deletion_forbidden")

        def prepare_child(self):
            raise RuntimeError("pending_helper_replacement_forbidden")

        def create_child(self):
            raise RuntimeError("pending_helper_replacement_forbidden")

    return maintained, ReviewedHelper()


def catalog_guard_pool(settings):
    # Catalog guards take short row locks to validate one coherent action.
    # PostgreSQL forbids those locks in a transaction declared READ ONLY.
    return ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=2, timeout=5)


@contextmanager
def original(*, recover_unsent=False):
    for path in (LEDGER, RUNTIME, CODE, FOLDER, CACHE):
        private_directory(path)
    assert RUNTIME != CODE and not any(
        os.environ.get(k) for k in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN")
    )
    binding_candidate = retained_binding_inputs()
    binding_stop = retained_binding_stop()
    selection = RetainedWriterSelection(RUNTIME, preparation="initial")
    identity = RetainedAwsIdentity(selection)
    assert os.environ.get("AWS_PROFILE") == identity.context["profile"]
    settings = replace(Settings.load(RUNTIME), database=selection.expected["database"])
    tls = _private_json(CONNECTION / "tls-review.json")[0]
    assert datetime.fromisoformat(tls["expires_at"]) > datetime.now(UTC) + timedelta(minutes=30)
    assert digest(CONNECTION / "tls/ca.pem") == tls["ca_sha256"]
    leaf = re.search(
        "-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----",
        (CONNECTION / "tls/server.pem").read_text(),
        re.S,
    )
    assert (
        leaf is not None
        and hashlib.sha256(ssl.PEM_cert_to_DER_cert(leaf.group())).hexdigest()
        == tls["endpoint"]["certificate_sha256"]
    )
    server_context()
    installed = _private_json(CONNECTION / "attachment-inputs.json")[0]
    pin = _private_json(LEDGER / "holder-installation-scope/proposal.json")[0]
    tools = {name: Path(shutil.which(name)).resolve() for name in ("aws", "kubectl", "gh")}
    preparation = _private_json(CONNECTION / "private-preparation.json")[0]
    assert {k: digest(v) for k, v in tools.items()} == preparation["tool_sha256"]
    assert (
        digest(RUNTIME / ".local/cloud/kubeconfig")
        == pin["kubeconfig_sha256"]
        == installed["original_kubeconfig_sha256"]
    )
    assert digest(Path(installed["attach_kubeconfig"])) == installed["kubeconfig_sha256"]
    github = PrivateGithubDelivery(tools["gh"], digest(tools["gh"]))
    head = github.read("git/ref/heads/main")["object"]["sha"]
    proof = source_proof(head)
    workflow = json.loads(
        github._run(
            [
                "api",
                "--method",
                "GET",
                f"repos/{REPOSITORY}/actions/workflows/writer-probes.yml",
                "--hostname",
                "github.com",
            ]
        )
    )
    assert workflow["path"] == ".github/workflows/writer-probes.yml" and workflow["state"] == "active"
    with ExitStack() as stack:
        sql = stack.enter_context(catalog_guard_pool(settings))
        catalog = selection.catalog(sql, settings)
        assert catalog.inspect()["current_action_observed"] and catalog.binding == pin["binding"]
        read_pool = stack.enter_context(OriginalWriterReadPool(identity, catalog))
        parent_resources = ConnectedWriterResources(
            identity, catalog, tools["aws"], pin["aws_executable_sha256"], read_pool=read_pool
        )
        partial = _private_json(LEDGER / "fresh-source-partial-bootstrap/result.json")[0]
        parent_hashes = {name: value["sha256"] for name, value in partial["files"].items()}
        custody = _private_json(LEDGER / "combined-window-independent-readback/operator-files.json")[0]
        child_hashes = {name: value["sha256"] for name, value in custody.items()}
        old_claim = _private_json(LEDGER / "combined-window-independent-readback/operator-claim.json")[0]
        claim_hash = hashlib.sha256(
            json.dumps(old_claim, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        mount_review = None
        mount_folder = LEDGER / "writer-mount-custody"
        if (mount_folder / "review-pin.json").exists():
            mount_pin = _private_json(mount_folder / "review-pin.json")[0]
            assert set(mount_pin) == {"review_sha256"}
            mount_review = ReviewedMountCustody(mount_folder / "review.json", mount_pin["review_sha256"])
        stopped = retained_startup_stop(catalog.binding)
        partial_custody = _private_json(
            LEDGER / "mount-custody-window-independent-readback/operator-files.json"
        )[0]
        partial_hashes = {name: value["sha256"] for name, value in partial_custody.items()}
        partial_claim = _private_json(
            LEDGER / "mount-custody-window-independent-readback/operator-claim.json"
        )[0]
        partial_claim_hash = checksum(partial_claim)
        latest = _private_json(LEDGER / "writer-unstarted-recovery-window/window-review.json")[0]
        history = _private_json(LEDGER / "observed-recovery-intake/history-hashes.json")[0]
        verify_retained_history(history)
        unstarted_hashes = latest["scope"]["unstarted_hashes"]
        unstarted_claim_hash = latest["scope"]["unstarted_claim_sha256"]
        completed_directory = Path(latest["scope"]["operator_child_directory"])
        completed_hashes = {path.name: history[str(path)] for path in completed_directory.iterdir()}
        completed_claim_hash = history[latest["scope"]["operator_claim_path"]]
        prepared = _private_json(LEDGER / "writer-prepared-recovery-window/window-review.json")[0]
        prepared_directory = Path(prepared["scope"]["operator_child_directory"])
        prepared_hashes = {path.name: history[str(path)] for path in prepared_directory.iterdir()}
        prepared_claim_hash = history[prepared["scope"]["operator_claim_path"]]
        continuation = stack.enter_context(
            BindingPreparationSuccessor(
                parent_resources,
                parent_hashes,
                child_hashes,
                claim_hash,
                partial_hashes,
                partial_claim_hash,
                unstarted_hashes,
                unstarted_claim_hash,
                completed_hashes=completed_hashes,
                completed_claim_hash=completed_claim_hash,
                prepared_hashes=prepared_hashes,
                prepared_claim_hash=prepared_claim_hash,
                observed_hashes=binding_candidate["observed_operator_hashes"],
                observed_claim_hash=binding_candidate["observed_operator_claim_sha256"],
                mount_review=mount_review,
            )
        )
        assert (
            continuation.retained_preparation.retained_preparation.scope
            == prepared["scope"]["preparation_scope_sha256"]
        )
        assert (
            str(continuation.retained_preparation.retained_preparation.directory)
            == prepared["scope"]["operator_child_directory"]
        )
        reads = OriginalAwsReads(identity, services=("sts", "eks", "s3"))
        stack.callback(reads.close)
        native = stack.enter_context(
            OriginalKubernetesClient(
                reads,
                tools["aws"],
                pin["aws_executable_sha256"],
                pin["kubeconfig_sha256"],
                catalog=catalog,
                local_signing=True,
            )
        )
        live = dict(
            binding_candidate=binding_candidate,
            stack=stack,
            settings=settings,
            selection=selection,
            identity=identity,
            catalog=catalog,
            read_pool=read_pool,
            preparation=continuation,
            reads=reads,
            tools=tools,
            installed=installed,
            github=github,
            source=head,
            tls=tls,
            publications=PublicationRunReader(GithubReader(REPOSITORY), str(REPOSITORY_ID)),
        )
        helper_live = dict(live, preparation=continuation.retained_preparation)
        maintained, helper = reconstruct_helper(helper_live, pin, native)
        live.update(maintained=maintained, helper=helper, retained_creation=helper.parent, pin=pin)
        custody_reader = stack.enter_context(
            OriginalKubernetesClient(
                reads,
                tools["aws"],
                pin["aws_executable_sha256"],
                pin["kubeconfig_sha256"],
                catalog=catalog,
                creation=helper.parent,
                local_signing=True,
            )
        )
        live["custody"] = UnstartedPodCustody(
            helper.parent, custody_reader, binding_candidate["current_creation_record_sha256"]
        )
        live["custody"].observe()
        if recover_unsent:
            manifest = LEDGER / "binding-helper-claimed-window-custody.json"
            held = stack.enter_context(
                UnsentBindingRecoveryReview(RUNTIME, LEDGER, digest(manifest), preparation=continuation)
            )
            live["recovery"] = UnsentBindingRecovery(held, continuation, live["custody"])
        parent_sha, chain = delivery_history(catalog.binding)
        live["scope"] = {"delivery_parent_sha256": parent_sha, "delivery_recovery_chain": list(chain)}
        ancestry = make_delivery(live, create=False).inspect_retained_parents()
        verify_retained_delivery_history(
            {k: v for k, v in ancestry.items() if k not in {"branch_ancestry", "unsent_binding_ancestry"}},
            parent_sha,
            chain,
        )
        assert (
            ancestry["branch_ancestry"]["failed_branch_sha256"] == binding_candidate["failed_branch_sha256"]
        )
        cache = cache_current(reads, helper, **({"recover_unsent": True} if recover_unsent else {}))
        # Git, certificates, custody and cache reads precede this new target selection.
        targets = parent_resources.select()
        selected_fixture = fixture(parent_resources)
        continuation.unprogressed()
        if recover_unsent:
            assert continuation.directory.is_dir() and not any(continuation.directory.iterdir())
        else:
            assert not continuation.directory.exists() and not continuation.directory.is_symlink()
        assert not continuation.claim_path.exists() and not continuation.claim_path.is_symlink()
        directory = (
            Path(live["recovery"].plan["paths"]["delivery_successor_directory"])
            if recover_unsent
            else (
                RUNTIME
                / ".local/cloud/writer-binding-deliveries"
                / checksum(catalog.binding)
                / binding_candidate["failed_branch_sha256"]
            )
        )
        assert not directory.exists() and not directory.is_symlink()
        scope = {
            "consumed_binding_window": binding_stop,
            "binding_candidate_sha256": BINDING_INTAKE_FILE_SHA256,
            "failed_branch_sha256": binding_candidate["failed_branch_sha256"],
            "branch_ancestry": ancestry["branch_ancestry"],
            "secret_reservation_directory": str(
                UnstartedSecretReservation(live["custody"], "0" * 64).directory
            ),
            "unissued_delivery_record_sha256": binding_candidate["unissued_delivery_record_sha256"],
            "binding": deepcopy(catalog.binding),
            "verified_code": proof,
            "helper": helper.scope,
            "preparation_scope_sha256": continuation.scope,
            "parent_hashes": parent_hashes,
            "unstarted_hashes": unstarted_hashes,
            "unstarted_claim_sha256": unstarted_claim_hash,
            "completed_hashes": completed_hashes,
            "completed_claim_sha256": completed_claim_hash,
            "prepared_hashes": prepared_hashes,
            "prepared_claim_sha256": prepared_claim_hash,
            "retained_file_manifest_sha256": checksum(history),
            "unused_child_hashes": child_hashes,
            "unused_child_claim_sha256": claim_hash,
            "partial_successor_hashes": partial_hashes,
            "partial_successor_claim_sha256": partial_claim_hash,
            "retained_startup_stop_scope_sha256": stopped["scope_sha256"],
            "parent_mount_custody_scope": None if mount_review is None else mount_review.scope,
            "operator_child_directory": str(continuation.directory),
            "operator_claim_path": str(continuation.claim_path),
            "resource_targets": target_identity(targets),
            "delivery_parent_sha256": parent_sha,
            "delivery_recovery_chain": list(chain),
            "delivery_directory": str(directory),
            "failed_deliveries": ancestry["parents"],
            "cache": cache,
            "workflow_id": workflow["id"],
            "tls": tls["endpoint"],
            "ca_sha256": tls["ca_sha256"],
            "tls_expires_at": tls["expires_at"],
            "tool_sha256": {k: digest(v) for k, v in tools.items()},
            "fixture_manifest_digest": selected_fixture["digest"],
            "fixture_manifest_media_type": selected_fixture["media_type"],
            "policies": policies(parent_resources.repository_arn) | {"runner": runner_policy()},
            "bounds": deepcopy(BOUNDS),
        }
        if recover_unsent:
            recovery = live["recovery"]
            scope.update(
                consumed_binding_window={
                    "scope_sha256": recovery.review.review["scope_sha256"],
                    "execution_sha256": digest(recovery.review.window / "window-execution.json"),
                },
                unsent_binding_recovery_scope=recovery.scope,
                unsent_binding_plan=deepcopy(recovery.plan),
                unsent_binding_ancestry=ancestry["unsent_binding_ancestry"],
                secret_reservation_directory=recovery.plan["paths"]["secret_successor_directory"],
                window_directory=recovery.plan["paths"]["window_directory"],
            )
        live["scope"] = scope
        yield live


def cache_operation(stage, expected):
    assert stage in {"apply", "restore"}
    assert (
        digest(CACHE / "cache-window.py")
        == expected
        == _private_json(CACHE / "review.json")[0]["controller_sha256"]
    )
    # New operator code reads the unchanged retained runtime explicitly.
    env = {k: v for k, v in os.environ.items() if k in {"PATH", "HOME", "TMPDIR", "LANG", "LC_ALL"}}
    env.update(
        PYTHONPATH=str(CODE / "src") + os.pathsep + str(CODE / "scripts"),
        IDP_RETAINED_RUNTIME=str(RUNTIME),
        IDP_CACHE_WINDOW=CACHE.name,
        IDP_WRITER_LEDGER=str(LEDGER),
        AWS_EC2_METADATA_DISABLED="true",
        AWS_PROFILE="idp-new",
    )
    with (
        (FOLDER / ("cache-" + stage + ".stdout")).open("xb") as out,
        (FOLDER / ("cache-" + stage + ".stderr")).open("xb") as err,
    ):
        result = subprocess.run(
            [sys.executable, str(CACHE / "cache-window.py"), stage],
            env=env,
            cwd=RUNTIME,
            stdout=out,
            stderr=err,
            timeout=720,
            close_fds=True,
        )
    assert result.returncode == 0, "cache_window_requires_reconciliation"


class NativeOperations:
    def __init__(self, live, published_scope_commit):
        self.live, self.scope, self.published_scope_commit = (
            live,
            deepcopy(live["scope"]),
            published_scope_commit,
        )

    def current(self):
        assert self.live["scope"] == self.scope
        self.live["preparation"].unprogressed()
        self.live["helper"].guard()
        assert not (CACHE / "approval.json").exists() and not (CACHE / "execution.json").exists()

    def reuse_helper(self):
        live = self.live
        native = live["helper"]
        native.guard()
        live["creation"], live["active"] = native.parent, native.plan
        budget = HolderStartupBudget(live["catalog"].binding, live["active"].selected, live["catalog"].guard)
        release = HolderReleaseGate(budget, seconds=240)
        client = live["stack"].enter_context(
            OriginalKubernetesClient(
                live["reads"],
                live["tools"]["aws"],
                live["pin"]["aws_executable_sha256"],
                live["pin"]["kubeconfig_sha256"],
                catalog=live["catalog"],
                creation=live["creation"],
                startup=budget,
                release=release,
                local_signing=True,
            )
        )
        client._pending_holder()
        client._absent_creation("secret")
        live.update(budget=budget, release=release, client=client)

    def prepare_delivery(self):
        live = self.live
        assert retained_binding_inputs() == live["binding_candidate"]
        report = make_delivery(live, create=True, creation=live["creation"]).inspect_parents()
        assert report["parents"] == self.scope["failed_deliveries"]
        assert report["branch_ancestry"] == self.scope["branch_ancestry"]
        directory = Path(self.scope["delivery_directory"])
        assert report["directory"] == directory and not directory.exists()
        live["preparation"].unprogressed()
        operator = live["preparation"].directory
        assert str(operator) == self.scope["operator_child_directory"] and not operator.exists()
        namespaces = (
            (RUNTIME / ".local/cloud/writer-binding-deliveries", directory),
            (RUNTIME / ".local/cloud/writer-binding-successors", operator),
        )
        for namespace, leaf in namespaces:
            assert leaf.parent.parent == namespace if leaf == directory else leaf.parent == namespace
            parents = (namespace, leaf.parent) if leaf == directory else (namespace,)
            for parent in parents:
                parent.mkdir(mode=0o700, exist_ok=True)
                private_directory(parent)
            leaf.mkdir(mode=0o700, exist_ok=False)
        live["delivery"] = live["stack"].enter_context(
            make_delivery(live, create=True, creation=live["creation"])
        )

    def apply_cache(self):
        cache_scope = self.scope.get("native", self.scope)["cache"]
        durable_save(
            CACHE / "approval.json",
            {
                "scope_sha256": cache_scope["scope_sha256"],
                "controller_sha256": cache_scope["controller_sha256"],
                "approved_operations": ["apply", "restore"],
                "explicit_owner_approval": True,
            },
        )
        cache_operation("apply", cache_scope["controller_sha256"])

    def verify_writers(self):
        verify_with_diagnostics(self.live, FOLDER, verify_writers)

    def restore_cache_if_owned(self):
        path = CACHE / "execution.json"
        if not path.exists():
            return
        record = _private_json(path)[0]
        applied = record["stages"].get("apply")
        restored = record["stages"].get("restore")
        cache_scope = self.scope.get("native", self.scope)["cache"]
        assert record["scope_sha256"] == cache_scope["scope_sha256"]
        assert applied and applied.get("result") == "verified", "cache_application_uncertain_requires_review"
        if restored is None:
            cache_operation("restore", cache_scope["controller_sha256"])
            restored = _private_json(path)[0]["stages"].get("restore")
        assert restored and restored.get("result") == "verified", "cache_restoration_requires_review"


def exclusive_claim(path, value):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())
        handle.flush()
        os.fsync(handle.fileno())
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def execute_combined(folder, scope, approval, operations, controller_sha):
    assert sys.flags.optimize == 0
    assert scope["bounds"] == BOUNDS and all(type(scope["bounds"][k]) is type(v) for k, v in BOUNDS.items())
    private_directory(folder)
    assert set(approval) == {
        "scope_sha256",
        "controller_sha256",
        "published_scope_commit",
        "explicit_owner_approval",
    }
    assert approval["scope_sha256"] == checksum(scope) and approval["controller_sha256"] == controller_sha
    assert approval["explicit_owner_approval"] is True
    assert isinstance(approval["published_scope_commit"], str) and re.fullmatch(
        "[a-f0-9]{40}", approval["published_scope_commit"]
    )
    assert operations.scope == scope
    operations.current()
    state = {
        "scope_sha256": checksum(scope),
        "controller_sha256": controller_sha,
        "started_at": stamp(),
        "state": "claimed",
        "proofs_admitted": 0,
        "application_resource_deletions": 0,
        "shared_teardown": False,
    }
    path = folder / "window-execution.json"
    exclusive_claim(path, state)
    try:
        for name in ("reuse_helper", "prepare_delivery", "apply_cache", "verify_writers"):
            state["stage"] = name
            durable_save(path, state)
            getattr(operations, name)()
        state.update(state="writer_checks_verified", writer_checks_completed_at=stamp())
        durable_save(path, state)
    except BaseException:
        state.update(state="stopped_requires_review", stopped_at=stamp())
        durable_save(path, state)
        raise
    finally:
        try:
            operations.restore_cache_if_owned()
        except BaseException:
            state.update(state="cache_restoration_requires_review", stopped_at=stamp())
            durable_save(path, state)
            raise
    state.update(state="verified", completed_at=stamp())
    durable_save(path, state)
    return state


def catalog_rows(settings):
    import aws_delete_prepare

    with psycopg.connect(settings.conninfo("owner")) as connection:
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return aws_delete_prepare.catalog_rows(connection)


def main():
    assert sys.flags.optimize == 0
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("review", "run"))
    operation = parser.parse_args().operation
    private_directory(FOLDER)
    assert not (FOLDER / "window-execution.json").exists()
    if operation == "review":
        assert not (FOLDER / "window-review.json").exists() and not (FOLDER / "window-approval.json").exists()
    if operation == "run":
        authority = read("window-approval.json")
        assert authority["explicit_owner_approval"] is True
        assert authority["controller_sha256"] == digest(HERE)
        assert re.fullmatch("[a-f0-9]{40}", authority["published_scope_commit"])
    with original() as live:
        scope = deepcopy(live["scope"])
        if operation == "review":
            before = catalog_rows(live["settings"])
            assert (
                before == _private_json(LEDGER / "combined-window-independent-readback/catalog-after.json")[0]
            )
            dryruns = []
            live["helper"].guard()
            assert catalog_rows(live["settings"]) == before
            for kind, value in live["helper"].originals.items():
                write_private(FOLDER / ("original-" + kind + ".json"), value)
            durable_save(FOLDER / "catalog-before.json", before)
            durable_save(
                FOLDER / "window-review.json",
                {
                    "prepared_at": stamp(),
                    "scope": scope,
                    "scope_sha256": checksum(scope),
                    "controller_sha256": digest(HERE),
                    "actual_read_only_preflight": True,
                    "delete_dry_runs": dryruns,
                    "approved": False,
                },
            )
            print(
                json.dumps(
                    {
                        "review": "prepared",
                        "scope_sha256": checksum(scope),
                        "native_changes": 0,
                        "approved": False,
                    }
                )
            )
            return
        reviewed = read("window-review.json")
        assert reviewed["scope"] == scope and reviewed["scope_sha256"] == checksum(scope)
        assert reviewed["controller_sha256"] == digest(HERE)
        approval = read("window-approval.json")
        # The approved publication must contain these exact controller bytes.
        assert hashlib.sha256(
            committed(
                approval["published_scope_commit"],
                "evidence/aws-rebuild/writer-startup/binding-helper-window.py",
            )
        ).hexdigest() == digest(HERE)
        execute_combined(
            FOLDER, scope, approval, NativeOperations(live, approval["published_scope_commit"]), digest(HERE)
        )


if __name__ == "__main__":
    main()
