"""Working-account hooks; construction never dispatches a native operation.

Callers supply the original open recovery owners and independently collected
review inputs. Only the separately approved execution adapter invokes hooks.
This module installs no live CLI, changes no access policy and resets no history.
"""

import hashlib
import io
import json
import os
import re
import stat
import subprocess
import tarfile
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path, PurePosixPath

import httpx

from platform_core.deletion_inventory import checksum, require
from platform_core.holder_acknowledged_replacement import AcknowledgedSuccessorReplacement
from platform_core.holder_creation import HolderCreationJournal
from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor
from platform_core.writer_acknowledged_window import AcknowledgedExecutionAdapter, AcknowledgedWindowHooks
from platform_core.writer_installation import RetainedHolderInstallation
from platform_core.writer_kubernetes import OriginalKubernetesClient
from platform_core.writer_operator import _private_json
from platform_core.writer_pod import RunnerHolderPod
from platform_core.writer_release import HolderReleaseGate
from platform_core.writer_startup import HolderStartupBudget

BASE = "evidence/aws-rebuild/writer-startup/binding-helper-window.py"
REPLACEMENT = "evidence/aws-rebuild/writer-startup/replace-pending.py"
CACHE_CODE = "evidence/aws-rebuild/writer-startup/bounded-cache-window.py"
SELF = "src/platform_core/writer_acknowledged_native.py"
AGENT = "/apis/apps/v1/namespaces/kube-system/daemonsets/eks-pod-identity-agent"


class VerifiedWorkingCode:
    """Original complete receipt/archive plus current code; no native authority."""

    def __init__(self, code, receipt, receipt_sha256):
        self.code, self.receipt = Path(code), Path(receipt)
        self.digest = receipt_sha256
        self._pins = {}
        self._original = self.code, self.receipt, self.digest
        require(self.code.is_absolute() and self.code.resolve() == self.code, "working_hooks_code_path")
        raw = self._read(self.receipt, 2 * 1024 * 1024)
        require(hashlib.sha256(raw).hexdigest() == receipt_sha256, "working_hooks_receipt_digest")
        self.proof, _ = _private_json(self.receipt)
        self._proof_hash = checksum(self.proof)
        archive = self._read(self.receipt.parent / "source.tar.gz", 32 * 1024 * 1024)
        require(
            hashlib.sha256(archive).hexdigest() == self.proof["source_archive_sha256"],
            "working_hooks_archive_digest",
        )
        self.inputs = {}
        with tarfile.open(fileobj=io.BytesIO(archive)) as stream:
            for item in stream:
                name = PurePosixPath(item.name)
                require(not name.is_absolute() and ".." not in name.parts, "working_hooks_archive_path")
                if item.isdir():
                    continue
                require(
                    item.isfile() and item.size <= 2 * 1024 * 1024 and item.name not in self.inputs,
                    "working_hooks_archive_member",
                )
                self.inputs[item.name] = hashlib.sha256(stream.extractfile(item).read()).hexdigest()
        self._inputs_hash = checksum(self.inputs)
        self.source_commit = self.proof["source_commit"]
        self.current()

    def _read(self, path, limit):
        require(path.is_absolute() and path.resolve() == path, "working_hooks_original_file")
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(descriptor, "rb") as handle:
            before = os.fstat(handle.fileno())
            require(
                stat.S_ISREG(before.st_mode)
                and before.st_uid == os.getuid()
                and before.st_nlink == 1
                and stat.S_IMODE(before.st_mode) in {0o400, 0o600}
                and 0 < before.st_size <= limit,
                "working_hooks_private_file",
            )
            raw = handle.read(limit + 1)
            after = os.fstat(handle.fileno())
        attrs = ("st_dev", "st_ino", "st_mode", "st_uid", "st_nlink", "st_size", "st_mtime_ns", "st_ctime_ns")
        pin = tuple(getattr(before, key) for key in attrs)
        require(
            pin == tuple(getattr(after, key) for key in attrs)
            and len(raw) == before.st_size
            and self._pins.setdefault(path, pin) == pin,
            "working_hooks_file_changed",
        )
        return raw

    def file(self, relative):
        require(relative in self.inputs, "working_hooks_unverified_input")
        path = self.code / relative
        require(
            path.resolve() == path
            and path.is_file()
            and hashlib.sha256(path.read_bytes()).hexdigest() == self.inputs[relative],
            "working_hooks_source_changed",
        )
        return path

    def module(self, module, relative):
        require(Path(module.__file__).resolve() == self.file(relative), "working_hooks_foreign_module")

    def current(self):
        require(
            (self.code, self.receipt, self.digest) == self._original
            and checksum(self.proof) == self._proof_hash
            and checksum(self.inputs) == self._inputs_hash,
            "working_hooks_source_selection_changed",
        )
        raw = self._read(self.receipt, 2 * 1024 * 1024)
        archive = self._read(self.receipt.parent / "source.tar.gz", 32 * 1024 * 1024)
        self._read(self.receipt.parent / "input-hashes.json", 2 * 1024 * 1024)
        reported, _ = _private_json(self.receipt.parent / "input-hashes.json")
        require(
            hashlib.sha256(raw).hexdigest() == self.digest
            and hashlib.sha256(archive).hexdigest() == self.proof["source_archive_sha256"]
            and reported == self.inputs
            and len(reported) == self.proof["source_input_count"]
            and self.proof["success"] is True
            and self.proof["source_commit"] == self.source_commit,
            "working_hooks_complete_archive_required",
        )
        require(Path(__file__).resolve() == self.file(SELF), "working_hooks_code_origin")
        for relative in (BASE, REPLACEMENT, CACHE_CODE):
            self.file(relative)
        return deepcopy(self.proof)


