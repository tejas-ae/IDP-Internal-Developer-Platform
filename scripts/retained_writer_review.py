"""Observe retained catalog, IAM, ECR and publication history without changing access.

This planning observation cannot activate deletion, fence writers, probe upload
APIs, issue credentials or remove resources. Earlier observations stay immutable.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql

from platform_core.build_admission import GithubReader
from platform_core.cloud_bootstrap import ROOT, write_private
from platform_core.cloud_foundation import committed
from platform_core.config import CATALOG_REVISION, Settings
from platform_core.deletion_inventory import (
    catalog_boundary,
    checksum,
    image_inventory,
    require,
    retained_scope,
)
from platform_core.git_delivery import GitStore
from platform_core.publication import comparable_policy
from platform_core.publication_closure import (
    MAX_ATTEMPT_READS,
    PublicationRunReader,
    run_map,
    run_pin,
    same_run_execution,
    workflow_pin,
)
from platform_core.publication_fence import AwsFenceApi, target
from platform_core.runner_contract import Rejected
from platform_core.runner_fence import AwsRunnerFenceApi
from platform_core.web_identity import AwsFailure

PRIVATE = ROOT / ".local/ci/retained-writer-review"
REPORT = ROOT / "evidence/service-deletions/retained-writer-review-check.json"
RECONCILED = REPORT.with_name("retained-writer-review-reconciled-check.json")
READS = {
    "sts": {"get-caller-identity"},
    "iam": {
        "get-role",
        "list-role-policies",
        "get-role-policy",
        "list-attached-role-policies",
        "list-role-tags",
        "get-policy",
        "get-policy-version",
    },
    "ecr": {"describe-repositories", "list-tags-for-resource", "get-repository-policy", "describe-images"},
}
ENDPOINTS = {
    "sts": "https://sts.us-east-1.amazonaws.com",
    "iam": "https://iam.amazonaws.com",
    "ecr": "https://api.ecr.us-east-1.amazonaws.com",
}
FILES = [
    "scripts/retained_writer_review.py",
    "src/platform_core/publication_fence.py",
    "src/platform_core/runner_fence.py",
    "src/platform_core/publication_closure.py",
    "src/platform_core/deletion_inventory.py",
    "src/platform_core/git_delivery.py",
    "src/platform_core/config.py",
    "src/platform_core/build_admission.py",
    "deploy/ci/trust.json",
    "tests/test_publication_closure.py",
]


def rows(settings):
    with psycopg.connect(settings.conninfo("owner")) as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        require(
            c.execute("SELECT version_num FROM catalog.alembic_version").fetchone()[0] == CATALOG_REVISION,
            "retained_writer_catalog_revision",
        )
        tables = [
            r[0]
            for r in c.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname='catalog' AND tablename<>'alembic_version' ORDER BY tablename"
            )
        ]
        return {
            name: sorted(
                [
                    r[0]
                    for r in c.execute(
                        sql.SQL("SELECT to_jsonb(r) FROM catalog.{} r").format(sql.Identifier(name))
                    )
                ],
                key=lambda v: json.dumps(v, sort_keys=True),
            )
            for name in tables
        }


def original_role(value):
    role, boundary = value["role"], value["boundary"]
    return {
        "name": role["RoleName"],
        "arn": role["Arn"],
        "id": role["RoleId"],
        "created_at": role["CreateDate"],
        "path": role["Path"],
        "trust": comparable_policy(role["AssumeRolePolicyDocument"]),
        "max_session": role["MaxSessionDuration"],
        "boundary": role.get("PermissionsBoundary"),
        "tags": {t["Key"]: t["Value"] for t in role["Tags"]},
        "inline": {value["access"]["PolicyName"]: comparable_policy(value["access"]["PolicyDocument"])},
        "attached": [],
        "managed_policies": {
            boundary["Arn"]: {
                "id": boundary["PolicyId"],
                "version": boundary["DefaultVersionId"],
                "document": comparable_policy(value["boundary_document"]),
            }
        },
    }


def observe(reobserve=False):
    report_path = RECONCILED if reobserve else REPORT
    require(not report_path.exists(), "preserve_original_retained_writer_review")
    inputs = {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in FILES}
    if reobserve:
        failed = json.loads(REPORT.read_text())
        require(
            failed["success"] is False
            and failed.get("failure_code") == "retained_writer_latest_attempt_changed"
            and failed["aws_write_requests"] == 0
            and not failed["iam_policy_writes"]
            and not failed["deletion_request_created"]
            and not failed["shared_teardown"],
            "retained_writer_original_read_refusal_required",
        )
        inputs[str(REPORT.relative_to(ROOT))] = hashlib.sha256(REPORT.read_bytes()).hexdigest()
    source = committed(inputs)
    private_cloud = ROOT / ".local/cloud"
    release = json.loads((private_cloud / "aws-release-fixture.json").read_text())
    retained_scope(release)
    prior = json.loads((private_cloud / "aws-delete-preparation-recovery.json").read_text())
    original = Path(prior["directory"])
    selection = json.loads((original / "selection.json").read_text())
    require(
        selection["service_id"] == release["service_id"]
        and selection["previous_operation_id"] == release["operation_id"]
        and selection["authorizes_removal"] is False,
        "retained_writer_original_selection",
    )
    context = json.loads((private_cloud / "context.json").read_text())
    require(
        context["region"] == "us-east-1" and re.fullmatch(r"[0-9]{12}", context["account_id"]),
        "retained_writer_account_region",
    )
    directory = PRIVATE / "observations" / uuid4().hex[:12]
    directory.mkdir(parents=True, mode=0o700)
    report = {
        "classification": "Fresh read-only catalog, IAM, ECR and GitHub publication planning observation; no live fencing or removal",
        "source_commit": source,
        "input_checksums": inputs,
        "started_at": datetime.now(UTC).isoformat(),
        "generation": 2,
        "checks": {},
        "aws_read_requests": 0,
        "aws_write_requests": 0,
        "iam_policy_writes": False,
        "session_credentials_issued": False,
        "upload_api_probes": False,
        "deletion_request_created": False,
        "fencing_verified": False,
        "accepted_remote_requests_fully_reconciled": False,
        "native_lock_handoff": False,
        "retained_resource_removal": False,
        "shared_teardown": False,
        "success": False,
        "limits": [
            "This observes only the canonical catalog, current IAM/ECR and GitHub publication history. It does not query Kubernetes, S3 state/locks, endpoint health, Temporal history or billing.",
            "Matching current role/repository identities, image inventories and terminal runs are observations; they do not establish effective denial or settle every previously accepted remote request.",
            "No service request, plan activation, IAM change, credential issuance, upload initiation, workflow dispatch, proof admission, native handoff or resource removal is performed.",
            "The existing single-page ECR profile refuses continuation tokens rather than reporting an incomplete inventory as complete. GitHub inventories use the existing bounded complete reader.",
            "Existing preparations, failures, native histories, child journals, runtime selectors and originals remain immutable. A later live operation needs fresh matching scope and separate readiness checks.",
            "Collection seconds measure this read-only review, not provisioning, deployment, recovery speed, active manual effort or savings. Final shared teardown remains separately unapproved.",
        ],
    }
    if reobserve:
        report["previous_failed_report_file"] = REPORT.name
        report["previous_failed_report_sha256"] = hashlib.sha256(REPORT.read_bytes()).hexdigest()
    write_private(directory / "inputs.json", {"release": release, "selection": selection, "context": context})

    def check(name, value):
        require(value, "retained_writer_" + name)
        report["checks"][name] = True

    def call(args):
        service, operation = args[:2]
        require(service in READS and operation in READS[service], "retained_writer_read_only_transport")
        report["aws_read_requests"] += 1
        env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_ENDPOINT_URL", "TF_"))}
        env.update(AWS_MAX_ATTEMPTS="1", AWS_RETRY_MODE="standard", AWS_PAGER="")
        result = subprocess.run(
            [
                "aws",
                "--profile",
                context["profile"],
                "--region",
                "us-east-1",
                "--endpoint-url",
                ENDPOINTS[service],
                "--output",
                "json",
                "--no-cli-pager",
                "--no-cli-auto-prompt",
                *args,
            ],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
            env=env,
        )
        write_private(
            directory / f"aws-{report['aws_read_requests']:03d}.json",
            {
                "request": args,
                "returncode": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
            },
        )
        if result.returncode:
            match = re.search(r"An error occurred \(([A-Za-z0-9.]+)\)", result.stderr)
            raise AwsFailure(match[1] if match else "unclassified")
        return json.loads(result.stdout)

    try:
        settings = replace(Settings.load(ROOT), database=release["database"])
        before = rows(settings)
        previous = next(r["result"] for r in before["operations"] if r["id"] == release["operation_id"])
        catalog_boundary(before, release, previous)
        write_private(directory / "catalog-before.json", before)
        check("canonical_catalog_current_release_and_original_runner", True)
        identity = call(["sts", "get-caller-identity"])
        check(
            "selected_nonroot_operator",
            identity["Account"] == context["account_id"]
            and identity["Arn"] == context["principal_arn"]
            and not identity["Arn"].endswith(":root"),
        )
        sid = release["service_id"]
        repo = "idp/services/" + sid
        publisher_api = AwsFenceApi(call, "idp-publish-" + sid.replace("-", ""), repo, AwsFailure)
        runner_api = AwsRunnerFenceApi(call, "idp-run-" + sid.replace("-", ""), AwsFailure)
        publisher, runner = publisher_api.snapshot(), runner_api.snapshot()
        check(
            "publisher_matches_original_identity_and_authority",
            publisher["role"]
            == original_role(json.loads((original / "publisher-identity.json").read_text())),
        )
        check(
            "runner_matches_original_identity_and_authority",
            runner["role"] == original_role(json.loads((original / "identity-identity.json").read_text())),
        )
        selected = target(publisher, sid, context["account_id"])
        check(
            "original_repository_and_publisher_incarnations",
            selected["repository"]["arn"] == selection["repositories"]["service"]["arn"]
            and selected["repository"]["created_at"] == selection["repositories"]["service"]["created_at"]
            and selected["role"]["id"] == selection["identities"]["publisher"]["role_id"],
        )
        check(
            "original_runner_incarnation_and_no_runner_fence",
            runner["role"]["id"] == selection["identities"]["identity"]["role_id"]
            and runner["runner_fence"] is None,
        )
        write_private(directory / "publisher-before.json", publisher)
        write_private(directory / "runner-before.json", runner)

        def images():
            value = call(
                [
                    "ecr",
                    "describe-images",
                    "--registry-id",
                    context["account_id"],
                    "--repository-name",
                    repo,
                    "--max-results",
                    "100",
                    "--no-paginate",
                ]
            )
            require(
                all(
                    v.get("registryId") == context["account_id"] and v.get("repositoryName") == repo
                    for v in value.get("imageDetails", [])
                ),
                "retained_writer_foreign_image_response",
            )
            return image_inventory(value, selection["repositories"]["service"]["images"])

        before_images = images()
        check("current_images_match_all_original_digests_and_tags", True)
        trust = json.loads((ROOT / "deploy/ci/trust.json").read_text())
        github = GithubReader(trust["repository"])
        workflow = workflow_pin(github.read("actions/workflows/publish.yml"))
        publications = PublicationRunReader(github, trust["repository_id"])
        runs = publications.inventory(workflow["id"])
        mapped = run_map(runs, trust["repository_id"], workflow["id"])
        write_private(directory / "publication-runs-before.json", runs)
        require(
            sum(v["run_attempt"] for v in mapped.values()) + len(mapped) <= MAX_ATTEMPT_READS,
            "retained_writer_attempt_limit",
        )
        attempts = []
        for rid, value in sorted(mapped.items()):
            for attempt in range(1, value["run_attempt"] + 1):
                row = github.read(f"actions/runs/{rid}/attempts/{attempt}")
                pin = run_pin(row, trust["repository_id"], workflow["id"])
                require(
                    pin["id"] == rid
                    and pin["run_attempt"] == attempt
                    and all(pin[k] == value[k] for k in ("head_sha", "head_branch", "event", "created_at")),
                    "retained_writer_original_attempt_changed",
                )
                if attempt == value["run_attempt"]:
                    require(same_run_execution(pin, value), "retained_writer_latest_attempt_changed")
                attempts.append(row)
                write_private(directory / "publication-attempts-before.json", attempts)
        original_builds = [r for r in before["build_requests"] if r["service_id"] == sid]
        check(
            "catalog_builds_keep_original_runs_and_sources",
            bool(original_builds)
            and all(
                r["run_id"] is not None
                and (int(r["run_id"]), int(r["run_attempt"]), r["source_commit"])
                in {(v["id"], v["run_attempt"], v["head_sha"]) for v in attempts}
                for r in original_builds
            ),
        )
        check("all_visible_publication_attempts_terminal", True)
        store = GitStore(directory / "git", release["git_branch"])
        with store.locked():
            head = store.head()
        check(
            "current_delivery_head_matches_previous_release",
            head == release["git_candidate"] == previous["git_commit"],
        )
        latest_after = publications.latest_attempts(mapped, workflow["id"])
        write_private(directory / "publication-latest-attempts-after.json", latest_after)
        expected_latest = {
            v["id"]: run_pin(v, trust["repository_id"], workflow["id"])
            for v in attempts
            if v["run_attempt"] == mapped[v["id"]]["run_attempt"]
        }
        check(
            "latest_attempt_endpoint_stable",
            run_map(latest_after, trust["repository_id"], workflow["id"]) == expected_latest,
        )
        check(
            "publication_inventory_and_workflow_stable",
            run_map(publications.inventory(workflow["id"]), trust["repository_id"], workflow["id"]) == mapped
            and workflow_pin(github.read("actions/workflows/publish.yml")) == workflow,
        )
        runner_after = runner_api.snapshot()
        check(
            "publisher_and_runner_unchanged_after_inventory",
            publisher_api.snapshot() == publisher
            and runner_after["role"] == runner["role"]
            and runner_after["runner_fence"] is None,
        )
        check("all_images_unchanged_after_inventory", images() == before_images)
        after = rows(settings)
        check("every_canonical_catalog_row_unchanged", before == after)
        write_private(directory / "catalog-after.json", after)
        write_private(
            directory / "publication-history.json",
            {"runs": runs, "attempts": attempts, "latest_attempts_after": latest_after},
        )
        write_private(directory / "images.json", before_images)
        report.update(
            catalog_revision=CATALOG_REVISION,
            catalog_tables=len(before),
            catalog_rows=sum(map(len, before.values())),
            publication_runs=len(runs),
            terminal_publication_attempts=len(attempts),
            catalog_builds=len(original_builds),
            image_digests=len(before_images),
            image_tags=sum(map(len, before_images.values())),
            current_role_count=2,
            catalog_rowsets_sha256=checksum(before),
            permission_targets_sha256=checksum({"publisher": publisher, "runner": runner}),
            image_inventory_sha256=checksum(before_images),
            publication_history_sha256=checksum({"runs": runs, "attempts": attempts}),
            success=True,
        )
    except Exception as error:
        report["failure_type"] = type(error).__name__
        if isinstance(error, (Rejected, AwsFailure)):
            report["failure_code"] = str(error)
        write_private(directory / "failure-type.txt", type(error).__name__)
    finally:
        report["finished_at"] = datetime.now(UTC).isoformat()
        report["collection_seconds"] = (
            datetime.fromisoformat(report["finished_at"]) - datetime.fromisoformat(report["started_at"])
        ).total_seconds()
        write_private(directory / "report.json", report)
        write_private(
            PRIVATE / "observation.json", {"directory": str(directory), "report_sha256": checksum(report)}
        )
        with report_path.open("x") as output:
            output.write(json.dumps(report, indent=2) + "\n")
    show(report_path)
    return report["success"]


def show(path=None):
    report = json.loads((path or (RECONCILED if RECONCILED.exists() else REPORT)).read_text())
    for key in (
        "classification",
        "source_commit",
        "started_at",
        "finished_at",
        "catalog_revision",
        "catalog_tables",
        "catalog_rows",
        "current_role_count",
        "image_digests",
        "image_tags",
        "publication_runs",
        "terminal_publication_attempts",
        "aws_read_requests",
        "aws_write_requests",
        "fencing_verified",
        "accepted_remote_requests_fully_reconciled",
        "shared_teardown",
        "failure_type",
        "failure_code",
        "success",
    ):
        if key in report:
            print(f"{key}: {report[key]}")
    print(f"checks: {sum(report['checks'].values())}/{len(report['checks'])}")
    for text in report["limits"]:
        print("Limit:", text)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["observe", "reobserve", "show"])
    args = parser.parse_args()
    if args.action == "show":
        show()
    elif not observe(args.action == "reobserve"):
        raise SystemExit(1)
