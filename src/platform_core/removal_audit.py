"""Look for anything that is left of a removed service. This only reads.

The removal asks for every resource by its exact identity. The audit lists everything instead and
searches the lists for the service, so a mistake in one of the two does not hide in the other.
"""

import json
from hashlib import sha256
from pathlib import Path

from platform_core.cloud_delivery import APPS, kube
from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.parallel import together

KINDS = (
    "applications.argoproj.io",
    "targetgroupbindings.elbv2.k8s.aws",
    "namespaces",
    "deployments",
    "replicasets",
    "pods",
    "jobs",
    "services",
    "configmaps",
    "networkpolicies",
    "serviceaccounts",
    "roles",
    "rolebindings",
    "validatingadmissionpolicies",
    "validatingadmissionpolicybindings",
)
LISTS = {
    "repositories": (["ecr", "describe-repositories"], "repositories", "repositoryName"),
    "load_balancers": (["elbv2", "describe-load-balancers"], "LoadBalancers", "LoadBalancerName"),
    "target_groups": (["elbv2", "describe-target-groups"], "TargetGroups", "TargetGroupName"),
    "security_groups": (["ec2", "describe-security-groups"], "SecurityGroups", "GroupName"),
    "roles": (["iam", "list-roles"], "Roles", "RoleName"),
    "policies": (["iam", "list-policies", "--scope", "Local"], "Policies", "PolicyName"),
    "associations": (
        ["eks", "list-pod-identity-associations", "--cluster-name", "idp-development"],
        "associations",
        "namespace",
    ),
}
ROOTS = ("routing", "service", "publisher", "identity")
# These rows describe the present, so the removal itself changes them. Everything else is history.
CURRENT_TABLES = {"services", "outbox"}
# A removal writes its own progress into the request that asked for it. The request itself has to stay.
PROGRESS = {"state", "execution_step", "workflow_run_id", "workflow_namespace", "finished_at", "result"}


# A Secret is found by its label. What is inside stays in the cluster.
SECRETS = (
    '{range .items[*]}{.metadata.name} {.metadata.uid} {.metadata.labels.idp\\.local/service-id}{"\\n"}{end}'
)


def cluster_objects():
    found = kube(["get", ",".join(KINDS), "--all-namespaces", "-o", "json"], name="removal-audit")
    listed = kube(
        ["get", "secrets", "-n", APPS, "-l", "idp.local/service-id", "-o", "jsonpath=" + SECRETS],
        name="removal-audit-secrets",
    )
    secrets = [
        {
            "kind": "Secret",
            "metadata": {
                "name": name,
                "namespace": APPS,
                "uid": uid,
                "labels": {"idp.local/service-id": service},
            },
        }
        for name, uid, service in map(str.split, listed.stdout.splitlines())
    ]
    return json.loads(found.stdout)["items"] + secrets


