"""Verify a real scoped GitHub publisher using disposable catalog and AWS fixtures."""

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import time
import zipfile
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import psycopg
from aws_delivery_fixture import run_check as check_aws_delivery
from git_publication_fixture import check_git, remove_git
from psycopg import sql
from psycopg.errors import InsufficientPrivilege, RaiseException
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from platform_core.admin import initialize, seed_local
from platform_core.build_admission import BuildCatalog, GithubReader
from platform_core.catalog import Catalog
from platform_core.cloud_bootstrap import PRIVATE, ROOT, aws, write_private
from platform_core.cloud_foundation import committed
from platform_core.config import Settings
from platform_core.operator_terraform import apply, inputs, optional_aws, plan
from platform_core.publication import build_request, comparable_policy, publisher_contract, validate_candidate
from platform_core.runner_contract import Rejected

JOURNAL = PRIVATE / "publisher-fixture.json"
REPORT = ROOT / "evidence/continuous-delivery/publisher-check.json"
ADMISSION_REPORT = ROOT / "evidence/continuous-delivery/build-result-check.json"
GIT_REPORT = ROOT / "evidence/continuous-delivery/git-publication-check.json"
AWS_REPORT = ROOT / "evidence/continuous-delivery/aws-delivery-check.json"
PUBLIC_REPORT = ROOT / "evidence/continuous-delivery/public-routing-check.json"
REPO = "tejas-ae/IDP-Internal-Developer-Platform"
SECRETS = ["IDP_PUBLISH_ROLE_ARN", "IDP_PUBLISH_STATE_BUCKET", "IDP_PUBLISH_DENIED_REPOSITORY"]


def gh(args, body=None, binary=False):
    r = subprocess.run(
        ["gh", *args],
        input=json.dumps(body).encode() if body is not None else None,
        capture_output=True,
        timeout=60,
    )
    if r.returncode:
        raise RuntimeError("github_fixture_request_failed_no_raw_response_logged")
    if binary:
        return r.stdout
    return r.stdout.decode()


def api(path, method="GET", body=None, binary=False):
    out = gh(
        ["api", "--method", method, "repos/" + REPO + "/" + path]
        + (["--input", "-"] if body is not None else []),
        body,
        binary,
    )
    return out if binary else (json.loads(out) if out.strip() else {})


def require(r, name, value):
    r["checks"][name] = bool(value)
    if not value:
        raise RuntimeError("unproven_" + name)


def execute(profile, sid, mode):
    review = plan(profile, sid, mode)
    result = apply(profile, sid, review["plan_sha256"])
    if not result["success"]:
        raise RuntimeError("operator_fixture_apply_requires_reconciliation")
    return result


