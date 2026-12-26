"""Read-only ownership checks used before selecting any external deletion action."""

import hashlib
import json
import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

from platform_core.runner_contract import Rejected

STATE_ADDRESSES = {
    "service": {"aws_ecr_repository.service"},
    "auxiliary": {"aws_ecr_repository.service"},
    "publisher": {"aws_iam_policy.boundary", "aws_iam_role.publisher", "aws_iam_role_policy.access"},
    "identity": {
        "aws_iam_policy.boundary",
        "aws_iam_role.runner",
        "aws_iam_role_policy.access",
        "aws_eks_pod_identity_association.runner",
    },
    "routing": {
        "aws_security_group.frontend",
        "aws_vpc_security_group_ingress_rule.http",
        "aws_vpc_security_group_ingress_rule.application",
        "aws_vpc_security_group_egress_rule.application",
        "aws_lb.public",
        "aws_lb_target_group.application",
        "aws_lb_target_group.denial",
        "aws_lb_listener.http",
    },
}


def checksum(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def require(condition, code):
    if not condition:
        raise Rejected(code)


def retained_scope(journal):
    """A service can be removed once its creation, or its last release, was verified."""
    for key in ("service_id", "denied_service_id", "operation_id", "create_operation_id"):
        value = journal.get(key)
        try:
            canonical = isinstance(value, str) and str(UUID(value)) == value
        except ValueError:
            canonical = False
        require(canonical, "delete_inventory_identifiers")
    require(journal["service_id"] != journal["denied_service_id"], "delete_inventory_auxiliary_scope")
    generation = journal.get("generation")
    require(
        (journal["operation_id"] == journal["create_operation_id"]) == (generation == 1),
        "delete_inventory_prior_operations",
    )
    require(
        journal.get("create_verified") is True
        and type(generation) is int
        and generation >= 1
        and (generation == 1 or journal.get("release_verified") is True)
        and journal.get("completed") is False
        and not journal.get("dispatch_pending")
        and not journal.get("git_writer_unresolved"),
        "delete_inventory_retained_release_required",
    )


def state_resources(state, profile):
    require(profile in STATE_ADDRESSES and state.get("version") == 4, "delete_inventory_state_format")
    require(
        type(state.get("serial")) is int and bool(state.get("lineage")), "delete_inventory_state_identity"
    )
    result = {}
    for row in state.get("resources", []):
        if row.get("mode") != "managed":
            continue
        address = row["type"] + "." + row["name"]
        require(not row.get("module") and address not in result, "delete_inventory_state_duplicate")
        instances = row.get("instances", [])
        require(
            len(instances) == 1
            and "index_key" not in instances[0]
            and "deposed" not in instances[0]
            and instances[0].get("status") != "tainted",
            "delete_inventory_state_instance",
        )
        result[address] = instances[0]["attributes"]
    require(set(result) == STATE_ADDRESSES[profile], "delete_inventory_state_scope")
    return result


# Notes that tools keep on an object for themselves. The load balancer controller renews its own regularly.
NOTES = {
    "kubectl.kubernetes.io/last-applied-configuration",
    "elbv2.k8s.aws/checkpoint",
    "elbv2.k8s.aws/checkpoint-timestamp",
}


def object_pin(value, kind, name, namespace, uid=None):
    require(isinstance(value, dict), "delete_inventory_object_missing")
    m = value.get("metadata", {})
    require(
        value.get("kind") == kind
        and m.get("name") == name
        and m.get("namespace") == namespace
        and bool(m.get("uid"))
        and bool(m.get("resourceVersion"))
        and not m.get("deletionTimestamp")
        and (uid is None or m["uid"] == uid),
        "delete_inventory_object_incarnation",
    )
    # Ignore changing controller status and server bookkeeping, but retain authority/spec changes.
    body = {k: v for k, v in value.items() if k not in {"metadata", "status"}}
    body["metadata"] = {k: m[k] for k in ("labels", "ownerReferences", "finalizers") if k in m}
    body["metadata"]["annotations"] = {k: v for k, v in m.get("annotations", {}).items() if k not in NOTES}
    return {
        "kind": kind,
        "name": name,
        "namespace": namespace,
        "uid": m["uid"],
        "definition_sha256": checksum(body),
    }


def conditional_delete_options(current, selected):
    """Produce a UID/version precondition only after a fresh unchanged-definition readback."""
    actual = object_pin(current, selected["kind"], selected["name"], selected["namespace"], selected["uid"])
    require(actual == selected, "delete_inventory_object_definition_changed")
    return {
        "apiVersion": "v1",
        "kind": "DeleteOptions",
        "preconditions": {"uid": selected["uid"], "resourceVersion": current["metadata"]["resourceVersion"]},
    }


def network_policy_pin(current, expected):
    """The service selector lives in spec; ownership uses the existing delivery owner label."""

    def spec(value):
        result = dict(value.get("spec", {}))
        # Kubernetes omits empty optional rule lists. policyTypes still fixes deny semantics.
        for field in ("ingress", "egress"):
            if not result.get(field):
                result.pop(field, None)
        return result

    metadata = expected["metadata"]
    require(
        isinstance(current, dict)
        and current.get("metadata", {}).get("labels", {}).get("idp.local/owner")
        == metadata["labels"]["idp.local/owner"]
        and spec(current) == spec(expected),
        "delete_preparation_network_owner_or_spec",
    )
    return object_pin(current, "NetworkPolicy", metadata["name"], metadata["namespace"])


def closed_builds(connection, service_id):
    """The builds of releases that were closed, as pairs of generation and run."""
    return {
        (generation, run)
        for generation, run in connection.execute(
            "SELECT b.generation,b.run_id FROM catalog.build_requests b "
            "JOIN catalog.operations o ON o.id=b.operation_id WHERE b.service_id=%s "
            "AND o.kind='release' AND o.state='failed' AND b.run_id IS NOT NULL",
            (service_id,),
        ).fetchall()
    }


def of_verified_builds(images, closed):
    """Leave out what a closed release left behind. The only tag of such an image names its build."""

    def leftover(tags):
        found = re.fullmatch(r"g([0-9]+)-[0-9a-f]{12}-r([0-9]+)-a[0-9]+", tags[0]) if len(tags) == 1 else None
        return found is not None and (int(found[1]), found[2]) in closed

    return {digest: tags for digest, tags in images.items() if not leftover(tags)}


def image_inventory(response, expected, closed=frozenset()):
    require(
        not response.get("nextToken") and not response.get("NextToken"), "delete_inventory_images_incomplete"
    )
    observed = {}
    for image in response.get("imageDetails", []):
        digest, tags = image.get("imageDigest"), image.get("imageTags", [])
        require(
            isinstance(digest, str)
            and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
            and digest not in observed
            and isinstance(tags, list),
            "delete_inventory_image_identity",
        )
        observed[digest] = sorted(tags)
    require(
        of_verified_builds(observed, closed) == {k: sorted(v) for k, v in expected.items()},
        "delete_inventory_unreconciled_images",
    )
    return observed


def repository_pin(repository, tags, sid, arn, created):
    require(
        repository.get("repositoryName") == "idp/services/" + sid
        and repository.get("repositoryArn") == arn
        and repository.get("createdAt") == created
        and repository.get("imageTagMutability") == "IMMUTABLE"
        and repository.get("encryptionConfiguration", {}).get("encryptionType") == "AES256"
        and {t["Key"]: t["Value"] for t in tags}
        == {"Project": "idp", "ServiceId": sid, "ManagedBy": "terraform"},
        "delete_inventory_repository_incarnation_or_owner",
    )
    return {"arn": arn, "created_at": created}


def publication_runs(runs, recorded, repository_id):
    by_id = {}
    for run in runs:
        require(run["id"] not in by_id, "delete_inventory_duplicate_run")
        require(
            str(run["repository"]["id"]) == repository_id
            and str(run["head_repository"]["id"]) == repository_id
            and run["path"] == ".github/workflows/publish.yml",
            "delete_inventory_foreign_run",
        )
        require(run["status"] == "completed", "delete_inventory_publication_still_active")
        by_id[run["id"]] = run
    require(set(recorded).issubset(by_id), "delete_inventory_recorded_run_missing")


def catalog_boundary(rows, journal, previous):
    """The operator's records have to describe the version that runs, and nothing may be under way.

    A release that was closed has a generation of its own but changed nothing, so it may follow.
    """
    sid = journal["service_id"]
    services = [r for r in rows["services"] if r["id"] == sid]
    require(len(services) == 1, "delete_inventory_catalog_service")
    s = services[0]
    operations = sorted(
        (r for r in rows["operations"] if r["service_id"] == sid), key=lambda r: r["generation"]
    )
    # The developer may already have asked for the removal. Nothing happens until somebody starts it, but
    # the catalog forgets the health with every new request. The verified result below still proves it.
    asked = bool(operations) and operations[-1]["kind"] == "delete" and operations[-1]["state"] == "accepted"
    finished = operations[:-1] if asked else operations
    require(
        s["generation"] == len(operations)
        and s["desired_state"] == ("absent" if asked else "present")
        and s["observed_health"] == ("unknown" if asked else "healthy"),
        "delete_inventory_catalog_intent_changed",
    )
    require(
        [r["generation"] for r in finished] == list(range(1, len(finished) + 1))
        and [(r["id"], r["kind"], r["state"]) for r in finished[:1]]
        == [(journal["create_operation_id"], "create", "succeeded")]
        and all(r["kind"] == "release" and r["state"] in {"succeeded", "failed"} for r in finished[1:]),
        "delete_inventory_catalog_operations_changed",
    )
    running = [r for r in finished if r["state"] == "succeeded"][-1]
    require(
        (running["id"], running["generation"], running["result"])
        == (journal["operation_id"], journal["generation"], previous),
        "delete_inventory_previous_result_changed",
    )
    # Other services may have been removed before. Only this one must not have been started.
    require(
        all(r["service_id"] != sid for r in rows["delete_executions"]), "delete_inventory_already_activated"
    )
    require(
        not any(
            r["service_id"] == sid and r["state"] == "writing"
            for t in ("git_publications", "application_writes")
            for r in rows[t]
        ),
        "delete_inventory_catalog_writer_unresolved",
    )
    selections = [r for r in rows["runner_selections"] if r["operation_id"] == journal["create_operation_id"]]
    require(
        len(selections) == 1 and selections[0]["state"] == "provisioned" and bool(selections[0]["job_uid"]),
        "delete_inventory_original_runner",
    )
    return selections[0]


def fresh_selection(selection, now=None):
    """A saved inventory is an observation; even an unchanged one needs fresh reads before effects."""
    now = now or datetime.now(UTC)
    try:
        observed = datetime.fromisoformat(selection["finished_at"])
        fresh = observed.tzinfo is not None and timedelta(seconds=-5) <= now - observed <= timedelta(
            minutes=2
        )
    except KeyError, TypeError, ValueError:
        fresh = False
    require(fresh, "delete_inventory_requires_fresh_readback")
