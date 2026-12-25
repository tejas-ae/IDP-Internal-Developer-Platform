"""Guarded, durable IAM deny for one Terraform-selected service runner.

Control-plane readback is not proof of permission propagation or a full writer drain.
IAM has no RoleId precondition on PutRolePolicy; callers serialize administrators.
"""

import json
import re
from copy import deepcopy
from datetime import UTC, datetime

from platform_core.delete_guard import canonical_uuid, fresh, validate_binding, validate_snapshot
from platform_core.deletion_inventory import checksum, require, state_resources
from platform_core.parallel import together
from platform_core.publication import comparable_policy
from platform_core.publication_fence import AwsFenceApi
from platform_core.runner_association import (
    association_read,
    association_target,
    detail_pin,
    no_reuse,
    runner_trust,
)

POLICY_NAME = "IDPServiceRunnerFence"


def runner_policy():
    return {
        "Version": "2012-10-17",
        "Statement": [{"Sid": "StopRunner", "Effect": "Deny", "Action": "*", "Resource": "*"}],
    }


def _backend_scope(backend, service_id, account):
    require(canonical_uuid(service_id), "runner_fence_service")
    require(
        isinstance(account, str)
        and re.fullmatch(r"[0-9]{12}", account)
        and isinstance(backend, dict)
        and backend
        == {
            "bucket": backend.get("bucket"),
            "key": f"operator/identity/services/{service_id}/terraform.tfstate",
            "region": "us-east-1",
            "encrypt": True,
            "use_lockfile": True,
            "workspace_key_prefix": f"operator-discovery/identity/{service_id}",
            "allowed_account_ids": [account],
        }
        and type(backend["encrypt"]) is bool
        and type(backend["use_lockfile"]) is bool
        and isinstance(backend["bucket"], str)
        and re.fullmatch(r"idp-state-[a-z0-9]{12,40}", backend["bucket"]),
        "runner_fence_backend",
    )
    name = "idp-run-" + service_id.replace("-", "")
    return name, f"arn:aws:iam::{account}:role/{name}", f"arn:aws:iam::{account}:policy/{name}-boundary"


def _fresh_read(observation, now):
    fresh(observation.get("started_at"), now)
    fresh(observation.get("observed_at"), now)
    require(
        datetime.fromisoformat(observation["started_at"])
        <= datetime.fromisoformat(observation["observed_at"]),
        "runner_fence_read_order",
    )


def _validate_selected(selected, service_id):
    require(
        isinstance(selected, dict)
        and set(selected)
        == {
            "service_id",
            "role",
            "backend",
            "state_sha256",
            "state_lineage",
            "state_serial",
            "state_observation",
            "selected_at",
            "association",
        }
        and selected["service_id"] == service_id,
        "runner_fence_foreign_selection",
    )
    backend, role = selected["backend"], selected["role"]
    accounts = backend.get("allowed_account_ids", []) if isinstance(backend, dict) else []
    require(isinstance(accounts, list) and len(accounts) == 1, "runner_fence_account")
    name, arn, boundary_arn = _backend_scope(backend, service_id, accounts[0])
    require(
        isinstance(role, dict)
        and set(role)
        == {
            "name",
            "arn",
            "id",
            "created_at",
            "path",
            "trust",
            "max_session",
            "boundary",
            "tags",
            "inline",
            "attached",
            "managed_policies",
        }
        and role["name"] == name
        and role["arn"] == arn
        and isinstance(role["id"], str)
        and re.fullmatch(r"AROA[A-Z0-9]{17}", role["id"])
        and role["path"] == "/"
        and type(role["max_session"]) is int
        and role["max_session"] == 3600
        and all(
            role["tags"].get(k) == v
            for k, v in {"Project": "idp", "ManagedBy": "terraform", "ServiceId": service_id}.items()
        )
        and role["boundary"] == {"PermissionsBoundaryType": "Policy", "PermissionsBoundaryArn": boundary_arn}
        and role["attached"] == []
        and set(role["inline"]) == {"ServiceAccess"}
        and set(role["managed_policies"]) == {boundary_arn}
        and isinstance(selected["state_sha256"], str)
        and re.fullmatch(r"[a-f0-9]{64}", selected["state_sha256"])
        and isinstance(selected["state_lineage"], str)
        and bool(selected["state_lineage"])
        and type(selected["state_serial"]) is int
        and selected["state_serial"] >= 0,
        "runner_fence_selection_scope",
    )
    association = selected["association"]
    require(
        role["trust"] == runner_trust(service_id, accounts[0])
        and detail_pin(association, accounts[0]) == association
        and association["namespace"] == name
        and association["serviceAccount"] == "terraform"
        and association["roleArn"] == arn
        and association["tags"] == role["tags"]
        and association["disableSessionTags"] is False
        and all(
            association.get(k) in (None, "") for k in ("ownerArn", "targetRoleArn", "externalId", "policy")
        ),
        "runner_fence_association_selection",
    )
    observed = selected["state_observation"]
    require(
        isinstance(observed, dict)
        and set(observed) == {"backend_sha256", "state_sha256", "version_id", "started_at", "observed_at"}
        and observed["backend_sha256"] == checksum(backend)
        and observed["state_sha256"] == selected["state_sha256"]
        and isinstance(observed["version_id"], str)
        and 0 < len(observed["version_id"]) <= 1024
        and observed["version_id"] != "null",
        "runner_fence_state_observation",
    )


