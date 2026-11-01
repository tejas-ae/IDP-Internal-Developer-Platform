"""Prepare or execute one retained-holder verification window; never delete resources."""

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import ssl
import stat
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
from platform_core.deletion_inventory import checksum, object_pin
from platform_core.ecr_write_probes import MEDIA
from platform_core.holder_creation import HolderCreationJournal
from platform_core.holder_image_revision import HolderImageRevision
from platform_core.holder_image_update import HolderImageUpdateJournal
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
from platform_core.writer_kubernetes import OriginalKubernetesClient
from platform_core.writer_mailbox import MailboxPlan, S3MailboxSocket
from platform_core.writer_mailbox_signing import prepare_mailboxes
from platform_core.writer_operator import RetainedWriterSelection, WriterOperatorCatalog, _private_json
from platform_core.writer_pod import RunnerHolderPod
from platform_core.writer_readers import DeploymentWriterReader
from platform_core.writer_runtime import OperatorHolderConnection
from platform_core.writer_sources import OriginalWriterResources
from platform_core.writer_startup import HolderStartupBudget

FOLDER = ROOT / ".local/ci/writer-verification"
HISTORY = ROOT / ".local/ci/live-writer"
CACHE = ROOT / ".local/ci/runner-cache-verification"
HERE = Path(__file__).resolve()
VERIFIED = "4d8259a9b56cc2460268685a9e2db16bd20eeba7"


def stamp():
    return datetime.now(UTC).isoformat()


def read(name):
    directory = HISTORY if name in {"pod-update-execution-review.json", "pod-update-result.json"} else FOLDER
    return _private_json(directory / name)[0]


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


SOURCE_PATHS = [
    "src",
    "scripts",
    "tests",
    "migrations",
    "templates",
    "infra",
    "deploy",
    ".github",
    "Makefile",
    "pyproject.toml",
    "uv.lock",
    ".python-version",
    ".env.example",
    ".gitignore",
]
PARENT_SHA = "b4404a088391443ec3cc6c7b3610441c870d0bcfcae4411cdc8faa0557d39a78"
RECOVERY_CHAIN = (
    "a99192d81ecd205bc2102ef391258ba8b8439196d296c73cf20600f799d433f3",
    "1e77ced10484703ccaf7931785c6109a971cf402f8898457be7c7eefd45f1802",
)


def git(*args):
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, timeout=20)
    assert result.returncode == 0, "recovery_source_check_failed"
    return result.stdout


def verified_sources():
    report = json.loads((ROOT / ".local/ci/publisher-continuation/source/input-hashes.json").read_bytes())
    assert len(report) == 406
    assert all(digest(ROOT / k) == v for k, v in report.items())
    git("merge-base", "--is-ancestor", VERIFIED, "HEAD")
    git("diff", "--exit-code", VERIFIED, "HEAD", "--", *SOURCE_PATHS)
    git("diff", "--exit-code", "HEAD", "--", *SOURCE_PATHS)
    for name, expected in report.items():
        assert hashlib.sha256(git("show", VERIFIED + ":" + name)).hexdigest() == expected
    return checksum(report)


def retained_image():
    expected = read("image-compatibility.json")
    assert digest(HISTORY / "holder-image-check.json") == expected["image_check_report_sha256"]
    report = json.loads((HISTORY / "holder-image-check.json").read_bytes())
    assert report["source_commit"] == expected["image_source"]
    assert len(report["input_checksums"]) == expected["image_input_count"] == 49
    changed = {
        n: {"old": h, "current": digest(ROOT / n)}
        for n, h in report["input_checksums"].items()
        if digest(ROOT / n) != h
    }
    assert changed == expected["changed_inputs"] and set(changed) == {"src/platform_core/writer_context.py"}
    name = "src/platform_core/writer_context.py"

    def nodes(body):
        return {
            getattr(v, "name", str(i)): ast.dump(v, include_attributes=False)
            for i, v in enumerate(ast.parse(body).body)
        }

    old = nodes(git("show", report["source_commit"] + ":" + name))
    new = nodes((ROOT / name).read_bytes())
    assert sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k)) == ["github_holding_job"]
    assert expected["verified_operator_source"] == VERIFIED
    return expected


def checked_run(github, run_id):
    assert type(run_id) is int and run_id in {41169491480, 41225625475}
    return json.loads(
        github._run(
            [
                "api",
                "--method",
                "GET",
                f"repos/{REPOSITORY}/actions/runs/{run_id}",
                "--hostname",
                "github.com",
            ]
        )
    )


