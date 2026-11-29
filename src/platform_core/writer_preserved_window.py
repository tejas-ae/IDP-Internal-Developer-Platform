"""One approved writer window for an already installed distinct successor."""

import hashlib
import re
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path

import httpx

from platform_core.deletion_inventory import checksum, require
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.writer_acknowledged_native import VerifiedWorkingCode
from platform_core.writer_acknowledged_window import _exclusive_json, _private_directory
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_connections import CLUSTER, POD_IDENTITY_ADDON
from platform_core.writer_kubernetes import AGENT, OriginalKubernetesClient
from platform_core.writer_messages import _json
from platform_core.writer_preserved_launch import _absent, _read
from platform_core.writer_preserved_verification import PreservedPublisherDelivery, verify_preserved_writers
from platform_core.writer_retained_cache import RetainedCredentialCache, cache_scope
from platform_core.writer_retained_native import _check_delivery_certificate
from platform_core.writer_retained_recovery_execution import (
    _cache_receipt,
    _invoke,
    _require_retained_stage,
    claim_retained_stage,
)

BOUNDS = {
    "private_github_fetch_secrets": 1,
    "holding_workflow_dispatches": 1,
    "successor_configuration_sends": 1,
    "publisher_bootstrap_writes": 1,
    "private_mailbox_object_keys": 4,
    "credential_samples": 4,
    "publisher_denial_checks": 16,
    "runner_state_denial_checks": 2,
    "service_deny_policies": 3,
    "credential_cache_updates_max": 2,
    "helper_replacements": 0,
    "admission_policy_updates": 0,
    "resource_deletions": 0,
    "proof_admissions": 0,
    "automatic_retries": 0,
    "shared_teardown": False,
}
COUNTS = {"credential_samples": 4, "publisher_denials": 16, "runner_state_denials": 2}