def reviewed_helper(code, maintained, preparation, frame, originals):
    """Borrow the original owners; propose one child without opening its journal."""
    require(
        type(code) is VerifiedWorkingCode and type(preparation) is AcknowledgedPreparationSuccessor,
        "working_hooks_original_helper_inputs",
    )
    code.current()
    code.module(maintained, REPLACEMENT)
    preparation.unprogressed()

    class ReviewedHelper(maintained.NativeReplacement):
        def __init__(self):
            self.stack, self.selection, self.catalog = (
                frame["stack"],
                preparation.selection,
                preparation.catalog,
            )
            self.ledger = preparation.context.review.ledger
            self.identity, self.reads, self.tools, self.pin = (
                frame["identity"],
                frame["reads"],
                frame["tools"],
                frame["pin"],
            )
            self.client = frame["native_reader"]
            require(
                isinstance(self.client, OriginalKubernetesClient) and self.client.catalog is self.catalog,
                "working_hooks_original_reader",
            )
            self.parent, self.plan = preparation.context.creation, preparation.context.creation.active_plan()
            self.originals = deepcopy(originals)
            require(
                self.object_pin("namespace", self.originals["namespace"]) == self.plan.selected["namespace"]
                and self.object_pin("account", self.originals["account"])
                == self.plan.selected["service_account"],
                "working_hooks_original_surroundings",
            )
            installed, _ = _private_json(
                self.ledger / "holder-installation-execution/approved-window/state.json"
            )
            policy = self.originals["policy"]
            installation = RetainedHolderInstallation(self.selection)
            require(
                policy["metadata"]["uid"] == installed["policy_uid"]
                and policy["metadata"]["generation"]
                == policy["status"]["observedGeneration"]
                == installed["policy_generation"]
                and checksum(policy["spec"]) == self.pin["policy_spec_sha256"]
                and not policy["status"]["typeChecking"].get("expressionWarnings")
                and self.object_pin("binding", self.originals["binding"])
                == self.pin["reviewed_current_pins"]["binding"],
                "working_hooks_original_admission",
            )
            self.review = AcknowledgedSuccessorReplacement(
                preparation.context.acknowledgment,
                self.originals["pod"],
                self.originals["secret"],
                writer_preparation=preparation,
            )
            self.child = HolderCreationJournal(
                self.selection,
                RunnerHolderPod(self.catalog, self.plan.image),
                replacement=self.review,
                create=True,
            )
            self.paths = {
                key: "/api/v1/namespaces/" + self.plan.namespace + suffix
                for key, suffix in (
                    ("namespace", ""),
                    ("account", "/serviceaccounts/" + self.plan.selected["service_account"]["name"]),
                    ("pod", "/pods/" + self.plan.name),
                    ("secret", "/secrets/" + self.plan.secret_name),
                )
            }
            self.paths.update({k: v for k, v in installation.paths().items() if k in {"policy", "binding"}})
            self.node_path = "/api/v1/nodes/" + self.originals["pod"]["spec"]["nodeName"]
            self.paths.update(node=self.node_path, credential_agent=AGENT)
            self.ready_node(self.originals["node"])
            self.http = self.stack.enter_context(
                httpx.Client(
                    base_url=self.client.selected_base_url,
                    transport=httpx.HTTPTransport(verify=self.client.tls, retries=0, trust_env=False),
                    trust_env=False,
                    follow_redirects=False,
                    timeout=8,
                )
            )
            self.approved_commit, self.output = None, None
            self.scope = {
                "binding": deepcopy(preparation.binding),
                "predecessor_review": deepcopy(self.review.review),
                "predecessor_resource_versions": {
                    k: self.originals[k]["metadata"]["resourceVersion"] for k in ("pod", "secret")
                },
                "surrounding_pins": {
                    k: self.object_pin(k, self.originals[k])
                    for k in ("namespace", "account", "policy", "binding", "node")
                },
                "new_pod_manifest": self.child.plan.manifest(),
                "canonical_child_directory": str(self.child.directory),
                "access_reviews": [
                    {"attributes": b["spec"]["resourceAttributes"], "allowed": True}
                    for b in self.review_bodies()
                ],
            }
            for kind in ("secret", "pod"):
                self.delete_body(kind)
            self._review_choices = checksum([self.scope, self.originals, self.paths])

        def guard(self):
            require(
                checksum([self.scope, self.originals, self.paths]) == self._review_choices,
                "working_hooks_helper_review_changed",
            )
            code.current()
            super().guard()

    return ReviewedHelper()


