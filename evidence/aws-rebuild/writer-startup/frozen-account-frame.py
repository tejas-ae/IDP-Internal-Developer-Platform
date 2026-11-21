"""Reconstruct original owners before borrowing the frozen execution adapter.

Construction reviews existing custody; it starts no sender or execution hook.
The separately approved caller owns the single adapter invocation.
"""

import hashlib
import importlib.util
import json
import re
import shutil
from contextlib import ExitStack, contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
from psycopg_pool import ConnectionPool

from platform_core.build_admission import GithubReader
from platform_core.config import Settings
from platform_core.deletion_inventory import checksum, object_pin
from platform_core.holder_acknowledged_replacement import AcknowledgedSuccessorReplacement
from platform_core.holder_creation import HolderCreationJournal, HolderReplacementReview
from platform_core.publication_closure import PublicationRunReader
from platform_core.writer_acknowledged_native import (
    AGENT,
    VerifiedWorkingCode,
    WorkingAccountHooks,
    reviewed_helper,
)
from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor
from platform_core.writer_acknowledged_window import AcknowledgedExecutionAdapter
from platform_core.writer_binding_recovery import review_binding_recovery
from platform_core.writer_binding_successor import BindingPreparationSuccessor
from platform_core.writer_connections import OriginalAwsReads, RetainedAwsIdentity
from platform_core.writer_context import OWNER_ID, REPOSITORY, REPOSITORY_ID
from platform_core.writer_delivery import PrivateGithubDelivery
from platform_core.writer_installation import RetainedHolderInstallation
from platform_core.writer_kubernetes import OriginalKubernetesClient
from platform_core.writer_mount_custody import ReviewedMountCustody
from platform_core.writer_operator import RetainedWriterSelection
from platform_core.writer_pod import RunnerHolderPod
from platform_core.writer_resource_reads import ConnectedWriterResources, OriginalWriterReadPool
from platform_core.writer_successor_secret_review import SuccessorSecretAcknowledgment


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def published_commit(github, publication):
    require(type(publication) is str and re.fullmatch(r"[a-f0-9]{40}", publication), "publication_commit")
    # PrivateGithubDelivery.read accepts only its fixed bootstrap routes.
    # Commit metadata uses the same explicit GET path as historical run reads.
    return json.loads(
        github._run(
            [
                "api",
                "--method",
                "GET",
                f"repos/{REPOSITORY}/git/commits/{publication}",
                "--hostname",
                "github.com",
            ]
        )
    )


