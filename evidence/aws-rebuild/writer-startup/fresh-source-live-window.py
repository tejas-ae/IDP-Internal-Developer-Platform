"""Prepare one explicit successor bootstrap window; preserve failed delivery and creation histories."""

import argparse
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import time
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from psycopg_pool import ConnectionPool

from platform_core.build_admission import GithubReader
from platform_core.cloud_bootstrap import ROOT
from platform_core.config import Settings
from platform_core.delete_guard import fresh
from platform_core.deletion_inventory import checksum, object_pin
from platform_core.ecr_write_probes import MEDIA
from platform_core.holder_creation import HolderCreationJournal, HolderReplacementReview
from platform_core.local_manifests import service_name
from platform_core.publication_closure import PublicationRunReader
from platform_core.publication_fence import durable_save, policies
from platform_core.publisher_probe_handoff import OperatorPublisherProbes
from platform_core.runner_drain import RunnerDrainReader
from platform_core.runner_fence import runner_policy
from platform_core.runner_state_probe import OperatorRunnerStateProbe, RunnerStateControl
from platform_core.runner_state_sources import OriginalRunnerStateReader
from platform_core.writer_attach import KubectlHolderAttachment, PodStdioHoldingReader
from platform_core.writer_bootstrap import OriginalWriterOperator
from platform_core.writer_connections import OriginalAwsReads, RetainedAwsIdentity
from platform_core.writer_context import OWNER_ID, REPOSITORY, REPOSITORY_ID, GithubHoldingReader
from platform_core.writer_delivery import PrivateGithubDelivery
from platform_core.writer_delivery_recovery import RecoveredPublisherDelivery
from platform_core.writer_installation import RetainedHolderInstallation
from platform_core.writer_kubernetes import OriginalKubernetesClient
from platform_core.writer_mailbox import MailboxPlan, S3MailboxSocket
from platform_core.writer_mailbox_signing import prepare_mailboxes
from platform_core.writer_operator import RetainedWriterSelection, _private_json
from platform_core.writer_pod import RunnerHolderPod
from platform_core.writer_readers import DeploymentWriterReader
from platform_core.writer_release import HolderReleaseGate
from platform_core.writer_runtime import OperatorHolderConnection
from platform_core.writer_sources import OriginalWriterResources
from platform_core.writer_startup import HolderStartupBudget

LEDGER = Path(os.environ["IDP_WRITER_LEDGER"])
FOLDER = LEDGER / "writer-fresh-source-window"
CACHE = LEDGER / "writer-fresh-source-cache"
CONNECTION = LEDGER / "writer-connection-preparation-4"
HERE = Path(__file__).resolve()
VERIFIED = "5a3b232970836e5e68fef636afd8ecc026b98cd5"
REPLACEMENT = LEDGER / "holder-replacement-window-2"


def stamp():
    return datetime.now(UTC).isoformat()


def read(name):
    return _private_json(FOLDER / name)[0]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def stable(value):
    if isinstance(value, dict):
        return {
            k: stable(v) for k, v in value.items() if k not in {"selected_at", "observed_at", "started_at"}
        }
    if isinstance(value, list):
        return [stable(v) for v in value]
    return value


def publication_reader():
    """Validate the publication API's decimal-string contract before a window."""
    return PublicationRunReader(GithubReader(REPOSITORY), str(REPOSITORY_ID))


def collect_sources(live, publisher, runner, deployed, deployment, *, previous=None):
    """Read new evidence at its point of use; never retimestamp an old selection."""
    c = live["catalog"]
    if previous is not None:
        live["budget"].remaining()
    resources = OriginalWriterResources(
        live["identity"], c, live["tools"]["aws"], live["installed"]["aws_binary_sha256"]
    )
    assert stable(resources.select()) == live["scope"]["resource_targets"], "resource_targets_changed"
    sources = resources.sources(
        publisher,
        runner,
        live["publications"],
        RunnerDrainReader(live["client"]),
        deployed,
        deployment.collect,
    )
    if previous is not None:
        # The installed profile binds these exact holders, account and role.
        # Resource evidence can be newer; identities, state and deployment cannot change.
        for name in ("publisher_selected", "runner_selected", "deployment_selection"):
            assert stable(getattr(sources, name)) == stable(getattr(previous, name)), "source_target_changed"
        for name in ("publisher_holder", "runner_holder"):
            assert getattr(sources, name).selected == getattr(previous, name).selected, (
                "source_holder_changed"
            )
        live["budget"].remaining()
    fresh(sources.runner_selected["selected_at"], c.clock())
    fresh(sources.runner_selected["state_observation"]["started_at"], c.clock())
    fresh(sources.runner_selected["state_observation"]["observed_at"], c.clock())
    return resources, sources


