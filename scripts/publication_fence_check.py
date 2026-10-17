"""Observe both barriers on a new disposable role/repository, keeping the real service intact."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
import time
import traceback
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import aws_delete_prepare as preparation
import psycopg

from platform_core.cloud_bootstrap import PRIVATE, ROOT, write_private
from platform_core.cloud_foundation import committed
from platform_core.cloud_system_network import check_policies
from platform_core.config import Settings
from platform_core.deletion_inventory import catalog_boundary, checksum, require, retained_scope
from platform_core.publication import comparable_policy, publisher_contract
from platform_core.publication_fence import POLICY_NAME, AwsFenceApi, PublicationFence, durable_save, target
from platform_core.web_identity import AwsFailure

REPORT = ROOT / "evidence/service-deletions/publication-fence-check.json"
JOURNAL = PRIVATE / "publication-fence-check.json"
RECOVERY_REPORT = REPORT.with_name("publication-fence-recovery-check.json")
RECOVERY_JOURNAL = PRIVATE / "publication-fence-recovery.json"
FILES = (
    "src/platform_core/publication_fence.py",
    "tests/test_publication_fence.py",
    "scripts/publication_fence_check.py",
    "src/platform_core/web_identity.py",
)
EXPECTED_CHECKS = 18


def inputs(recovery=False):
    result = preparation.inputs() | {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in FILES}
    if recovery:
        result[str(REPORT.relative_to(ROOT))] = hashlib.sha256(REPORT.read_bytes()).hexdigest()
    return result


def recovery_checkpoint(failed, journal, trace, actions_exist):
    require(
        failed.get("success") is False
        and failed.get("failure_type") == "TimeoutExpired"
        and failed.get("checks") == {"selected_operator_address_and_retained_catalog_guard": True}
        and failed.get("source_commit") == journal.get("source_commit")
        and failed.get("service_id") == journal.get("service_id")
        and failed.get("fixture_id") == journal.get("fixture_id")
        and all(
            failed.get(k) is False
            for k in ("retained_service_fenced", "deletion_request_created", "shared_project_removed")
        )
        and journal.get("completed") is False
        and journal.get("creation_intent") is True
        and bool(journal.get("role_created", {}).get("id"))
        and bool(journal.get("repository_created", {}).get("created_at"))
        and not actions_exist
        and not journal.get("cleanup_intent")
        and "TimeoutExpired" in trace
        and "'iam', 'put-role-policy'" in trace
        and "'--policy-name', 'PublishOwnImages'" in trace,
        "fence_probe_original_setup_timeout_required",
    )


def call(args, env=None):
    """Capture only in memory: STS responses must never pass through a logging helper."""
    selected_env = dict(os.environ if env is None else env)
    selected_env.update(
        AWS_MAX_ATTEMPTS="1", AWS_RETRY_MODE="standard", AWS_CLI_AUTO_PROMPT="off", AWS_PAGER=""
    )
    r = subprocess.run(
        ["aws", *args, "--region", "us-east-1", "--output", "json", "--no-cli-pager"],
        env=selected_env,
        capture_output=True,
        text=True,
        timeout=90,
    )
    if r.returncode:
        match = re.search(r"An error occurred \(([A-Za-z0-9.]+)\)", r.stderr)
        raise AwsFailure(match[1] if match else "unclassified")
    return json.loads(r.stdout) if r.stdout.strip() else {}


def session(role, name):
    value = call(
        ["sts", "assume-role", "--role-arn", role, "--role-session-name", name, "--duration-seconds", "900"]
    )
    c = value["Credentials"]
    require(
        all(
            isinstance(c.get(k), str) and c[k]
            for k in ("AccessKeyId", "SecretAccessKey", "SessionToken", "Expiration")
        ),
        "fence_probe_session_shape",
    )
    remaining = (datetime.fromisoformat(c["Expiration"]) - datetime.now(UTC)).total_seconds()
    require(0 < remaining <= 905, "fence_probe_session_expiry")
    env = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")}
    env.update(
        AWS_ACCESS_KEY_ID=c["AccessKeyId"],
        AWS_SECRET_ACCESS_KEY=c["SecretAccessKey"],
        AWS_SESSION_TOKEN=c["SessionToken"],
        AWS_CONFIG_FILE=os.devnull,
        AWS_SHARED_CREDENTIALS_FILE=os.devnull,
        AWS_EC2_METADATA_DISABLED="true",
        AWS_DEFAULT_REGION="us-east-1",
        AWS_PAGER="",
    )
    return env, c["Expiration"]


def until(action, accepted, retry_codes=(), seconds=120):
    start = time.monotonic()
    attempts = 0
    while True:
        attempts += 1
        try:
            result = action()
        except AwsFailure as e:
            if e.code not in retry_codes:
                raise
        else:
            if accepted(result):
                return result, {"attempts": attempts, "elapsed_seconds": time.monotonic() - start}
        require(time.monotonic() - start < seconds, "fence_probe_propagation_unproven")
        time.sleep(3)


def upload(repository, env=None):
    return call(["ecr", "initiate-layer-upload", "--repository-name", repository], env)


def denied(repository, env=None):
    try:
        upload(repository, env)
    except AwsFailure as e:
        require(e.code in {"AccessDeniedException", "AccessDenied"}, "fence_probe_not_an_access_denial")
        return e.code
    return None


def rows(settings):
    with psycopg.connect(settings.conninfo("owner")) as c:
        c.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        return preparation.catalog_rows(c)


def check(recovery=False):
    report_path, journal_path = (RECOVERY_REPORT, RECOVERY_JOURNAL) if recovery else (REPORT, JOURNAL)
    require(
        not report_path.exists() and not journal_path.exists(), "preserve_original_publication_fence_check"
    )
    original = None
    if recovery:
        original = json.loads(JOURNAL.read_text())
        old_dir = Path(original["directory"])
        recovery_checkpoint(
            json.loads(REPORT.read_text()),
            original,
            (old_dir / "failure.log").read_text(),
            (old_dir / "actions.json").exists(),
        )
    checksums = inputs(recovery)
    revision = committed(checksums)
    network = check_policies()
    retained_file = preparation.release.JOURNAL
    retained = json.loads(retained_file.read_text())
    retained_scope(retained)
    settings = replace(Settings.load(ROOT), database=retained["database"])
    before = rows(settings)
    previous = json.loads((Path(retained["directory"]) / "release-result.json").read_text())
    catalog_boundary(before, retained, previous)
    original_files = {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in (
            retained_file,
            preparation.release.RELEASE_REPORT,
            preparation.REPORT,
            preparation.RECOVERY_REPORT,
            preparation.JOURNAL,
            preparation.RECOVERY_JOURNAL,
        )
    }
    selected_account = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
    operator = call(["sts", "get-caller-identity"])
    require(
        operator["Account"] == selected_account["account_id"]
        and operator["Arn"] == selected_account["operator_principal_arn"],
        "fence_probe_operator",
    )
    sid, fixture = (
        (original["service_id"], original["fixture_id"]) if recovery else (str(uuid4()), uuid4().hex[:12])
    )
    require(sid != retained["service_id"], "fence_probe_isolation")
    contract = publisher_contract(operator["Account"], sid, "unused-operator-fixture")
    directory = PRIVATE / (("publication-fence-recovery-" if recovery else "publication-fence-") + fixture)
    directory.mkdir(mode=0o700)
    write_private(directory / "retained-catalog-before.json", before)
    write_private(directory / "retained-artifact-hashes.json", original_files)
    plan = {
        "Version": "2012-10-17",
        "Statement": [{"Effect": "Allow", "Principal": {"AWS": operator["Arn"]}, "Action": "sts:AssumeRole"}],
    }
    tags = {
        "Project": "idp",
        "ServiceId": sid,
        "ManagedBy": "idp-publication-fence-check",
        "Fixture": fixture,
    }
    journal = {
        "fixture_id": fixture,
        "service_id": sid,
        "source_commit": revision,
        "directory": str(directory),
        "role_name": contract["role_name"],
        "repository_name": contract["repository_name"],
        "creation_intent": True,
        "completed": False,
    }
    preserved = {}
    if recovery:
        require(
            before == json.loads((old_dir / "retained-catalog-before.json").read_text()),
            "fence_probe_original_catalog_changed",
        )
        require(
            all(
                hashlib.sha256(Path(n).read_bytes()).hexdigest() == h
                for n, h in json.loads((old_dir / "retained-artifact-hashes.json").read_text()).items()
            ),
            "fence_probe_retained_artifacts_changed",
        )
        preserved = {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                REPORT,
                JOURNAL,
                old_dir / "failure.log",
                old_dir / "report.json",
                old_dir / "retained-catalog-before.json",
                old_dir / "retained-artifact-hashes.json",
            )
        }
        journal["original_artifact_hashes"] = preserved
        journal["original_directory"] = str(old_dir)
        journal["role_created"] = original["role_created"]
        journal["repository_created"] = original["repository_created"]
    durable_save(journal_path, journal)
    report = {
        "classification": "Actual AWS publication barriers on an isolated operator-trusted role and empty repository; not retained-service deletion",
        "source_commit": revision,
        "input_checksums": checksums,
        "fixture_id": fixture,
        "service_id": sid,
        "retained_service_id": retained["service_id"],
        "started_at": datetime.now(UTC).isoformat(),
        "expected_checks": EXPECTED_CHECKS + (2 if recovery else 0),
        "checks": {},
        "observations": {},
        "success": False,
        "retained_service_fenced": False,
        "deletion_request_created": False,
        "shared_project_removed": False,
        "session_credentials_written_to_disk": False,
        "github_oidc_tested_here": False,
        "image_payload_uploaded": False,
        "full_image_pull_tested": False,
        "manual_effort_seconds": None,
        "baseline_seconds": None,
        "limits": [
            "This isolated role trusts the selected operator, not GitHub OIDC; the retained generation-two publisher is untouched.",
            "Live probes use InitiateLayerUpload and empty-repository reads; full push, existing registry token, in-flight request draining and full pull are untested here.",
            "The lost acknowledgement is injected after AWS accepts the identity policy; restart recovery is a new controller over the same durable journal in this process.",
            "AWS policy APIs have no compare-and-swap; readbacks and a local lock do not exclude another administrator or prove perpetual denial.",
            "The full service-removal adapter and independent AWS absence audit remain pending; final shared teardown requires explicit owner approval.",
        ],
    }

    def record(name, condition):
        report["checks"][name] = bool(condition)
        require(condition, "fence_probe_" + name)

    try:
        record(
            "selected_operator_address_and_retained_catalog_guard", network["exact_policy_content_verified"]
        )
        if not recovery:
            repository = call(
                [
                    "ecr",
                    "create-repository",
                    "--repository-name",
                    contract["repository_name"],
                    "--image-tag-mutability",
                    "IMMUTABLE",
                    "--encryption-configuration",
                    "encryptionType=AES256",
                    "--tags",
                    json.dumps([{"Key": k, "Value": v} for k, v in tags.items()]),
                ]
            )["repository"]
            journal["repository_created"] = {
                "arn": repository["repositoryArn"],
                "created_at": repository["createdAt"],
            }
            durable_save(journal_path, journal)
            role = call(
                [
                    "iam",
                    "create-role",
                    "--role-name",
                    contract["role_name"],
                    "--assume-role-policy-document",
                    json.dumps(plan),
                    "--tags",
                    json.dumps([{"Key": k, "Value": v} for k, v in tags.items()]),
                ]
            )["Role"]
            journal["role_created"] = {"arn": role["Arn"], "id": role["RoleId"]}
            durable_save(journal_path, journal)
            call(
                [
                    "iam",
                    "put-role-policy",
                    "--role-name",
                    contract["role_name"],
                    "--policy-name",
                    "PublishOwnImages",
                    "--policy-document",
                    json.dumps(contract["access_json"]),
                ]
            )
        else:
            role = {"Arn": original["role_created"]["arn"], "RoleId": original["role_created"]["id"]}
            repository = {"createdAt": original["repository_created"]["created_at"]}
            probe = AwsFenceApi(call, contract["role_name"], contract["repository_name"], AwsFailure)
            current = probe.snapshot()
            require(
                current["role"]["id"] == role["RoleId"]
                and current["role"]["arn"] == role["Arn"]
                and current["repository"]["arn"] == original["repository_created"]["arn"]
                and current["repository"]["created_at"] == repository["createdAt"]
                and current["role"]["tags"] == current["repository"]["tags"] == tags
                and current["role"]["trust"] == comparable_policy(plan)
                and current["role"]["attached"] == []
                and current["role"]["boundary"] is None
                and current["identity_fence"] is None
                and current["repository_fence"] is None,
                "fence_probe_original_setup_resources_changed",
            )
            grants = comparable_policy({"PublishOwnImages": contract["access_json"]})
            require(current["role"]["inline"] in ({}, grants), "fence_probe_foreign_setup_policy")
            record("same_original_setup_timeout_checkpoint_and_resources", True)
            if not current["role"]["inline"]:
                # Reapplying this identical grant is idempotent. A delayed first call writes the
                # same slot/value and cannot remove the separate unconditional deny installed later.
                journal["baseline_grant_repair_dispatched"] = True
                durable_save(journal_path, journal)
                call(
                    [
                        "iam",
                        "put-role-policy",
                        "--role-name",
                        contract["role_name"],
                        "--policy-name",
                        "PublishOwnImages",
                        "--policy-document",
                        json.dumps(contract["access_json"]),
                    ]
                )
            report["original_failed_report_sha256"] = preserved[str(REPORT)]
            report["original_failed_source_commit"] = json.loads(REPORT.read_text())["source_commit"]
            report["original_failure_trace_sha256"] = preserved[str(old_dir / "failure.log")]
            report["baseline_grant_repair_dispatched"] = journal.get(
                "baseline_grant_repair_dispatched", False
            )
            report["setup_repair_boundary"] = (
                "Same fixture; identical setup grant may be dispatched again after original incarnation/policy reconciliation. Physical fence writes are not retried."
            )

        class CountingApi(AwsFenceApi):
            def put(self, kind, policy):
                report["observations"].setdefault("policy_write_calls", []).append(kind)
                super().put(kind, policy)

        api = CountingApi(call, contract["role_name"], contract["repository_name"], AwsFailure)
        raw, wait = until(
            api.snapshot,
            lambda s: (
                comparable_policy(s["role"]["inline"])
                == comparable_policy({"PublishOwnImages": contract["access_json"]})
            ),
        )
        require(
            raw["role"]["id"] == role["RoleId"]
            and raw["repository"]["created_at"] == repository["createdAt"]
            and raw["role"]["tags"] == raw["repository"]["tags"] == tags
            and raw["role"]["trust"] == comparable_policy(plan)
            and raw["role"]["attached"] == []
            and raw["role"]["boundary"] is None,
            "fence_probe_original_resources",
        )
        selected = target(raw, sid, operator["Account"])
        write_private(directory / "selected.json", selected)
        record("new_owned_role_and_repository_incarnations_pinned", True)
        (old_env, old_expiry), _ = until(
            lambda: session(role["Arn"], "idp-fence-existing-" + fixture), lambda _: True, ("AccessDenied",)
        )
        old_identity = call(["sts", "get-caller-identity"], old_env)
        record(
            "existing_session_bound_to_selected_role_id",
            old_identity["UserId"] == role["RoleId"] + ":idp-fence-existing-" + fixture,
        )
        _, wait = until(
            lambda: upload(contract["repository_name"], old_env),
            lambda r: bool(r.get("uploadId")),
            ("AccessDeniedException", "AccessDenied"),
        )
        report["observations"]["baseline_role_upload"] = wait
        record("existing_session_upload_allowed_before_barrier", True)
        record(
            "operator_upload_allowed_before_repository_barrier",
            bool(upload(contract["repository_name"]).get("uploadId")),
        )
        action_file = directory / "actions.json"

        class LostReplyApi:
            def snapshot(self):
                return api.snapshot()

            def put(self, kind, policy):
                api.put(kind, policy)
                raise TimeoutError("injected_after_accepted_policy_write")

        c = PublicationFence(selected, LostReplyApi(), lambda r: durable_save(action_file, r))
        try:
            c.install("identity")
        except TimeoutError as e:
            require(str(e) == "injected_after_accepted_policy_write", "fence_probe_actual_lost_reply")
        else:
            require(False, "fence_probe_fault_not_reached")
        record(
            "identity_write_reply_lost_after_aws_acceptance",
            json.loads(action_file.read_text())["steps"]["identity"]["state"] == "dispatched",
        )
        c = PublicationFence(
            selected, api, lambda r: durable_save(action_file, r), json.loads(action_file.read_text())
        )
        _, wait = until(lambda: c.reconcile("identity"), bool)
        report["observations"]["identity_readback_recovery"] = wait
        record(
            "same_durable_action_reconciled_without_second_identity_write",
            report["observations"]["policy_write_calls"] == ["identity"],
        )
        code, wait = until(lambda: denied(contract["repository_name"], old_env), bool)
        require(
            datetime.fromisoformat(old_expiry) > datetime.now(UTC),
            "fence_probe_old_session_must_not_be_expired",
        )
        report["observations"]["existing_session_denial"] = wait | {
            "code": code,
            "credential_expiry": old_expiry,
        }
        record("same_unexpired_existing_session_upload_denied", True)
        new_env, new_expiry = session(role["Arn"], "idp-fence-fresh-" + fixture)
        record(
            "fresh_session_bound_to_same_role_id",
            call(["sts", "get-caller-identity"], new_env)["UserId"]
            == role["RoleId"] + ":idp-fence-fresh-" + fixture,
        )
        code, wait = until(lambda: denied(contract["repository_name"], new_env), bool)
        require(
            datetime.fromisoformat(new_expiry) > datetime.now(UTC),
            "fence_probe_new_session_must_not_be_expired",
        )
        report["observations"]["fresh_session_denial"] = wait | {
            "code": code,
            "credential_expiry": new_expiry,
        }
        record("fresh_unexpired_session_upload_denied", True)
        record(
            "operator_upload_still_allowed_before_repository_policy",
            bool(upload(contract["repository_name"]).get("uploadId")),
        )
        c.install("repository")
        until(lambda: c.reconcile("repository"), bool)
        code, wait = until(lambda: denied(contract["repository_name"]), bool)
        report["observations"]["operator_repository_denial"] = wait | {"code": code}
        record("repository_policy_independently_denies_operator_upload", True)
        for _ in range(3):
            require(
                denied(contract["repository_name"], old_env)
                and denied(contract["repository_name"], new_env)
                and denied(contract["repository_name"]),
                "fence_probe_denial_recheck",
            )
        record("three_further_existing_fresh_operator_denial_rounds", True)
        images = call(
            ["ecr", "describe-images", "--repository-name", contract["repository_name"], "--no-paginate"]
        )
        layers = call(
            [
                "ecr",
                "batch-check-layer-availability",
                "--repository-name",
                contract["repository_name"],
                "--layer-digests",
                "sha256:" + "0" * 64,
            ]
        )
        record(
            "operator_repository_reads_allowed_and_no_images",
            images.get("imageDetails") == []
            and not images.get("nextToken")
            and isinstance(layers.get("failures"), list),
        )
        final = c.read()
        write_private(directory / "fenced-readback.json", final)
        record(
            "both_exact_policies_and_original_incarnations_read_back",
            c.journal["steps"]["repository"]["state"] == "observed",
        )
        # Only the freshly created empty fixture is retired, with another exact read first.
        require(c.read() == final, "fence_probe_cleanup_resource_changed")
        journal["cleanup_intent"] = {"target_sha256": checksum(selected), "steps": []}
        durable_save(journal_path, journal)
        call(["ecr", "delete-repository", "--repository-name", contract["repository_name"]])
        journal["cleanup_intent"]["steps"].append("repository_removed")
        durable_save(journal_path, journal)
        for policy_name in (POLICY_NAME, "PublishOwnImages"):
            require(
                call(["iam", "get-role", "--role-name", contract["role_name"]])["Role"]["RoleId"]
                == role["RoleId"],
                "fence_probe_cleanup_role_replaced",
            )
            call(
                [
                    "iam",
                    "delete-role-policy",
                    "--role-name",
                    contract["role_name"],
                    "--policy-name",
                    policy_name,
                ]
            )
            journal["cleanup_intent"]["steps"].append("policy_removed:" + policy_name)
            durable_save(journal_path, journal)
        require(
            call(["iam", "get-role", "--role-name", contract["role_name"]])["Role"]["RoleId"]
            == role["RoleId"],
            "fence_probe_cleanup_role_replaced",
        )
        call(["iam", "delete-role", "--role-name", contract["role_name"]])
        journal["cleanup_intent"]["steps"].append("role_removed")
        durable_save(journal_path, journal)
        absent = []
        for args, code in (
            (["iam", "get-role", "--role-name", contract["role_name"]], "NoSuchEntity"),
            (
                ["ecr", "describe-repositories", "--repository-names", contract["repository_name"]],
                "RepositoryNotFoundException",
            ),
        ):
            try:
                call(args)
            except AwsFailure as e:
                require(e.code == code, "fence_probe_absence_uncertain")
                absent.append(code)
        record("only_new_empty_fixture_removed_and_absence_read_back", len(absent) == 2)
        after = rows(settings)
        write_private(directory / "retained-catalog-after.json", after)
        catalog_boundary(after, retained, previous)
        record(
            "all_retained_catalog_rows_and_preparation_artifacts_unchanged",
            after == before
            and all(
                hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest
                for p, digest in original_files.items()
            ),
        )
        record("committed_execution_inputs_unchanged", inputs(recovery) == checksums)
        if recovery:
            record(
                "all_original_failed_attempt_artifacts_preserved",
                all(hashlib.sha256(Path(n).read_bytes()).hexdigest() == h for n, h in preserved.items()),
            )
        report["retained_catalog_table_count"] = len(before)
        report["retained_catalog_rowsets_sha256"] = checksum(before)
        report["target_sha256"] = checksum(selected)
        report["action_journal_sha256"] = hashlib.sha256(action_file.read_bytes()).hexdigest()
        report["observations"]["experiment_start_to_reconciliation_seconds"] = (
            datetime.now(UTC) - datetime.fromisoformat(report["started_at"])
        ).total_seconds()
        report["success"] = len(report["checks"]) == report["expected_checks"] and all(
            report["checks"].values()
        )
        require(report["success"], "fence_probe_incomplete_conditions")
        journal["completed"] = True
        durable_save(journal_path, journal)
    except Exception as error:
        write_private(directory / "failure.log", traceback.format_exc())
        report["failure_type"] = type(error).__name__
        raise
    finally:
        report["observed_at"] = datetime.now(UTC).isoformat()
        write_private(directory / "report.json", report)
        report_path.write_text(json.dumps(report, indent=2) + "\n")
        # This report contains metadata only. Both temporary session environments die with this process.
    return report


def show():
    report = json.loads((RECOVERY_REPORT if RECOVERY_REPORT.exists() else REPORT).read_text())
    return {k: v for k, v in report.items() if k not in {"input_checksums", "checks", "observations"}} | {
        "policy_write_calls": report["observations"].get("policy_write_calls", []),
        "denial_codes": {
            k: v["code"] for k, v in report["observations"].items() if isinstance(v, dict) and "code" in v
        },
        "passing_checks": f"{sum(report['checks'].values())}/{report['expected_checks']}",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("check", "resume", "show"))
    action = parser.parse_args().action
    if action == "show":
        print(json.dumps(show(), indent=2))
    else:
        PRIVATE.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (PRIVATE / "publication-fence.lock").open("a") as lock:
            os.chmod(lock.name, 0o600)
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = check(recovery=action == "resume")
        print(json.dumps({"success": result["success"], "checks": len(result["checks"])}))
