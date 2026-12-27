"""One complete removal and its audit against simulated services that enforce the real order.

A second service and the shared parts live in the same simulated account and must never change.
Nothing here shows how long AWS takes or that it answers the same way.
"""

import json
from copy import deepcopy
from hashlib import sha256

import pytest

from platform_core import service_removal
from platform_core.delete_execution import CHECKS, STEPS
from platform_core.deletion_inventory import checksum, object_pin
from platform_core.publication_fence import POLICY_NAME as PUBLISHER_BLOCK
from platform_core.removal_audit import ROOTS, RemovalAudit
from platform_core.runner_contract import Rejected
from platform_core.runner_fence import POLICY_NAME as RUNNER_BLOCK
from platform_core.service_removal import Roots, ServiceRemoval, saved_route
from platform_core.web_identity import AwsFailure

SID, OTHER = "f4f61d41-83c1-4a7f-a332-28bf685b0797", "0a6ee7ce-07b1-4a0e-8a53-6d6cf1f41b11"
ACCOUNT, PARENT = "111122223333", "b" * 40
BRANCH = "delivery-check-0123456789ab"
IMAGES = {"sha256:" + "1" * 64: ["build-1", "writer-check-7"], "sha256:" + "2" * 64: ["build-2"]}
SECRETS = {"IDP_PUBLISH_ROLE_ARN": "2026-12-01T00:00:00Z", "IDP_PUBLISH_STATE_BUCKET": "2026-12-01T00:00:01Z"}


class Crash(BaseException):
    """Stop the operator at one exact call. No handler in the code under test may swallow it."""


def hexed(sid):
    return sid.replace("-", "")


def arn(kind, name):
    return f"arn:aws:{kind}:us-east-1:{ACCOUNT}:{name}"


def cluster_objects(sid):
    name, route, run = "svc-" + hexed(sid), "route-" + hexed(sid)[:20], "idp-run-" + hexed(sid)
    rows = [
        ("TargetGroupBinding", "idp-apps", route),
        ("Application", "argocd", name),
        ("Deployment", "idp-apps", name),
        ("Service", "idp-apps", name),
        ("NetworkPolicy", "idp-apps", route),
        ("ServiceAccount", "argocd", "idp-app-" + hexed(sid)[-12:]),
        ("Role", "argocd", "idp-app-" + hexed(sid)[-12:]),
        ("RoleBinding", "argocd", "idp-app-" + hexed(sid)[-12:]),
        ("Namespace", None, run),
        ("ValidatingAdmissionPolicy", None, run + "-jobs"),
        ("ValidatingAdmissionPolicyBinding", None, run + "-jobs"),
        ("Job", run, "terraform-" + sid[:8]),
    ]
    return {
        (kind, namespace, name): {
            "kind": kind,
            "metadata": {
                "name": name,
                **({"namespace": namespace} if namespace else {}),
                "uid": f"{kind}-{sid[:8]}",
                "resourceVersion": "1",
                "labels": {"idp.local/service-id": sid},
            },
            "spec": {"for": sid},
        }
        for kind, namespace, name in rows
    }