def committed_json(commit, path):
    raw = subprocess.check_output(["git", "show", commit + ":" + path], cwd=LEDGER.parents[2])
    return json.loads(raw)


def verified_sources(head):
    proof, _ = _private_json(LEDGER / "creation-boundary-source/verification.json")
    inputs, _ = _private_json(LEDGER / "creation-boundary-source/input-hashes.json")
    assert proof["success"] and proof["source_commit"] == VERIFIED and len(inputs) == 418
    assert all(digest(ROOT / name) == value for name, value in inputs.items())
    for name, value in inputs.items():
        raw = subprocess.check_output(["git", "show", head + ":" + name], cwd=LEDGER.parents[2])
        assert hashlib.sha256(raw).hexdigest() == value
    publication, _ = _private_json(LEDGER / "holder-publication-proposal/proposal.json")
    image_path = Path(publication["image_report"])
    assert digest(image_path) == publication["image_report_sha256"]
    image = json.loads(image_path.read_text())
    image_inputs = image["input_checksums"]
    assert len(image_inputs) == 49
    changed = {
        name: {"image": value, "current": digest(ROOT / name)}
        for name, value in image_inputs.items()
        if digest(ROOT / name) != value
    }
    path = "evidence/aws-rebuild/writer-startup/recovery-image-compatibility.json"
    compatibility = committed_json(VERIFIED, path)
    assert compatibility["success"] and compatibility["changed_inputs"] == changed
    assert set(changed) == {"src/platform_core/writer_startup.py"}
    assert compatibility["image_source"] == image["source_commit"]
    assert compatibility["legacy_start_body_ast_identical_when_new_branch_not_selected"]
    assert compatibility["all_other_module_ast_identical_except_module_docstring"]
    return checksum(inputs)


def empty_new_history(binding, parent_sha, chain=()):
    h = checksum(binding)
    operator = ROOT / ".local/cloud/writer-actions" / h
    assert operator.resolve() == operator and operator.is_dir() and not operator.is_symlink()
    assert operator.stat().st_uid == os.getuid() and operator.stat().st_mode & 0o777 == 0o700
    assert not any(operator.iterdir()), "operator_history_already_progressed"
    original = ROOT / ".local/cloud/writer-delivery" / h
    assert {p.name for p in original.iterdir()} == {"delivery.lock", "delivery.json"}
    assert _private_json(original / "delivery.json")[1] == parent_sha
    assert len(chain) <= 1, "unexpected_recovery_chain"
    recovery = ROOT / ".local/cloud/writer-delivery-recovery" / h
    if chain:
        assert recovery.resolve() == recovery and not recovery.is_symlink()
        assert {p.name for p in recovery.iterdir()} == {"delivery.lock", "delivery.json"}
        assert _private_json(recovery / "delivery.json")[1] == chain[0], "recovery_parent_changed"
    else:
        assert not recovery.exists() and not recovery.is_symlink(), "successor_delivery_already_exists"
    continuation = ROOT / ".local/cloud/writer-delivery-continuations" / h
    assert not continuation.exists() and not continuation.is_symlink(), "successor_delivery_already_exists"