class PreservedWriterWindow:
    """Use the original readers with the retained one-send EKS cache controller."""

    def __init__(
        self,
        code,
        reader,
        client,
        resources,
        deployment,
        delivery,
        *,
        attachment_options,
        tls_context,
        fresh_scope,
    ):
        require(
            type(code) is VerifiedWorkingCode
            and type(reader) is type(client) is OriginalKubernetesClient
            and type(delivery) is PreservedPublisherDelivery
            and reader.creation is None
            and reader.startup is None
            and reader.release is None
            and client.creation is delivery.creation
            and reader.identity is client.identity is resources.identity
            and reader.catalog is None
            and client.catalog is resources.catalog is delivery.catalog
            and deployment.client is client
            and reader.authenticated is client.authenticated is True
            and reader.selected_base_url == client.selected_base_url
            and reader.ca_hashes == client.ca_hashes
            and callable(fresh_scope),
            "preserved_window_original_components",
        )
        self.code, self._kube, self.client = code, reader, client
        self.resources, self.deployment, self.delivery = resources, deployment, delivery
        self.attachment_options, self.tls_context = dict(attachment_options), tls_context
        self._attachment_pin = checksum({k: str(v) for k, v in self.attachment_options.items()})
        self._fresh_scope = fresh_scope
        self._review = delivery.preparation._owners[0]
        self._cache = self._review._json("cache_review")["scope"]
        self._cache_pin = checksum(self._cache)
        self._cache_window = RetainedCredentialCache(self)
        self._authority = self._scope = self._http = None
        self._owners = self._components()

    def _components(self):
        return (
            self.code,
            self._kube,
            self.client,
            self.resources,
            self.deployment,
            self.delivery,
            self._review,
            self._cache,
            self._cache_window,
            self._fresh_scope,
            self.tls_context,
        )

    def _current(self, scope):
        require(
            self._authority is not None
            and checksum(scope) == self._scope
            and checksum(self._cache) == self._cache_pin
            and all(a is b for a, b in zip(self._owners, self._components(), strict=True)),
            "preserved_window_scope_changed",
        )
        self._authority.read()
        self._review.current()
        self._kube._current()

    def _agent(self):
        self._kube._current()
        addon = self._kube.reads._call(
            "eks", "describe_addon", clusterName=CLUSTER, addonName=POD_IDENTITY_ADDON
        )["addon"]
        response = self._http.get(
            AGENT,
            headers={"Authorization": "Bearer " + self._kube._token()},
            follow_redirects=False,
        )
        require(response.status_code == 200, "preserved_window_agent_read_unavailable")
        return addon, _json(response.content)

    def preflight(self, proposal):
        self.code.current()
        for check in (verify_preserved_writers, RetainedCredentialCache.update, _cache_receipt):
            path = Path(check.__code__.co_filename).resolve()
            require(
                self.code.file("src/platform_core/" + path.name) == path,
                "preserved_window_writer_source_changed",
            )
        preparation = self.delivery.preparation
        creation = self.client.creation
        preparation.unprogressed()
        preparation.match_creation(creation)
        if preparation.recovery_parent is not None:
            require(
                proposal.get("stopped_writer_manifest_sha256") == preparation.stopped.digest
                and proposal["creation_record_sha256"] == preparation.stopped.creation.digest,
                "preserved_window_stopped_custody_changed",
            )
            preparation.configuration_custody.observe()
        else:
            require(
                proposal.get("stopped_writer_manifest_sha256") is None
                and creation._read()["slots"]["secret"] is None,
                "preserved_window_configuration_already_claimed",
            )
        result = self._fresh_scope()
        require(type(result) is dict and result == proposal, "preserved_window_fresh_scope_changed")
        require(
            proposal["source_commit"] == self.code.source_commit == self.delivery.scope["source"]
            and proposal["configuration"] == creation.plan.secret_name
            and proposal["successor"] == creation.plan.selected["pod"]
            and proposal["creation_record_sha256"] == creation.pinned.digest
            and proposal["installation_receipt_sha256"] == preparation._installed[1].digest
            and proposal["installation_scope_sha256"] == _read(preparation._installed[1])["scope_sha256"]
            and proposal["preparation_scope_sha256"] == preparation.scope
            and proposal["late_delivery_sha256"] == preparation._late_delivery.digest
            and proposal["delivery_scope_sha256"] == self.delivery.scope_hash
            and proposal["workflow_id"] == self.delivery.workflow_id
            and proposal["deployment_sha256"] == checksum(self.deployment.selected)
            and self.client.startup.state == self.client.release.state == "prepared"
            and not self.delivery.used,
            "preserved_window_fresh_inputs_changed",
        )
        require(
            proposal["cache"]
            == cache_scope(
                {k: v for k, v in proposal.items() if k != "cache"},
                self._cache,
                proposal["cache"]["default_generation"],
            ),
            "preserved_window_cache_scope_changed",
        )
        self.delivery._source()
        _check_delivery_certificate(
            self.tls_context,
            self.delivery.scope["endpoint"],
            self.delivery.scope["ca_pem"],
        )
        self.client._pending_holder()
        self.client._absent_creation("secret")

    def apply_cache(self, scope, receipts):
        claim_retained_stage(self._review, scope, "apply_cache", receipts)
        return self._cache_window.update(scope, "apply", receipts)

    def restore_cache(self, scope, receipts):
        claim_retained_stage(self._review, scope, "restore_cache", receipts)
        return self._cache_window.update(scope, "restore", receipts)

    def verify_writers(self, scope, receipts):
        claim_retained_stage(self._review, scope, "verify_writers", receipts)
        require(
            checksum({k: str(v) for k, v in self.attachment_options.items()}) == self._attachment_pin,
            "preserved_window_attachment_inputs_changed",
        )

        def cache_guard():
            _require_retained_stage(self._review, scope, "verify_writers", receipts, claimed=True)
            self._cache_window.applied_observation(scope)

        cache_guard()
        with ExitStack() as stack:
            return verify_preserved_writers(
                stack,
                self.client,
                self.resources,
                self.deployment,
                self.delivery,
                attachment_options=self.attachment_options,
                tls_context=self.tls_context,
                fixture=scope["proposal"]["fixture_digest"],
                cache_guard=cache_guard,
            )