def recovery_parents(creation, github, s3, identity, source, tls):
    candidate = RecoveredPublisherDelivery(
        creation.selection,
        creation.plan.catalog,
        github,
        s3,
        identity.foundation["state_bucket_name"],
        identity.context["account_id"],
        source,
        tls["endpoint"],
        (FOLDER / "tls/ca.pem").read_text(),
        original_creation=creation,
        parent_sha256=PARENT_SHA,
        recovery_chain=RECOVERY_CHAIN,
        create=True,
    )
    observed = candidate.inspect_parents()
    assert [p["sha256"] for p in observed["parents"]] == [PARENT_SHA, *RECOVERY_CHAIN]
    assert [p["run_id"] for p in observed["parents"]] == [41169491480, 41224269435, 41254136306]
    assert observed["directory"] == continuation_directory(creation.binding)
    return observed["parents"]


def continuation_directory(binding):
    return ROOT / ".local/cloud/writer-delivery-continuations" / checksum(binding) / RECOVERY_CHAIN[-1]


def parent_paths(binding):
    binding_hash = checksum(binding)
    paths = [ROOT / ".local/cloud/writer-delivery" / binding_hash / "delivery.json"]
    for index in range(len(RECOVERY_CHAIN)):
        directory = (
            ROOT / ".local/cloud/writer-delivery-recovery" / binding_hash
            if index == 0
            else ROOT
            / ".local/cloud/writer-delivery-continuations"
            / binding_hash
            / RECOVERY_CHAIN[index - 1]
        )
        paths.append(directory / "delivery.json")
    return paths


def empty_history(binding):
    path = ROOT / ".local/cloud/writer-actions" / checksum(binding)
    info = path.lstat()
    assert path.resolve() == path and stat.S_ISDIR(info.st_mode)
    assert info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700 and not any(path.iterdir())
    child = continuation_directory(binding)
    for parent in (ROOT / ".local/cloud/writer-delivery-continuations", child.parent):
        if parent.exists() or parent.is_symlink():
            info = parent.lstat()
            assert parent.resolve() == parent and stat.S_ISDIR(info.st_mode)
            assert info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700
    assert not child.exists() and not child.is_symlink(), "recovery_history_already_exists"


def publication_reader():
    """Validate the publication API's decimal-string contract before a window."""
    return PublicationRunReader(GithubReader(REPOSITORY), str(REPOSITORY_ID))


