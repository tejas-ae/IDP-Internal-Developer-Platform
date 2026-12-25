"""Remove one service from AWS in the recorded order, after its writers are proven blocked.

Every step looks before it acts. A resource that is already gone is fine, the reviewed one is
deleted, and anything else under its name stops the run. After that the step reads everything
again, and the catalog records the result before the next step may start. So a run that was
interrupted at any point can simply be started again with the same removal id.
"""

import json
import time
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

from platform_core.cloud_delivery import APPS, get, kube
from platform_core.cloud_foundation import state_snapshot
from platform_core.delete_execution import CHECKS, STEPS, DeleteVerifier
from platform_core.deletion_inventory import (
    checksum,
    conditional_delete_options,
    object_pin,
    require,
    state_resources,
)
from platform_core.operator_terraform import apply, paths, plan, selected
from platform_core.publication_fence import POLICY_NAME as PUBLISHER_BLOCK
from platform_core.publication_fence import durable_save
from platform_core.runner_fence import POLICY_NAME as RUNNER_BLOCK
from platform_core.state_handoff import settle
from platform_core.web_identity import AwsFailure
from platform_core.writer_check import Registry
from platform_core.writer_samples import stamp

POLL_SECONDS = 3
OBJECT_SECONDS = 300
# IAM changes take a few seconds to spread, so our block has to outlast the policy it blocks.
IAM_SECONDS = 15
# The route goes first, so no request reaches a Pod that is going away. Argo CD then removes what it
# deployed, and the last entries are the operator's own helpers.
WORKLOAD = (
    "TargetGroupBinding",
    "Application",
    "Deployment",
    "Service",
    "NetworkPolicy",
    "RoleBinding",
    "Role",
    "ServiceAccount",
)
ADMISSION = ("ValidatingAdmissionPolicyBinding", "ValidatingAdmissionPolicy")
# Role name prefix, then its access policy and our block, in the order in which they may go.
ROLES = {
    "publisher": ("idp-publish-", "ImagePublication", PUBLISHER_BLOCK),
    "identity": ("idp-run-", "ServiceAccess", RUNNER_BLOCK),
}


PATHS = {
    "Application": "/apis/argoproj.io/v1alpha1/namespaces/{namespace}/applications/{name}",
    "TargetGroupBinding": "/apis/elbv2.k8s.aws/v1beta1/namespaces/{namespace}/targetgroupbindings/{name}",
    "Deployment": "/apis/apps/v1/namespaces/{namespace}/deployments/{name}",
    "Service": "/api/v1/namespaces/{namespace}/services/{name}",
    "NetworkPolicy": "/apis/networking.k8s.io/v1/namespaces/{namespace}/networkpolicies/{name}",
    "ServiceAccount": "/api/v1/namespaces/{namespace}/serviceaccounts/{name}",
    "Role": "/apis/rbac.authorization.k8s.io/v1/namespaces/{namespace}/roles/{name}",
    "RoleBinding": "/apis/rbac.authorization.k8s.io/v1/namespaces/{namespace}/rolebindings/{name}",
    "Namespace": "/api/v1/namespaces/{name}",
    "ValidatingAdmissionPolicy": "/apis/admissionregistration.k8s.io/v1/validatingadmissionpolicies/{name}",
    "ValidatingAdmissionPolicyBinding": (
        "/apis/admissionregistration.k8s.io/v1/validatingadmissionpolicybindings/{name}"
    ),
}


class Cluster:
    """Read and delete single objects with the operator's kubectl profile."""

    def get(self, pin):
        return get(pin["kind"], pin["name"], pin["namespace"])

    def delete(self, pin, options):
        # A refusal only means that the object changed after it was read. The next read decides.
        kube(
            ["delete", "--raw", PATHS[pin["kind"]].format(**pin), "-f", "-"],
            value=options,
            name="removal-delete",
            check=False,
        )

    def pods(self, service_id):
        found = kube(
            ["get", "pods", "-n", APPS, "-l", "idp.local/service-id=" + service_id, "-o", "json"],
            name="removal-pods",
        )
        return sorted(row["metadata"]["name"] for row in json.loads(found.stdout)["items"])


