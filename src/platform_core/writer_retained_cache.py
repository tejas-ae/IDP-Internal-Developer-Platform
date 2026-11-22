"""Bind the retained writer window to two one-send credential-agent updates."""

import json
import time
from contextlib import closing
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

from platform_core.credential_cache_update import dispatch_cache_update_once
from platform_core.deletion_inventory import checksum, require
from platform_core.writer_acknowledged_window import _exclusive_json
from platform_core.writer_connections import CLUSTER, POD_IDENTITY_ADDON
from platform_core.writer_operator import _private_json

AGENT_VERSION = "v1.3.10-eksbuild.3"
CACHE_FLAG = "--max-cache-size"
DISABLED = {"agent": {"additionalArgs": {CACHE_FLAG: "0"}}}
ROLLOUT_SECONDS = 600


def _agent_container(spec):
    containers = spec["template"]["spec"]["containers"]
    require(len(containers) == 1, "retained_cache_agent_container")
    return containers[0]


def _flags(args):
    require(type(args) is list, "retained_cache_agent_arguments")
    flags = {}
    remaining = iter(args)
    for argument in remaining:
        require(type(argument) is str and argument.startswith("--"), "retained_cache_agent_arguments")
        name, separator, value = argument.partition("=")
        if not separator:
            value = next(remaining, None)
        require(
            name not in flags and type(value) is str and not value.startswith("--"),
            "retained_cache_agent_arguments",
        )
        flags[name] = value
    return flags


def _check_spec(spec, original, *, disabled):
    if disabled:
        spec = deepcopy(spec)
        current = _agent_container(spec)
        args = _agent_container(original)["args"]
        reviewed = _flags(args)
        require(
            CACHE_FLAG not in reviewed and _flags(current["args"]) == reviewed | {CACHE_FLAG: "0"},
            "retained_cache_agent_arguments_changed",
        )
        current["args"] = args
    require(spec == original, "retained_account_cache_identity_changed")


def cache_observation(addon, daemon, reviewed, account, *, disabled=False):
    metadata = daemon["metadata"]
    require(
        addon.get("addonName") == POD_IDENTITY_ADDON
        and addon.get("clusterName") == CLUSTER
        and addon.get("addonArn") == reviewed["addon_arn"]
        and addon["addonArn"].startswith(
            f"arn:aws:eks:us-east-1:{account}:addon/{CLUSTER}/{POD_IDENTITY_ADDON}/"
        )
        and addon.get("addonVersion") == reviewed["addon_version"]
        and addon.get("health", {}).get("issues") == []
        and daemon.get("apiVersion") == "apps/v1"
        and daemon.get("kind") == "DaemonSet"
        and metadata.get("uid") == reviewed["daemonset_uid"]
        and metadata.get("name") == POD_IDENTITY_ADDON
        and metadata.get("namespace") == "kube-system",
        "retained_account_cache_identity_changed",
    )
    _check_spec(daemon["spec"], reviewed["original_daemonset_spec"], disabled=disabled)
    status = daemon["status"]
    return {
        "addon_status": addon.get("status"),
        "configuration": json.loads(addon.get("configurationValues") or "{}"),
        "generation": metadata.get("generation"),
        "observed_generation": status.get("observedGeneration"),
        "ready": all(
            type(status.get(key)) is int and status[key] == 1
            for key in ("desiredNumberScheduled", "numberReady", "numberAvailable", "updatedNumberScheduled")
        ),
    }


def cache_scope(scope, reviewed, generation):
    """Derive distinct requests and bind them to the reviewed default agent."""
    require(
        reviewed["addon_version"] == AGENT_VERSION
        and type(generation) is int
        and generation > 0
        and CACHE_FLAG not in _flags(_agent_container(reviewed["original_daemonset_spec"])["args"]),
        "retained_cache_reviewed_default_required",
    )
    owner = checksum([scope, reviewed["addon_arn"], reviewed["daemonset_uid"], generation])
    requests = {
        operation: {
            "clusterName": CLUSTER,
            "addonName": POD_IDENTITY_ADDON,
            "addonVersion": AGENT_VERSION,
            "configurationValues": json.dumps(DISABLED, separators=(",", ":")) if apply else "{}",
            "resolveConflicts": "PRESERVE" if apply else "OVERWRITE",
            "clientRequestToken": checksum([owner, operation]),
        }
        for operation, apply in (("apply", True), ("restore", False))
    }
    return {
        "addon_arn_sha256": checksum(reviewed["addon_arn"]),
        "daemonset_uid_sha256": checksum(reviewed["daemonset_uid"]),
        "default_daemonset_spec_sha256": checksum(reviewed["original_daemonset_spec"]),
        "default_generation": generation,
        "rollout_timeout_seconds": ROLLOUT_SECONDS,
        "requests": requests,
    }


def _ready(cache, generation, *, disabled):
    return (
        cache["addon_status"] == "ACTIVE"
        and cache["configuration"] == (DISABLED if disabled else {})
        and type(cache["generation"]) is type(cache["observed_generation"]) is int
        and cache["generation"] == cache["observed_generation"] == generation
        and cache["ready"] is True
    )


