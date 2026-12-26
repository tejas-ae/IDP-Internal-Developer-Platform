"""Read a retained AWS service and save a private ownership/backup selection without deleting it.

Without --service this is the first service of the installation, whose report is public evidence.
With --service it is one that a developer requested in the portal. Everything about it stays private,
and the preparation can be repeated, since it only reads.
"""

import argparse
import hashlib
import json
import os
import subprocess
import traceback
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import aws_release_check as release
import psycopg
from local_catalog import COMPOSE
from psycopg import sql

from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, write_private
from platform_core.cloud_delivery import APPS, CONTROL, get, kube
from platform_core.cloud_foundation import committed, state_snapshot
from platform_core.cloud_routing import DIRECTORY as ROUTING_DIRECTORY
from platform_core.cloud_routing import application_network
from platform_core.cloud_system_network import check_policies
from platform_core.config import CATALOG_REVISION, Settings
from platform_core.deletion_inventory import (
    catalog_boundary,
    checksum,
    image_inventory,
    network_policy_pin,
    object_pin,
    publication_runs,
    repository_pin,
    require,
    retained_scope,
    state_resources,
)
from platform_core.git_delivery import GitStore
from platform_core.local_manifests import service_name
from platform_core.operator_terraform import no_unresolved_writer, paths, selected
from platform_core.publication import comparable_policy
from platform_core.routing_contract import binding_name

REPORT = ROOT / "evidence/service-deletions/aws-preparation-check.json"
JOURNAL = PRIVATE / "aws-delete-preparation.json"
RECOVERY_REPORT = ROOT / "evidence/service-deletions/aws-preparation-recovery-check.json"
RECOVERY_JOURNAL = PRIVATE / "aws-delete-preparation-recovery.json"
# The first inventory of the first service is public evidence and stays. A removal needs a fresh one.
FRESH_JOURNAL = PRIVATE / "aws-delete-preparation-fresh.json"
INITIAL_CHECKS = (
    "selected_operator_address_cluster_and_system_policies",
    "retained_generation_two_previous_result_and_original_runner",
    "consistent_catalog_backup_and_listing",
    "five_owned_state_backups_and_no_locks_or_operator_writers",
    "application_and_workload_still_match_previous_release",
    "four_original_kubernetes_incarnations_present",
)
FILES = [
    "scripts/aws_delete_prepare.py",
    "src/platform_core/deletion_inventory.py",
    "tests/test_deletion_inventory.py",
    "scripts/local_catalog.py",
    "Makefile",
]


def service_folder(service):
    """The private folder of a service that came from the portal."""
    require(str(UUID(service)) == service, "delete_preparation_service_id")
    folder = PRIVATE / "services" / service
    require((folder / "journal.json").exists(), "this_service_was_not_created_from_the_portal")
    return folder


def saved_preparation(service=None):
    """The journal of a service and the folder of its last preparation."""
    if service is None:
        prepared = [p for p in (FRESH_JOURNAL, RECOVERY_JOURNAL, JOURNAL) if p.exists()]
        journal = release.JOURNAL
    else:
        folder = service_folder(service)
        prepared = [p for p in [folder / "removal-preparation.json"] if p.exists()]
        journal = folder / "journal.json"
    require(bool(prepared), "run_the_removal_preparation_first")
    return json.loads(journal.read_text()), Path(json.loads(prepared[0].read_text())["directory"])


def inputs(recovery=False):
    result = release.inputs() | {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in FILES}
    if recovery:
        result[str(REPORT.relative_to(ROOT))] = hashlib.sha256(REPORT.read_bytes()).hexdigest()
    return result