def previous_window(binding):
    """Pin the consumed attempt; the delivery API independently checks its failed job."""
    previous = LEDGER / "writer-successor-window"
    reviewed = _private_json(previous / "window-review.json")[0]
    execution, execution_sha = _private_json(previous / "window-execution.json")
    cache, cache_sha = _private_json(LEDGER / "writer-successor-cache/execution.json")
    assert reviewed["scope"]["binding"] == binding
    assert execution["state"] == "stopped_requires_review"
    assert execution["scope_sha256"] == reviewed["scope_sha256"]
    assert (
        not (previous / "runner-authenticated.json").exists()
        and not (previous / "window-result.json").exists()
    )
    assert cache["stages"]["apply"]["result"] == cache["stages"]["restore"]["result"] == "verified"
    path = ROOT / ".local/cloud/writer-delivery-recovery" / checksum(binding) / "delivery.json"
    assert reviewed["scope"]["delivery_directory"] == str(path.parent)
    record, digest = _private_json(path)
    assert "publication" not in record["steps"]
    return (digest,), execution_sha, cache_sha


def read_connection(name):
    return _private_json(CONNECTION / name)[0]


@contextmanager
def original():
    publications = publication_reader()
    tls = read_connection("tls-review.json")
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
    installed = read_connection("attachment-inputs.json")
    pin, _ = _private_json(LEDGER / "holder-installation-scope/proposal.json")
    saved, _ = _private_json(REPLACEMENT / "successor-selection.json")
    executed, _ = _private_json(LEDGER / "holder-installation-execution/approved-window/state.json")
    selection = RetainedWriterSelection(ROOT, preparation="initial")
    identity = RetainedAwsIdentity(selection)
    assert os.environ.get("AWS_PROFILE") == identity.context["profile"]
    assert not any(
        os.environ.get(key) for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN")
    )
    settings = replace(Settings.load(ROOT), database=selection.expected["database"])
    tools = {name: Path(shutil.which(name)).resolve() for name in ("aws", "kubectl", "gh")}
    metadata = read_connection("private-preparation.json")
    assert {k: digest(v) for k, v in tools.items()} == metadata["tool_sha256"]
    assert (
        digest(ROOT / ".local/cloud/kubeconfig")
        == pin["kubeconfig_sha256"]
        == installed["original_kubeconfig_sha256"]
    )
    assert digest(Path(installed["attach_kubeconfig"])) == installed["kubeconfig_sha256"]
    with ExitStack() as stack:
        pool = stack.enter_context(ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=2))
        catalog = selection.catalog(pool, settings)
        assert catalog.inspect()["current_action_observed"] and catalog.binding == pin["binding"]
        active = RunnerHolderPod(catalog, pin["image"])
        reads = OriginalAwsReads(identity, services=("sts", "eks", "s3"))
        stack.callback(reads.close)
        installation = RetainedHolderInstallation(selection)
        with OriginalKubernetesClient(
            reads,
            tools["aws"],
            pin["aws_executable_sha256"],
            pin["kubeconfig_sha256"],
            catalog=catalog,
            installation=installation,
        ) as check:

            def get(path):
                response = check.get(path, follow_redirects=False)
                assert response.status_code == 200
                return response.json()

            paths = installation.paths()
            ns, sa = (get(paths["namespace"]), get(paths["service_account"]))
            policy, binding = (get(paths["policy"]), get(paths["binding"]))
            assert (
                policy["metadata"]["uid"] == executed["policy_uid"]
                and policy["metadata"]["generation"] == executed["policy_generation"]
            )
            assert checksum(policy["spec"]) == pin["policy_spec_sha256"]
            assert (
                policy["status"]["observedGeneration"] == executed["policy_generation"]
                and policy["status"].get("typeChecking") is not None
                and (not policy["status"]["typeChecking"].get("expressionWarnings"))
            )
            assert (
                object_pin(binding, *installation.definitions()["binding"])
                == pin["reviewed_current_pins"]["binding"]
            )
            pod = get(f"/api/v1/namespaces/{active.namespace}/pods/{active.name}")
            issuer = saved["selected"]["context"]["issuer"]
            selected = active.select(ns, sa, pod, issuer, reviewed_pod_pin=saved["selected"]["pod"])
            assert selected == saved["selected"]
        replaced, _ = _private_json(REPLACEMENT / "result.json")
        replacement_scope, _ = _private_json(REPLACEMENT / "proposal.json")
        replacement_scope = replacement_scope["scope"]
        checked, _ = _private_json(LEDGER / "holder-replacement-independent-readback/result.json")
        assert replaced["success"] and checked["success"] and checked["approval_consumed"]
        assert checked["replacement_secret_absent_and_journal_slot_unprepared"]
        assert checked["scope_sha256"] == checksum(replacement_scope)
        historical, _ = _private_json(LEDGER / "holder-installation-execution/approved-window/selection.json")
        old_pending, _ = _private_json(
            LEDGER / "holder-installation-execution/approved-window/response-024.json"
        )
        old_failed, _ = _private_json(REPLACEMENT / "original-pod.json")
        old_secret, _ = _private_json(REPLACEMENT / "original-secret.json")
        original_plan = RunnerHolderPod(catalog, pin["image"])
        assert (
            original_plan.select(
                ns,
                sa,
                old_pending,
                historical["selected"]["context"]["issuer"],
                reviewed_pod_pin=historical["selected"]["pod"],
            )
            == historical["selected"]
        )
        parent = stack.enter_context(HolderCreationJournal(selection, original_plan))
        assert parent.pinned.digest == replaced["original_creation_journal_sha256"]
        review = HolderReplacementReview(parent, old_failed, old_secret)
        assert review.review == replacement_scope["predecessor_review"]
        creation = stack.enter_context(HolderCreationJournal(selection, active, replacement=review))
        assert str(creation.directory) == replacement_scope["canonical_child_directory"]
        assert creation.pinned.digest == replaced["child_creation_journal_sha256"]
        assert creation._read()["slots"]["secret"] is None
        assert creation._read()["slots"]["pod"]["acknowledged"]["uid"] == selected["pod"]["uid"]
        budget = HolderStartupBudget(catalog.binding, active.selected, catalog.guard)
        release = HolderReleaseGate(budget, seconds=240)
        client = stack.enter_context(
            OriginalKubernetesClient(
                reads,
                tools["aws"],
                pin["aws_executable_sha256"],
                pin["kubeconfig_sha256"],
                catalog=catalog,
                creation=creation,
                startup=budget,
                release=release,
            )
        )
        client._pending_holder()
        client._absent_creation("secret")
        resources = OriginalWriterResources(identity, catalog, tools["aws"], pin["aws_executable_sha256"])
        targets = resources.select()
        github = PrivateGithubDelivery(tools["gh"], digest(tools["gh"]))
        repo = github.read("")
        assert (
            repo["id"] == REPOSITORY_ID
            and repo["owner"]["id"] == OWNER_ID
            and (repo["full_name"] == REPOSITORY)
        )
        head = github.read("git/ref/heads/main")["object"]["sha"]
        source_hash = verified_sources(head)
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
        digests = sorted(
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
        assert digests and all((re.fullmatch("sha256:[a-f0-9]{64}", v) for v in digests))
        fixture = resources._execute(
            [
                "ecr",
                "batch-get-image",
                "--registry-id",
                resources.account,
                "--repository-name",
                resources.repository,
                "--image-ids",
                "imageDigest=" + digests[0],
            ]
        )
        assert not fixture.get("failures") and len(fixture["images"]) == 1
        image = fixture["images"][0]
        assert (
            image["registryId"] == resources.account
            and image["repositoryName"] == resources.repository
            and (image["imageId"]["imageDigest"] == digests[0])
        )
        assert (
            image["imageManifestMediaType"] in MEDIA
            and hashlib.sha256(image["imageManifest"].encode()).hexdigest() == digests[0].split(":")[1]
        )
        manifest = json.loads(image["imageManifest"])
        assert manifest["schemaVersion"] == 2 and 0 < len(manifest["layers"]) <= 128
        assert all(
            (
                re.fullmatch("sha256:[a-f0-9]{64}", d["digest"]) and d["size"] > 0
                for d in [manifest["config"], *manifest["layers"]]
            )
        )
        cache_review, _ = _private_json(CACHE / "review.json")
        scope = {
            "binding": catalog.binding,
            "selected": active.selected,
            "image": active.image,
            "resource_targets": stable(targets),
            "verified_runtime_source": VERIFIED,
            "source_inputs_sha256": source_hash,
            "workflow_id": workflow["id"],
            "fixture_manifest_digest": digests[0],
            "fixture_manifest_media_type": image["imageManifestMediaType"],
            "tls": tls["endpoint"],
            "ca_sha256": tls["ca_sha256"],
            "policies": policies(resources.repository_arn) | {"runner": runner_policy()},
            "cache_scope_sha256": cache_review["scope_sha256"],
            "cache_controller_sha256": digest(CACHE / "cache-window.py"),
            "tool_sha256": {k: digest(v) for k, v in tools.items()},
            "attachment_configuration_sha256": installed["kubeconfig_sha256"],
            "original_configuration_sha256": installed["original_kubeconfig_sha256"],
            "bounds": {
                "credential_agent_updates": 2,
                "workflow_dispatches": 1,
                "github_fetch_secrets": 1,
                "holder_secrets": 1,
                "bootstrap_objects": 1,
                "transport_objects": 4,
                "role_policy_installs": 2,
                "repository_policy_installs": 1,
                "credential_samples": 4,
                "publisher_denial_results": 16,
                "runner_state_denial_results": 2,
                "startup_seconds": 60,
                "session_seconds": 900,
                "resource_deletions": 0,
                "proof_admissions": 0,
            },
        }
        _, parent_sha = _private_json(
            ROOT / ".local/cloud/writer-delivery" / checksum(catalog.binding) / "delivery.json"
        )
        chain, previous_execution_sha, previous_cache_sha = previous_window(catalog.binding)
        empty_new_history(catalog.binding, parent_sha, chain)
        recovery = RecoveredPublisherDelivery(
            selection,
            catalog,
            github,
            reads.clients["s3"],
            identity.foundation["state_bucket_name"],
            identity.context["account_id"],
            head,
            tls["endpoint"],
            (CONNECTION / "tls/ca.pem").read_text(),
            original_creation=creation,
            parent_sha256=parent_sha,
            recovery_chain=chain,
            create=True,
        )
        inspected = recovery.inspect_parents()
        assert len(inspected["parents"]) == 2
        assert [p["sha256"] for p in inspected["parents"]] == [parent_sha, *chain]
        scope.update(
            delivery_parent_sha256=parent_sha,
            delivery_recovery_chain=list(chain),
            previous_window_execution_sha256=previous_execution_sha,
            previous_cache_execution_sha256=previous_cache_sha,
            delivery_directory=str(inspected["directory"]),
            predecessor_creation_sha256=parent.pinned.digest,
            successor_creation_sha256=creation.pinned.digest,
            successor_review_sha256=review.scope,
            replacement_scope_sha256=checksum(replacement_scope),
        )
        scope["bounds"]["release_wait_seconds"] = release.seconds
        failed, failed_sha = _private_json(LEDGER / "writer-live-window/window-execution.json")
        restored, restored_sha = _private_json(LEDGER / "writer-live-cache/execution.json")
        assert failed["state"] == "stopped_requires_review"
        assert restored["stages"]["apply"]["result"] == restored["stages"]["restore"]["result"] == "verified"
        scope["failed_live_execution_sha256"] = failed_sha
        scope["consumed_cache_execution_sha256"] = restored_sha
        yield dict(
            stack=stack,
            selection=selection,
            identity=identity,
            catalog=catalog,
            creation=creation,
            active=active,
            budget=budget,
            release=release,
            client=client,
            reads=reads,
            resources=resources,
            targets=targets,
            github=github,
            source=head,
            tools=tools,
            installed=installed,
            tls=tls,
            scope=scope,
            publications=publications,
        )


def cache(stage, expected_controller_sha):
    assert stage in {"apply", "restore"}
    assert (
        digest(CACHE / "cache-window.py")
        == expected_controller_sha
        == _private_json(CACHE / "review.json")[0]["controller_sha256"]
    )
    with (
        (FOLDER / ("cache-" + stage + ".stdout")).open("xb") as out,
        (FOLDER / ("cache-" + stage + ".stderr")).open("xb") as err,
    ):
        result = subprocess.run(
            [sys.executable, str(CACHE / "cache-window.py"), stage],
            stdout=out,
            stderr=err,
            timeout=660,
            close_fds=True,
        )
    assert result.returncode == 0, "cache_window_requires_reconciliation"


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


def wait_for_runner(live, runner):
    release = live["release"]
    while True:
        release.remaining()
        response = live["client"].get(
            f"/api/v1/namespaces/{live['active'].namespace}/pods/{live['active'].name}"
        )
        assert response.status_code == 200
        pod = response.json()
        assert pod.get("status", {}).get("phase") in {"Pending", "Running"}, (
            "holder_exited_before_authentication"
        )
        if pod["status"]["phase"] == "Running":
            release.observe_running(pod)
            runner.collect()
            return
        time.sleep(min(0.5, release.remaining()))


def run(scope, approval):
    assert approval == {
        "scope_sha256": checksum(scope),
        "controller_sha256": digest(HERE),
        "explicit_owner_approval": True,
    }
    assert not (FOLDER / "window-execution.json").exists()
    assert not (CACHE / "execution.json").exists(), "existing_cache_window_must_not_be_replayed"
    assert not (CACHE / "approval.json").exists()
    claim = {"scope_sha256": checksum(scope), "started_at": stamp(), "state": "claimed"}
    descriptor = os.open(
        FOLDER / "window-execution.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 384
    )
    with os.fdopen(descriptor, "w") as handle:
        handle.write(json.dumps(claim, sort_keys=True, indent=2) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    directory = os.open(FOLDER, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    durable_save(
        CACHE / "approval.json",
        {
            "scope_sha256": scope["cache_scope_sha256"],
            "controller_sha256": scope["cache_controller_sha256"],
            "approved_operations": ["apply", "restore"],
            "explicit_owner_approval": True,
        },
    )
    try:
        cache("apply", scope["cache_controller_sha256"])
        with original() as live:
            assert live["scope"] == scope, "reviewed_live_scope_changed"
            c, selection, stack = (live["catalog"], live["selection"], live["stack"])
            binding_hash = checksum(c.binding)
            chain = tuple(scope["delivery_recovery_chain"])
            assert len(chain) == 1
            empty_new_history(c.binding, scope["delivery_parent_sha256"], chain)
            directory = Path(scope["delivery_directory"])
            assert directory == ROOT / ".local/cloud/writer-delivery-continuations" / binding_hash / chain[-1]
            assert directory.resolve() == directory and not directory.exists()
            directory.mkdir(parents=True, mode=0o700, exist_ok=False)
            ca = (CONNECTION / "tls/ca.pem").read_text()
            delivery = stack.enter_context(
                RecoveredPublisherDelivery(
                    selection,
                    c,
                    live["github"],
                    live["reads"].clients["s3"],
                    live["identity"].foundation["state_bucket_name"],
                    live["identity"].context["account_id"],
                    live["source"],
                    live["tls"]["endpoint"],
                    ca,
                    original_creation=live["creation"],
                    parent_sha256=scope["delivery_parent_sha256"],
                    recovery_chain=chain,
                    create=True,
                )
            )
            delivery.prepare_grant()
            delivery.install_secret()
            dispatched = delivery.dispatch()
            reader = live["publications"].reader
            publisher = wait_for_job(
                c, reader, dispatched["workflow_run_id"], scope["workflow_id"], live["source"]
            )
            runner = PodStdioHoldingReader(
                c.binding, live["active"].selected, live["client"], c.guard, clock=c.clock
            )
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
            assert result.returncode == 0 and re.fullmatch(
                "[a-f0-9]{40}\\t" + re.escape(ref) + "\\n", result.stdout
            )
            deployed = {"branch": ownership["branch"], "head": result.stdout[:40], "application": app}
            deployment = DeploymentWriterReader(c.binding, deployed, live["client"], c.guard)
            deployment.collect()
            # Git/deployment work belongs before the thirty-second resource observation.
            resources, sources = collect_sources(live, publisher, runner, deployed, deployment)
            secret = live["creation"].prepare_secret(sources, live["tls"]["endpoint"], ca)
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
            live["client"].create_holder("secret", secret)
            del secret
            wait_for_runner(live, runner)
            # Kubernetes may take 240 seconds. Collect actual new observations rather
            # than feeding the pre-Secret selection into a newly created RunnerFence.
            resources, sources = collect_sources(
                live, publisher, runner, deployed, deployment, previous=sources
            )
            operator = stack.enter_context(
                OriginalWriterOperator(selection, c, sources, create=True, startup=live["budget"])
            )
            resources.bind(operator)
            attachment = stack.enter_context(
                KubectlHolderAttachment(
                    runner,
                    kubectl=live["tools"]["kubectl"],
                    kubectl_sha256=live["installed"]["kubectl_binary_sha256"],
                    aws=live["tools"]["aws"],
                    aws_sha256=live["installed"]["aws_binary_sha256"],
                    kubeconfig=Path(live["installed"]["attach_kubeconfig"]),
                    kubeconfig_sha256=live["installed"]["kubeconfig_sha256"],
                    startup=live["budget"],
                )
            )
            runner_connection = OperatorHolderConnection(
                operator.remote,
                operator.observations,
                "runner",
                attachment.connection,
                server_context(),
                startup=live["budget"],
            )
            stack.callback(runner_connection.close)
            runner_connection.open()
            durable_save(
                FOLDER / "runner-authenticated.json",
                {
                    "observed_at": stamp(),
                    "startup_state": live["budget"].state,
                    "selected": live["active"].selected,
                },
            )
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
            probes.prepare_manifest("baseline", scope["fixture_manifest_digest"])
            probes.publish_baseline_manifest("baseline")
            for barrier in ("identity", "repository"):
                for sample in ("old", "later"):
                    prefix = barrier + "-" + sample
                    probes.prepare_layer(prefix + "-part")
                    probes.prepare_layer(prefix + "-complete", stage_part=True)
                    probes.prepare_manifest(prefix + "-manifest", scope["fixture_manifest_digest"])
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
        claim.update(state="writer_checks_verified", writer_checks_completed_at=stamp())
        durable_save(FOLDER / "window-execution.json", claim)
    except BaseException:
        claim.update(state="stopped_requires_review", stopped_at=stamp())
        durable_save(FOLDER / "window-execution.json", claim)
        raise
    finally:
        try:
            path = CACHE / "execution.json"
            if path.exists():
                record, _ = _private_json(path)
                if (
                    record["stages"].get("apply", {}).get("result") == "verified"
                    and "restore" not in record["stages"]
                ):
                    cache("restore", scope["cache_controller_sha256"])
        except BaseException:
            claim.update(state="cache_restoration_requires_review", stopped_at=stamp())
            durable_save(FOLDER / "window-execution.json", claim)
            raise
    claim.update(state="verified", completed_at=stamp())
    durable_save(FOLDER / "window-execution.json", claim)


def main():
    assert sys.flags.optimize == 0, "optimized_execution_not_supported"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("review", "run"))
    operation = parser.parse_args().operation
    with original() as live:
        scope = deepcopy(live["scope"])
        empty_new_history(
            scope["binding"], scope["delivery_parent_sha256"], tuple(scope["delivery_recovery_chain"])
        )
        assert not (FOLDER / "window-execution.json").exists()
        if operation == "review":
            assert not (FOLDER / "window-review.json").exists()
            durable_save(
                FOLDER / "window-review.json",
                {
                    "prepared_at": stamp(),
                    "scope": scope,
                    "scope_sha256": checksum(scope),
                    "controller_sha256": digest(HERE),
                    "published_source_observed": live["source"],
                    "actual_read_only_preflight": True,
                    "startup_authorized": False,
                },
            )
            print(json.dumps({"review": "prepared", "scope_sha256": checksum(scope), "external_writes": 0}))
            return
    reviewed = read("window-review.json")
    assert reviewed["scope"] == scope and reviewed["scope_sha256"] == checksum(scope)
    assert reviewed["controller_sha256"] == digest(HERE)
    run(scope, read("window-approval.json"))


if __name__ == "__main__":
    main()