class World:
    """One account, cluster and GitHub repository. Every outside call is counted and can be the last."""

    def __init__(self, folder):
        self.folder, self.prepared = folder / "removal", folder / "prepared"
        self.prepared.mkdir()
        self.objects = {
            ("Namespace", None, "idp-apps"): {
                "kind": "Namespace",
                "metadata": {"name": "idp-apps", "uid": "shared", "resourceVersion": "1"},
            }
        }
        self.leaving, self.repositories, self.roles, self.policies = {}, {}, {}, set()
        self.route, self.associations, self.states = {}, set(), {}
        for sid in (SID, OTHER):
            self.add_service(sid)
        self.locked, self.lock_released = True, 0
        self.refs = {"refs/heads/" + BRANCH: PARENT, "refs/heads/main": "a" * 40}
        self.secrets = {**SECRETS, "ANOTHER": "2026-01-01T00:00:00Z"}
        self.recorded, self.reserved, self.applied, self.waited = {}, [], [], 0
        self.calls, self.crash = 0, None
        self.selection = self.prepare()
        self.others = self.of(OTHER)
        for name in ("aws", "github", "get", "delete", "pods", "retire", "retired_refs", "destroy"):
            setattr(self, name, self.counted(getattr(self, name)))
        for name in ("tracked", "release_lock", "reserve", "admit"):
            setattr(self, name, self.counted(getattr(self, name)))

    def add_service(self, sid):
        short, repository = hexed(sid), "idp/services/" + sid
        self.objects.update(cluster_objects(sid))
        self.repositories[repository] = {"created": "2026-12-01", "images": deepcopy(IMAGES)}
        for prefix, access, block in service_removal.ROLES.values():
            self.roles[prefix + short] = {"id": "AROA" + prefix + sid[:4], "policies": {access, block}}
            self.policies.add(f"arn:aws:iam::{ACCOUNT}:policy/{prefix}{short}-boundary")
        self.associations.add("idp-run-" + short)
        self.route.update(
            {
                "lb-" + sid: "idp-public-" + short[:20],
                "app-" + sid: "idp-public-" + short[:20],
                "denied-" + sid: "idp-public-deny-" + short[:16],
                "sg-" + sid: "idp-public-" + short[:20],
            }
        )
        self.states.update({(root, sid): 1 for root in ROOTS})

    def of(self, sid):
        """Everything that belongs to one service, to compare later."""
        return deepcopy(
            (
                {k: v for k, v in self.objects.items() if k in cluster_objects(sid)},
                self.repositories.get("idp/services/" + sid),
                {k: v for k, v in self.roles.items() if hexed(sid) in k},
                {p for p in self.policies if hexed(sid) in p},
                {k for k in self.route if sid in k},
                {a for a in self.associations if hexed(sid) in a},
                {k: v for k, v in self.states.items() if sid in k},
            )
        )

    def prepare(self):
        """What the read-only preparation saved before the removal was requested."""
        attributes = {
            "aws_lb.public": {"arn": "lb-" + SID},
            "aws_lb_target_group.application": {"arn": "app-" + SID},
            "aws_lb_target_group.denial": {"arn": "denied-" + SID},
            "aws_security_group.frontend": {"id": "sg-" + SID, "arn": "sg-arn"},
            "aws_lb_listener.http": {"arn": "listener"},
            "aws_vpc_security_group_ingress_rule.http": {},
            "aws_vpc_security_group_ingress_rule.application": {},
            "aws_vpc_security_group_egress_rule.application": {},
        }
        # The only tagged resource whose saved state has no plain "arn".
        linked = {"aws_eks_pod_identity_association.runner": {"association_arn": "association-" + SID}}
        files = {"catalog.dump": "dump", "service-history.bundle": "bundle"}
        for root in ROOTS:
            rows = {"routing": attributes, "identity": linked}.get(root, {})
            files[root + ".tfstate"] = json.dumps(
                {
                    "version": 4,
                    "serial": 1,
                    "lineage": root,
                    "resources": [
                        {
                            "mode": "managed",
                            "type": address.split(".")[0],
                            "name": address.split(".")[1],
                            "instances": [{"attributes": values}],
                        }
                        for address, values in rows.items()
                    ],
                }
            )
            files[root + "-versions.json"] = json.dumps({"versions": [{"VersionId": root + "-1"}]})
        self.catalog = {
            "services": [{"id": SID, "generation": 2}],
            "operations": [{"id": "create", "service_id": SID}, {"id": "other", "service_id": OTHER}],
            "build_results": [
                {"operation_id": "create", "digest": 1},
                {"operation_id": "other", "digest": 2},
            ],
        }
        files["catalog-before.json"] = json.dumps(self.catalog)
        for name, text in files.items():
            (self.prepared / name).write_text(text)
        digest = {name: sha256(text.encode()).hexdigest() for name, text in files.items()}

        def pin(value):
            m = value["metadata"]
            return object_pin(value, value["kind"], m["name"], m.get("namespace"))

        return {
            "service_id": SID,
            "kubernetes": [pin(v) for k, v in self.objects.items() if k in cluster_objects(SID)],
            "shared": [pin(self.objects["Namespace", None, "idp-apps"])],
            "repositories": {
                "service": {
                    "arn": arn("ecr", "repository/idp/services/" + SID),
                    "created_at": "2026-12-01",
                }
            },
            "identities": {
                profile: {"role_id": self.roles[prefix + hexed(SID)]["id"]}
                for profile, (prefix, *_) in service_removal.ROLES.items()
            },
            "git_parent": PARENT,
            "git_bundle_sha256": digest["service-history.bundle"],
            "catalog_backup": {"sha256": digest["catalog.dump"]},
            "state_summaries": {r: {"backup_sha256": digest[r + ".tfstate"]} for r in ROOTS},
            "original_ownership": {"branch": BRANCH},
        }

    def counted(self, function):
        def wrapper(*args, **kwargs):
            self.calls += 1
            number = self.calls
            if self.crash == (number, "before"):
                raise Crash(number)
            try:
                return function(*args, **kwargs)
            finally:
                for prefix, access, block in service_removal.ROLES.values():
                    policies = self.roles.get(prefix + hexed(SID), {"policies": ()})["policies"]
                    assert access not in policies or block in policies, "a blocked role could write again"
                if self.crash == (number, "after"):
                    raise Crash(number)

        return wrapper

    # Kubernetes. A deleted object stays visible for a moment, and Argo CD removes what it deployed.
    def key(self, pin):
        return pin["kind"], pin["namespace"], pin["name"]

    def get(self, pin):
        key = self.key(pin)
        if key in self.leaving:
            self.leaving[key] -= 1
            if self.leaving[key] == 0:
                del self.leaving[key], self.objects[key]
        return deepcopy(self.objects.get(key))

    def delete(self, pin, options):
        current = self.objects.get(self.key(pin))
        m = current["metadata"] if current else {}
        if options["preconditions"] != {k: m.get(k) for k in ("uid", "resourceVersion")}:
            return
        targets = [self.key(pin)]
        if pin["kind"] == "Application":
            targets += [(k, "idp-apps", pin["name"]) for k in ("Deployment", "Service")]
        if pin["kind"] == "Namespace":
            targets += [k for k in self.objects if k[1] == pin["name"]]
        for key in targets:
            if key in self.objects:
                self.objects[key]["metadata"]["deletionTimestamp"] = "now"
                self.leaving[key] = 2
                if key[0] == "Job":
                    del self.objects[key], self.leaving[key]

    def pods(self, sid):
        return ["pod"] if ("Deployment", "idp-apps", "svc-" + hexed(sid)) in self.objects else []

    # Git and GitHub.
    def retired_refs(self):
        return {
            "branch": self.refs.get("refs/heads/" + BRANCH),
            "archive": self.refs.get("refs/tags/archive/" + BRANCH),
        }

    def retire(self, parent):
        if self.refs.get("refs/heads/" + BRANCH) == parent:
            self.refs["refs/tags/archive/" + BRANCH] = self.refs.pop("refs/heads/" + BRANCH)

    def github(self, path, method="GET"):
        if path.startswith("git/matching-refs/"):
            wanted = "refs/" + path.removeprefix("git/matching-refs/")
            return [{"ref": k, "object": {"sha": v}} for k, v in self.refs.items() if k.startswith(wanted)]
        if method == "DELETE":
            del self.secrets[path.rpartition("/")[2]]
            return {}
        rows = [{"name": k, "updated_at": v} for k, v in self.secrets.items()]
        return {"total_count": len(rows), "secrets": rows}

    # AWS. Each delete refuses what the real service refuses.
    def aws(self, args):
        command, options = tuple(args[:2]), dict(zip(args[2::2], args[3::2], strict=False))
        if command == ("ecr", "describe-repositories"):
            wanted = options.get("--repository-names")
            if wanted and wanted not in self.repositories:
                raise AwsFailure("RepositoryNotFoundException")
            return {
                "repositories": [
                    {
                        "repositoryName": n,
                        "repositoryArn": arn("ecr", "repository/" + n),
                        "createdAt": r["created"],
                    }
                    for n, r in self.repositories.items()
                    if wanted in (None, n)
                ]
            }
        if command == ("ecr", "describe-images"):
            images = self.repositories[options["--repository-name"]]["images"]
            return {"imageDetails": [{"imageDigest": d, "imageTags": t} for d, t in images.items()]}
        if command == ("ecr", "batch-delete-image"):
            images = self.repositories[options["--repository-name"]]["images"]
            for value in args[args.index("--image-ids") + 1 :]:
                images.pop(value.removeprefix("imageDigest="))
            return {}
        if command == ("elbv2", "describe-load-balancers"):
            return {"LoadBalancers": self.routed("lb-", options, "--load-balancer-arns", "LoadBalancer")}
        if command == ("elbv2", "describe-target-groups"):
            return {
                "TargetGroups": self.routed(
                    ("app-", "denied-"), options, "--target-group-arns", "TargetGroup"
                )
            }
        if command == ("ec2", "describe-security-groups"):
            if options.get("--group-ids") not in (None, *self.route):
                raise AwsFailure("InvalidGroup.NotFound")
            return {
                "SecurityGroups": [{"GroupName": n} for k, n in self.route.items() if k.startswith("sg-")]
            }
        if command == ("iam", "list-roles"):
            return {"Roles": [{"RoleName": name} for name in self.roles], "IsTruncated": False}
        if command == ("iam", "list-policies"):
            return {"Policies": [{"PolicyName": p.rpartition("/")[2]} for p in self.policies]}
        if command == ("iam", "get-policy"):
            if options["--policy-arn"] not in self.policies:
                raise AwsFailure("NoSuchEntity")
            return {}
        if command[0] == "iam":
            role = self.roles.get(options["--role-name"])
            if role is None:
                raise AwsFailure("NoSuchEntity")
            if command[1] == "get-role":
                return {"Role": {"RoleId": role["id"]}}
            if command[1] == "list-role-policies":
                return {"PolicyNames": sorted(role["policies"])}
            if options["--policy-name"] not in role["policies"]:
                raise AwsFailure("NoSuchEntity")
            role["policies"].remove(options["--policy-name"])
            return {}
        if command == ("eks", "list-pod-identity-associations"):
            namespace = options.get("--namespace")
            return {"associations": [{"namespace": a} for a in self.associations if namespace in (None, a)]}
        assert command == ("resourcegroupstaggingapi", "get-resources")
        # The real index still lists deleted resources for a while.
        return {"ResourceTagMappingList": [{"ResourceARN": a} for a in self.tagged]}

    tagged = ("lb-" + SID, "app-" + SID, "association-" + SID)

    def routed(self, prefix, options, key, kind):
        wanted = options.get(key)
        if wanted and wanted not in self.route:
            raise AwsFailure(kind + "NotFound")
        return [
            {kind + "Name": n} for k, n in self.route.items() if k.startswith(prefix) and wanted in (None, k)
        ]

    # Terraform. A destroy fails for the same reasons as the real one.
    def tracked(self, root):
        return self.states[root, SID]

    def destroy(self, root):
        if self.states[root, SID] == 0:
            return
        short = hexed(SID)
        if root == "routing":
            assert ("TargetGroupBinding", "idp-apps", "route-" + short[:20]) not in self.objects
            for key in [k for k in self.route if SID in k]:
                del self.route[key]
        elif root == "service":
            assert not self.locked and not self.repositories["idp/services/" + SID]["images"]
            del self.repositories["idp/services/" + SID]
        else:
            assert ("Namespace", None, "idp-run-" + short) not in self.objects
            assert "idp/services/" + SID not in self.repositories
            role = service_removal.ROLES[root][0] + short
            assert not self.roles.pop(role)["policies"]
            self.policies.remove(f"arn:aws:iam::{ACCOUNT}:policy/{role}-boundary")
            if root == "identity":
                self.associations.remove(role)
        self.states[root, SID] = 0
        self.applied.append(root)

    def release_lock(self):
        assert self.reserved[-1] == "registry_removed"
        self.lock_released += self.locked
        self.locked = False

    # The catalog keeps the order and accepts one proof for each step.
    def reserve(self, step):
        position = STEPS.index(step)
        assert all(s in self.recorded for s in STEPS[1:position])
        if step not in self.reserved:
            self.reserved.append(step)
        return step, step in self.recorded

    def admit(self, step, proof):
        assert step not in self.recorded
        assert set(proof) == {"checks", "evidence_mode", "observed_at", "snapshot_sha256"}
        assert set(proof["checks"]) == set(CHECKS[step]) and set(proof["checks"].values()) == {True}
        self.recorded[step] = proof

    def pause(self, seconds):
        self.waited += seconds

    def removal(self):
        return ServiceRemoval(
            selection=self.selection,
            images=IMAGES,
            route=saved_route(self.prepared),
            secrets=SECRETS,
            prepared=self.prepared,
            folder=self.folder,
            catalog=self,
            cluster=self,
            aws=self.aws,
            git=self,
            github=self.github,
            roots=self,
            release_lock=self.release_lock,
            progress=lambda _: None,
            clock=lambda: self.waited,
            sleep=self.pause,
        )

    def audit(self):
        return RemovalAudit(
            self.selection,
            self.prepared,
            aws=self.aws,
            github=self.github,
            state=lambda root: {
                "tracked_resources": self.states[root, SID],
                "versions": [root + "-1", root + "-2"],
                "locked": root == "service" and self.locked,
            },
            catalog=lambda: self.catalog,
            read=lambda kind, name, namespace: self.objects.get((kind, namespace, name)),
            objects=lambda: list(self.objects.values()),
        ).run()


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def finished(world):
    assert list(world.recorded) == list(STEPS[1:-1])
    assert world.of(SID) == ({}, None, {}, set(), set(), set(), {(r, SID): 0 for r in ROOTS})
    assert world.of(OTHER) == world.others
    assert sorted(world.applied) == sorted(ROOTS) and world.lock_released == 1
    assert world.refs == {"refs/heads/main": "a" * 40, "refs/tags/archive/" + BRANCH: PARENT}
    assert world.secrets == {"ANOTHER": "2026-01-01T00:00:00Z"}
    for step, proof in world.recorded.items():
        evidence = json.loads((world.folder / (step + ".json")).read_text())
        assert (
            checksum(evidence) == proof["snapshot_sha256"] and evidence["observed_at"] == proof["observed_at"]
        )