class RemovalAudit:
    """`objects()` lists everything in the cluster and `read(kind, name, namespace)` returns one object.

    `state(root)` reads the newest state of one Terraform root, its version ids and its lock.
    `catalog()` reads every catalog table, in the form that the preparation saved.
    """

    def __init__(self, selection, prepared, *, aws, github, state, catalog, read, objects=cluster_objects):
        self.selection, self.prepared = selection, Path(prepared)
        self.aws, self.github, self.state = aws, github, state
        self.catalog, self.read, self.objects = catalog, read, objects
        self.service_id = selection["service_id"]
        # Every generated name holds the id itself or at least the first 16 digits of it.
        self.marks = (self.service_id, self.service_id.replace("-", "")[:16])

    def mine(self, *texts):
        return any(mark in text for mark in self.marks for text in texts if isinstance(text, str))

    def listed(self, arguments, key):
        body = self.aws(arguments)
        require(
            not any(body.get(k) for k in ("NextToken", "nextToken", "IsTruncated")),
            "removal_audit_list_is_incomplete",
        )
        return body[key]

    def aws_left(self):
        rows = together(*(lambda q=query: self.listed(q[0], q[1]) for query in LISTS.values()))
        left = {
            kind: sorted(row[name] for row in found if self.mine(row[name]))
            for (kind, (_, _, name)), found in zip(LISTS.items(), rows, strict=True)
        }
        # The tag index forgets slowly. An entry counts unless it names a resource that the lists cover.
        tagged = {
            row["ResourceARN"]
            for row in self.listed(
                ["resourcegroupstaggingapi", "get-resources"]
                + ["--tag-filters", "Key=ServiceId,Values=" + self.service_id],
                "ResourceTagMappingList",
            )
        }
        return {**left, "tagged": sorted(tagged - self.known_arns())}

    def known_arns(self):
        """What the saved states tracked before the removal."""
        found = set()
        for root in ROOTS:
            for row in json.loads((self.prepared / (root + ".tfstate")).read_text())["resources"]:
                # The link between a cluster account and its role has no plain "arn".
                found.update(
                    i["attributes"].get(name) for i in row["instances"] for name in ("arn", "association_arn")
                )
        return found

    def cluster_left(self):
        pinned = {pin["uid"] for pin in self.selection["kubernetes"]}
        names = {(pin["kind"], pin["name"]) for pin in self.selection["kubernetes"]}
        left = []
        for row in self.objects():
            m = row["metadata"]
            if (
                m["uid"] in pinned
                or (row["kind"], m["name"]) in names
                or self.mine(m["name"], m.get("namespace"), *m.get("labels", {}).values())
            ):
                left.append(f"{row['kind']}/{m.get('namespace', '')}/{m['name']}")
        return sorted(left)

    def states_left(self):
        """Every root is empty and unlocked, and every state version from before is still there."""
        states = dict(zip(ROOTS, together(*(lambda r=root: self.state(r) for root in ROOTS)), strict=True))
        busy = [r for r, s in states.items() if s["tracked_resources"] or s["locked"]]
        lost = [
            root
            for root, state in states.items()
            if not {
                row["VersionId"]
                for row in json.loads((self.prepared / (root + "-versions.json")).read_text())["versions"]
            }
            <= set(state["versions"])
        ]
        return busy, lost

    def history_lost(self):
        """Rows about this service that existed before the removal and are missing or different now."""
        before = json.loads((self.prepared / "catalog-before.json").read_text())
        after = self.catalog()
        operations = {r["id"] for r in before["operations"] if r["service_id"] == self.service_id}

        def lasting(row):
            return {k: v for k, v in row.items() if row.get("kind") != "delete" or k not in PROGRESS}

        lost = []
        for table in sorted(set(before) - CURRENT_TABLES):
            found = after.get(table, [])
            if table == "app_databases":
                # The user of the app is locked during its removal, and its row says when. A row that had
                # this time before keeps it, and nothing else may change.
                found = found + [row | {"closed_at": None} for row in found]
            kept = {checksum(lasting(row)) for row in found}
            lost += [
                table
                for row in before[table]
                if (
                    row.get("service_id") == self.service_id
                    or row.get("operation_id") in operations
                    or row.get("id") in operations
                )
                and checksum(lasting(row)) not in kept
            ]
        return lost

    def backups_lost(self):
        expected = {
            "catalog.dump": self.selection["catalog_backup"]["sha256"],
            "service-history.bundle": self.selection["git_bundle_sha256"],
            **{r + ".tfstate": self.selection["state_summaries"][r]["backup_sha256"] for r in ROOTS},
        }
        return [
            name
            for name, digest in expected.items()
            if not (self.prepared / name).exists()
            or sha256((self.prepared / name).read_bytes()).hexdigest() != digest
        ]

    def refs(self):
        branch = self.selection["original_ownership"]["branch"]
        heads = self.github("git/matching-refs/heads/" + branch)
        tags = self.github("git/matching-refs/tags/archive/" + branch)
        return [r["ref"] for r in heads], [r["object"]["sha"] for r in tags]

    def shared_changed(self):
        return [
            pin["kind"] + "/" + pin["name"]
            for pin in self.selection["shared"]
            if (current := self.read(pin["kind"], pin["name"], pin["namespace"])) is None
            or object_pin(current, pin["kind"], pin["name"], pin["namespace"]) != pin
        ]

    def run(self):
        """Return what was found and the three facts that the catalog asks for."""
        aws, objects, (busy, lost), rows, backups, (heads, tags), shared = together(
            self.aws_left,
            self.cluster_left,
            self.states_left,
            self.history_lost,
            self.backups_lost,
            self.refs,
            self.shared_changed,
        )
        facts = {
            "aws_left": aws,
            "cluster_left": objects,
            "roots_not_empty": busy,
            "state_versions_lost": lost,
            "catalog_rows_lost": rows,
            "backups_lost": backups,
            "branch_left": heads,
            "archive": tags,
            "shared_changed": shared,
        }
        return facts, {
            "fresh_full_inventory_matches": not any(aws.values()) and not (objects or busy or heads),
            "history_and_backups_retained": not (lost or rows or backups)
            and tags == [self.selection["git_parent"]],
            "shared_environment_retained": not shared,
        }
