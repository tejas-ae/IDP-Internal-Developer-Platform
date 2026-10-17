"""Correct one definitively rejected repository policy on the original fenced fixture."""

import argparse
import fcntl
import hashlib
import json
import os
import traceback
from datetime import UTC, datetime
from pathlib import Path

import publication_fence_check as first

from platform_core.cloud_bootstrap import PRIVATE, ROOT, write_private
from platform_core.cloud_foundation import committed
from platform_core.cloud_system_network import check_policies
from platform_core.deletion_inventory import checksum, require
from platform_core.publication_fence import POLICY_NAME, AwsFenceApi, PublicationFence, durable_save, policies
from platform_core.web_identity import AwsFailure

REPORT = first.REPORT.with_name("publication-fence-repository-recovery-check.json")
JOURNAL = PRIVATE / "publication-fence-repository-recovery.json"
EXPECTED = 16
READ_REPORT = REPORT.with_name("publication-fence-read-recovery-check.json")
READ_JOURNAL = PRIVATE / "publication-fence-read-recovery.json"


def inputs(resume_read=False):
    result = first.inputs(True)
    for p in (Path(__file__), first.RECOVERY_REPORT):
        result[str(p.relative_to(ROOT))] = hashlib.sha256(p.read_bytes()).hexdigest()
    if resume_read:
        result[str(REPORT.relative_to(ROOT))] = hashlib.sha256(REPORT.read_bytes()).hexdigest()
    return result


def checkpoint(report, journal, actions, trace):
    require(
        report.get("success") is False
        and report.get("failure_type") == "AwsFailure"
        and len(report.get("checks", {})) == 12
        and all(report["checks"].values())
        and "operator_upload_still_allowed_before_repository_policy" in report["checks"]
        and report.get("source_commit") == journal.get("source_commit")
        and report.get("service_id") == journal.get("service_id")
        and journal.get("completed") is False
        and not journal.get("cleanup_intent")
        and actions.get("steps", {}).get("identity", {}).get("state") == "observed"
        and actions.get("steps", {}).get("repository", {}).get("state") == "dispatched"
        and report.get("observations", {}).get("policy_write_calls") == ["identity", "repository"]
        and trace.rstrip().endswith("aws_request_failed_InvalidParameterException")
        and all(
            report.get(k) is False
            for k in ("retained_service_fenced", "deletion_request_created", "shared_project_removed")
        ),
        "repository_recovery_exact_rejected_action_required",
    )


def read_checkpoint(report, journal, actions_exist, trace):
    require(
        report.get("success") is False
        and report.get("failure_type") == "TimeoutExpired"
        and report.get("checks")
        == {
            "selected_operator_network_and_unchanged_retained_catalog": True,
            "exact_definitive_rejection_and_original_action_fingerprints": True,
        }
        and report.get("source_commit") == journal.get("source_commit")
        and report.get("service_id") == journal.get("service_id")
        and journal.get("completed") is False
        and not journal.get("cleanup_intent")
        and not actions_exist
        and report.get("policy_write_calls_this_continuation") == []
        and "'iam', 'list-role-policies'" in trace
        and "TimeoutExpired" in trace,
        "repository_recovery_read_only_timeout_required",
    )