def runner_target(
    snapshot, state, backend, state_observation, service_id, account, *, association_observation, now=None
):
    """Select using trusted collectors under serialized administration.

    The state collector must read the latest retained S3 version, verify its
    bytes, and bind that parsed state and backend to state_observation. The
    digest/timestamps validate the receipt, not the collector's honesty.
    No Terraform lock is held by this function.
    """
    now = now or datetime.now(UTC)
    _fresh_read(snapshot, now)
    _fresh_read(state_observation, now)
    name, arn, boundary_arn = _backend_scope(backend, service_id, account)
    resources = state_resources(state, "identity")
    role_state = resources["aws_iam_role.runner"]
    boundary = resources["aws_iam_policy.boundary"]
    access = resources["aws_iam_role_policy.access"]
    association = resources["aws_eks_pod_identity_association.runner"]
    role = snapshot["role"]
    require(
        role["name"] == role_state["id"] == role_state["name"] == name
        and role["arn"] == role_state["arn"] == arn
        and isinstance(role["id"], str)
        and re.fullmatch(r"AROA[A-Z0-9]{17}", role["id"])
        and role["id"] == role_state["unique_id"]
        and role["tags"] == role_state["tags"]
        and all(
            role["tags"].get(k) == v
            for k, v in {"Project": "idp", "ManagedBy": "terraform", "ServiceId": service_id}.items()
        )
        and role["trust"] == comparable_policy(json.loads(role_state["assume_role_policy"]))
        and role["max_session"] == role_state["max_session_duration"] == 3600
        and role["path"] == role_state["path"] == "/"
        and role["boundary"] == {"PermissionsBoundaryType": "Policy", "PermissionsBoundaryArn": boundary_arn}
        and role_state["permissions_boundary"] == boundary["arn"] == boundary_arn
        and boundary["name"] == name + "-boundary"
        and role["attached"] == []
        and set(role["managed_policies"]) == {boundary_arn}
        and role["managed_policies"][boundary_arn]["id"] == boundary["policy_id"]
        and role["managed_policies"][boundary_arn]["document"]
        == comparable_policy(json.loads(boundary["policy"]))
        and access["role"] == name
        and access["name"] == "ServiceAccess"
        and role["inline"] == {"ServiceAccess": comparable_policy(json.loads(access["policy"]))}
        and association["cluster_name"] == "idp-development"
        and association["namespace"] == name
        and association["service_account"] == "terraform"
        and association["role_arn"] == arn
        and association["disable_session_tags"] is False,
        "runner_fence_state_or_role_changed",
    )
    require(snapshot.get("runner_fence") is None, "runner_fence_preexisting_policy")
    selected = {
        "service_id": service_id,
        "role": deepcopy(role),
        "backend": deepcopy(backend),
        "state_sha256": checksum(state),
        "state_lineage": state["lineage"],
        "state_serial": state["serial"],
        "state_observation": deepcopy(state_observation),
        "selected_at": snapshot["observed_at"],
        "association": association_target(
            association_observation, association, role, service_id, account, now
        ),
    }
    _validate_selected(selected, service_id)
    return selected