def test_one_run_removes_only_this_service_in_the_recorded_order(world):
    world.removal().run()
    finished(world)
    assert world.applied == ["routing", "service", "publisher", "identity"]
    # A finished removal can be started again and does nothing.
    before = deepcopy(world.recorded)
    world.removal().run()
    assert world.recorded == before


# One complete run makes this many outside calls.
CALLS = 99


@pytest.mark.parametrize("moment", ["before", "after"])
@pytest.mark.parametrize("number", range(1, CALLS + 1))
def test_a_run_that_stops_at_any_call_can_be_started_again(world, number, moment):
    world.crash = (number, moment)
    with pytest.raises(Crash):
        world.removal().run()
    world.crash = None
    world.removal().run()
    finished(world)


def test_the_number_of_outside_calls_is_covered(world):
    world.removal().run()
    assert world.calls == CALLS


def stop(world, reason):
    before = world.of(OTHER)
    with pytest.raises(Rejected, match=reason):
        world.removal().run()
    assert world.of(OTHER) == before


def change(world, kind, **metadata):
    next(v for k, v in world.objects.items() if k[0] == kind and SID[:8] in v["metadata"]["uid"])[
        "metadata"
    ].update(metadata)


@pytest.mark.parametrize(
    "fault,reason,steps",
    [
        ("branch_moved", "removal_is_not_proven_git_retired", 0),
        ("bundle_changed", "removal_is_not_proven_git_retired", 0),
        ("object_replaced", "removal_object_was_replaced_Deployment", 1),
        ("object_changed", "delete_inventory_object_definition_changed", 1),
        ("object_stays", "removal_object_is_still_there_TargetGroupBinding", 1),
        ("route_left", "removal_is_not_proven_route_removed", 2),
        ("firewall_left", "removal_is_not_proven_route_removed", 2),
        ("repository_replaced", "removal_repository_was_replaced", 3),
        ("unknown_image", "removal_found_an_unknown_image", 3),
        ("moved_tag", "removal_found_an_unknown_image", 3),
        ("role_replaced", "removal_role_was_replaced", 4),
        ("unknown_policy", "removal_role_has_an_unknown_policy", 4),
        ("rules_replaced", "removal_object_was_replaced_ValidatingAdmissionPolicy", 4),
        ("secret_changed", "removal_secret_was_changed", 4),
    ],
)
def test_anything_unexpected_stops_the_run_and_is_left_alone(world, fault, reason, steps):
    short, repository = hexed(SID), world.repositories["idp/services/" + SID]
    if fault == "branch_moved":
        world.refs["refs/heads/" + BRANCH] = "c" * 40
    elif fault == "bundle_changed":
        (world.prepared / "service-history.bundle").write_text("another")
    elif fault == "object_replaced":
        change(world, "Deployment", uid="new-" + SID[:8])
    elif fault == "object_changed":
        change(world, "TargetGroupBinding", labels={"idp.local/service-id": OTHER})
    elif fault == "object_stays":
        world.delete = lambda pin, options: None
    elif fault in {"route_left", "firewall_left"}:
        destroy, left = world.destroy, ("lb-" if fault == "route_left" else "sg-") + SID

        def incomplete(root):
            destroy(root)
            world.route[left] = "still-there"

        world.destroy = incomplete
    elif fault == "repository_replaced":
        repository["created"] = "2026-12-24"
    elif fault == "unknown_image":
        repository["images"]["sha256:" + "9" * 64] = ["pushed-later"]
    elif fault == "moved_tag":
        repository["images"]["sha256:" + "2" * 64] = ["build-1"]
    elif fault == "role_replaced":
        world.roles["idp-publish-" + short]["id"] = "AROANEW"
    elif fault == "unknown_policy":
        world.roles["idp-run-" + short]["policies"].add("AddedByHand")
    elif fault == "rules_replaced":
        change(world, "ValidatingAdmissionPolicy", uid="new-" + SID[:8])
    elif fault == "secret_changed":
        world.secrets["IDP_PUBLISH_ROLE_ARN"] = "2026-12-24T00:00:00Z"
    kept = deepcopy((repository, world.roles, world.secrets))
    stop(world, reason)
    assert len(world.recorded) == steps
    if fault in {"repository_replaced", "unknown_image", "moved_tag"}:
        assert (repository, world.roles, world.secrets) == kept and world.locked