def guard(recovery=False):
    if not recovery:
        require(not REPORT.exists() and not JOURNAL.exists(), "preserve_original_aws_delete_preparation")
    else:
        require(
            not RECOVERY_REPORT.exists() and not RECOVERY_JOURNAL.exists(),
            "preserve_original_preparation_reobservation",
        )
        require(REPORT.exists() and JOURNAL.exists(), "original_failed_preparation_required")
    journal = json.loads(release.JOURNAL.read_text())
    retained_scope(journal)
    require(
        json.loads(release.RELEASE_REPORT.read_text()).get("success") is True,
        "verified_release_report_required",
    )
    if recovery:
        failed = json.loads(REPORT.read_text())
        original = json.loads(JOURNAL.read_text())
        require(
            failed.get("success") is False
            and failed.get("failure_type") == "Rejected"
            and tuple(failed.get("checks", {})) == INITIAL_CHECKS
            and all(failed["checks"].values())
            and all(
                failed.get(k) is False
                for k in ("deletion_request_created", "external_removal_performed", "publisher_fenced")
            )
            and failed.get("source_commit") == original.get("source_commit")
            and failed.get("service_id") == journal["service_id"]
            and failed.get("previous_operation_id") == journal["operation_id"]
            and original.get("fixture_id") == journal["fixture"],
            "reconcile_original_preparation_checkpoint",
        )
        trace = Path(original["directory"]) / "failure.log"
        require(
            trace.exists()
            and trace.read_text().rstrip().endswith("Rejected: delete_preparation_network_owner"),
            "original_network_policy_refusal_required",
        )
    return journal


def catalog_rows(connection):
    tables = [
        r[0]
        for r in connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname='catalog' AND tablename<>'alembic_version' ORDER BY tablename"
        )
    ]
    result = {}
    for table in tables:
        values = [
            r[0]
            for r in connection.execute(
                sql.SQL("SELECT to_jsonb(r) FROM catalog.{} r").format(sql.Identifier(table))
            )
        ]
        result[table] = sorted(values, key=lambda r: json.dumps(r, sort_keys=True))
    return result


def catalog_backup(settings, directory):
    backup = directory / "catalog.dump"
    with psycopg.connect(settings.conninfo("owner")) as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        require(
            c.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0] == CATALOG_REVISION,
            "delete_preparation_catalog_revision",
        )
        rows = catalog_rows(c)
        snapshot = c.execute("SELECT pg_export_snapshot()").fetchone()[0]
        with backup.open("xb") as output:
            backup.chmod(0o600)
            r = subprocess.run(
                COMPOSE
                + [
                    "exec",
                    "-T",
                    "postgres",
                    "pg_dump",
                    "-U",
                    settings.admin_user,
                    "-d",
                    settings.database,
                    "-Fc",
                    "--snapshot",
                    snapshot,
                ],
                stdout=output,
                stderr=subprocess.PIPE,
                timeout=60,
            )
            output.flush()
            os.fsync(output.fileno())
        write_private(directory / "dump-diagnostics.log", r.stderr.decode())
        require(r.returncode == 0 and backup.stat().st_size > 0, "delete_preparation_catalog_backup")
    listing = subprocess.run(
        COMPOSE + ["exec", "-T", "postgres", "pg_restore", "--list"],
        input=backup.read_bytes(),
        capture_output=True,
        timeout=30,
    )
    require(
        listing.returncode == 0 and b"catalog services" in listing.stdout,
        "delete_preparation_archive_listing",
    )
    write_private(directory / "catalog-archive-list.txt", listing.stdout.decode())
    write_private(directory / "catalog-before.json", rows)
    return rows, {
        "sha256": hashlib.sha256(backup.read_bytes()).hexdigest(),
        "bytes": backup.stat().st_size,
        "archive_listing_verified": True,
        "restoration_tested": False,
    }


def closed_runs(journal, directory):
    runs = []
    expected = None
    for page in range(1, 101):
        response = release.publisher.api("actions/workflows/publish.yml/runs?per_page=100&page=" + str(page))
        if expected is None:
            expected = response["total_count"]
        require(response["total_count"] == expected, "delete_preparation_publication_inventory_changed")
        runs.extend(response["workflow_runs"])
        if len(response["workflow_runs"]) < 100:
            break
    else:
        require(False, "delete_preparation_publication_inventory_incomplete")
    require(len(runs) == expected, "delete_preparation_publication_inventory_incomplete")
    trust = json.loads((ROOT / "deploy/ci/trust.json").read_text())
    publication_runs(runs, journal["runs"], trust["repository_id"])
    write_private(directory / "publication-runs.json", runs)
    return len(runs)


