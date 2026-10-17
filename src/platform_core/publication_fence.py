"""Durable, fail-closed installation of a selected publisher's two access barriers.

This is a policy component, not a deletion authorization or a complete writer drain.
The caller must select current owned resources and serialize other administrators.
AWS policy APIs have no incarnation precondition; readbacks cannot remove that race.
"""

import json
import os
import re
from copy import deepcopy
from pathlib import Path
from subprocess import TimeoutExpired
from uuid import UUID, uuid4

from platform_core.deletion_inventory import checksum, require
from platform_core.publication import comparable_policy

POLICY_NAME = "IDPServicePublicationFence"
KINDS = ("identity", "repository")
PUSH_ACTIONS = [
    "ecr:InitiateLayerUpload",
    "ecr:UploadLayerPart",
    "ecr:CompleteLayerUpload",
    "ecr:PutImage",
]


def policies(_repository_arn):
    # ECR selects the repository through the API request, not a Resource member.
    return {
        "identity": {
            "Version": "2012-10-17",
            "Statement": [{"Sid": "StopPublisher", "Effect": "Deny", "Action": "*", "Resource": "*"}],
        },
        "repository": {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Sid": "StopPublication",
                    "Effect": "Deny",
                    "Principal": "*",
                    "Action": PUSH_ACTIONS,
                }
            ],
        },
    }


def target(snapshot, service_id, account):
    """Pin an independently validated role/repository, never adopt an existing barrier."""
    require(str(UUID(service_id)) == service_id, "fence_service_identifier")
    role, repo = snapshot["role"], snapshot["repository"]
    name = "idp-publish-" + service_id.replace("-", "")
    repository = "idp/services/" + service_id
    require(
        re.fullmatch(r"[0-9]{12}", account)
        and role["name"] == name
        and role["arn"] == f"arn:aws:iam::{account}:role/{name}"
        and re.fullmatch(r"AROA[A-Z0-9]{17}", role["id"])
        and repo["name"] == repository
        and repo["arn"] == f"arn:aws:ecr:us-east-1:{account}:repository/{repository}"
        and bool(repo["created_at"])
        and repo["mutability"] == "IMMUTABLE"
        and repo["encryption"] == {"encryptionType": "AES256"}
        and role["tags"].get("ServiceId") == service_id
        and repo["tags"].get("ServiceId") == service_id,
        "fence_resource_scope",
    )
    require(all(snapshot[k + "_fence"] is None for k in KINDS), "fence_preexisting_policy")
    return deepcopy({"service_id": service_id, "role": role, "repository": repo})