def test_a_changed_admission_rule_with_the_same_identity_is_expected(world):
    # The writer check points these rules at its own Jobs.
    for kind in service_removal.ADMISSION:
        next(v for k, v in world.objects.items() if k[0] == kind and SID[:8] in v["metadata"]["uid"])[
            "spec"
        ] = {"for": "the writer check"}
    world.removal().run()
    finished(world)


def test_the_block_outlasts_the_access_policy(world):
    removed = []
    aws = world.aws

    def watch(args):
        if args[1] == "delete-role-policy":
            removed.append((args[-1], world.waited))
        return aws(args)

    world.aws = watch
    world.removal().run()
    for access, block in [("ImagePublication", PUBLISHER_BLOCK), ("ServiceAccess", RUNNER_BLOCK)]:
        times = dict(removed)
        assert times[block] - times[access] >= service_removal.IAM_SECONDS


@pytest.fixture
def launcher(monkeypatch, tmp_path):
    """The real Roots class with the operator's Terraform commands replaced."""
    log, state = [], {"state_present": True, "backup_verified": True, "tracked_resource_count": 3}
    answers = {"success": True}
    monkeypatch.setattr(service_removal, "selected", lambda root, sid: ({}, {"key": root + "/" + sid}))
    monkeypatch.setattr(service_removal, "paths", lambda root, sid: (tmp_path / root, None))
    monkeypatch.setattr(service_removal, "state_snapshot", lambda backend, folder, label: dict(state))
    monkeypatch.setattr(
        service_removal,
        "settle",
        lambda pool, backend, removal, folder: log.append((backend["key"], removal)),
    )

    def plan(root, sid, mode, *, partial):
        log.append(("plan", root, mode, partial))
        return {"plan_sha256": "f" * 64}

    def apply(root, sid, checksum, *, removal):
        log.append(("apply", root, checksum, removal))
        return dict(answers)

    monkeypatch.setattr(service_removal, "plan", plan)
    monkeypatch.setattr(service_removal, "apply", apply)
    return Roots(None, SID, "removal", tmp_path), log, state, answers