@contextmanager
def original():
    """Reopen original metadata and freshly validate the updated Pending holder."""
    publications = publication_reader()
    tls = read("tls-review.json")
    assert datetime.fromisoformat(tls["expires_at"]) > datetime.now(UTC) + timedelta(minutes=30)
    assert digest(FOLDER / "tls/ca.pem") == tls["ca_sha256"]
    leaf = re.search(
        r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----",
        (FOLDER / "tls/server.pem").read_text(),
        re.S,
    )
    assert leaf is not None
    der = ssl.PEM_cert_to_DER_cert(leaf.group())
    assert hashlib.sha256(der).hexdigest() == tls["endpoint"]["certificate_sha256"]
    server_context()
    installed, _ = _private_json(ROOT / ".local/ci/holder-installation/proposal.json")
    saved = read("pod-update-execution-review.json")
    result = read("pod-update-result.json")
    review = saved["review"]
    assert checksum(review) == saved["revision_scope_sha256"] == result["revision_scope_sha256"]
    selection = RetainedWriterSelection(ROOT)
    identity = RetainedAwsIdentity(selection)
    settings = replace(Settings.load(ROOT), database=selection.expected["database"])
    assert settings.host == "127.0.0.1"
    tools = {name: Path(shutil.which(name)).resolve() for name in ("aws", "kubectl", "gh")}
    for name, key in (("aws", "aws_binary_sha256"), ("kubectl", "kubectl_binary_sha256")):
        assert digest(tools[name]) == installed[key]
    assert digest(ROOT / ".local/cloud/kubeconfig") == installed["kubeconfig_sha256"]
    with ExitStack() as stack:
        pool = stack.enter_context(ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=2))
        catalog = WriterOperatorCatalog(pool, selection.expected, check_selection=selection.current)
        assert catalog.inspect()["current_action_observed"] and catalog.binding == review["binding"]
        old = RunnerHolderPod(catalog, installed["image"])
        old.select(
            review["namespace"],
            review["service_account"],
            review["before"],
            review["issuer"],
            reviewed_pod_pin=saved["original_selected"]["pod"],
        )
        creation = stack.enter_context(HolderCreationJournal(selection, old))
        revision = HolderImageRevision(
            creation,
            review["image"],
            review["namespace"],
            review["service_account"],
            review["before"],
            review["issuer"],
            secret=None,
        )
        assert revision._scope() == review
        reads = OriginalAwsReads(identity, services=("sts", "eks", "s3"))
        stack.callback(reads.close)
        with HolderImageUpdateJournal(revision) as update:
            assert update.pinned.digest == result["update_record_sha256"]
            with OriginalKubernetesClient(
                reads,
                tools["aws"],
                installed["aws_binary_sha256"],
                installed["kubeconfig_sha256"],
                catalog=catalog,
                creation=creation,
                image_update=update,
            ) as client:
                observed = client._image_update_observations()
            active = creation.adopt_image_update(update, **observed)
        assert active.selected == result["selected"]
        budget = HolderStartupBudget(catalog.binding, active.selected, catalog.guard)
        client = stack.enter_context(
            OriginalKubernetesClient(
                reads,
                tools["aws"],
                installed["aws_binary_sha256"],
                installed["kubeconfig_sha256"],
                catalog=catalog,
                creation=creation,
                startup=budget,
            )
        )
        resources = OriginalWriterResources(identity, catalog, tools["aws"], installed["aws_binary_sha256"])
        targets = resources.select()
        github = PrivateGithubDelivery(tools["gh"], digest(tools["gh"]))
        repo = github.read("")
        assert (
            repo["id"] == REPOSITORY_ID
            and repo["owner"]["id"] == OWNER_ID
            and repo["full_name"] == REPOSITORY
        )
        head = github.read("git/ref/heads/main")["object"]["sha"]
        local = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=10
        )
        assert local.returncode == 0 and local.stdout.strip() == head, "local_and_published_source_disagree"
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
        image_rows = resources._execute(
            [
                "ecr",
                "describe-images",
                "--registry-id",
                resources.account,
                "--repository-name",
                resources.repository,
                "--max-results",
                "100",
                "--no-paginate",
            ]
        )
        configs = {
            None,
            "application/vnd.oci.image.config.v1+json",
            "application/vnd.docker.container.image.v1+json",
        }
        digests = sorted(
            {
                v["imageDigest"]
                for v in image_rows["imageDetails"]
                if v.get("imageManifestMediaType") in MEDIA and v.get("artifactMediaType") in configs
            }
        )
        assert digests and all(re.fullmatch(r"sha256:[a-f0-9]{64}", v) for v in digests)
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
        assert image["registryId"] == resources.account and image["repositoryName"] == resources.repository
        assert image["imageId"]["imageDigest"] == digests[0] and image["imageManifestMediaType"] in MEDIA
        assert hashlib.sha256(image["imageManifest"].encode()).hexdigest() == digests[0].split(":")[1]
        manifest = json.loads(image["imageManifest"])
        assert manifest["schemaVersion"] == 2 and isinstance(manifest["config"], dict)
        assert 0 < len(manifest["layers"]) <= 128
        for descriptor in [manifest["config"], *manifest["layers"]]:
            assert re.fullmatch(r"sha256:[a-f0-9]{64}", descriptor["digest"]) and descriptor["size"] > 0
        source_hash = verified_sources()
        compatibility = retained_image()
        parents = recovery_parents(creation, github, reads.clients["s3"], identity, head, tls)
        publication_inventory = publications.collect(catalog.binding, catalog.guard(catalog.binding))
        empty_history(catalog.binding)
        ci = checked_run(github, 41225625475)
        assert ci["head_sha"] == VERIFIED and ci["run_attempt"] == 1 and ci["event"] == "push"
        assert (
            ci["path"] == ".github/workflows/verify.yml"
            and ci["status"] == "completed"
            and ci["conclusion"] == "success"
        )
        cache, _ = _private_json(CACHE / "review.json")
        assert (
            digest(CACHE / "cache-window.py")
            == "53b31dedc7df15c93436b3a3657ba83d945acd3287d6459f37afcfd87f534517"
        )
        scope = {
            "recovery_parent": parents[0],
            "retained_parents": parents,
            "recovery_chain": list(RECOVERY_CHAIN),
            "publication_reader_repository_id": publications.repository_id,
            "publication_selected_builds_sha256": publication_inventory["selected_builds_sha256"],
            "publication_workflow_id": publication_inventory["workflow_before"]["id"],
            "retained_image_compatibility": compatibility,
            "verification_run_id": 41225625475,
            "cache_controller_sha256": digest(CACHE / "cache-window.py"),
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
            "cache_scope_sha256": cache["scope_sha256"],
            "tool_sha256": {k: digest(v) for k, v in tools.items()},
            "bounds": {
                "cache_updates": 2,
                "workflow_dispatches": 1,
                "github_fetch_secrets": 1,
                "holder_secrets": 1,
                "bootstrap_objects": 1,
                "transport_objects": 4,
                "role_policy_installs": 2,
                "repository_policy_installs": 1,
                "credential_samples": 4,
                "startup_seconds": 60,
                "session_seconds": 900,
                "resource_deletions": 0,
                "proof_admissions": 0,
            },
        }
        assert catalog.guard(catalog.binding)
        yield dict(
            stack=stack,
            selection=selection,
            identity=identity,
            catalog=catalog,
            creation=creation,
            active=active,
            budget=budget,
            client=client,
            reads=reads,
            resources=resources,
            targets=targets,
            github=github,
            publications=publications,
            source=head,
            tools=tools,
            installed=installed,
            tls=tls,
            scope=scope,
        )