def states(journal, directory, auxiliary=True):
    result, summaries = {}, {}
    selection = [
        ("service", "service", journal["service_id"]),
        ("publisher", "publisher", journal["service_id"]),
        ("identity", "identity", journal["service_id"]),
        ("routing", "routing", journal["service_id"]),
    ]
    if auxiliary:
        # Only the first service has a second, empty repository, to which its publisher was refused.
        selection.insert(1, ("auxiliary", "service", journal["denied_service_id"]))
    for label, profile, sid in selection:
        operator_dir, _ = paths(profile, sid)
        no_unresolved_writer(operator_dir)
        _, backend = selected(profile, sid)
        proof = state_snapshot(backend, directory, label)
        require(
            proof["state_present"] and proof["backup_verified"], "delete_preparation_state_backup_missing"
        )
        require(
            not aws(
                [
                    "s3api",
                    "list-objects-v2",
                    "--bucket",
                    backend["bucket"],
                    "--prefix",
                    backend["key"] + ".tflock",
                ],
                name="delete-preparation-locks-" + label,
            ).get("Contents"),
            "delete_preparation_state_lock_present",
        )
        result[label] = state_resources(json.loads((directory / (label + ".tfstate")).read_text()), label)
        summaries[label] = proof
    return result, summaries


def role_inventory(profile, state, directory):
    address = "aws_iam_role." + ("publisher" if profile == "publisher" else "runner")
    selected_role = state[address]
    role = aws(
        ["iam", "get-role", "--role-name", selected_role["name"]], name="delete-preparation-role-" + profile
    )["Role"]
    require(
        role["Arn"] == selected_role["arn"] and role["RoleId"] == selected_role["unique_id"],
        "delete_preparation_role_replaced",
    )
    require(
        {t["Key"]: t["Value"] for t in role.get("Tags", [])} == selected_role["tags"],
        "delete_preparation_role_owner_changed",
    )
    require(
        comparable_policy(role["AssumeRolePolicyDocument"])
        == comparable_policy(json.loads(selected_role["assume_role_policy"])),
        "delete_preparation_trust_changed",
    )
    boundary = state["aws_iam_policy.boundary"]
    require(
        role.get("PermissionsBoundary", {}).get("PermissionsBoundaryArn") == boundary["arn"],
        "delete_preparation_boundary_changed",
    )
    policy = aws(
        ["iam", "get-policy", "--policy-arn", boundary["arn"]], name="delete-preparation-boundary-" + profile
    )["Policy"]
    require(policy["PolicyId"] == boundary["policy_id"], "delete_preparation_boundary_replaced")
    document = aws(
        [
            "iam",
            "get-policy-version",
            "--policy-arn",
            boundary["arn"],
            "--version-id",
            policy["DefaultVersionId"],
        ],
        name="delete-preparation-boundary-version-" + profile,
    )["PolicyVersion"]["Document"]
    require(
        comparable_policy(document) == comparable_policy(json.loads(boundary["policy"])),
        "delete_preparation_boundary_document_changed",
    )
    access = state["aws_iam_role_policy.access"]
    names = aws(
        ["iam", "list-role-policies", "--role-name", role["RoleName"]],
        name="delete-preparation-inline-" + profile,
    )
    attached = aws(
        ["iam", "list-attached-role-policies", "--role-name", role["RoleName"]],
        name="delete-preparation-attached-" + profile,
    )
    require(
        not names.get("IsTruncated")
        and names["PolicyNames"] == [access["name"]]
        and not attached.get("IsTruncated")
        and not attached["AttachedPolicies"],
        "delete_preparation_unselected_role_policy",
    )
    current = aws(
        ["iam", "get-role-policy", "--role-name", role["RoleName"], "--policy-name", access["name"]],
        name="delete-preparation-access-" + profile,
    )
    require(
        comparable_policy(current["PolicyDocument"]) == comparable_policy(json.loads(access["policy"])),
        "delete_preparation_role_access_changed",
    )
    write_private(
        directory / (profile + "-identity.json"),
        {"role": role, "boundary": policy, "boundary_document": document, "access": current},
    )
    return {"role_id": role["RoleId"], "boundary_id": policy["PolicyId"]}