@contextmanager
def review_preserved_account(
    code,
    stopped,
    context,
    retired_pod,
    *,
    plan_path,
    plan_sha256,
    old_scope,
    originals,
    successor_absence,
    creator,
    installed=None,
    stopped_writer=None,
):
    """Working-account entry for the late acknowledged stop, using read-only inputs."""
    from platform_core.writer_preserved_launch import review_preserved_working_account
    from platform_core.writer_retained_native import open_stopped_creation

    # This is the earlier, retired Pod used to reopen the stopped owner's
    # original journal. The failed current Pod and its Secret remain in place.
    with (
        open_stopped_creation(
            stopped, context, retired_pod, None, originals["namespace"], originals["account"]
        ) as parent,
        ExitStack() as stack,
    ):
        yield review_preserved_working_account(
            stack,
            code,
            stopped,
            parent,
            plan_path=plan_path,
            plan_sha256=plan_sha256,
            old_scope=old_scope,
            originals=originals,
            successor_absence=successor_absence,
            creator=creator,
            installed=installed,
            stopped=stopped_writer,
        )


def install_preserved_account(
    code, stopped, context, retired_pod, *, client, approval_path, approval_sha256, **review_inputs
):
    """Use the distinct-name review while the original owners remain locked."""
    from platform_core.writer_preserved_installation import install_preserved_helper

    with (
        review_preserved_account(code, stopped, context, retired_pod, **review_inputs) as reviewed,
        ExitStack() as stack,
    ):
        return install_preserved_helper(
            stack, code, reviewed, client, approval_path=approval_path, approval_sha256=approval_sha256
        )


@contextmanager
def open_preserved_writer_account(code, stopped, context, retired_pod, *, reader, installed, **review_inputs):
    """Open the exact installed successor for writer startup checks without starting it."""
    from platform_core.writer_preserved_verification import preserved_startup_client

    require(installed is not None, "preserved_verification_installation_pins_required")
    with (
        review_preserved_account(
            code, stopped, context, retired_pod, installed=installed, **review_inputs
        ) as (creation, preparation),
        ExitStack() as stack,
    ):
        yield preparation, preserved_startup_client(stack, reader, creation, preparation)