class RemovalCatalog:
    """Reserve, look up and record the seven steps of one activated removal."""

    def __init__(self, owner, verifier, operation, plan_sha256):
        self.owner, self.verifier = owner, DeleteVerifier(verifier)
        self.operation, self.plan_sha256 = operation, plan_sha256

    def reserve(self, step):
        with self.owner.connection() as c, c.transaction():
            action = c.execute(
                "SELECT catalog.reserve_delete_step(%s,%s,%s)", (self.operation, step, self.plan_sha256)
            ).fetchone()[0]
            recorded = c.execute(
                "SELECT EXISTS(SELECT 1 FROM catalog.delete_observations WHERE action_id=%s)", (action["id"],)
            ).fetchone()[0]
        return action, recorded

    def admit(self, action, proof):
        return self.verifier.admit(self.operation, action["id"], self.plan_sha256, proof)


class Roots:
    """Destroy one Terraform root at a time under the removal id that owns the claimed lock."""

    def __init__(self, pool, service_id, removal, folder):
        self.pool, self.service_id, self.removal, self.folder = pool, service_id, removal, Path(folder)

    def tracked(self, profile):
        """Count the resources in the newest state version of one root. A missing state is not an empty one."""
        _, backend = selected(profile, self.service_id)
        state = state_snapshot(backend, self.folder, profile + "-now")
        require(state["state_present"] and state["backup_verified"], "removal_state_is_missing_" + profile)
        return state["tracked_resource_count"]

    def destroy(self, profile):
        _, own = selected("service", self.service_id)
        settle(self.pool, own, self.removal, lambda root: paths(root, self.service_id)[0])
        if self.tracked(profile) == 0:
            return
        review = plan(profile, self.service_id, "delete", partial=True)
        result = apply(profile, self.service_id, review["plan_sha256"], removal=self.removal)
        require(result["success"], "removal_destroy_failed_" + profile)