def test_a_root_is_settled_planned_and_applied_under_the_removal_id(launcher):
    roots, log, state, answers = launcher
    roots.destroy("routing")
    assert log == [
        ("service/" + SID, "removal"),
        ("plan", "routing", "delete", True),
        ("apply", "routing", "f" * 64, "removal"),
    ]
    answers["success"] = False
    with pytest.raises(Rejected, match="removal_destroy_failed_routing"):
        roots.destroy("routing")


def test_an_empty_root_is_not_planned_but_a_missing_state_is_refused(launcher):
    roots, log, state, _ = launcher
    state["tracked_resource_count"] = 0
    roots.destroy("service")
    assert log == [("service/" + SID, "removal")]
    state["state_present"] = False
    with pytest.raises(Rejected, match="removal_state_is_missing_service"):
        roots.destroy("service")


def test_every_kind_is_deleted_by_its_own_path_with_the_precondition(monkeypatch):
    sent = []
    monkeypatch.setattr(service_removal, "kube", lambda args, **options: sent.append((args, options)))
    for (kind, namespace, name), value in cluster_objects(SID).items():
        if kind == "Job":
            continue
        pin = object_pin(value, kind, name, namespace)
        service_removal.Cluster().delete(pin, service_removal.conditional_delete_options(value, pin))
        args, options = sent.pop()
        assert args[:2] == ["delete", "--raw"] and args[3:] == ["-f", "-"] and options["check"] is False
        assert args[2].endswith("/" + name) and ("/namespaces/" + str(namespace) + "/" in args[2]) == bool(
            namespace
        )
        assert options["value"]["preconditions"] == {
            "uid": value["metadata"]["uid"],
            "resourceVersion": "1",
        }