def durable_save(path, record):
    """Atomic private replacement, with data and directory fsync before returning."""
    path = Path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_name(path.name + "." + uuid4().hex)
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as out:
            out.write(json.dumps(record, sort_keys=True, indent=2) + "\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


class PublicationFence:
    """API supplies snapshot() and put(kind, policy); save must be durable.

    A dispatched action is never sent twice, including a lost acknowledgement.
    Missing readback after dispatch remains unresolved; a caller may poll reconcile.
    An exact policy with no durable original intent is never silently adopted.
    """

    def __init__(self, selected, api, save, journal=None):
        self.selected = deepcopy(selected)
        self.api, self.save = api, save
        self.expected = policies(selected["repository"]["arn"])
        if journal is None:
            journal = {"schema": 1, "target": selected, "target_sha256": checksum(selected), "steps": {}}
            self.save(deepcopy(journal))
        require(
            journal.get("schema") == 1
            and journal.get("target") == selected
            and journal.get("target_sha256") == checksum(selected)
            and set(journal.get("steps", {})).issubset(KINDS),
            "fence_journal_target_changed",
        )
        self.journal = deepcopy(journal)
        for kind, step in self.journal["steps"].items():
            require(
                step.get("state") in {"intent", "dispatched", "observed"}
                and step.get("policy_sha256") == checksum(self.expected[kind]),
                "fence_journal_step_changed",
            )
        if "repository" in self.journal["steps"]:
            require(self.journal["steps"].get("identity", {}).get("state") == "observed", "fence_order")

    def _save(self):
        self.save(deepcopy(self.journal))

    def read(self):
        current = self.api.snapshot()
        require(
            all(current[k] == self.selected[k] for k in ("role", "repository")),
            "fence_incarnation_or_authority_changed",
        )
        for kind in KINDS:
            actual = current[kind + "_fence"]
            step = self.journal["steps"].get(kind)
            if actual is not None:
                require(
                    step is not None
                    and step["state"] in {"dispatched", "observed"}
                    and comparable_policy(actual) == comparable_policy(self.expected[kind]),
                    "fence_unowned_or_changed_policy",
                )
            elif step and step["state"] == "observed":
                require(False, "fence_observed_policy_disappeared")
        return current

    def reconcile(self, kind):
        require(kind in KINDS, "fence_unknown_step")
        current = self.read()
        step = self.journal["steps"].get(kind)
        require(step is not None and step["state"] != "intent", "fence_not_dispatched")
        if current[kind + "_fence"] is None:
            return False
        step["state"] = "observed"
        self._save()
        return True

    def install(self, kind):
        require(kind in KINDS, "fence_unknown_step")
        self.read()
        if kind == "repository":
            require(self.journal["steps"].get("identity", {}).get("state") == "observed", "fence_order")
        step = self.journal["steps"].get(kind)
        if step and step["state"] in {"dispatched", "observed"}:
            return self.reconcile(kind)
        if step is None:
            self.journal["steps"][kind] = {"state": "intent", "policy_sha256": checksum(self.expected[kind])}
            self._save()
        # Recheck after persisting intent, immediately before the single dispatch.
        self.read()
        self.journal["steps"][kind]["state"] = "dispatched"
        self._save()
        self.api.put(kind, deepcopy(self.expected[kind]))
        return self.reconcile(kind)


class AwsFenceApi:
    """Narrow policy adapter. call must never log credential-issuing responses."""

    def __init__(self, call, role_name, repository_name, missing_error):
        self.call, self.role_name, self.repository_name = call, role_name, repository_name
        self.missing_error = missing_error

    def _list(self, args, key):
        result = self.call(args + ["--no-paginate"])
        require(
            not any(result.get(k) for k in ("IsTruncated", "Marker", "NextToken", "nextToken")),
            "fence_incomplete_list",
        )
        return result[key]

    def snapshot(self):
        # Repeating an incomplete set of reads cannot duplicate a policy write.
        for attempt in range(2):
            try:
                return self._snapshot()
            except TimeoutExpired:
                if attempt:
                    raise
            except self.missing_error as error:
                if attempt or error.code != "unclassified":
                    raise
        raise AssertionError("unreachable")

    def _role_snapshot(self, fence_name=POLICY_NAME):
        role = self.call(["iam", "get-role", "--role-name", self.role_name])["Role"]
        names = self._list(["iam", "list-role-policies", "--role-name", self.role_name], "PolicyNames")
        require(len(names) == len(set(names)), "fence_duplicate_policy")
        inline = {
            name: self.call(["iam", "get-role-policy", "--role-name", self.role_name, "--policy-name", name])[
                "PolicyDocument"
            ]
            for name in sorted(names)
        }
        attached = self._list(
            ["iam", "list-attached-role-policies", "--role-name", self.role_name], "AttachedPolicies"
        )
        tags = self._list(["iam", "list-role-tags", "--role-name", self.role_name], "Tags")
        require(len(tags) == len({t["Key"] for t in tags}), "fence_duplicate_tag")
        require(len(attached) == len({p["PolicyArn"] for p in attached}), "fence_duplicate_attachment")
        managed_arns = {p["PolicyArn"] for p in attached}
        if role.get("PermissionsBoundary"):
            managed_arns.add(role["PermissionsBoundary"]["PermissionsBoundaryArn"])
        managed = {}
        for arn in sorted(managed_arns):
            metadata = self.call(["iam", "get-policy", "--policy-arn", arn])["Policy"]
            version = self.call(
                [
                    "iam",
                    "get-policy-version",
                    "--policy-arn",
                    arn,
                    "--version-id",
                    metadata["DefaultVersionId"],
                ]
            )["PolicyVersion"]
            require(
                version["IsDefaultVersion"] and version["VersionId"] == metadata["DefaultVersionId"],
                "fence_managed_policy_changed",
            )
            managed[arn] = {
                "id": metadata["PolicyId"],
                "version": version["VersionId"],
                "document": comparable_policy(version["Document"]),
            }
        return {
            "name": role["RoleName"],
            "arn": role["Arn"],
            "id": role["RoleId"],
            "created_at": role["CreateDate"],
            "path": role["Path"],
            "trust": comparable_policy(role["AssumeRolePolicyDocument"]),
            "max_session": role["MaxSessionDuration"],
            "boundary": role.get("PermissionsBoundary"),
            "tags": {t["Key"]: t["Value"] for t in tags},
            "inline": {k: comparable_policy(v) for k, v in inline.items() if k != fence_name},
            "attached": sorted(attached, key=lambda p: p["PolicyArn"]),
            "managed_policies": managed,
        }, inline

    def _snapshot(self):
        role, inline = self._role_snapshot()
        repositories = self.call(
            ["ecr", "describe-repositories", "--repository-names", self.repository_name]
        )["repositories"]
        require(len(repositories) == 1, "fence_repository_count")
        repo = repositories[0]
        repo_tags = self.call(["ecr", "list-tags-for-resource", "--resource-arn", repo["repositoryArn"]])[
            "tags"
        ]
        try:
            policy = json.loads(
                self.call(["ecr", "get-repository-policy", "--repository-name", self.repository_name])[
                    "policyText"
                ]
            )
        except self.missing_error as error:
            if error.code != "RepositoryPolicyNotFoundException":
                raise
            policy = None
        return {
            "role": role,
            "repository": {
                "name": repo["repositoryName"],
                "arn": repo["repositoryArn"],
                "created_at": repo["createdAt"],
                "mutability": repo["imageTagMutability"],
                "encryption": repo["encryptionConfiguration"],
                "tags": {t["Key"]: t["Value"] for t in repo_tags},
            },
            "identity_fence": inline.get(POLICY_NAME),
            "repository_fence": policy,
        }

    def put(self, kind, policy):
        if kind == "identity":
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
        elif kind == "repository":
            self.call(
                [
                    "ecr",
                    "set-repository-policy",
                    "--repository-name",
                    self.repository_name,
                    "--policy-text",
                    json.dumps(policy),
                ]
            )
        else:
            require(False, "fence_unknown_step")