@contextmanager
def open_frame(bundle, publication):
    """Reopen original owners, compare the frozen scope, then borrow the adapter.

    This function creates no review, cache proposal, journal or approval. Only
    its caller may invoke the verified adapter after its own explicit entry gate.
    """
    r, b, runtime = bundle.project, bundle.ledger, bundle.runtime
    read = bundle.private
    code_root = bundle.code
    receipt = bundle.path("source_receipt")
    verified = VerifiedWorkingCode(code_root, receipt, hashlib.sha256(receipt.read_bytes()).hexdigest())
    verified.current()

    def module(name, relative):
        spec = importlib.util.spec_from_file_location(name, verified.file(relative))
        result = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(result)
        return result

    base = module("frozen_verified_base", "evidence/aws-rebuild/writer-startup/binding-helper-window.py")
    maintained = module(
        "frozen_verified_replacement", "evidence/aws-rebuild/writer-startup/replace-pending.py"
    )

    def rows():
        return base.catalog_rows(settings)

    bundle.current()
    window = bundle.frozen("consumed_review")
    scope = window["scope"]
    candidate = read(b / "binding-recovery-intake/files.json")
    selection = RetainedWriterSelection(runtime, preparation="initial")
    identity = RetainedAwsIdentity(selection)
    settings = replace(Settings.load(runtime), database=selection.expected["database"])
    before = rows()
    require(before == bundle.frozen("catalog_before"), "catalog_snapshot_changed")
    image = scope["helper"]["new_pod_manifest"]["spec"]["containers"][0]["image"]
    pin = read(b / "holder-installation-scope/proposal.json")
    aws = Path(shutil.which("aws")).resolve()
    with ExitStack() as stack:
        pool = stack.enter_context(
            ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=2, timeout=5)
        )
        catalog = selection.catalog(pool, settings)
        assert catalog.inspect()["current_action_observed"] and catalog.binding == scope["binding"]
        rp = stack.enter_context(OriginalWriterReadPool(identity, catalog))
        resources = ConnectedWriterResources(
            identity, catalog, aws, pin["aws_executable_sha256"], read_pool=rp
        )
        parent_hashes = {
            k: v["sha256"] for k, v in read(b / "fresh-source-partial-bootstrap/result.json")["files"].items()
        }
        child_hashes = {
            k: v["sha256"]
            for k, v in read(b / "combined-window-independent-readback/operator-files.json").items()
        }
        claim_hash = checksum(read(b / "combined-window-independent-readback/operator-claim.json"))
        partial_hashes = {
            k: v["sha256"]
            for k, v in read(b / "mount-custody-window-independent-readback/operator-files.json").items()
        }
        partial_claim = checksum(read(b / "mount-custody-window-independent-readback/operator-claim.json"))
        latest = read(b / "writer-unstarted-recovery-window/window-review.json")["scope"]
        history = read(b / "observed-recovery-intake/history-hashes.json")
        assert all(hashlib.sha256(Path(k).read_bytes()).hexdigest() == v for k, v in history.items())
        complete = Path(latest["operator_child_directory"])
        completed_hashes = {p.name: history[str(p)] for p in complete.iterdir()}
        completed_claim = history[latest["operator_claim_path"]]
        prepared_scope = read(b / "writer-prepared-recovery-window/window-review.json")["scope"]
        prepared_dir = Path(prepared_scope["operator_child_directory"])
        prepared_hashes = {p.name: history[str(p)] for p in prepared_dir.iterdir()}
        prepared_claim = history[prepared_scope["operator_claim_path"]]
        mount_folder = b / "writer-mount-custody"
        mount_pin = read(mount_folder / "review-pin.json")
        mount = ReviewedMountCustody(mount_folder / "review.json", mount_pin["review_sha256"])
        prep = stack.enter_context(
            BindingPreparationSuccessor(
                resources,
                parent_hashes,
                child_hashes,
                claim_hash,
                partial_hashes,
                partial_claim,
                latest["unstarted_hashes"],
                latest["unstarted_claim_sha256"],
                completed_hashes=completed_hashes,
                completed_claim_hash=completed_claim,
                prepared_hashes=prepared_hashes,
                prepared_claim_hash=prepared_claim,
                observed_hashes=candidate["observed_operator_hashes"],
                observed_claim_hash=candidate["observed_operator_claim_sha256"],
                mount_review=mount,
                create=False,
            )
        )
        assert (
            prep.directory == Path(scope["operator_child_directory"])
            and prep.scope == scope["preparation_scope_sha256"]
        )
        observed = prep.retained_preparation
        prepared = observed.retained_preparation
        reads = OriginalAwsReads(identity, services=("sts", "eks", "s3"))
        stack.callback(reads.close)
        native = stack.enter_context(
            OriginalKubernetesClient(
                reads,
                aws,
                pin["aws_executable_sha256"],
                pin["kubeconfig_sha256"],
                catalog=catalog,
                local_signing=True,
            )
        )
        names = scope["helper"]["original_selected"]
        namespace = names["namespace"]["name"]
        prefix = "/api/v1/namespaces/" + namespace
        routes = {
            "namespace": prefix,
            "account": prefix + "/serviceaccounts/" + names["service_account"]["name"],
            "pod": prefix + "/pods/" + names["pod"]["name"],
        }
        secret_names = [
            v["secret"]["secretName"]
            for v in scope["helper"]["new_pod_manifest"]["spec"]["volumes"]
            if "secret" in v
        ]
        assert len(secret_names) == 1
        routes["secret"] = prefix + "/secrets/" + secret_names[0]
        objects = {}
        with httpx.Client(
            base_url=native.selected_base_url,
            transport=httpx.HTTPTransport(verify=native.tls, retries=0, trust_env=False),
            trust_env=False,
            follow_redirects=False,
            timeout=8,
        ) as http:
            for name, route in routes.items():
                catalog.guard(scope["binding"])
                response = http.get(route, headers={"Authorization": "Bearer " + native._token()})
                assert response.status_code == 200
                objects[name] = response.json()

        assert object_pin(objects["namespace"], "Namespace", namespace, None) == names["namespace"]
        assert (
            object_pin(objects["account"], "ServiceAccount", names["service_account"]["name"], namespace)
            == names["service_account"]
        )

        def select(plan, selected, pending):
            assert (
                plan.select(
                    objects["namespace"],
                    objects["account"],
                    pending,
                    selected["context"]["issuer"],
                    reviewed_pod_pin=selected["pod"],
                )
                == selected
            )
            return plan

        def child(parent, folder, preparation=None):
            scope_row = (
                read(folder / "window-review.json")["scope"]["helper"]
                if (folder / "window-review.json").exists()
                else read(folder / "proposal.json")["scope"]
            )
            review = HolderReplacementReview(
                parent,
                read(folder / "original-pod.json"),
                read(folder / "original-secret.json"),
                writer_preparation=preparation,
                existing_only=True,
            )
            assert review.review == scope_row["predecessor_review"]
            selected = read(folder / "successor-selection.json")["selected"]
            plan = select(RunnerHolderPod(catalog, image), selected, read(folder / "successor-pod.json"))
            current = stack.enter_context(HolderCreationJournal(selection, plan, replacement=review))
            assert str(current.directory) == scope_row["canonical_child_directory"]
            return current

        first = read(b / "holder-installation-execution/approved-window/selection.json")["selected"]
        root_plan = select(
            RunnerHolderPod(catalog, image),
            first,
            read(b / "holder-installation-execution/approved-window/response-024.json"),
        )
        creation = stack.enter_context(HolderCreationJournal(selection, root_plan))
        creation = child(creation, b / "holder-replacement-window-2")
        ancestors = [prepared]
        for _ in range(4):
            ancestors.append(ancestors[-1].retained_preparation)
        for folder, ancestor in [
            ("writer-preparation-continuation-window", ancestors[4]),
            ("writer-unused-successor-window", ancestors[3]),
            ("writer-startup-recovery-window", ancestors[2]),
        ]:
            creation = child(creation, b / folder, ancestor)
        hashes = read(b / "failed-helper-review-intake/history-hashes.json")
        latest_window = read(b / "writer-unstarted-recovery-window/window-review.json")["scope"]
        record = Path(latest_window["secret_reservation_directory"]) / "reservation.json"
        body = read(b / "writer-unstarted-recovery-window/startup-profile-review.json")["secret_body_sha256"]
        ack = SuccessorSecretAcknowledgment(
            creation,
            parent_record_sha256=hashes[str(creation.directory / "creation.json")],
            reservation_sha256=hashes[str(record)],
            body_sha256=body,
        )
        folder = b / "writer-prepared-recovery-window"
        review = AcknowledgedSuccessorReplacement(
            ack,
            read(folder / "original-pod.json"),
            read(folder / "original-secret.json"),
            writer_preparation=prepared,
            existing_only=True,
        )
        helper = prepared_scope["helper"]
        assert review.review == helper["predecessor_review"]
        selected = read(folder / "successor-selection.json")["selected"]
        plan = select(RunnerHolderPod(catalog, image), selected, read(folder / "successor-pod.json"))
        creation = stack.enter_context(HolderCreationJournal(selection, plan, replacement=review))
        assert str(creation.directory) == helper["canonical_child_directory"]
        creation = child(creation, b / "writer-observed-recovery-window", observed)
        assert (
            creation.directory == Path(scope["helper"]["creation_directory"])
            and creation.pinned.digest == scope["helper"]["creation_record_sha256"]
        )
        manifest = b / "unsent-window-stopped-attempt-custody.json"
        manifest_digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
        with review_binding_recovery(
            runtime, b, manifest_digest, preparation=prep, creation=creation
        ) as context:
            context.inspect_helper(objects["pod"], objects["secret"])
            context.current()
            caller = reads._call("sts", "get_caller_identity")
            assert (
                caller["Account"] == identity.context["account_id"]
                and caller["Arn"] == identity.context["principal_arn"]
            )
            connection = b / "writer-connection-preparation-6"
            tls = read(connection / "tls-review.json")
            installed = read(connection / "attachment-inputs.json")
            private = read(connection / "private-preparation.json")
            tools = {k: Path(shutil.which(k)).resolve() for k in ("aws", "kubectl", "gh")}
            assert {k: hashlib.sha256(p.read_bytes()).hexdigest() for k, p in tools.items()} == private[
                "tool_sha256"
            ]
            assert (
                hashlib.sha256(Path(installed["attach_kubeconfig"]).read_bytes()).hexdigest()
                == installed["kubeconfig_sha256"]
            )
            assert (
                hashlib.sha256((runtime / ".local/cloud/kubeconfig").read_bytes()).hexdigest()
                == pin["kubeconfig_sha256"]
                == installed["original_kubeconfig_sha256"]
            )
            assert datetime.fromisoformat(tls["expires_at"]) > datetime.now(UTC) + timedelta(minutes=30)
            base.CONNECTION = connection
            base.server_context()
            paths = RetainedHolderInstallation(selection).paths()
            more = {k: v for k, v in paths.items() if k in {"policy", "binding"}}
            more.update(node="/api/v1/nodes/" + objects["pod"]["spec"]["nodeName"], credential_agent=AGENT)
            with httpx.Client(
                base_url=native.selected_base_url,
                transport=httpx.HTTPTransport(verify=native.tls, retries=0, trust_env=False),
                trust_env=False,
                follow_redirects=False,
                timeout=8,
            ) as http:
                for name, route in more.items():
                    catalog.guard(scope["binding"])
                    response = http.get(route, headers={"Authorization": "Bearer " + native._token()})
                    assert response.status_code == 200
                    objects[name] = response.json()
            addon = reads.clients["eks"].describe_addon(
                clusterName="idp-development", addonName="eks-pod-identity-agent"
            )["addon"]
            daemon = objects["credential_agent"]
            assert (
                addon["status"] == "ACTIVE"
                and not addon.get("health", {}).get("issues")
                and json.loads(addon.get("configurationValues") or "{}") == {}
            )
            assert daemon["metadata"]["generation"] == daemon["status"]["observedGeneration"] and all(
                daemon["status"][k] == 1
                for k in (
                    "desiredNumberScheduled",
                    "updatedNumberScheduled",
                    "numberReady",
                    "numberAvailable",
                )
            )

            frozen_cache = bundle.frozen("cache_review")
            cache_scope = frozen_cache["scope"]
            require(
                addon["addonArn"] == cache_scope["addon_arn"]
                and addon["addonVersion"] == cache_scope["addon_version"]
                and daemon["metadata"]["uid"] == cache_scope["daemonset_uid"]
                and daemon["metadata"]["generation"] == cache_scope["original_generation"]
                and daemon["spec"] == cache_scope["original_daemonset_spec"],
                "frozen_cache_changed",
            )
            cache_dir = bundle.path("cache_review").parent
            require(
                not (cache_dir / "approval.json").exists() and not (cache_dir / "execution.json").exists(),
                "cache_already_consumed",
            )
            require(
                bundle.private_raw(bundle.path("cache_code"))
                == verified.file("evidence/aws-rebuild/writer-startup/bounded-cache-window.py").read_bytes(),
                "cache_code_changed",
            )
            github = PrivateGithubDelivery(tools["gh"], private["tool_sha256"]["gh"])
            repo = github.read("")
            require(repo["id"] == REPOSITORY_ID and repo["owner"]["id"] == OWNER_ID, "original_repository")
            require(
                github.read("git/ref/heads/main")["object"]["sha"] == verified.source_commit,
                "published_main_changed",
            )
            remote = published_commit(github, publication)
            require(
                remote["sha"] == publication
                and remote["tree"]["sha"]
                == bundle.git(["rev-parse", publication + "^{tree}"]).decode().strip(),
                "entry_not_published",
            )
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
            require(
                workflow["id"] == context.review.scope["workflow_id"]
                and workflow["path"] == ".github/workflows/writer-probes.yml"
                and workflow["state"] == "active",
                "holding_workflow_changed",
            )
            seen = set()
            for path in context.review._raw:
                if path.name != "delivery.json":
                    continue
                row = context.review._json(path)
                step = row["steps"].get("dispatch")
                if step is None:
                    continue
                run = step["response"]["workflow_run_id"]
                require(run not in seen, "duplicate_historical_run")
                observed = json.loads(
                    github._run(
                        [
                            "api",
                            "--method",
                            "GET",
                            f"repos/{REPOSITORY}/actions/runs/{run}",
                            "--hostname",
                            "github.com",
                        ]
                    )
                )
                require(
                    observed["id"] == run
                    and type(observed["run_attempt"]) is int
                    and observed["run_attempt"] == 1
                    and observed["status"] == "completed"
                    and observed["conclusion"] == "failure"
                    and observed["head_sha"] == row["scope"]["source"]
                    and observed["head_branch"] == "main"
                    and observed["event"] == "workflow_dispatch"
                    and observed["path"] == ".github/workflows/writer-probes.yml"
                    and observed["workflow_id"] == workflow["id"]
                    and observed["repository"]["id"] == REPOSITORY_ID,
                    "historical_job_changed",
                )
                seen.add(run)
            retained = AcknowledgedSuccessorReplacement(
                context.acknowledgment,
                objects["pod"],
                objects["secret"],
                writer_preparation=context.preparation,
                existing_only=True,
            )
            cap = stack.enter_context(AcknowledgedPreparationSuccessor(context, retained))
            plan = context.review.plan()
            require(plan == bundle.plan, "original_recovery_plan_changed")
            frame = dict(
                stack=stack,
                selection=selection,
                catalog=catalog,
                identity=identity,
                reads=reads,
                github=github,
                native_reader=native,
                settings=settings,
                read_pool=rp,
                publications=PublicationRunReader(GithubReader(REPOSITORY), str(REPOSITORY_ID)),
                tools=tools,
                tls=tls,
                installed=installed,
                pin=pin,
                connection=connection,
                repository=r,
                catalog_before=before,
            )
            helper = reviewed_helper(
                verified,
                maintained,
                cap,
                frame,
                {
                    k: objects[k]
                    for k in ("namespace", "account", "policy", "binding", "pod", "secret", "node")
                },
            )
            helper.guard()
            helper.check_original("secret")
            observer = ConnectedWriterResources(
                identity, catalog, tools["aws"], pin["aws_executable_sha256"], read_pool=rp
            )
            targets = base.target_identity(observer.select())
            fixture = base.fixture(observer)
            native_scope = dict(
                helper=helper.scope,
                cache=dict(
                    scope_sha256=frozen_cache["scope_sha256"],
                    controller_sha256=frozen_cache["controller_sha256"],
                    generation=daemon["metadata"]["generation"],
                ),
                workflow_id=workflow["id"],
                fixture_manifest_digest=fixture["digest"],
                resource_targets=targets,
            )
            require(native_scope == bundle.review["scope"]["native"], "fresh_native_scope_changed")
            factory = WorkingAccountHooks(
                verified,
                base,
                maintained,
                cap,
                helper,
                frame,
                cache_directory=cache_dir,
                native_scope=native_scope,
                scope_document=bundle.spec["scope_document"],
            )
            adapter = AcknowledgedExecutionAdapter(
                cap, plan, factory.hooks, source_commit=verified.source_commit, native_scope=native_scope
            )
            factory.bind(adapter)
            factory.source_current()
            factory._cache_review()
            factory.published_controller(publication, adapter.controller_sha256, adapter.scope_sha256)
            require(
                adapter.scope == bundle.review["scope"]
                and adapter.scope_sha256 == bundle.spec["scope_sha256"]
                and adapter.review_directory == bundle.review_directory,
                "frozen_adapter_changed",
            )
            require(
                not adapter.execution.exists()
                and not helper.child.directory.exists()
                and not cap.directory.exists(),
                "prospective_path_changed",
            )
            require(rows() == before, "catalog_changed_during_intake")
            bundle.current()
            yield adapter
            context.current()
    require(rows() == before, "catalog_changed_after_execution")
    bundle.current()