def built_images(journal):
    """Every image that our own builds left in the registry, also one of a release that was closed later."""
    expected, folder = {}, Path(journal["directory"])
    receipts = {p.name.removesuffix("-receipt.json"): p for p in folder.glob("*-receipt.json")}
    for run, path in sorted(receipts.items()):
        receipt = json.loads(path.read_text())
        require(
            receipt["service_id"] == journal["service_id"]
            and (receipt["success"] is True or int(run) not in journal["runs"]),
            "delete_preparation_foreign_image_receipt",
        )
        if receipt["success"] is True:
            expected.setdefault(receipt["image_digest"], []).append(receipt["image_tag"])
    require({str(run) for run in journal["runs"]} <= receipts.keys(), "delete_preparation_receipt_missing")
    return expected


def numbered(folder, name):
    return folder / f"{name}-{len(list(folder.glob(name + '-*'))) + 1}"


def prepare(recovery=False, service=None, fresh=False):
    """With `fresh`, the first service gets a new private inventory too, like every other one."""
    first = service is None
    if first and fresh:
        journal_file, report_path, journal_path = release.JOURNAL, None, FRESH_JOURNAL
        journal = json.loads(journal_file.read_text())
        retained_scope(journal)
        directory = numbered(PRIVATE, "delete-preparation-" + journal["fixture"] + "-fresh")
    elif first:
        journal, journal_file = guard(recovery), release.JOURNAL
        report_path = RECOVERY_REPORT if recovery else REPORT
        journal_path = RECOVERY_JOURNAL if recovery else JOURNAL
        directory = PRIVATE / ("delete-preparation-" + ("recovery-" if recovery else "") + journal["fixture"])
    else:
        folder = service_folder(service)
        journal_file = folder / "journal.json"
        journal = json.loads(journal_file.read_text())
        require(journal["service_id"] == service, "delete_preparation_service_id")
        retained_scope(journal)
        report_path, journal_path = None, folder / "removal-preparation.json"
        directory = numbered(folder, "removal-preparation")
    released = journal["generation"] > 1
    result_file = Path(journal["directory"]) / journal.get(
        "result_file", "release-result.json" if released else "create-result.json"
    )
    checksums = inputs(recovery)
    source = committed(checksums)
    # Identity, current address and cluster checks precede backup/runtime work.
    network = check_policies()
    directory.mkdir(mode=0o700)
    write_private(
        journal_path,
        {
            "fixture_id": journal["fixture"],
            "source_commit": source,
            "directory": str(directory),
            "started_at": datetime.now(UTC).isoformat(),
        },
    )
    report = {
        "classification": "Fresh read-only inventory of the retained AWS "
        + (f"service at generation {journal['generation']}" if released else "service after its creation")
        + " with private catalog/state/Git backups; no deletion or writer fence",
        "source_commit": source,
        "input_checksums": checksums,
        "fixture_id": journal["fixture"],
        "service_id": journal["service_id"],
        "previous_operation_id": journal["operation_id"],
        "provisioning_operation_id": journal["create_operation_id"],
        "generation": journal["generation"],
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "expected_checks": 20,
        "success": False,
        "deletion_request_created": False,
        "external_removal_performed": False,
        "publisher_fenced": False,
        "manual_effort_seconds": None,
        "manual_baseline_seconds": None,
        "backup_restoration_tested": False,
        "limits": [
            "Fresh AWS/Kubernetes/Git/catalog reads establish only this retained-service inventory. No deletion request, activation, publisher fence, cloud write or resource removal is performed.",
            "Exact private catalog archive listing, versioned Terraform state copies and a self-contained Git bundle are checked. Archive inspection is not catalog/state restoration.",
            "Closed publication runs are not a durable writer fence. Every resource incarnation, current intent, writer and state lock must be read again before a later removal; this saved selection does not authorize execution.",
            "Actual AWS removal/fencing, partial-removal recovery and independent absence proof remain pending. Real service/route and shared project remain retained and chargeable; final shared teardown requires explicit owner approval.",
        ],
    }

    def check(key, value):
        report["checks"][key] = bool(value)
        require(value, "delete_preparation_" + key)

    if recovery:
        old = json.loads(REPORT.read_text())
        old_journal = json.loads(JOURNAL.read_text())
        report.update(
            original_failed_report_sha256=hashlib.sha256(REPORT.read_bytes()).hexdigest(),
            original_failed_report_source=old["source_commit"],
            original_failure_trace_sha256=hashlib.sha256(
                (Path(old_journal["directory"]) / "failure.log").read_bytes()
            ).hexdigest(),
            observation_boundary="Separate fresh read-only observation after correcting the network-policy selector check; original failed report and backups retained unchanged",
        )

    try:
        check(
            "selected_operator_address_cluster_and_system_policies", network["exact_policy_content_verified"]
        )
        request_file = Path(journal["completion_runtime"]["request_directory"]) / "operator.json"
        original = {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                journal_file,
                *([release.RELEASE_REPORT] if first else []),
                request_file,
                Path(journal["directory"]) / "create-ownership.json",
                result_file,
                PRIVATE / "foundation.tfvars.json",
                PRIVATE / "context.json",
            )
        }
        settings = replace(Settings.load(ROOT), database=journal["database"])
        rows, backup = catalog_backup(settings, directory)
        previous = json.loads(result_file.read_text())
        runner = catalog_boundary(rows, journal, previous)
        check(
            {
                1: "verified_creation_and_original_runner",
                2: "retained_generation_two_previous_result_and_original_runner",
            }.get(journal["generation"], "newest_verified_version_and_original_runner"),
            True,
        )
        check("consistent_catalog_backup_and_listing", backup["archive_listing_verified"])
        selected_states, summaries = states(journal, directory, auxiliary=first)
        check(
            ("five" if first else "four") + "_owned_state_backups_and_no_locks_or_operator_writers",
            len(summaries) == (5 if first else 4),
        )
        ownership = json.loads((Path(journal["directory"]) / "create-ownership.json").read_text())
        pins = []
        name = service_name(journal["service_id"])
        for kind, ns, objname, key in [
            ("Application", CONTROL, name, "application_uid"),
            ("Deployment", APPS, name, "deployment_uid"),
            ("Service", APPS, name, "service_uid"),
            ("TargetGroupBinding", APPS, binding_name(journal["service_id"]), "binding_uid"),
        ]:
            pins.append(object_pin(get(kind, objname, ns), kind, objname, ns, ownership[key]))
        app = get("Application", name, CONTROL)
        check(
            "application_and_workload_still_match_previous_release",
            app["spec"]["source"]["targetRevision"] == previous["git_commit"]
            and app["status"]["sync"]["revision"] == previous["git_commit"]
            and app["status"]["sync"]["status"] == "Synced"
            and app["status"]["health"]["status"] == "Healthy",
        )
        check("four_original_kubernetes_incarnations_present", len(pins) == 4)
        netname = binding_name(journal["service_id"])
        net = get("NetworkPolicy", netname, APPS)
        network_selection = json.loads((ROUTING_DIRECTORY / "network.json").read_text())
        pins.append(network_policy_pin(net, application_network(journal["service_id"], network_selection)))
        deployment = get("Deployment", name, APPS)
        require(
            len(deployment["spec"]["template"]["spec"]["containers"]) == 1
            and deployment["spec"]["template"]["spec"]["containers"][0]["image"].endswith(
                "/idp/services/" + journal["service_id"] + "@" + previous["image_digest"]
            ),
            "delete_preparation_deployed_digest_changed",
        )
        for entry in journal["completion_runtime"]["application_objects"]:
            if entry["kind"] == "Application":
                continue
            pins.append(
                object_pin(
                    get(entry["kind"], entry["name"], CONTROL),
                    entry["kind"],
                    entry["name"],
                    CONTROL,
                    entry.get("uid"),
                )
            )
        request = json.loads(
            (Path(journal["completion_runtime"]["request_directory"]) / "operator.json").read_text()
        )
        ns = get("Namespace", request["namespace"])
        pins.append(object_pin(ns, "Namespace", request["namespace"], None, request["namespace_uid"]))
        for entry in request["admission_objects"]:
            kind, objname = entry["kind"], entry["metadata"]["name"]
            current = get(kind, objname)
            check(
                "admission_owner_" + kind + "_" + objname,
                current["metadata"].get("labels", {}).get("fixture") == request["fixture"],
            )
            pins.append(object_pin(current, kind, objname, None))
        jobs = json.loads(
            kube(
                ["get", "jobs", "-n", request["namespace"], "-o", "json"], name="delete-preparation-jobs"
            ).stdout
        )
        require(len(jobs["items"]) == 1, "delete_preparation_unselected_job")
        job = jobs["items"][0]
        require(
            job["metadata"]["uid"] == runner["job_uid"]
            and any(
                c["type"] == "Complete" and c["status"] == "True"
                for c in job.get("status", {}).get("conditions", [])
            )
            and not job.get("status", {}).get("active"),
            "delete_preparation_runner_not_terminal",
        )
        pins.append(object_pin(job, "Job", job["metadata"]["name"], request["namespace"], runner["job_uid"]))
        check("original_runner_namespace_and_terminal_job_pinned", True)
        count = closed_runs(journal, directory)
        check("complete_publication_run_inventory_closed", True)
        repo_pins = {}
        repositories = {"service": journal["service_id"], "auxiliary": journal["denied_service_id"]}
        for label, sid in repositories.items():
            if label not in selected_states:
                continue
            state = selected_states[label]["aws_ecr_repository.service"]
            repo = aws(
                ["ecr", "describe-repositories", "--repository-names", state["name"]],
                name="delete-preparation-repository-" + label,
            )["repositories"][0]
            tags = aws(
                ["ecr", "list-tags-for-resource", "--resource-arn", repo["repositoryArn"]],
                name="delete-preparation-repository-tags-" + label,
            )["tags"]
            if label == "service":
                require(
                    repo["repositoryArn"] == ownership["repository_arn"]
                    and repo["createdAt"] == ownership["repository_created_at"],
                    "delete_preparation_original_repository_replaced",
                )
            repo_pins[label] = repository_pin(repo, tags, sid, state["arn"], repo["createdAt"])
            expected = {}
            if label == "service":
                expected = built_images(journal)
                require(previous["image_digest"] in expected, "delete_preparation_release_image_missing")
            images = aws(
                ["ecr", "describe-images", "--repository-name", state["name"]],
                name="delete-preparation-images-" + label,
            )
            repo_pins[label]["images"] = image_inventory(images, expected)
        check(
            ("original_and_auxiliary_repositories" if first else "original_repository")
            + "_owned_and_all_images_reconciled",
            True,
        )
        role_pins = {p: role_inventory(p, selected_states[p], directory) for p in ("publisher", "identity")}
        require(
            role_pins["publisher"]["role_id"] == ownership["publisher_role_id"],
            "delete_preparation_original_publisher_replaced",
        )
        check("publisher_runner_boundary_incarnations_and_exact_policies", True)
        builds = [b for b in rows["build_requests"] if b["operation_id"] == journal["operation_id"]]
        require(
            len(builds) == 1
            and builds[0]["publisher_principal_sha256"]
            == hashlib.sha256(ownership["publisher_role_id"].encode()).hexdigest(),
            "delete_preparation_catalog_publisher_binding",
        )
        association = selected_states["identity"]["aws_eks_pod_identity_association.runner"]
        current = aws(
            [
                "eks",
                "describe-pod-identity-association",
                "--cluster-name",
                "idp-development",
                "--association-id",
                association["association_id"],
            ],
            name="delete-preparation-association",
        )["association"]
        require(
            all(
                current[k] == association[v]
                for k, v in [
                    ("associationArn", "association_arn"),
                    ("roleArn", "role_arn"),
                    ("namespace", "namespace"),
                    ("serviceAccount", "service_account"),
                ]
            ),
            "delete_preparation_association_changed",
        )
        check("original_runner_association_matches_owned_state", True)
        route = selected_states["routing"]
        for address, api, key in [
            ("aws_lb.public", "describe-load-balancers", "LoadBalancers"),
            ("aws_lb_target_group.application", "describe-target-groups", "TargetGroups"),
            ("aws_lb_target_group.denial", "describe-target-groups", "TargetGroups"),
        ]:
            arn = route[address]["arn"]
            current = aws(
                [
                    "elbv2",
                    api,
                    "--load-balancer-arns" if key == "LoadBalancers" else "--target-group-arns",
                    arn,
                ],
                name="delete-preparation-route-" + address,
            )[key]
            require(len(current) == 1, "delete_preparation_route_missing")
            tags = aws(
                ["elbv2", "describe-tags", "--resource-arns", arn],
                name="delete-preparation-route-tags-" + address,
            )["TagDescriptions"][0]["Tags"]
            require(
                {t["Key"]: t["Value"] for t in tags} == route[address]["tags"],
                "delete_preparation_route_owner_changed",
            )
        require(
            route["aws_lb.public"]["arn"] == ownership["load_balancer_arn"]
            and route["aws_lb_target_group.application"]["arn"] == ownership["target_group_arn"],
            "delete_preparation_original_route_changed",
        )
        check("original_load_balancer_and_both_target_groups_owned", True)
        listeners = aws(
            ["elbv2", "describe-listeners", "--load-balancer-arn", ownership["load_balancer_arn"]],
            name="delete-preparation-listeners",
        )
        require(
            len(listeners["Listeners"]) == 1
            and not listeners.get("NextMarker")
            and listeners["Listeners"][0]["ListenerArn"] == route["aws_lb_listener.http"]["arn"]
            and listeners["Listeners"][0]["DefaultActions"][0]["TargetGroupArn"]
            == ownership["target_group_arn"],
            "delete_preparation_listener_changed",
        )
        sg = route["aws_security_group.frontend"]
        current_sg = aws(
            ["ec2", "describe-security-groups", "--group-ids", sg["id"]],
            name="delete-preparation-security-group",
        )["SecurityGroups"]
        require(
            len(current_sg) == 1
            and current_sg[0]["VpcId"] == sg["vpc_id"]
            and {t["Key"]: t["Value"] for t in current_sg[0]["Tags"]} == sg["tags"],
            "delete_preparation_security_group_owner",
        )
        for address in (
            "aws_vpc_security_group_ingress_rule.http",
            "aws_vpc_security_group_ingress_rule.application",
            "aws_vpc_security_group_egress_rule.application",
        ):
            rule = route[address]
            observed = aws(
                [
                    "ec2",
                    "describe-security-group-rules",
                    "--security-group-rule-ids",
                    rule["security_group_rule_id"],
                ],
                name="delete-preparation-rule-" + address,
            )["SecurityGroupRules"]
            require(len(observed) == 1, "delete_preparation_rule_missing")
            current_rule = observed[0]
            require(
                current_rule["GroupId"] == rule["security_group_id"]
                and current_rule["IpProtocol"] == rule["ip_protocol"]
                and current_rule["FromPort"] == rule["from_port"]
                and current_rule["ToPort"] == rule["to_port"]
                and current_rule["IsEgress"] == ("egress_rule" in address)
                and current_rule.get("CidrIpv4") == rule.get("cidr_ipv4")
                and current_rule.get("ReferencedGroupInfo", {}).get("GroupId")
                == rule.get("referenced_security_group_id"),
                "delete_preparation_rule_changed",
            )
        check("owned_listener_security_group_and_three_exact_rules", True)
        store = GitStore(directory / "git", journal["git_branch"])
        with store.locked():
            head = store.head()
            require(
                head == journal["git_candidate"] == previous["git_commit"],
                "delete_preparation_git_parent_changed",
            )
            store.run("update-ref", "refs/heads/retained-service", head)
            bundle = directory / "service-history.bundle"
            store.run("bundle", "create", str(bundle), "refs/heads/retained-service")
            bundle.chmod(0o600)
            store.run("bundle", "verify", str(bundle))
        check("exact_git_parent_and_self_contained_history_bundle", True)
        shared = []
        for kind, objname, ns in [
            ("Namespace", APPS, None),
            ("Namespace", CONTROL, None),
            ("StatefulSet", "argocd-application-controller", CONTROL),
            ("Deployment", "idp-target-registrar", "idp-routing"),
        ]:
            current = get(kind, objname, ns)
            shared.append(object_pin(current, kind, objname, ns))
        check("shared_namespaces_and_controllers_retained", len(shared) == 4)
        with psycopg.connect(settings.conninfo("owner")) as c:
            c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            after = catalog_rows(c)
        require(after == rows, "delete_preparation_catalog_changed_during_inventory")
        check(
            "every_catalog_table_and_original_journal_unchanged",
            all(hashlib.sha256(Path(p).read_bytes()).hexdigest() == h for p, h in original.items()),
        )
        require(inputs(recovery) == checksums, "delete_preparation_source_changed")
        selection = {
            "source_commit": source,
            "service_id": journal["service_id"],
            "previous_operation_id": journal["operation_id"],
            "provisioning_operation_id": journal["create_operation_id"],
            "original_ownership": ownership,
            "kubernetes": pins,
            "repositories": repo_pins,
            "identities": role_pins,
            "state_summaries": summaries,
            "shared": shared,
            "git_parent": head,
            "git_bundle_sha256": hashlib.sha256(bundle.read_bytes()).hexdigest(),
            "catalog_backup": backup,
            "catalog_rowsets_sha256": checksum(rows),
            "finished_at": datetime.now(UTC).isoformat(),
            "authorizes_removal": False,
        }
        write_private(directory / "selection.json", selection)
        report.update(
            selection_sha256=checksum(selection),
            catalog_backup=backup,
            catalog_table_count=len(rows),
            catalog_rowsets_sha256=checksum(rows),
            state_backups=summaries,
            pinned_kubernetes_objects=len(pins),
            publication_runs_observed=count,
            git_history_bundle_sha256=selection["git_bundle_sha256"],
            private_selection_authorizes_removal=False,
            success=len(report["checks"]) == report["expected_checks"] and all(report["checks"].values()),
        )
    except Exception as error:
        write_private(directory / "failure.log", traceback.format_exc())
        report.update(failure_type=type(error).__name__, reconciliation_required=True)
    finally:
        report["finished_at"] = datetime.now(UTC).isoformat()
        write_private(directory / "report.json", report)
        if report_path:
            report_path.write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {
                "success": report["success"],
                "passing_checks": sum(report["checks"].values()),
                "observed_checks": len(report["checks"]),
                "external_removal_performed": False,
            }
        )
    )
    return report["success"]


def show():
    report = json.loads((RECOVERY_REPORT if RECOVERY_REPORT.exists() else REPORT).read_text())
    summary = {k: v for k, v in report.items() if k not in {"input_checksums", "checks", "state_backups"}}
    summary["passing_checks"] = str(sum(report["checks"].values())) + "/" + str(report["expected_checks"])
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("action", choices=["check", "show", "resume"])
    parser.add_argument("--service", help="check only: ID of a service that was requested in the portal")
    args = parser.parse_args()
    if args.service and args.action != "check":
        parser.error("--service works with check")
    if args.action == "show":
        show()
    else:
        raise SystemExit(0 if prepare(args.action == "resume", args.service) else 1)