# The audit. It has to find each kind of leftover on its own.


@pytest.fixture
def removed(world):
    world.removal().run()
    return world


def test_the_audit_accepts_a_finished_removal_and_ignores_other_services(removed):
    facts, checks = removed.audit()
    assert set(checks) == set(CHECKS["absence_verified"]) and all(checks.values()), facts
    assert facts["archive"] == [PARENT]


def test_the_audit_sees_everything_before_the_removal(world):
    facts, checks = world.audit()
    assert checks["fresh_full_inventory_matches"] is False
    assert all(facts["aws_left"][kind] for kind in facts["aws_left"] if kind != "tagged")
    assert len(facts["cluster_left"]) == len(cluster_objects(SID))
    assert facts["roots_not_empty"] == list(ROOTS) and facts["branch_left"]


@pytest.mark.parametrize(
    "left,fact,check",
    [
        ("repository", "aws_left", "fresh_full_inventory_matches"),
        ("route", "aws_left", "fresh_full_inventory_matches"),
        ("role", "aws_left", "fresh_full_inventory_matches"),
        ("policy", "aws_left", "fresh_full_inventory_matches"),
        ("association", "aws_left", "fresh_full_inventory_matches"),
        ("unknown_tagged", "aws_left", "fresh_full_inventory_matches"),
        ("pod", "cluster_left", "fresh_full_inventory_matches"),
        ("renamed_object", "cluster_left", "fresh_full_inventory_matches"),
        ("state", "roots_not_empty", "fresh_full_inventory_matches"),
        ("lock", "roots_not_empty", "fresh_full_inventory_matches"),
        ("branch", "branch_left", "fresh_full_inventory_matches"),
        ("state_version", "state_versions_lost", "history_and_backups_retained"),
        ("catalog_row", "catalog_rows_lost", "history_and_backups_retained"),
        ("backup", "backups_lost", "history_and_backups_retained"),
        ("archive", "archive", "history_and_backups_retained"),
        ("shared", "shared_changed", "shared_environment_retained"),
    ],
)
def test_the_audit_finds_every_kind_of_leftover(removed, left, fact, check):
    world, short = removed, hexed(SID)
    if left == "repository":
        world.repositories["idp/services/" + SID] = {"created": "now", "images": {}}
    elif left == "route":
        world.route["app-new"] = "idp-public-deny-" + short[:16]
    elif left == "role":
        world.roles["idp-run-" + short] = {"id": "AROA", "policies": set()}
    elif left == "policy":
        world.policies.add(f"arn:aws:iam::{ACCOUNT}:policy/idp-run-{short}-boundary")
    elif left == "association":
        world.associations.add("idp-run-" + short)
    elif left == "unknown_tagged":
        world.tagged = (*world.tagged, "arn:aws:lambda:us-east-1:1:function:x")
    elif left == "pod":
        world.objects["Pod", "idp-apps", "x"] = {
            "kind": "Pod",
            "metadata": {
                "name": "x",
                "namespace": "idp-apps",
                "uid": "x",
                "labels": {"idp.local/service-id": SID},
            },
        }
    elif left == "renamed_object":
        world.objects["ConfigMap", "argocd", "x"] = {
            "kind": "ConfigMap",
            "metadata": {"name": "x-" + short, "namespace": "argocd", "uid": "x"},
        }
    elif left == "state":
        world.states["identity", SID] = 1
    elif left == "lock":
        world.locked = True
    elif left == "branch":
        world.refs["refs/heads/" + BRANCH] = PARENT
    elif left == "state_version":
        (world.prepared / "routing-versions.json").write_text('{"versions": [{"VersionId": "lost"}]}')
    elif left == "catalog_row":
        world.catalog["build_results"] = world.catalog["build_results"][1:]
    elif left == "backup":
        (world.prepared / "catalog.dump").unlink()
    elif left == "archive":
        world.refs["refs/tags/archive/" + BRANCH] = "c" * 40
    elif left == "shared":
        world.objects["Namespace", None, "idp-apps"]["metadata"]["uid"] = "recreated"
    facts, checks = world.audit()
    assert facts[fact] and [name for name, value in checks.items() if not value] == [check]