def cache(stage):
    assert stage in {"apply", "restore"}
    assert (
        digest(CACHE / "cache-window.py")
        == "53b31dedc7df15c93436b3a3657ba83d945acd3287d6459f37afcfd87f534517"
    )
    # Retain each stage's output; never overwrite a prior operation attempt.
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
    context.load_cert_chain(FOLDER / "tls/server.pem", FOLDER / "tls/server.key")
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
        FOLDER / "window-execution.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600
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
        cache("apply")
        with original() as live:
            assert live["scope"] == scope, "reviewed_live_scope_changed"
            c, selection, stack = live["catalog"], live["selection"], live["stack"]
            binding_hash = checksum(c.binding)
            empty_history(c.binding)
            base = ROOT / ".local/cloud/writer-delivery-continuations"
            for parent in (base, base / binding_hash):
                parent.mkdir(mode=0o700, exist_ok=True)
                info = parent.lstat()
                assert parent.resolve() == parent and stat.S_ISDIR(info.st_mode)
                assert info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o700
            directory = continuation_directory(c.binding)
            directory.mkdir(mode=0o700, exist_ok=False)
            ca = (FOLDER / "tls/ca.pem").read_text()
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
                    parent_sha256=scope["recovery_parent"]["sha256"],
                    recovery_chain=tuple(scope["recovery_chain"]),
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
            # Select again after workflow setup so profile construction uses fresh original observations.
            resources = OriginalWriterResources(
                live["identity"], c, live["tools"]["aws"], live["installed"]["aws_binary_sha256"]
            )
            assert stable(resources.select()) == scope["resource_targets"]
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
                r"[a-f0-9]{40}\t" + re.escape(ref) + r"\n", result.stdout
            )
            deployed = {"branch": ownership["branch"], "head": result.stdout[:40], "application": app}
            deployment = DeploymentWriterReader(c.binding, deployed, live["client"], c.guard)
            deployment.collect()
            sources = resources.sources(
                publisher,
                runner,
                live["publications"],
                RunnerDrainReader(live["client"]),
                deployed,
                deployment.collect,
            )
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
            while True:
                live["budget"].remaining()
                response = live["client"].get(
                    f"/api/v1/namespaces/{live['active'].namespace}/pods/{live['active'].name}"
                )
                assert response.status_code == 200
                phase = response.json().get("status", {}).get("phase")
                assert phase in {"Pending", "Running"}, "holder_exited_before_authentication"
                if phase == "Running":
                    runner.collect()
                    break
                time.sleep(min(0.5, live["budget"].remaining()))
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
                    kubeconfig=ROOT / ".local/cloud/kubeconfig",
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
                    cache("restore")
        except BaseException:
            claim.update(state="cache_restoration_requires_review", stopped_at=stamp())
            durable_save(FOLDER / "window-execution.json", claim)
            raise
        finally:
            for index, (path, parent) in enumerate(
                zip(parent_paths(scope["binding"]), scope["retained_parents"], strict=True)
            ):
                assert digest(path) == parent["sha256"], (
                    "original_delivery_changed" if index == 0 else "recovery_delivery_changed"
                )
    claim.update(state="verified", completed_at=stamp())
    durable_save(FOLDER / "window-execution.json", claim)


def main():
    assert sys.flags.optimize == 0, "optimized_execution_not_supported"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("review", "run"))
    operation = parser.parse_args().operation
    with original() as live:
        scope = deepcopy(live["scope"])
        empty_history(scope["binding"])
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