class RunnerFence:
    """Caller owns serialized administration and a durable save callback.

    selected must come from runner_target and trusted collectors, not user JSON.
    guard(binding) must freshly read the original catalog action every time.
    state_reader() must freshly collect the latest version receipt for the pinned
    backend on each ownership read, including restart. It is trusted internal code.
    association_reader() must freshly collect the complete configured-cluster
    association inventory, including full descriptions, on each ownership read.
    Version-one runner journals are refused, never upgraded or rewritten.
    AWS mode is required even before journal creation. No live authority is
    inferred from saved inventories, test results, synthetic plans or readback.
    """

    def __init__(
        self, binding, selected, api, guard, save, *, state_reader, association_reader, journal=None
    ):
        self.binding, self.selected = deepcopy(binding), deepcopy(selected)
        self.api, self.guard, self.save = api, guard, save
        self.state_reader, self.association_reader = state_reader, association_reader
        self.expected = runner_policy()
        self._guard()
        _validate_selected(self.selected, self.binding["service_id"])
        if journal is None:
            now = datetime.now(UTC)
            fresh(selected["selected_at"], now)
            _fresh_read(selected["state_observation"], now)
            journal = {
                "schema": 2,
                "binding": binding,
                "target": selected,
                "target_sha256": checksum(selected),
                "policy_sha256": checksum(self.expected),
                "state": "prepared",
            }
            self.save(deepcopy(journal))
        require(
            isinstance(journal, dict)
            and set(journal) == {"schema", "binding", "target", "target_sha256", "policy_sha256", "state"}
            and type(journal["schema"]) is int
            and journal["schema"] == 2
            and journal["binding"] == binding
            and journal["target"] == selected
            and journal["target_sha256"] == checksum(selected)
            and journal["policy_sha256"] == checksum(self.expected)
            and journal["state"] in {"prepared", "intent", "dispatched", "observed"},
            "runner_fence_journal_changed",
        )
        self.journal = deepcopy(journal)

    def _guard(self):
        validate_binding(self.binding)
        require(
            self.binding["evidence_mode"] == "aws" and self.binding["step"] == "writers_fenced",
            "runner_fence_live_action_required",
        )
        validate_snapshot(self.binding, self.guard(deepcopy(self.binding)))

    def _save(self):
        self.save(deepcopy(self.journal))

    def read(self):
        self._guard()
        # Three independent reads of several calls each. One after another they would not stay fresh.
        current, state, associations = together(self.api.snapshot, self.state_reader, self.association_reader)
        _fresh_read(current, datetime.now(UTC))
        require(current["role"] == self.selected["role"], "runner_fence_role_or_authority_changed")
        actual = current["runner_fence"]
        if actual is not None:
            require(
                self.journal["state"] in {"dispatched", "observed"}
                and comparable_policy(actual) == comparable_policy(self.expected),
                "runner_fence_unowned_or_changed_policy",
            )
        elif self.journal["state"] == "observed":
            require(False, "runner_fence_observed_policy_disappeared")
        _fresh_read(state, datetime.now(UTC))
        original = self.selected["state_observation"]
        require(
            set(state) == set(original)
            and all(state[k] == original[k] for k in ("backend_sha256", "state_sha256", "version_id")),
            "runner_fence_current_state_changed",
        )
        rows = association_read(associations, self.selected["backend"]["allowed_account_ids"][0])
        no_reuse(rows, self.selected["association"])
        self._guard()
        _fresh_read(associations, datetime.now(UTC))
        _fresh_read(current, datetime.now(UTC))
        _fresh_read(state, datetime.now(UTC))
        self.last_read_started_at = min(
            current["started_at"], state["started_at"], associations["started_at"], key=datetime.fromisoformat
        )
        return current

    def reconcile(self):
        require(self.journal["state"] in {"dispatched", "observed"}, "runner_fence_not_dispatched")
        current = self.read()
        if current["runner_fence"] is None:
            return False
        self.journal["state"] = "observed"
        self._save()
        return True

    def install(self):
        self.read()
        if self.journal["state"] in {"dispatched", "observed"}:
            return self.reconcile()
        if self.journal["state"] == "prepared":
            self.journal["state"] = "intent"
            self._save()
        self.read()
        self.journal["state"] = "dispatched"
        self._save()
        current = self.read()
        if current["runner_fence"] is not None:
            return self.reconcile()
        fresh(self.last_read_started_at, datetime.now(UTC))
        self.api.put(deepcopy(self.expected))
        return self.reconcile()


class AwsRunnerFenceApi(AwsFenceApi):
    """Exact-role IAM adapter; inherited retries apply only to ownership reads."""

    def __init__(self, call, role_name, missing_error):
        require(
            isinstance(role_name, str) and re.fullmatch(r"idp-run-[a-f0-9]{32}", role_name),
            "runner_fence_adapter_scope",
        )
        super().__init__(call, role_name, None, missing_error)

    def _snapshot(self):
        started = datetime.now(UTC).isoformat()
        role, inline = self._role_snapshot(POLICY_NAME)
        return {
            "started_at": started,
            "observed_at": datetime.now(UTC).isoformat(),
            "role": role,
            "runner_fence": inline.get(POLICY_NAME),
        }

    def put(self, policy):
        require(policy == runner_policy(), "runner_fence_policy_changed")
        self.call(
            [
                "iam",
                "put-role-policy",
                "--role-name",
                self.role_name,
                "--policy-name",
                POLICY_NAME,
                "--policy-document",
                json.dumps(policy),
            ]
        )