def controller_sha256():
    return hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def execute_preserved_window(
    window, proposal_path, proposal_file_sha256, approval_path, approval_file_sha256
):
    """Make an exclusive entry before effects and retain all results. There is no retry path."""
    require(type(window) is PreservedWriterWindow, "preserved_window_concrete_launcher_required")
    proposal = _read(_PinnedFile(Path(proposal_path), proposal_file_sha256))
    authority = _PinnedFile(Path(approval_path), approval_file_sha256)
    expected = {
        "scope_sha256": checksum(proposal),
        "controller_sha256": controller_sha256(),
        "workflow_source_commit": proposal["source_commit"],
        "explicit_owner_approval": True,
    }
    approval = _read(authority)
    require(
        approval == expected
        and approval["explicit_owner_approval"] is True
        and proposal["execution_authorized"] is False
        and checksum(proposal["bounds"]) == checksum(BOUNDS)
        and proposal["deadlines_seconds"]
        == {
            "publisher_bootstrap": 120,
            "runner_startup": 60,
            "runner_release_wait": 240,
        }
        and isinstance(proposal["installation_receipt_sha256"], str)
        and re.fullmatch(r"[a-f0-9]{64}", proposal["installation_receipt_sha256"]),
        "preserved_window_approval_scope_mismatch",
    )
    prep = window.delivery.preparation
    # Canonical across reviews for the same installed Pod, even if source or cache generation changes.
    root = prep.selection.root / ".local/cloud"
    _private_directory(root)
    key = "writer-preserved-window-" + proposal["installation_receipt_sha256"]
    if proposal.get("stopped_writer_manifest_sha256") is not None:
        require(
            prep.recovery_parent is not None
            and proposal["stopped_writer_manifest_sha256"] == prep.stopped.digest,
            "preserved_window_original_stopped_entry",
        )
        # The directory key comes from the consumed records, independent of
        # the manifest encoding or a later proposal's source or cache generation.
        key += "-" + prep.stopped.path("coordinator").name
    entry = root / (key + ".entry.json")
    progress = root / (key + ".progress.json")
    cache_dir = root / (key + ".cache")
    require(
        all(
            _absent(p)
            for p in (
                entry,
                progress,
                cache_dir,
                prep.directory,
                prep.claim_path,
                window.delivery._directory_path(prep.binding),
            )
        ),
        "preserved_window_already_entered",
    )
    authority.read()
    scope = {
        "proposal": deepcopy(proposal),
        "controller_sha256": expected["controller_sha256"],
        "credential_cache": deepcopy(proposal["cache"]),
        "paths": {"coordinator": str(cache_dir)},
    }
    window._authority, window._scope = authority, checksum(scope)
    state = {
        "scope_sha256": expected["scope_sha256"],
        "execution_scope_sha256": window._scope,
        "approval_sha256": authority.digest,
        "state": "entered",
        "stage": "read_only_preflight",
        "cache_restoration": "not_started",
        "receipts": {},
        "automatic_retry": False,
    }
    _exclusive_json(entry, state)
    receipts = state["receipts"]
    failure = restoration_failure = None
    with ExitStack() as stack:
        try:
            window.preflight(proposal)
            authority.read()
            window._http = stack.enter_context(
                httpx.Client(
                    base_url=window._kube.selected_base_url,
                    transport=httpx.HTTPTransport(verify=window._kube.tls, retries=0, trust_env=False),
                    trust_env=False,
                    follow_redirects=False,
                    timeout=8,
                )
            )
            cache_dir.mkdir(mode=0o700)
            state["stage"] = "apply_cache"
            durable_save(progress, state)
            window._current(scope)
            window._cache_window.observation(scope)
            returned = _invoke(window._review, scope, "apply_cache", window, receipts)
            receipts["apply_cache"] = _cache_receipt("apply_cache", returned, scope, receipts)
            state["stage"] = "verify_writers"
            durable_save(progress, state)
            result = _invoke(window._review, scope, "verify_writers", window, receipts)
            require(
                type(result) is dict and checksum(result) == checksum(COUNTS),
                "preserved_window_writer_result",
            )
            state["writer_verification"] = deepcopy(result)
        except BaseException as exc:
            failure = exc
            state["failed_stage"] = state["stage"]
            if state["stage"] == "apply_cache":
                journal = cache_dir / "cache-apply-request.json"
                if not _absent(journal):
                    # A present or uncertain request journal needs operator review.
                    state["cache_restoration"] = "requires_review"
        finally:
            if "apply_cache" in receipts:
                try:
                    state.update(stage="restore_cache", cache_restoration="requires_review")
                    durable_save(progress, state)
                    _cache_receipt("apply_cache", receipts["apply_cache"], scope, receipts)
                    returned = _invoke(window._review, scope, "restore_cache", window, receipts)
                    receipts["restore_cache"] = _cache_receipt("restore_cache", returned, scope, receipts)
                    state["cache_restoration"] = "verified"
                except BaseException as exc:
                    restoration_failure = exc
            window._http = None
    if failure is not None or restoration_failure is not None:
        state["state"] = "stopped_requires_review"
        durable_save(progress, state)
        raise Rejected("preserved_window_stopped_requires_review") from None
    state.update(state="writer_verification_observed", stage="complete")
    durable_save(progress, state)
    return deepcopy(state)