def source_inputs():
    values = {}
    for folder in ["src", "migrations"]:
        for path in (ROOT / folder).rglob("*.py"):
            values[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    for profile in ["oidc", "publisher", "service", "routing", "routing-controller"]:
        values.update(inputs(profile))
    for name in [
        "scripts/publisher_check.py",
        "scripts/admit_publication.py",
        "scripts/publish_desired.py",
        "scripts/git_publication_fixture.py",
        "scripts/aws_delivery_fixture.py",
        "scripts/public_routing_fixture.py",
        "scripts/cloud_routing.py",
        "scripts/cloud_delivery.py",
        "deploy/aws/gitops-lock.json",
        "deploy/local/delivery-lock.json",
        "scripts/publish_service_image.py",
        "scripts/github_identity_check.py",
        "src/platform_core/ci_contract.py",
        ".github/workflows/publish.yml",
        ".github/workflows/verify.yml",
        "templates/python-http/Dockerfile",
        "templates/python-http/app.py",
    ]:
        values[name] = hashlib.sha256((ROOT / name).read_bytes()).hexdigest()
    return values


def wait_run(run_id, source, branch):
    deadline = time.monotonic() + 1200
    last = None
    while time.monotonic() < deadline:
        run = api("actions/runs/" + str(run_id))
        if (
            run["head_sha"] != source
            or run["head_branch"] != branch
            or run["path"] != ".github/workflows/publish.yml"
        ):
            raise RuntimeError("dispatched_run_binding_changed")
        if run["status"] != last:
            print(json.dumps({"run_id": run_id, "status": run["status"]}), flush=True)
            last = run["status"]
        if run["status"] == "completed":
            return run
        time.sleep(15)
    raise RuntimeError("original_publication_run_still_requires_observation")


def artifact(run, directory, kind="publication"):
    inventory = api("actions/runs/" + str(run["id"]) + "/artifacts?per_page=100")
    name = kind + "-" + str(run["id"]) + "-" + str(run["run_attempt"])
    records = [x for x in inventory["artifacts"] if x["name"] == name and not x["expired"]]
    if len(records) != 1 or records[0]["size_in_bytes"] > 1000000:
        raise RuntimeError("publication_artifact_missing_or_ambiguous")
    record = records[0]
    if record["workflow_run"]["id"] != run["id"] or record["workflow_run"]["head_sha"] != run["head_sha"]:
        raise RuntimeError("publication_artifact_source_mismatch")
    data = api("actions/artifacts/" + str(record["id"]) + "/zip", binary=True)
    digest = "sha256:" + hashlib.sha256(data).hexdigest()
    if digest != record["digest"]:
        raise RuntimeError("publication_archive_digest_changed")
    write_private(directory / (str(run["id"]) + "-artifact-metadata.json"), record)
    path = directory / (str(run["id"]) + ".zip")
    path.write_bytes(data)
    path.chmod(0o600)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = [x for x in z.namelist() if not x.endswith("/")]
        if len(names) != 1 or Path(names[0]).name != kind + ".json" or ".." in Path(names[0]).parts:
            raise RuntimeError("unexpected_publication_artifact_members")
        receipt = json.loads(z.read(names[0]))
    if (
        receipt["source_commit"] != run["head_sha"]
        or receipt["run_id"] != str(run["id"])
        or receipt["run_attempt"] != str(run["run_attempt"])
    ):
        raise RuntimeError("publication_receipt_run_mismatch")
    write_private(directory / (str(run["id"]) + "-receipt.json"), receipt)
    return receipt, {
        "artifact_id": record["id"],
        "archive_sha256": digest,
        "digest_verified": True,
        "expires_at": record["expires_at"],
    }


def dispatch(journal, branch, mode, on_ack=None, *, journal_path=None, more=None):
    journal_path = JOURNAL if journal_path is None else journal_path
    inputs = {
        "service_id": journal["service_id"],
        "operation_id": journal["operation_id"],
        "generation": str(journal.get("generation", 1)),
        "mode": mode,
        **(more or {}),
    }
    journal["dispatch_pending"] = {"ref": branch, "mode": mode, "requested_at": datetime.now(UTC).isoformat()}
    write_private(journal_path, journal)
    out = gh(["workflow", "run", "publish.yml", "--ref", branch, "--json"], inputs)
    match = re.search(r"/actions/runs/([0-9]+)", out)
    if not match:
        raise RuntimeError("dispatch_ack_unknown_reconcile_original_run")
    run_id = int(match[1])
    journal["runs"].append(run_id)
    journal.pop("dispatch_pending")
    write_private(journal_path, journal)
    if on_ack is not None:
        on_ack(run_id)
    return wait_run(run_id, journal["source_commit"], branch)


def cleanup(journal, before_catalog_remove=None):
    if journal.get("public_routing_active"):
        raise RuntimeError("reconcile_original_public_route_before_fixture_cleanup")
    if journal.get("aws_delivery_active"):
        raise RuntimeError("reconcile_original_aws_application_before_fixture_cleanup")
    if journal.get("dispatch_pending"):
        raise RuntimeError("dispatch_outcome_must_be_reconciled_before_cleanup")
    for run_id in journal["runs"]:
        if api("actions/runs/" + str(run_id))["status"] != "completed":
            raise RuntimeError("leave_original_publication_writer_running")
    active = api("actions/workflows/publish.yml/runs?per_page=50")["workflow_runs"]
    if any(r["status"] != "completed" for r in active):
        raise RuntimeError("publication_runs_still_active")
    directory = Path(journal["directory"])
    sid = journal["service_id"]
    remove_git(journal, api)
    write_private(JOURNAL, journal)
    for name, modified in journal["secrets"].items():
        current = api("actions/secrets/" + name)
        if current["updated_at"] != modified:
            raise RuntimeError("publication_secret_changed_by_another_writer")
        api("actions/secrets/" + name, "DELETE")
    journal["secrets_removed"] = True
    write_private(JOURNAL, journal)
    own = aws(
        ["ecr", "describe-repositories", "--repository-names", "idp/services/" + sid],
        name="publisher-cleanup-repository",
    )["repositories"][0]
    tags = aws(
        ["ecr", "list-tags-for-resource", "--resource-arn", own["repositoryArn"]],
        name="publisher-cleanup-tags",
    )["tags"]
    if {t["Key"]: t["Value"] for t in tags} != {"Project": "idp", "ServiceId": sid, "ManagedBy": "terraform"}:
        raise RuntimeError("publication_repository_owner_changed")
    inventory = aws(
        ["ecr", "describe-images", "--repository-name", "idp/services/" + sid],
        name="publisher-cleanup-images",
    )
    if inventory.get("nextToken"):
        raise RuntimeError("publication_image_inventory_incomplete")
    images = inventory["imageDetails"]
    if len(images) > 1:
        raise RuntimeError("unexpected_publication_images_preserve_repository")
    if images:
        image = images[0]
        expected = journal.get("image_digest")
        if not expected or image["imageDigest"] != expected or image["imageTags"] != [journal["image_tag"]]:
            raise RuntimeError("publication_image_not_reconciled")
        result = aws(
            [
                "ecr",
                "batch-delete-image",
                "--repository-name",
                "idp/services/" + sid,
                "--image-ids",
                "imageDigest=" + expected,
            ],
            name="publisher-owned-image-remove",
        )
        if result.get("failures") or result["imageIds"][0]["imageDigest"] != expected:
            raise RuntimeError("exact_image_removal_failed")
    states = {}
    for service in [sid, journal["denied_service_id"]]:
        result = execute("service", service, "delete")
        states[service] = result["after_state"]
        if result["after_state"]["tracked_resource_count"] != 0:
            raise RuntimeError("publication_service_state_not_empty")
        if (
            optional_aws(
                ["ecr", "describe-repositories", "--repository-names", "idp/services/" + service],
                "RepositoryNotFoundException",
                directory,
            )
            is not None
        ):
            raise RuntimeError("publication_repository_still_exists")
    if before_catalog_remove is not None:
        before_catalog_remove()
    removed = execute("publisher", sid, "delete")
    role = "idp-publish-" + sid.replace("-", "")
    context = json.loads((PRIVATE / "context.json").read_text())
    if optional_aws(["iam", "get-role", "--role-name", role], "NoSuchEntity", directory) is not None:
        raise RuntimeError("publication_role_still_exists")
    if (
        optional_aws(
            [
                "iam",
                "get-policy",
                "--policy-arn",
                f"arn:aws:iam::{context['account_id']}:policy/{role}-boundary",
            ],
            "NoSuchEntity",
            directory,
        )
        is not None
    ):
        raise RuntimeError("publication_boundary_still_exists")
    if journal.get("branch_creation_pending"):
        raise RuntimeError("reconcile_original_branch_creation_before_cleanup")
    if journal.get("branch_created"):
        branch = journal["denial_branch"]
        current = api("git/ref/heads/" + branch)
        if current["object"]["sha"] != journal["source_commit"]:
            raise RuntimeError("denial_branch_has_new_work")
        response = subprocess.run(
            [
                "git",
                "push",
                "origin",
                "--delete",
                branch,
                "--force-with-lease=refs/heads/" + branch + ":" + journal["source_commit"],
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        write_private(directory / "branch-cleanup.log", response.stdout + response.stderr)
        if response.returncode:
            raise RuntimeError("denial_branch_cleanup_failed")
    base = Settings.load(ROOT)
    with psycopg.connect(base.conninfo("admin"), autocommit=True) as c:
        c.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(journal["database"])))
    journal["completed"] = True
    write_private(JOURNAL, journal)
    write_private(directory / "completed-fixture.json", journal)
    return {
        "service_states": states,
        "publisher_state": removed["after_state"],
        "temporary_secrets_removed": True,
        "temporary_branch_removed": True,
        "isolated_catalog_removed": True,
        "retained_shared_provider": True,
    }


def check(admission=False, git=False, aws_delivery=False, public=False):
    aws_delivery = aws_delivery or public
    git = git or aws_delivery
    admission = admission or git
    report_path = (
        PUBLIC_REPORT
        if public
        else AWS_REPORT
        if aws_delivery
        else GIT_REPORT
        if git
        else ADMISSION_REPORT
        if admission
        else REPORT
    )
    expected_checks = 20 if public else 19 if aws_delivery else 18 if git else 17 if admission else 10
    if JOURNAL.exists() and not json.loads(JOURNAL.read_text()).get("completed"):
        raise RuntimeError("reconcile_original_publisher_fixture_first")
    snapshot = source_inputs()
    source = committed(snapshot)
    current = api("actions/secrets?per_page=100")
    if current["total_count"] != len(current["secrets"]) or any(
        x["name"] in SECRETS for x in current["secrets"]
    ):
        raise RuntimeError("existing_publication_secrets_require_separate_configuration")
    fixture = uuid4().hex[:12]
    directory = PRIVATE / ("publisher-" + fixture)
    directory.mkdir(mode=0o700)
    base = Settings.load(ROOT)
    settings = replace(base, database="idp_publish_check_" + fixture)
    journal = {
        "fixture": fixture,
        "source_commit": source,
        "directory": str(directory),
        "database": settings.database,
        "runs": [],
        "secrets": {},
        "completed": False,
    }
    write_private(JOURNAL, journal)
    report = {
        "classification": "Real hosted publication, persistent build admission and atomic deployment handoff"
        if admission
        else "Real scoped GitHub OIDC publication and disposable catalog candidate verification",
        "source_commit": source,
        "input_checksums": snapshot,
        "fixture_id": fixture,
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "success": False,
        "limits": [
            "Repository resources are prepared by the operator for this publication fixture; the complete Temporal/GitOps lifecycle is not established.",
            "The isolated catalog persists a verified build and pending deployment handoff; desired Git publication and the AWS endpoint remain separate work."
            if admission
            else "Candidate validation reads a locked isolated catalog row; desired Git publication and a persistent product build-result transition remain separate work.",
            "Shared GitHub provider and versioned empty fixture state are retained; final project teardown requires explicit owner approval.",
            "No performance guarantee, independent manual baseline, actual billed cost or application deployment is established.",
        ],
    }
    if git:
        report["classification"] = (
            "Real hosted image publication, build admission and fenced Git publication recovery"
        )
        report["limits"][1] = (
            "Desired Git was published on a disposable branch; AWS Argo configuration, private registry binding and endpoint verification remain pending."
        )
    if aws_delivery:
        report["classification"] = (
            "Actual hosted build, admitted desired Git and AWS GitOps application through an authenticated operator tunnel"
        )
        report["limits"] = [
            "Operator-led fixture; automatic Temporal-to-application completion and developer release/deletion are not established.",
            "The endpoint is accessed through an authenticated loopback tunnel; public load balancing and a continuously hosted publisher remain pending.",
            "Single-replica Argo controllers and their read-only repository key remain on the retained cluster; final shared teardown requires explicit owner approval.",
            "A single guided sample establishes neither a performance guarantee nor manual speedup, backup restoration or actual billed charges.",
        ]
    if public:
        report["classification"] = (
            "Actual hosted build, GitOps application and disposable public AWS HTTP route"
        )
        report["limits"][1] = (
            "The public sample uses HTTP without credentials; TLS and a continuously hosted publisher are not established."
        )
    try:
        with psycopg.connect(base.conninfo("admin"), autocommit=True) as c:
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(settings.database)))
        initialize(settings)
        seed_local(settings)
        with ConnectionPool(settings.conninfo("api"), kwargs={"row_factory": dict_row}) as pool:
            accepted = Catalog(pool).create(
                settings.issuer,
                "a7912dd0-4c7d-4261-b61a-d31d737eb29d",
                str(uuid4()),
                {
                    "name": "publish-" + fixture,
                    "team": "demo-team",
                    "template": "python-http",
                    "environment": "dev",
                },
            )
        sid = str(accepted["service_id"])
        op = str(accepted["operation_id"])
        peer = str(uuid4())
        journal.update(
            service_id=sid,
            operation_id=op,
            denied_service_id=peer,
            denial_branch="idp-publish-denial-" + sid.replace("-", "")[:12],
        )
        write_private(JOURNAL, journal)
        report.update(service_id=sid, operation_id=op)
        account = json.loads((PRIVATE / "context.json").read_text())["account_id"]
        provider_arn = f"arn:aws:iam::{account}:oidc-provider/token.actions.githubusercontent.com"
        existing = optional_aws(
            ["iam", "get-open-id-connect-provider", "--open-id-connect-provider-arn", provider_arn],
            "NoSuchEntity",
            directory,
        )
        if existing is None:
            result = execute("oidc", None, "create")
            report["shared_provider_state"] = result["after_state"]
        else:
            if (
                existing["Url"] != "token.actions.githubusercontent.com"
                or "sts.amazonaws.com" not in existing["ClientIDList"]
            ):
                raise RuntimeError("incompatible_existing_github_provider")
            report["provider_reused_without_modification"] = True
        observed = aws(
            ["iam", "get-open-id-connect-provider", "--open-id-connect-provider-arn", provider_arn],
            name="publisher-shared-provider",
        )
        require(
            report,
            "shared_github_provider_and_sts_audience",
            observed["Url"] == "token.actions.githubusercontent.com"
            and "sts.amazonaws.com" in observed["ClientIDList"],
        )
        for service in [sid, peer]:
            execute("service", service, "create")
        created = execute("publisher", sid, "create")
        report["publisher_created_state"] = created["after_state"]
        role_name = "idp-publish-" + sid.replace("-", "")
        role = aws(["iam", "get-role", "--role-name", role_name], name="publisher-role-read")["Role"]
        trust = json.loads((ROOT / "deploy/ci/trust.json").read_text())
        expected = publisher_contract(account, sid, trust["subject_prefix"] + ":ref:" + trust["ref"])
        boundary = aws(
            [
                "iam",
                "get-policy-version",
                "--policy-arn",
                role["PermissionsBoundary"]["PermissionsBoundaryArn"],
                "--version-id",
                "v1",
            ],
            name="publisher-boundary-read",
        )["PolicyVersion"]["Document"]
        access = aws(
            ["iam", "get-role-policy", "--role-name", role_name, "--policy-name", "ImagePublication"],
            name="publisher-access-read",
        )["PolicyDocument"]
        attached = aws(
            ["iam", "list-attached-role-policies", "--role-name", role_name], name="publisher-role-policies"
        )
        inline = aws(
            ["iam", "list-role-policies", "--role-name", role_name], name="publisher-inline-policies"
        )
        require(
            report,
            "actual_publisher_trust_boundary_and_access",
            comparable_policy(role["AssumeRolePolicyDocument"]) == comparable_policy(expected["trust_json"])
            and comparable_policy(boundary) == comparable_policy(expected["boundary_json"])
            and comparable_policy(access) == comparable_policy(expected["access_json"])
            and not attached.get("IsTruncated")
            and not attached["AttachedPolicies"]
            and not inline.get("IsTruncated")
            and inline["PolicyNames"] == ["ImagePublication"],
        )
        if admission:
            with psycopg.connect(settings.conninfo("owner")) as c:
                c.execute("SELECT catalog.route_cloud_request(%s,%s,%s)", (op, "build-check", "build-check"))
                c.execute(
                    "SELECT catalog.select_build_request(%s,%s,%s,%s,clock_timestamp()+interval '20 minutes')",
                    (op, source, trust["repository_id"], hashlib.sha256(role["RoleId"].encode()).hexdigest()),
                )
            with ConnectionPool(settings.conninfo("build_verifier"), min_size=1, max_size=1) as pool:
                selected = BuildCatalog(pool).snapshot(op)
                require(
                    report,
                    "build_selection_persisted_before_dispatch",
                    selected["source_commit"] == source and selected["run_id"] is None,
                )
        foundation = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
        values = [role["Arn"], foundation["state_bucket_name"], "idp/services/" + peer]
        for name, value in zip(SECRETS, values):
            r = subprocess.run(
                ["gh", "secret", "set", name], input=value, capture_output=True, text=True, timeout=60
            )
            if r.returncode:
                raise RuntimeError("private_publication_secret_setup_failed")
            journal["secrets"][name] = api("actions/secrets/" + name)["updated_at"]
            write_private(JOURNAL, journal)
        journal["branch_creation_pending"] = True
        write_private(JOURNAL, journal)
        api("git/refs", "POST", {"ref": "refs/heads/" + journal["denial_branch"], "sha": source})
        journal.pop("branch_creation_pending")
        journal["branch_created"] = True
        write_private(JOURNAL, journal)
        denied = dispatch(journal, journal["denial_branch"], "denied-ref")
        receipt, archive = artifact(denied, directory)
        report["denied_ref_run"] = {
            "run_id": denied["id"],
            "url": denied["html_url"],
            "conclusion": denied["conclusion"],
            "archive": archive,
            "receipt": receipt,
        }
        require(
            report,
            "actual_foreign_ref_trust_denied",
            denied["conclusion"] == "success"
            and receipt["success"]
            and receipt["checks"].get("foreign_ref_assumption_denied") is True,
        )

        def bind_run(run_id):
            with psycopg.connect(settings.conninfo("owner")) as c:
                c.execute("SELECT catalog.bind_build_run(%s,%s,%s)", (op, str(run_id), "1"))

        positive = dispatch(journal, "main", "publish", on_ack=bind_run if admission else None)
        receipt, archive = artifact(positive, directory)
        report["publication_run"] = {
            "run_id": positive["id"],
            "url": positive["html_url"],
            "conclusion": positive["conclusion"],
            "archive": archive,
            "receipt": receipt,
        }
        require(
            report,
            "actual_scoped_upload_and_denials",
            positive["conclusion"] == "success" and receipt["success"] and all(receipt["checks"].values()),
        )
        require(
            report,
            "publisher_principal_incarnation_matches",
            receipt["principal_incarnation_sha256"] == hashlib.sha256(role["RoleId"].encode()).hexdigest(),
        )
        journal.update(image_digest=receipt["image_digest"], image_tag=receipt["image_tag"])
        write_private(JOURNAL, journal)
        own = aws(
            [
                "ecr",
                "describe-images",
                "--repository-name",
                "idp/services/" + sid,
                "--image-ids",
                "imageTag=" + receipt["image_tag"],
            ],
            name="publisher-independent-image",
        )["imageDetails"][0]
        require(report, "independent_registry_digest_matches", own["imageDigest"] == receipt["image_digest"])
        if admission:
            child = """import json,os
from pathlib import Path
from psycopg_pool import ConnectionPool
from platform_core.config import Settings
from platform_core.build_admission import BuildCatalog,GithubReader
root=Path.cwd();trust=json.loads((root/'deploy/ci/trust.json').read_text())
with ConnectionPool(Settings.load(root).conninfo('build_verifier'),min_size=1,max_size=1) as pool:
    BuildCatalog(pool).verify_and_admit(os.environ['IDP_CHECK_OPERATION'],GithubReader(trust['repository']),trust)
os._exit(73)
"""
            env = {**os.environ, "CATALOG_DB": settings.database, "IDP_CHECK_OPERATION": op}
            lost = subprocess.run(
                [str(ROOT / ".venv/bin/python"), "-c", child],
                env=env,
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=180,
            )
            write_private(directory / "verifier-lost-reply.log", lost.stdout + lost.stderr)
            with ConnectionPool(settings.conninfo("build_verifier"), min_size=1, max_size=1) as pool:
                builds = BuildCatalog(pool)
                after = builds.snapshot(op)
                require(
                    report,
                    "build_admission_survives_verifier_exit",
                    lost.returncode == 73 and after["admitted_proof"]["image_digest"] == own["imageDigest"],
                )
                replay, proof = builds.verify_and_admit(op, GithubReader(trust["repository"]), trust)
                require(
                    report,
                    "duplicate_build_returns_same_persisted_result",
                    replay["duplicate"] is True and proof == after["admitted_proof"],
                )
                try:
                    builds.admit(op, proof | {"image_digest": "sha256:" + "0" * 64})
                except RaiseException as error:
                    require(
                        report,
                        "conflicting_build_cannot_replace_digest",
                        error.diag.message_primary == "BUILD_RESULT_CONFLICT",
                    )
                else:
                    raise RuntimeError("conflicting_build_result_accepted")
            report["admitted_build_proof"] = proof
            denials = {}
            for profile in ["api", "worker", "cloud_worker"]:
                try:
                    with psycopg.connect(settings.conninfo(profile)) as c:
                        c.execute("SELECT catalog.admit_build_result(%s,%s::jsonb)", (op, json.dumps(proof)))
                except InsufficientPrivilege:
                    denials[profile] = True
                else:
                    denials[profile] = False
            report["admission_role_denials"] = denials
            require(report, "runtime_roles_cannot_admit_builds", all(denials.values()))
            with psycopg.connect(settings.conninfo("owner")) as c:
                counts = c.execute(
                    "SELECT (SELECT count(*) FROM catalog.build_results WHERE operation_id=%s),(SELECT count(*) FROM catalog.deployment_outbox WHERE operation_id=%s AND image_digest=%s AND state='pending')",
                    (op, op, proof["image_digest"]),
                ).fetchone()
            require(report, "one_build_result_and_one_pending_deployment_handoff", counts == (1, 1))
            if git:
                report["git_publication"] = check_git(settings, journal, JOURNAL, api)
                require(
                    report,
                    "actual_git_publication_and_lost_reply_recovery",
                    all(report["git_publication"]["checks"].values()),
                )
                if aws_delivery:
                    report["aws_delivery"] = check_aws_delivery(settings, journal, JOURNAL, public=public)
                    require(
                        report,
                        "actual_aws_gitops_endpoint_isolation_and_recovery",
                        report["aws_delivery"]["success"],
                    )

        if public:
            report["public_routing"] = report["aws_delivery"]["public_routing"]
            require(
                report,
                "actual_public_endpoint_denial_replacement_and_withdrawal",
                report["public_routing"]["success"],
            )

        request = build_request(sid, op, "1", source, str(positive["id"]), str(positive["run_attempt"]))

        def intent(connection):
            row = connection.execute(
                "SELECT o.id AS operation_id,s.id AS service_id,s.generation,s.desired_state,o.state FROM catalog.operations o JOIN catalog.services s ON s.id=o.service_id WHERE o.id=%s FOR UPDATE OF s,o",
                (op,),
            ).fetchone()
            return dict(row, service_id=str(row["service_id"]), operation_id=str(row["operation_id"]))

        with psycopg.connect(settings.conninfo("owner"), row_factory=dict_row) as c:
            digest = validate_candidate(request, receipt, positive, intent(c), trust["repository_id"])
            require(report, "candidate_matches_current_locked_catalog_request", digest == own["imageDigest"])
            c.execute("UPDATE catalog.services SET generation=2 WHERE id=%s", (sid,))
            try:
                validate_candidate(request, receipt, positive, intent(c), trust["repository_id"])
            except Rejected:
                require(report, "stale_catalog_generation_candidate_rejected", True)
            else:
                raise RuntimeError("stale_candidate_was_accepted")
            row = c.execute(
                "SELECT o.state,s.observed_health FROM catalog.operations o JOIN catalog.services s ON s.id=o.service_id WHERE o.id=%s",
                (op,),
            ).fetchone()
            require(
                report,
                "publication_does_not_complete_application",
                row["state"] == "accepted" and row["observed_health"] == "unknown",
            )
        if admission:
            with ConnectionPool(settings.conninfo("build_verifier"), min_size=1, max_size=1) as pool:
                try:
                    BuildCatalog(pool).admit(op, proof)
                except RaiseException as error:
                    require(
                        report,
                        "database_rechecks_generation_after_verification",
                        error.diag.message_primary == "STALE_BUILD_OPERATION",
                    )
                else:
                    raise RuntimeError("stale_persisted_build_was_admitted")

        report["cleanup"] = cleanup(journal)
        require(
            report,
            "owned_fixtures_removed_and_state_preserved",
            all(
                v["tracked_resource_count"] == 0 and v["backup_verified"]
                for v in report["cleanup"]["service_states"].values()
            )
            and report["cleanup"]["publisher_state"]["tracked_resource_count"] == 0,
        )
        report["success"] = len(report["checks"]) == expected_checks and all(report["checks"].values())
    except Exception as error:
        report["failure_type"] = type(error).__name__
        report["failure_step"] = (
            str(error) if isinstance(error, RuntimeError) else "publisher_fixture_step_failed"
        )
        report["reconciliation_required"] = True
    finally:
        git_observation = directory / "git-observation.json"
        if git and git_observation.exists():
            report["git_publication"] = json.loads(git_observation.read_text())
        aws_observation = directory / "aws-delivery-observation.json"
        if aws_delivery and aws_observation.exists():
            report["aws_delivery"] = json.loads(aws_observation.read_text())
        public_observation = directory / "public-routing-observation.json"
        if public and public_observation.exists():
            report["public_routing"] = json.loads(public_observation.read_text())
        report["finished_at"] = datetime.now(UTC).isoformat()
        report_path.write_text(json.dumps(report, indent=2) + "\n")
    return report