class WorkingAccountHooks:
    """Concrete stage wiring. No method is called merely by obtaining hooks."""

    def __init__(
        self,
        code,
        base,
        maintained,
        preparation,
        helper,
        frame,
        *,
        cache_directory,
        native_scope,
        scope_document,
    ):
        require(
            type(code) is VerifiedWorkingCode
            and type(preparation) is AcknowledgedPreparationSuccessor
            and isinstance(helper, maintained.NativeReplacement)
            and helper.child.plan.preserved_replacement is None
            and helper.parent is preparation.context.creation
            and helper.review.writer_preparation is preparation
            and helper.child.replacement is helper.review
            and helper.catalog is preparation.catalog
            and helper.selection is preparation.selection
            and helper.client is frame["native_reader"]
            and helper.reads is frame["reads"]
            and frame["identity"] is preparation.resources.identity,
            "working_hooks_original_components",
        )
        code.current()
        code.module(base, BASE)
        code.module(maintained, REPLACEMENT)
        require(
            scope_document.startswith("docs/") and ".." not in PurePosixPath(scope_document).parts,
            "working_hooks_published_scope_document",
        )
        self.code, self.base, self.maintained, self.preparation, self.helper, self.frame = (
            code,
            base,
            maintained,
            preparation,
            helper,
            frame,
        )
        self.cache = Path(cache_directory)
        require(
            self.cache.parent == preparation.context.review.ledger
            and re.fullmatch(r"writer-[a-z0-9-]{1,80}", self.cache.name),
            "working_hooks_canonical_cache",
        )
        self.native_scope, self.scope_document = deepcopy(native_scope), scope_document
        require(
            self.native_scope["helper"] == helper.scope
            and self.native_scope["workflow_id"] == preparation.context.review.scope["workflow_id"]
            and type(self.native_scope["resource_targets"]) is dict
            and re.fullmatch(r"sha256:[a-f0-9]{64}", self.native_scope["fixture_manifest_digest"]),
            "working_hooks_original_native_scope",
        )
        self._native_hash = checksum(self.native_scope)
        self._objects = code, base, maintained, preparation, helper, frame, self.cache, scope_document
        self._frame_refs = {
            name: frame[name]
            for name in (
                "stack",
                "selection",
                "catalog",
                "identity",
                "reads",
                "github",
                "native_reader",
                "settings",
                "read_pool",
                "publications",
            )
        }
        self._frame_choices = checksum(self._frame_selection())
        self._helper_choices = checksum([helper.scope, helper.originals, helper.paths])
        self.adapter = self._adapter = None
        self.published_commit = None
        self.hooks = AcknowledgedWindowHooks(
            self.source_current,
            self.published_controller,
            self.native_preflight,
            self.replace_helper,
            self.prepare_delivery,
            self.apply_cache,
            self.verify_writers,
            self.restore_cache_if_owned,
        )

    def bind(self, adapter):
        require(
            self.adapter is None
            and type(adapter) is AcknowledgedExecutionAdapter
            and adapter.preparation is self.preparation
            and adapter.hooks is self.hooks
            and adapter.scope["native"] == self.native_scope
            and adapter.scope["source_commit"] == self.code.source_commit,
            "working_hooks_original_adapter",
        )
        self.adapter = self._adapter = adapter
        self.base.LEDGER, self.base.RUNTIME, self.base.CODE = adapter.ledger, adapter.runtime, self.code.code
        self.base.FOLDER, self.base.CACHE = adapter.execution, self.cache
        self.base.CONNECTION = self.frame["connection"]
        self.frame.update(scope=adapter.scope, source=self.code.source_commit, preparation=self.preparation)
        self.helper.output = adapter.execution / "helper"

    def _current(self, scope=None, *, unprogressed=False):
        require(
            (
                self.code,
                self.base,
                self.maintained,
                self.preparation,
                self.helper,
                self.frame,
                self.cache,
                self.scope_document,
            )
            == self._objects
            and self.adapter is self._adapter
            and self.adapter is not None
            and checksum(self.native_scope) == self._native_hash
            and self.adapter.scope["native"] == self.native_scope
            and self.frame["scope"] == self.adapter.scope
            and (scope is None or scope == self.adapter.scope)
            and (
                self.base.LEDGER,
                self.base.RUNTIME,
                self.base.CODE,
                self.base.FOLDER,
                self.base.CACHE,
                self.base.CONNECTION,
            )
            == (
                self.adapter.ledger,
                self.adapter.runtime,
                self.code.code,
                self.adapter.execution,
                self.cache,
                self.frame["connection"],
            )
            and self.frame["selection"] is self.preparation.selection
            and self.frame["catalog"] is self.preparation.catalog,
            "working_hooks_scope_changed",
        )
        require(
            all(self.frame.get(k) is v for k, v in self._frame_refs.items())
            and checksum(self._frame_selection()) == self._frame_choices
            and self.helper.scope == self.native_scope["helper"]
            and checksum([self.helper.scope, self.helper.originals, self.helper.paths])
            == self._helper_choices
            and self.helper.output == self.adapter.execution / "helper"
            and self.frame["source"] == self.code.source_commit,
            "working_hooks_review_changed",
        )
        self.preparation.unprogressed() if unprogressed else self.preparation.current()
        self.code.current()
        self.code.module(self.base, BASE)
        self.code.module(self.maintained, REPLACEMENT)

    def _frame_selection(self):
        return {
            "tools": {k: str(v) for k, v in self.frame["tools"].items()},
            "tls": self.frame["tls"],
            "installed": self.frame["installed"],
            "pin": self.frame["pin"],
            "connection": str(self.frame["connection"]),
            "repository": str(self.frame["repository"]),
            "catalog_before": self.frame["catalog_before"],
        }

    def source_current(self):
        self._current()
        return self.code.current()

    def published_controller(self, commit, controller_sha256, scope_sha256):
        self._current(unprogressed=True)
        require(
            re.fullmatch(r"[a-f0-9]{40}", commit)
            and controller_sha256 == self.adapter.controller_sha256
            and scope_sha256 == self.adapter.scope_sha256,
            "working_hooks_original_publication",
        )

        def committed(relative):
            result = subprocess.run(
                ["git", "show", f"{commit}:{relative}"],
                cwd=self.frame["repository"],
                capture_output=True,
                timeout=30,
                close_fds=True,
            )
            require(result.returncode == 0, "working_hooks_publication_unavailable")
            return result.stdout

        require(
            hashlib.sha256(committed("src/platform_core/writer_acknowledged_window.py")).hexdigest()
            == controller_sha256
            and scope_sha256.encode() in committed(self.scope_document),
            "working_hooks_publication_changed",
        )
        self.published_commit = commit

    def _cache_review(self):
        row, _ = _private_json(self.cache / "review.json")
        require(
            row["scope_sha256"] == checksum(row["scope"])
            and {
                "scope_sha256": row["scope_sha256"],
                "controller_sha256": row["controller_sha256"],
                "generation": row["scope"]["original_generation"],
            }
            == self.native_scope["cache"]
            and hashlib.sha256((self.cache / "cache-window.py").read_bytes()).hexdigest()
            == row["controller_sha256"]
            and (self.cache / "cache-window.py").read_bytes() == self.code.file(CACHE_CODE).read_bytes(),
            "working_hooks_cache_review_changed",
        )
        return row

    def native_preflight(self, scope):
        self._current(scope, unprogressed=True)
        self.adapter.authorize_hook(self.hooks, "native_preflight", scope)
        require(self.published_commit is not None, "working_hooks_publication_required")
        helper, frame = self.helper, self.frame
        caller = frame["reads"]._call("sts", "get_caller_identity")
        require(
            caller.get("Account") == frame["identity"].context["account_id"]
            and caller.get("Arn") == frame["identity"].context["principal_arn"],
            "working_hooks_caller_changed",
        )
        helper.guard()
        helper.check_original("secret")
        require(helper.access_reviews() == helper.scope["access_reviews"], "working_hooks_access_changed")
        require(
            not helper.child.directory.exists()
            and not self.preparation.directory.exists()
            and not Path(self.adapter.plan["paths"]["delivery_review"]).exists(),
            "working_hooks_candidate_exists",
        )
        require(
            datetime.fromisoformat(frame["tls"]["expires_at"]) > datetime.now(UTC) + timedelta(minutes=30),
            "working_hooks_tls_expired",
        )
        self.base.server_context()
        require(
            self.base.catalog_rows(frame["settings"]) == frame["catalog_before"],
            "working_hooks_catalog_changed",
        )
        reviewed = self._cache_review()["scope"]
        require(
            not (self.cache / "approval.json").exists() and not (self.cache / "execution.json").exists(),
            "working_hooks_cache_consumed",
        )
        addon = (
            frame["reads"]
            .clients["eks"]
            .describe_addon(clusterName="idp-development", addonName="eks-pod-identity-agent")["addon"]
        )
        daemon = helper.get(AGENT)
        require(
            addon["status"] == "ACTIVE"
            and not addon.get("health", {}).get("issues")
            and json.loads(addon.get("configurationValues") or "{}") == {}
            and addon["addonArn"] == reviewed["addon_arn"]
            and addon["addonVersion"] == reviewed["addon_version"]
            and daemon["metadata"]["uid"] == reviewed["daemonset_uid"]
            and daemon["spec"] == reviewed["original_daemonset_spec"]
            and daemon["metadata"]["generation"]
            == daemon["status"]["observedGeneration"]
            == reviewed["original_generation"]
            and all(
                daemon["status"][k] == 1
                for k in (
                    "desiredNumberScheduled",
                    "numberReady",
                    "numberAvailable",
                    "updatedNumberScheduled",
                )
            ),
            "working_hooks_cache_not_default_ready",
        )
        require(
            self.base.fixture(self.preparation.resources)["digest"]
            == self.native_scope["fixture_manifest_digest"],
            "working_hooks_fixture_changed",
        )
        require(
            self.base.target_identity(self.preparation.resources.select())
            == self.native_scope["resource_targets"],
            "working_hooks_resource_targets_changed",
        )
        self._current(scope, unprogressed=True)

    def replace_helper(self, scope):
        self._current(scope, unprogressed=True)
        self.adapter.authorize_hook(self.hooks, "replace_helper", scope)
        require(self.published_commit is not None, "working_hooks_publication_required")
        helper, frame = self.helper, self.frame
        helper.output.mkdir(mode=0o700)
        helper.approved_commit = self.published_commit
        self.maintained.execute(
            helper.output / "replacement-execution",
            helper.scope,
            {
                "scope_sha256": checksum(helper.scope),
                "controller_sha256": self.adapter.controller_sha256,
                "approved_scope_commit": self.published_commit,
            },
            helper,
            self.adapter.controller_sha256,
        )
        self.preparation.match_creation(helper.child)
        frame["creation"], frame["active"] = helper.child, helper.child.plan
        budget = HolderStartupBudget(
            self.preparation.binding, frame["active"].selected, self.preparation.catalog.guard
        )
        release = HolderReleaseGate(budget, seconds=240)
        client = frame["stack"].enter_context(
            OriginalKubernetesClient(
                frame["reads"],
                frame["tools"]["aws"],
                frame["pin"]["aws_executable_sha256"],
                frame["pin"]["kubeconfig_sha256"],
                catalog=self.preparation.catalog,
                creation=helper.child,
                startup=budget,
                release=release,
                local_signing=True,
            )
        )
        client._pending_holder()
        client._absent_creation("secret")
        frame.update(client=client, budget=budget, release=release)

    def prepare_delivery(self, scope):
        self._current(scope, unprogressed=True)
        self.adapter.authorize_hook(self.hooks, "prepare_delivery", scope)
        self.preparation.match_creation(self.frame["creation"])
        directory = Path(self.adapter.plan["paths"]["delivery_review"])
        for namespace in (
            self.preparation.directory.parent.parent,
            self.preparation.directory.parent,
            directory.parent.parent,
            directory.parent,
        ):
            namespace.mkdir(mode=0o700, exist_ok=True)
            self.base.private_directory(namespace)
        self.preparation.directory.mkdir(mode=0o700)
        directory.mkdir(mode=0o700)
        self.frame["delivery"] = self.frame["stack"].enter_context(
            self.base.make_delivery(self.frame, create=True)
        )
        require(
            self.preparation._delivery is self.frame["delivery"]
            and self.frame["delivery"].directory == directory,
            "working_hooks_original_delivery_lease",
        )

    def apply_cache(self, scope):
        self._current(scope, unprogressed=True)
        self.adapter.authorize_hook(self.hooks, "apply_cache", scope)
        self._cache_review()
        self.base.NativeOperations(self.frame, self.published_commit).apply_cache()

    def verify_writers(self, scope):
        self._current(scope, unprogressed=True)
        self.adapter.authorize_hook(self.hooks, "verify_writers", scope)
        self._cache_review()
        self.base.verify_with_diagnostics(self.frame, self.adapter.execution, self.base.verify_writers)
        result, _ = _private_json(self.adapter.execution / "window-result.json")
        require(
            result["scope_sha256"] == self.adapter.scope_sha256
            and result["proofs_admitted"] == 0
            and result["resource_deletions"] == 0
            and result["shared_teardown"] is False,
            "working_hooks_original_writer_result",
        )
        self._current(scope)

    def restore_cache_if_owned(self, scope):
        self._current(scope)
        self.adapter.authorize_hook(self.hooks, "restore_cache_if_owned", scope)
        self._cache_review()
        self.base.NativeOperations(self.frame, self.published_commit).restore_cache_if_owned()