@dataclass
class ServiceRemoval:
    # The reviewed preparation: every object, repository, role and branch that belongs to the service.
    selection: dict
    # Digest and tags of every image that the writer check compared with the admitted builds.
    images: dict
    # Load balancer, target groups and security group, read from the route's saved Terraform state.
    route: dict
    # The names and last change of the GitHub secrets that were set for this service's publisher.
    secrets: dict
    # The preparation's folder is only read. This run writes its own records to the other one.
    prepared: Path
    folder: Path
    catalog: Any
    cluster: Any
    aws: Any
    git: Any
    github: Any
    roots: Any
    # Deletes the reserved Terraform lock object, right before Terraform needs the same object.
    release_lock: Any
    progress: Any = print
    clock: Any = time.monotonic
    sleep: Any = time.sleep

    def run(self):
        """Do the five removing steps. The writers come before them, the separate audit after them."""
        for step in STEPS[1:-1]:
            action, recorded = self.catalog.reserve(step)
            if recorded:
                continue
            self.progress(step + ": removing")
            getattr(self, "remove_" + step.rpartition("_")[0])()
            observed_at = stamp()
            facts, checks = getattr(self, "read_" + step.rpartition("_")[0])()
            self.catalog.admit(action, step_proof(self.folder, step, observed_at, facts, checks))
            self.progress(step + ": recorded")

    # Small helpers. Each one treats only the service's own answer as an absence.

    def pins(self, *kinds):
        """The reviewed objects of these kinds, in this order. The runner's own Job goes with its namespace."""
        rows = [pin for kind in kinds for pin in self.selection["kubernetes"] if pin["kind"] == kind]
        require({pin["kind"] for pin in rows} == set(kinds), "removal_selection_is_incomplete")
        return rows

    def wait(self, condition, reason):
        end = self.clock() + OBJECT_SECONDS
        while not condition():
            require(self.clock() < end, reason)
            self.sleep(POLL_SECONDS)

    def remove_object(self, pin, exact=True):
        """Delete one object and wait until it is gone.

        Every request names the UID and the version that was just read. Sending it again after a
        lost reply therefore cannot hit an object that somebody created later under the same name.
        """

        def gone():
            current = self.cluster.get(pin)
            if current is None:
                return True
            require(current["metadata"]["uid"] == pin["uid"], "removal_object_was_replaced_" + pin["kind"])
            if not current["metadata"].get("deletionTimestamp"):
                known = pin if exact else object_pin(current, pin["kind"], pin["name"], pin["namespace"])
                self.cluster.delete(pin, conditional_delete_options(current, known))
            return False

        self.wait(gone, "removal_object_is_still_there_" + pin["kind"])

    def absent(self, code, *arguments):
        """True only if AWS itself answers that the resource does not exist."""
        try:
            self.aws(list(arguments))
        except AwsFailure as error:
            if error.code == code:
                return True
            raise
        return False

    def role(self, profile):
        return ROLES[profile][0] + self.selection["service_id"].replace("-", "")

    # Git: the branch goes, its history stays.

    def remove_git(self):
        self.git.retire(self.selection["git_parent"])

    def read_git(self):
        refs = self.git.retired_refs()
        bundle = sha256((self.prepared / "service-history.bundle").read_bytes()).hexdigest()
        return {**refs, "bundle_sha256": bundle}, {
            "expected_ref_retired": refs["branch"] is None,
            "git_history_retained": refs["archive"] == self.selection["git_parent"]
            and bundle == self.selection["git_bundle_sha256"],
        }

    # Application: everything in the shared namespaces that serves this one service.

    def remove_application(self):
        for pin in self.pins(*WORKLOAD):
            self.remove_object(pin)
        self.wait(
            lambda: not self.cluster.pods(self.selection["service_id"]), "removal_pods_are_still_running"
        )

    def read_application(self):
        left = {pin["kind"] for pin in self.pins(*WORKLOAD) if self.cluster.get(pin) is not None}
        pods = self.cluster.pods(self.selection["service_id"])
        require(
            left <= {"Application", "Deployment", "Service", "TargetGroupBinding"}, "removal_helpers_left"
        )
        return {"left": sorted(left), "pods": pods}, {
            "application_absent": "Application" not in left,
            "workload_absent": "Deployment" not in left and not pods,
            "service_absent": "Service" not in left,
            "binding_absent": "TargetGroupBinding" not in left,
        }

    # Route: load balancer, both target groups and the security group.

    def remove_route(self):
        self.roots.destroy("routing")

    def read_route(self):
        balancer = self.absent(
            "LoadBalancerNotFound",
            *("elbv2", "describe-load-balancers", "--load-balancer-arns", self.route["load_balancer"]),
        )
        groups = [
            self.absent("TargetGroupNotFound", "elbv2", "describe-target-groups", "--target-group-arns", arn)
            for arn in self.route["target_groups"]
        ]
        firewall = self.absent(
            "InvalidGroup.NotFound",
            *("ec2", "describe-security-groups", "--group-ids", self.route["security_group"]),
        )
        tracked = self.roots.tracked("routing")
        return {**self.route, "tracked_resources": tracked}, {
            "load_balancer_absent": balancer,
            "target_group_absent": len(groups) == 2 and all(groups),
            "route_state_empty": tracked == 0 and firewall,
        }

    # Registry: only images that were compared with the admitted builds, then the repository.

    def repository(self):
        """The service's repository, or None once it is gone. A new one under the same name is refused."""
        name = "idp/services/" + self.selection["service_id"]
        try:
            rows = self.aws(["ecr", "describe-repositories", "--repository-names", name])["repositories"]
        except AwsFailure as error:
            if error.code == "RepositoryNotFoundException":
                return None
            raise
        pin = self.selection["repositories"]["service"]
        require(
            len(rows) == 1
            and rows[0]["repositoryArn"] == pin["arn"]
            and rows[0]["createdAt"] == pin["created_at"],
            "removal_repository_was_replaced",
        )
        return name

    def remove_registry(self):
        if name := self.repository():
            images = Registry(self.aws, self.selection["service_id"]).images()
            require(
                all(self.images.get(digest) == tags for digest, tags in images.items()),
                "removal_found_an_unknown_image",
            )
            if images:
                answer = self.aws(
                    ["ecr", "batch-delete-image", "--repository-name", name, "--image-ids"]
                    + ["imageDigest=" + digest for digest in sorted(images)]
                )
                require(
                    all(row["failureCode"] == "ImageNotFound" for row in answer.get("failures", [])),
                    "removal_image_was_not_deleted",
                )
        self.release_lock()
        self.roots.destroy("service")

    def read_registry(self):
        repository, tracked = self.repository(), self.roots.tracked("service")
        return {"images": self.images, "tracked_resources": tracked}, {
            "repository_absent": repository is None,
            "service_state_empty": tracked == 0,
            # Every image had to match the recorded list before it was deleted.
            "images_reconciled": repository is None and bool(self.images),
        }

    # Identities: runner namespace, admission rules, both roles and the secrets that named them.

    def disarm(self, profile):
        """Empty the role so that Terraform can delete it, without ever allowing it again."""
        role = self.role(profile)
        try:
            current = self.aws(["iam", "get-role", "--role-name", role])["Role"]
        except AwsFailure as error:
            if error.code == "NoSuchEntity":
                return
            raise
        require(
            current["RoleId"] == self.selection["identities"][profile]["role_id"], "removal_role_was_replaced"
        )
        names = self.aws(["iam", "list-role-policies", "--role-name", role])["PolicyNames"]
        _, access, block = ROLES[profile]
        require(set(names) <= {access, block}, "removal_role_has_an_unknown_policy")
        for name in (access, block):
            if name not in names:
                continue
            if name == block:
                self.sleep(IAM_SECONDS)
            # An older answer can still list a policy that is already gone.
            self.absent(
                "NoSuchEntity", "iam", "delete-role-policy", "--role-name", role, "--policy-name", name
            )

    def remove_identities(self):
        for pin in self.pins("Namespace"):
            self.remove_object(pin)
        for pin in self.pins(*ADMISSION):
            # The writer check pointed these rules at its own Jobs, so only their identity is unchanged.
            self.remove_object(pin, exact=False)
        for profile in ROLES:
            self.disarm(profile)
            self.roots.destroy(profile)
        for row in self.github("actions/secrets?per_page=100")["secrets"]:
            if row["name"] in self.secrets:
                require(row["updated_at"] == self.secrets[row["name"]], "removal_secret_was_changed")
                self.github("actions/secrets/" + row["name"], "DELETE")

    def read_identities(self):
        sid = self.selection["service_id"]
        gone, tracked = {}, {}
        for profile in ROLES:
            policy = self.selection["repositories"]["service"]["arn"].split(":")[4]
            boundary = f"arn:aws:iam::{policy}:policy/{self.role(profile)}-boundary"
            gone[profile] = self.absent(
                "NoSuchEntity", "iam", "get-role", "--role-name", self.role(profile)
            ) and self.absent("NoSuchEntity", "iam", "get-policy", "--policy-arn", boundary)
            tracked[profile] = self.roots.tracked(profile)
        namespace = "idp-run-" + sid.replace("-", "")
        associations = self.aws(
            ["eks", "list-pod-identity-associations", "--cluster-name", "idp-development"]
            + ["--namespace", namespace]
        )["associations"]
        left = [
            pin["kind"] for pin in self.pins("Namespace", *ADMISSION) if self.cluster.get(pin) is not None
        ]
        listed = {row["name"] for row in self.github("actions/secrets?per_page=100")["secrets"]}
        require(not listed & set(self.secrets), "removal_secret_is_still_there")
        return {"left": left, "associations": associations, "tracked_resources": tracked}, {
            "publisher_absent": gone["publisher"],
            "runner_absent": gone["identity"],
            "association_absent": associations == [],
            # The Jobs lived in this namespace. It disappears only after everything in it is gone.
            "runner_jobs_absent": "Namespace" not in left,
            "admission_absent": not set(left) & set(ADMISSION),
            "identity_states_empty": set(tracked.values()) == {0},
        }


def step_proof(folder, step, observed_at, facts, checks):
    """Save what was read, then return the short proof that the catalog keeps."""
    require(
        set(checks) == set(CHECKS[step]) and all(value is True for value in checks.values()),
        "removal_is_not_proven_" + step,
    )
    evidence = {"schema": 1, "step": step, "observed_at": observed_at, "facts": facts, "checks": checks}
    durable_save(Path(folder) / (step + ".json"), evidence)
    return {
        "checks": checks,
        "evidence_mode": "aws",
        "observed_at": observed_at,
        "snapshot_sha256": checksum(evidence),
    }


def saved_route(folder):
    """The route's AWS identities, from the state copy that was taken before the removal."""
    state = state_resources(json.loads((Path(folder) / "routing.tfstate").read_text()), "routing")
    return {
        "load_balancer": state["aws_lb.public"]["arn"],
        "target_groups": [state["aws_lb_target_group." + name]["arn"] for name in ("application", "denial")],
        "security_group": state["aws_security_group.frontend"]["id"],
    }