class RetainedCredentialCache:
    """Use the original observed account and keep independent journals for both sends."""

    def __init__(self, account):
        self._account = account
        self._applied = None

    def _observe(self, addon, daemon, *, disabled):

        observed = cache_observation(
            addon,
            daemon,
            self._account._cache,
            self._account._kube.identity.context["account_id"],
            disabled=disabled,
        )
        return observed, checksum(daemon["spec"])

    def _read(self, *, disabled):
        return self._observe(*self._account._agent(), disabled=disabled)

    def applied_observation(self, scope):
        self._account._current(scope)
        receipt = self._applied
        require(receipt is not None, "retained_cache_apply_ownership_required")
        directory = Path(scope["paths"]["coordinator"])
        saved, digest = _private_json(directory / "cache-apply.json")
        journal, journal_sha = _private_json(directory / "cache-apply-request.json")
        require(
            {**saved, "record_sha256": digest} == receipt
            and receipt["scope_sha256"] == checksum(scope)
            and journal_sha == receipt["request_record_sha256"]
            and journal.get("update_id") == receipt["update_id"],
            "retained_cache_apply_record_changed",
        )
        observed, spec_sha = self._read(disabled=True)
        require(
            _ready(observed, receipt["generation"], disabled=True)
            and spec_sha == receipt["daemonset_spec_sha256"],
            "retained_cache_owned_apply_drifted",
        )
        self._account._current(scope)
        return observed

    def observation(self, scope):
        if self._applied is None:
            observed, _ = self._read(disabled=False)
            require(
                _ready(observed, scope["credential_cache"]["default_generation"], disabled=False),
                "retained_cache_default_drifted",
            )
            return observed
        return self.applied_observation(scope)

    def update(self, scope, operation, receipts):
        from platform_core.writer_retained_recovery_execution import _require_retained_stage

        require(operation in {"apply", "restore"}, "retained_cache_operation")

        def guard():
            _require_retained_stage(
                self._account._review, scope, f"{operation}_cache", receipts, claimed=True
            )
            require(self._account._cache_window is self, "retained_cache_original_account_required")
            self._account._current(scope)

        guard()
        binding = scope["credential_cache"]
        applying = operation == "apply"
        baseline = binding["default_generation"]
        generation = baseline + (1 if applying else 2)
        request = deepcopy(binding["requests"][operation])
        directory = Path(scope["paths"]["coordinator"])
        path = directory / f"cache-{operation}.json"
        journal = directory / f"cache-{operation}-request.json"
        require(not path.exists() and not path.is_symlink(), "retained_cache_result_already_exists")

        def before_send():
            guard()
            if applying:
                observed, spec_sha = self._read(disabled=False)
                require(
                    self._applied is None
                    and _ready(observed, baseline, disabled=False)
                    and spec_sha == binding["default_daemonset_spec_sha256"],
                    "retained_cache_default_drifted",
                )
            else:
                self.applied_observation(scope)
                require(receipts.get("apply_cache") == self._applied, "retained_cache_apply_receipt_changed")
            guard()

        identity = self._account._kube.identity
        with closing(identity.addon_update_client()) as client:
            update = dispatch_cache_update_once(client, request, journal, before_send, response_guard=guard)
        update_id = update["id"]
        deadline = time.monotonic() + ROLLOUT_SECONDS
        reads = self._account._kube.reads
        while True:
            guard()
            require(time.monotonic() < deadline, "retained_cache_rollout_requires_review")
            result = reads._call(
                "eks", "describe_update", name=CLUSTER, addonName=POD_IDENTITY_ADDON, updateId=update_id
            )["update"]
            status = result.get("status")
            require(
                result.get("id") == update_id
                and status in {"InProgress", "Successful"}
                and not result.get("errors")
                and time.monotonic() < deadline,
                "retained_cache_rollout_requires_review",
            )
            if status == "Successful":
                # EKS configuration, the DaemonSet spec and its status can converge separately.
                addon, daemon = self._account._agent()
                current_generation = daemon["metadata"].get("generation")
                require(
                    type(current_generation) is int and current_generation in (generation - 1, generation),
                    "retained_cache_rollout_drifted",
                )
                updated = current_generation == generation
                observed, spec_sha = self._observe(addon, daemon, disabled=applying == updated)
                require(
                    (updated or applying or spec_sha == self._applied["daemonset_spec_sha256"])
                    and observed["configuration"] in ({}, DISABLED)
                    and observed["addon_status"] in {"ACTIVE", "UPDATING"}
                    and time.monotonic() < deadline,
                    "retained_cache_rollout_drifted",
                )
                if _ready(observed, generation, disabled=applying):
                    break
            time.sleep(min(5, max(0, deadline - time.monotonic())))
        guard()
        sent, journal_sha = _private_json(journal)
        require(
            sent["state"] == "returned"
            and sent["send_claimed"] is True
            and sent["request_sha256"] == checksum(request)
            and sent["update_id"] == update_id,
            "retained_cache_send_journal_changed",
        )
        record = {
            "scope_sha256": checksum(scope),
            "operation": operation,
            "request_sha256": checksum(request),
            "request_record_sha256": journal_sha,
            "update_id": update_id,
            "generation": generation,
            "daemonset_spec_sha256": spec_sha,
            "verified_at": datetime.now(UTC).isoformat(),
        }
        _exclusive_json(path, record)
        receipt = {**record, "record_sha256": _private_json(path)[1]}
        self._applied = receipt if applying else None
        return deepcopy(receipt)