def show(admission=False, git=False, aws_delivery=False, public=False):
    aws_delivery = aws_delivery or public
    git = git or aws_delivery
    expected_checks = 20 if public else 19 if aws_delivery else 18 if git else 17 if admission else 10
    r = json.loads(
        (
            PUBLIC_REPORT
            if public
            else AWS_REPORT
            if aws_delivery
            else GIT_REPORT
            if git
            else ADMISSION_REPORT
            if admission
            else REPORT
        ).read_text()
    )
    return {
        k: r.get(k)
        for k in [
            "source_commit",
            "fixture_id",
            "service_id",
            "operation_id",
            "started_at",
            "finished_at",
            "limits",
        ]
    } | {
        "passing_checks": f"{sum(v is True for v in r['checks'].values())}/{expected_checks}",
        "success": r.get("success") is True
        and len(r["checks"]) == expected_checks
        and all(r["checks"].values()),
        "image_digest": r.get("publication_run", {}).get("receipt", {}).get("image_digest"),
        "negative_run": r.get("denied_ref_run", {}).get("run_id"),
        "publication_run": r.get("publication_run", {}).get("run_id"),
        **(
            {
                "aws_checks": f"{sum(r['aws_delivery']['checks'].values())}/{len(r['aws_delivery']['checks'])}",
                "endpoint_response": r["aws_delivery"].get("endpoint_response"),
                "submission_to_endpoint_seconds": r["aws_delivery"].get(
                    "submission_to_verified_endpoint_seconds"
                ),
                "drift_recovery_seconds": r["aws_delivery"].get("drift_recovery", {}).get("seconds"),
                "pod_replacement_seconds": r["aws_delivery"].get("pod_replacement", {}).get("seconds"),
                "public_endpoint_verified": False,
            }
            if aws_delivery and "aws_delivery" in r
            else {}
        ),
        **(
            {
                "public_endpoint_verified": r["public_routing"].get("public_endpoint_verified", False),
                "routing_checks": f"{sum(r['public_routing']['checks'].values())}/{len(r['public_routing']['checks'])}",
                "public_endpoint_response": r["public_routing"].get("endpoint_response"),
                "route_to_response_seconds": r["public_routing"].get(
                    "route_submission_to_verified_response_seconds"
                ),
                "public_recovery_seconds": r["public_routing"].get("public_pod_recovery", {}).get("seconds"),
                "protocol": r["public_routing"].get("protocol"),
                "route_resources_removed": r["public_routing"].get("success", False),
            }
            if public and "public_routing" in r
            else {}
        ),
        **(
            {
                "git_commit": r["git_publication"]["candidate_commit"],
                "git_checks": f"{sum(r['git_publication']['checks'].values())}/{len(r['git_publication']['checks'])}",
                "recovery_observation_seconds": r["git_publication"]["recovery_observation_seconds"],
            }
            if git and "git_publication" in r
            else {}
        ),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["check", "show"])
    p.add_argument("--admission", action="store_true")
    p.add_argument("--git", action="store_true")
    p.add_argument("--aws-delivery", action="store_true")
    p.add_argument("--public", action="store_true")
    args = p.parse_args()
    r = (
        check(args.admission, args.git, args.aws_delivery, args.public)
        if args.command == "check"
        else show(args.admission, args.git, args.aws_delivery, args.public)
    )
    print(json.dumps({k: v for k, v in r.items() if k != "input_checksums"}, indent=2))
    if not r["success"]:
        raise SystemExit(1)