def check(resume_read=False):
    report_path, journal_path = (READ_REPORT, READ_JOURNAL) if resume_read else (REPORT, JOURNAL)
    require(not report_path.exists() and not journal_path.exists(), "preserve_repository_recovery")
    startup = None
    if resume_read:
        startup = json.loads(JOURNAL.read_text())
        startup_dir = Path(startup["directory"])
        read_checkpoint(
            json.loads(REPORT.read_text()),
            startup,
            (startup_dir / "actions.json").exists(),
            (startup_dir / "failure.log").read_text(),
        )
    prior = json.loads(first.RECOVERY_REPORT.read_text())
    old = json.loads(first.RECOVERY_JOURNAL.read_text())
    old_dir = Path(old["directory"])
    actions = json.loads((old_dir / "actions.json").read_text())
    checkpoint(prior, old, actions, (old_dir / "failure.log").read_text())
    checksums = inputs(resume_read)
    source = committed(checksums)
    network = check_policies()
    retained = json.loads(first.preparation.release.JOURNAL.read_text())
    settings = first.replace(first.Settings.load(ROOT), database=retained["database"])
    before = first.rows(settings)
    require(
        before == json.loads((old_dir / "retained-catalog-before.json").read_text()),
        "repository_recovery_retained_catalog_changed",
    )
    selected = json.loads((old_dir / "selected.json").read_text())
    require(
        actions["target"] == selected and actions["target_sha256"] == checksum(selected),
        "repository_recovery_target_changed",
    )
    invalid = policies(selected["repository"]["arn"])
    invalid["repository"]["Statement"][0]["Resource"] = selected["repository"]["arn"]
    require(
        all(actions["steps"][k]["policy_sha256"] == checksum(invalid[k]) for k in ("identity", "repository")),
        "repository_recovery_original_policy_changed",
    )
    directory = PRIVATE / (
        ("publication-fence-read-recovery-" if resume_read else "publication-fence-repository-recovery-")
        + old["fixture_id"]
    )
    directory.mkdir(mode=0o700)
    preserved = json.loads((old_dir / "retained-artifact-hashes.json").read_text())
    require(
        all(hashlib.sha256(Path(n).read_bytes()).hexdigest() == h for n, h in preserved.items()),
        "repository_recovery_retained_artifacts_changed",
    )
    for p in (first.REPORT, first.JOURNAL, first.RECOVERY_REPORT, first.RECOVERY_JOURNAL, *old_dir.iterdir()):
        if p.is_file():
            preserved[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    if resume_read:
        for p in (REPORT, JOURNAL, *startup_dir.iterdir()):
            if p.is_file():
                preserved[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    write_private(directory / "retained-catalog-before.json", before)
    write_private(directory / "original-artifact-hashes.json", preserved)
    write_private(directory / "selected.json", selected)
    journal = old | {
        "directory": str(directory),
        "source_commit": source,
        "original_directory": str(old_dir),
        "completed": False,
        "rejected_action_journal_sha256": hashlib.sha256((old_dir / "actions.json").read_bytes()).hexdigest(),
    }
    durable_save(journal_path, journal)
    report = {
        "classification": "Actual corrected repository fence on the original isolated fixture; earlier session and identity recovery proofs are saved observations",
        "source_commit": source,
        "input_checksums": checksums,
        "fixture_id": old["fixture_id"],
        "service_id": old["service_id"],
        "retained_service_id": retained["service_id"],
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "expected_checks": EXPECTED,
        "success": False,
        "original_setup_failure_sha256": preserved[str(first.REPORT)],
        "repository_rejection_report_sha256": preserved[str(first.RECOVERY_REPORT)],
        "repository_rejection_source": prior["source_commit"],
        "rejected_action_journal_sha256": journal["rejected_action_journal_sha256"],
        "saved_prior_identity_observations": prior["observations"],
        "prior_observed_at": prior["observed_at"],
        "policy_write_calls_this_continuation": [],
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
            "The original existing/fresh session denials and identity lost-reply recovery are saved at the prior source; their credentials are not restored or replayed here.",
            "This continuation tests a newly issued session and operator upload denial after the corrected repository policy, plus empty-repository reads; full push/pull and old registry tokens remain untested.",
            "Resource wildcard is scoped by the repository-policy attachment; the exact repository ARN/creation identity is separately pinned. The rejected original action and reports remain unchanged.",
            "No identity policy is repeated here. A new corrected repository action follows definitive InvalidParameterException and fresh unchanged-resource/absent-policy reads, not an uncertain-write retry.",
            "AWS policy APIs have no incarnation compare-and-swap; a local lock/readbacks do not exclude concurrent administrators or drain already-authorized requests or Git/Application writers.",
            "The real service and shared project remain retained and chargeable; complete service removal/absence and backup restoration remain pending. Final shared teardown needs explicit owner approval.",
        ],
    }

    if resume_read:
        report["original_read_timeout_report_sha256"] = preserved[str(REPORT)]
        report["original_read_timeout_source"] = startup["source_commit"]

    def record(name, value):
        report["checks"][name] = bool(value)
        require(value, "repository_recovery_" + name)

    class Api(AwsFenceApi):
        def put(self, kind, policy):
            require(kind == "repository", "repository_recovery_no_identity_dispatch")
            report["policy_write_calls_this_continuation"].append(kind)
            super().put(kind, policy)

    api = Api(first.call, old["role_name"], old["repository_name"], AwsFailure)
    try:
        record(
            "selected_operator_network_and_unchanged_retained_catalog",
            network["exact_policy_content_verified"],
        )
        record("exact_definitive_rejection_and_original_action_fingerprints", True)
        current = api.snapshot()
        record(
            "fresh_same_incarnations_identity_barrier_and_absent_repository_policy",
            all(current[k] == selected[k] for k in ("role", "repository"))
            and first.comparable_policy(current["identity_fence"])
            == first.comparable_policy(invalid["identity"])
            and current["repository_fence"] is None,
        )
        record(
            "saved_original_session_denials_unexpired_at_original_observation",
            all(
                prior["observations"][k]["code"] in ("AccessDenied", "AccessDeniedException")
                and datetime.fromisoformat(prior["observations"][k]["credential_expiry"])
                > datetime.fromisoformat(prior["observed_at"])
                for k in ("existing_session_denial", "fresh_session_denial")
            ),
        )
        repo = old["repository_name"]
        record(
            "operator_upload_allowed_before_corrected_repository_policy",
            bool(first.upload(repo).get("uploadId")),
        )
        env, expiry = first.session(selected["role"]["arn"], "idp-fence-correction-" + old["fixture_id"])
        record(
            "new_session_bound_and_upload_denied_before_repository_policy",
            first.call(["sts", "get-caller-identity"], env)["UserId"]
            == selected["role"]["id"] + ":idp-fence-correction-" + old["fixture_id"]
            and bool(first.denied(repo, env)),
        )
        inherited = {
            "schema": 1,
            "target": selected,
            "target_sha256": checksum(selected),
            "steps": {"identity": actions["steps"]["identity"]},
            "rejected_predecessor_sha256": journal["rejected_action_journal_sha256"],
        }
        action_file = directory / "actions.json"
        durable_save(action_file, inherited)
        controller = PublicationFence(selected, api, lambda r: durable_save(action_file, r), inherited)
        record(
            "new_corrected_action_preserves_original_identity_observation",
            controller.read()["identity_fence"] is not None,
        )
        controller.install("repository")
        first.until(lambda: controller.reconcile("repository"), bool)
        record(
            "corrected_repository_action_observed_without_identity_write",
            report["policy_write_calls_this_continuation"] == ["repository"],
        )
        code, window = first.until(lambda: first.denied(repo), bool)
        report["operator_denial"] = window | {"code": code}
        record("operator_upload_denied_by_repository_barrier", bool(code))
        record(
            "new_unexpired_session_upload_denied_after_repository_barrier",
            bool(first.denied(repo, env)) and datetime.fromisoformat(expiry) > datetime.now(UTC),
        )
        report["new_session_expiry"] = expiry
        for _ in range(3):
            require(first.denied(repo) and first.denied(repo, env), "repository_recovery_denial_round")
        record("three_further_operator_and_new_session_denial_rounds", True)
        images = first.call(["ecr", "describe-images", "--repository-name", repo, "--no-paginate"])
        layers = first.call(
            [
                "ecr",
                "batch-check-layer-availability",
                "--repository-name",
                repo,
                "--layer-digests",
                "sha256:" + "0" * 64,
            ]
        )
        record(
            "repository_reads_allowed_and_no_image_payloads",
            images.get("imageDetails") == []
            and not images.get("nextToken")
            and isinstance(layers.get("failures"), list),
        )
        final = controller.read()
        write_private(directory / "fenced-readback.json", final)
        record("both_exact_policies_and_original_resource_pins_read_back", True)
        require(controller.read() == final, "repository_recovery_cleanup_changed")
        journal["cleanup_intent"] = {"target_sha256": checksum(selected), "steps": []}
        durable_save(journal_path, journal)
        first.call(["ecr", "delete-repository", "--repository-name", repo])
        journal["cleanup_intent"]["steps"].append("repository_removed")
        durable_save(journal_path, journal)
        for name in (POLICY_NAME, "PublishOwnImages"):
            require(
                first.call(["iam", "get-role", "--role-name", old["role_name"]])["Role"]["RoleId"]
                == selected["role"]["id"],
                "repository_recovery_cleanup_role_replaced",
            )
            first.call(["iam", "delete-role-policy", "--role-name", old["role_name"], "--policy-name", name])
            journal["cleanup_intent"]["steps"].append("policy_removed:" + name)
            durable_save(journal_path, journal)
        require(
            first.call(["iam", "get-role", "--role-name", old["role_name"]])["Role"]["RoleId"]
            == selected["role"]["id"],
            "repository_recovery_cleanup_role_replaced",
        )
        first.call(["iam", "delete-role", "--role-name", old["role_name"]])
        journal["cleanup_intent"]["steps"].append("role_removed")
        durable_save(journal_path, journal)
        count = 0
        for args, expected in (
            (["iam", "get-role", "--role-name", old["role_name"]], "NoSuchEntity"),
            (["ecr", "describe-repositories", "--repository-names", repo], "RepositoryNotFoundException"),
        ):
            try:
                first.call(args)
            except AwsFailure as e:
                require(e.code == expected, "repository_recovery_absence_uncertain")
                count += 1
        record("only_original_empty_fixture_removed_and_absence_read_back", count == 2)
        after = first.rows(settings)
        write_private(directory / "retained-catalog-after.json", after)
        record(
            "all_retained_catalog_rows_and_failed_attempt_artifacts_unchanged",
            after == before
            and all(hashlib.sha256(Path(n).read_bytes()).hexdigest() == h for n, h in preserved.items()),
        )
        record("execution_inputs_unchanged", inputs(resume_read) == checksums)
        report.update(
            target_sha256=checksum(selected),
            action_journal_sha256=hashlib.sha256(action_file.read_bytes()).hexdigest(),
            retained_catalog_table_count=len(before),
            retained_catalog_rowsets_sha256=checksum(before),
            experiment_start_to_reconciliation_seconds=(
                datetime.now(UTC) - datetime.fromisoformat(report["started_at"])
            ).total_seconds(),
        )
        report["success"] = len(report["checks"]) == EXPECTED and all(report["checks"].values())
        require(report["success"], "repository_recovery_conditions_incomplete")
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
    return report


def show():
    r = json.loads((READ_REPORT if READ_REPORT.exists() else REPORT).read_text())
    return {
        k: v
        for k, v in r.items()
        if k not in {"input_checksums", "checks", "saved_prior_identity_observations"}
    } | {"passing_checks": f"{sum(r['checks'].values())}/{r['expected_checks']}"}


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=("check", "resume-read", "show"))
    action = p.parse_args().action
    if action == "show":
        print(json.dumps(show(), indent=2))
    else:
        with (PRIVATE / "publication-fence.lock").open("a") as lock:
            os.chmod(lock.name, 0o600)
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            r = check(resume_read=action == "resume-read")
        print(json.dumps({"success": r["success"], "checks": len(r["checks"])}))
