"""One explicitly approved policy-format test; never clean up or retry a write."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import publication_fence_check as first

from platform_core.cloud_bootstrap import PRIVATE, ROOT, write_private
from platform_core.cloud_foundation import committed
from platform_core.deletion_inventory import checksum, require
from platform_core.publication import comparable_policy
from platform_core.publication_fence import AwsFenceApi, durable_save, policies

PROPOSAL = ROOT / "evidence/service-deletions/repository-policy-diagnostic-proposal.json"
REPORT = PROPOSAL.with_name("publication-fence-approved-diagnostic.json")
JOURNAL = PRIVATE / "publication-fence-approved-diagnostic.json"
DIRECTORY = PRIVATE / "publication-fence-approved-diagnostic-6a531c8a32df"
APPROVAL = "Approve one scoped test"
QUESTION = (
    "Approve exactly one additional ECR policy diagnostic on the existing empty isolated test "
    "repository, followed by readback and denial checks? The prepared request omits Resource and "
    "keeps the same four upload-deny actions. It permits no identity-policy writes, cleanup, "
    "real-service changes, shared-resource changes or teardown."
)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def empty_repository_reads(images, layers):
    """An absent layer is a successful read reporting UNAVAILABLE, not an API failure."""
    return (
        images.get("imageDetails") == []
        and not images.get("nextToken")
        and layers
        == {
            "layers": [{"layerDigest": "sha256:" + "0" * 64, "layerAvailability": "UNAVAILABLE"}],
            "failures": [],
        }
    )


def validate(proposal, selected, request, previous):
    expected = policies("attachment")["repository"]
    del expected["Statement"][0]["Resource"]
    require(
        proposal["fixture_id"] == "6a531c8a32df"
        and proposal["service_id"] == "e7e6dc6f-125c-4ad6-9eea-3140a89ad07d"
        and selected["service_id"] == proposal["service_id"]
        and checksum(selected) == proposal["target_sha256"]
        and checksum(request) == proposal["request_sha256"]
        and request == {"repositoryName": selected["repository"]["name"], "policyText": json.dumps(expected)}
        and proposal["proposed_policy"] == expected
        and previous == proposal["previous_failed_report_sha256"]
        and proposal["maximum_set_repository_policy_calls"] == 1
        and all(
            proposal[k] is False
            for k in (
                "identity_policy_writes_permitted",
                "shared_resource_changes_permitted",
                "fixture_removal_authorized_by_this_proposal",
            )
        ),
        "approved_diagnostic_exact_request_required",
    )


def run():
    require(not any(p.exists() for p in (REPORT, JOURNAL, DIRECTORY)), "preserve_approved_diagnostic")
    proposal = json.loads(PROPOSAL.read_text())
    old = json.loads((PRIVATE / "publication-fence-read-recovery.json").read_text())
    original = Path(old["directory"])
    selected = json.loads((original / "selected.json").read_text())
    request = json.loads((PRIVATE / "publication-fence-proposed-request.json").read_text())
    failed = PROPOSAL.with_name("publication-fence-read-recovery-check.json")
    validate(proposal, selected, request, sha(failed))
    inputs = first.inputs(True)
    inputs.update({str(p.relative_to(ROOT)): sha(p) for p in (Path(__file__), PROPOSAL, failed)})
    source = committed(inputs)
    DIRECTORY.mkdir(mode=0o700)
    saved = {}
    for prefix in (
        "publication-fence-check.json",
        "publication-fence-recovery.json",
        "publication-fence-repository-recovery.json",
        "publication-fence-read-recovery.json",
    ):
        p = PRIVATE / prefix
        saved[str(p)] = sha(p)
        for child in Path(json.loads(p.read_text())["directory"]).iterdir():
            if child.is_file():
                saved[str(child)] = sha(child)
    for p in REPORT.parent.glob("*.json"):
        saved[str(p)] = sha(p)
    write_private(DIRECTORY / "preserved-hashes.json", saved)
    write_private(DIRECTORY / "request.json", request)
    journal = {
        "approval_question": QUESTION,
        "approval_answer": APPROVAL,
        "approval_source": "Owner reply in the active conversation before this execution",
        "proposal_sha256": sha(PROPOSAL),
        "source_commit": source,
        "target_sha256": checksum(selected),
        "request_sha256": checksum(request),
        "maximum_calls": 1,
        "dispatch_count": 0,
        "state": "preflight",
        "cleanup_authorized": False,
    }
    durable_save(JOURNAL, journal)
    report = {
        "classification": "One owner-approved live ECR policy-format diagnostic on the original empty isolated fixture",
        "source_commit": source,
        "input_checksums": inputs,
        "fixture_id": proposal["fixture_id"],
        "service_id": proposal["service_id"],
        "proposal_sha256": sha(PROPOSAL),
        "request_sha256": checksum(request),
        "previous_failed_report_sha256": sha(failed),
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "success": False,
        "policy_write_calls": 0,
        "repository_policy_accepted": False,
        "retained_service_fenced": False,
        "identity_policy_written": False,
        "cleanup_performed": False,
        "shared_project_removed": False,
        "session_credentials_written_to_disk": False,
        "image_payload_uploaded": False,
        "limits": [
            "This is a separate approved diagnostic, not recovery or success of any earlier failed experiment.",
            "Earlier existing-session and lost-reply observations remain saved at their earlier source/time. This run uses one newly issued session only.",
            "Upload initiation denial and empty-repository reads do not prove all four actions, full image push/pull, old registry tokens or in-flight writer drain.",
            "No identity policy, real service or shared resource is changed or removed. The isolated fixture remains retained; final project teardown requires separate explicit approval.",
            "The policy component still generates its previous Resource form; this diagnostic does not change or verify that production path. AWS writes have no incarnation compare-and-swap.",
        ],
    }

    def record(name, value):
        report["checks"][name] = bool(value)
        require(value, "approved_diagnostic_" + name)

    def preserved():
        return all(sha(Path(n)) == h for n, h in saved.items())

    api = AwsFenceApi(first.call, old["role_name"], old["repository_name"], first.AwsFailure)
    retained = json.loads(first.preparation.release.JOURNAL.read_text())
    settings = first.replace(first.Settings.load(ROOT), database=retained["database"])
    try:
        record("selected_network_guard", first.check_policies()["exact_policy_content_verified"])
        expected = json.loads((PRIVATE / "foundation.tfvars.json").read_text())
        operator = first.call(["sts", "get-caller-identity"])
        record(
            "selected_operator_identity",
            operator["Account"] == expected["account_id"]
            and operator["Arn"] == expected["operator_principal_arn"],
        )
        before = first.rows(settings)
        write_private(DIRECTORY / "catalog-before.json", before)
        record(
            "retained_catalog_matches_original",
            before == json.loads((original / "retained-catalog-before.json").read_text()),
        )
        current = api.snapshot()
        write_private(DIRECTORY / "before.json", current)
        record(
            "original_incarnations_authority_and_identity_fence",
            all(current[k] == selected[k] for k in ("role", "repository"))
            and comparable_policy(current["identity_fence"])
            == comparable_policy(policies("attachment")["identity"]),
        )
        record("repository_policy_absent", current["repository_fence"] is None)
        images = first.call(
            ["ecr", "describe-images", "--repository-name", old["repository_name"], "--no-paginate"]
        )
        record("original_repository_empty", images.get("imageDetails") == [] and not images.get("nextToken"))
        record("earlier_artifacts_unchanged_before_dispatch", preserved())
        # Record dispatch before invoking AWS. Any uncertain response consumes this approval.
        journal.update(state="dispatched", dispatch_count=1, dispatched_at=datetime.now(UTC).isoformat())
        durable_save(JOURNAL, journal)
        report["policy_write_calls"] = 1
        env = dict(os.environ)
        env.update(AWS_MAX_ATTEMPTS="1", AWS_RETRY_MODE="standard", AWS_CLI_AUTO_PROMPT="off", AWS_PAGER="")
        try:
            result = subprocess.run(
                [
                    "aws",
                    "ecr",
                    "set-repository-policy",
                    "--cli-input-json",
                    "file://" + str(DIRECTORY / "request.json"),
                    "--region",
                    "us-east-1",
                    "--output",
                    "json",
                    "--no-cli-pager",
                ],
                env=env,
                capture_output=True,
                text=True,
                timeout=90,
            )
            write_private(DIRECTORY / "response.txt", result.stdout + result.stderr)
            report["response_exit_code"] = result.returncode
            match = re.search(r"An error occurred \(([A-Za-z0-9.]+)\)", result.stderr)
            report["response_error_code"] = match[1] if match else None
            report["repository_policy_accepted"] = result.returncode == 0
        except subprocess.TimeoutExpired:
            report["response_error_code"] = "TimeoutExpired"
            journal["state"] = "uncertain_reply"
        durable_save(JOURNAL, journal)
        current = api.snapshot()
        write_private(DIRECTORY / "after.json", current)
        report["repository_policy_observed"] = (
            comparable_policy(current["repository_fence"]) == comparable_policy(proposal["proposed_policy"])
            if current["repository_fence"]
            else False
        )
        record(
            "original_incarnations_and_identity_unchanged_after_dispatch",
            all(current[k] == selected[k] for k in ("role", "repository"))
            and comparable_policy(current["identity_fence"])
            == comparable_policy(policies("attachment")["identity"]),
        )
        record("approved_policy_exactly_observed", report["repository_policy_observed"])
        journal.update(state="observed", observed_at=datetime.now(UTC).isoformat())
        durable_save(JOURNAL, journal)
        name = "idp-approved-fence-" + proposal["fixture_id"]
        session_env, expiry = first.session(selected["role"]["arn"], name)
        record(
            "new_session_bound_to_original_role_id",
            first.call(["sts", "get-caller-identity"], session_env)["UserId"]
            == selected["role"]["id"] + ":" + name,
        )
        observations = []
        for iteration in range(3):
            code = first.denied(old["repository_name"])
            record("operator_upload_denied_round_" + str(iteration + 1), bool(code))
            fresh_code = first.denied(old["repository_name"], session_env)
            record(
                "new_session_upload_denied_round_" + str(iteration + 1),
                bool(fresh_code) and datetime.fromisoformat(expiry) > datetime.now(UTC),
            )
            observations.append(
                {
                    "operator_code": code,
                    "new_session_code": fresh_code,
                    "observed_at": datetime.now(UTC).isoformat(),
                    "credential_expiry": expiry,
                }
            )
        report["denial_observations"] = observations
        images = first.call(
            ["ecr", "describe-images", "--repository-name", old["repository_name"], "--no-paginate"]
        )
        layers = first.call(
            [
                "ecr",
                "batch-check-layer-availability",
                "--repository-name",
                old["repository_name"],
                "--layer-digests",
                "sha256:" + "0" * 64,
            ]
        )
        record(
            "operator_empty_image_and_layer_reads_available",
            empty_repository_reads(images, layers),
        )
        record("retained_catalog_unchanged_after_checks", first.rows(settings) == before)
        record("all_earlier_artifacts_unchanged", preserved())
        report["success"] = True
    except Exception as error:
        report["failure_type"] = type(error).__name__
        if isinstance(error, first.AwsFailure):
            report["failure_code"] = error.code
        journal["stopped"] = True
    finally:
        report["observed_at"] = datetime.now(UTC).isoformat()
        report["passing_checks"] = f"{sum(report['checks'].values())}/{len(report['checks'])}"
        journal["diagnostic_success"] = report["success"]
        durable_save(JOURNAL, journal)
        write_private(DIRECTORY / "report.json", report)
        REPORT.write_text(json.dumps(report, indent=2) + "\n")
    return report


def show():
    report = json.loads(REPORT.read_text())
    return {k: v for k, v in report.items() if k not in ("input_checksums", "checks")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "show"))
    args = parser.parse_args()
    if args.action == "show":
        print(json.dumps(show(), indent=2))
    else:
        with (PRIVATE / "publication-fence.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            result = run()
        print(
            json.dumps({k: result[k] for k in ("success", "passing_checks", "policy_write_calls")}, indent=2)
        )
        raise SystemExit(0 if result["success"] else 1)