def test_the_audit_lets_the_removal_lock_the_user_of_the_app(removed):
    """On AWS it took the locked user of a deleted app for a lost record, and the deletion could not end."""
    open_row = {"operation_id": "o-2", "service_id": SID, "database_id": OTHER, "closed_at": None}
    closed = open_row | {"closed_at": "2026-12-27T06:35:47+00:00"}
    earlier = open_row | {"operation_id": "o-1", "closed_at": "2026-12-27T06:21:18+00:00"}
    path = removed.prepared / "catalog-before.json"
    path.write_text(json.dumps(json.loads(path.read_text()) | {"app_databases": [open_row, earlier]}))
    for after, lost in (
        ([closed, earlier], 0),
        ([open_row, earlier], 0),
        ([closed], 1),
        ([earlier], 1),
        ([closed | {"database_id": SID}, earlier], 1),
        ([closed, earlier | {"closed_at": "2026-12-27T07:00:00+00:00"}], 1),
        ([closed, earlier | {"closed_at": None}], 1),
    ):
        removed.catalog["app_databases"] = after
        facts, checks = removed.audit()
        assert facts["catalog_rows_lost"] == ["app_databases"] * lost
        assert checks["history_and_backups_retained"] is (lost == 0)


def test_the_audit_refuses_an_incomplete_list(removed):
    aws = removed.aws
    removed.aws = lambda args: {**aws(args), "NextToken": "more"}
    with pytest.raises(Rejected, match="removal_audit_list_is_incomplete"):
        removed.audit()


def test_a_secret_that_somebody_forgot_is_found_by_its_label(monkeypatch):
    from types import SimpleNamespace

    from platform_core import removal_audit

    asked = []

    def kube(arguments, **_):
        asked.append(arguments)
        listed = f"database-1 u-1 {SID}\ndatabase-2 u-2 {OTHER}\n"
        return SimpleNamespace(stdout=listed if "secrets" in arguments else '{"items": []}')

    monkeypatch.setattr(removal_audit, "kube", kube)
    audit = object.__new__(removal_audit.RemovalAudit)
    audit.selection, audit.objects = {"kubernetes": []}, removal_audit.cluster_objects
    audit.marks = (SID, SID.replace("-", "")[:16])
    assert audit.cluster_left() == ["Secret/idp-apps/database-1"]
    # What is inside of a Secret is never asked for.
    [query] = [arguments[-1] for arguments in asked if "secrets" in arguments]
    assert query.startswith("jsonpath=") and ".data" not in query
