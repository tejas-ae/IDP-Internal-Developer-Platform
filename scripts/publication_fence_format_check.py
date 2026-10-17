"""Compare maintained policy output with saved evidence, without contacting AWS."""

import argparse
import hashlib
import json
from copy import deepcopy
from datetime import UTC, datetime

from platform_core.cloud_bootstrap import ROOT
from platform_core.cloud_foundation import committed
from platform_core.deletion_inventory import checksum, require
from platform_core.publication_fence import policies

DIRECTORY = ROOT / "evidence/service-deletions"
REPORT = DIRECTORY / "publication-fence-format-check.json"
FILES = (
    "src/platform_core/publication_fence.py",
    "tests/test_publication_fence.py",
    "scripts/publication_fence_format_check.py",
    "scripts/publication_fence_scoped_diagnostic.py",
    "tests/test_publication_fence_scoped_diagnostic.py",
    "Makefile",
    "evidence/service-deletions/repository-policy-diagnostic-proposal.json",
    "evidence/service-deletions/publication-fence-approved-diagnostic.json",
    "evidence/service-deletions/publication-fence-approved-receipt.json",
    "evidence/service-deletions/publication-fence-approved-independent-audit.json",
    "evidence/service-deletions/publication-fence-read-recovery-check.json",
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check():
    require(not REPORT.exists(), "preserve_policy_format_report")
    started = datetime.now(UTC).isoformat()
    inputs = {name: digest(ROOT / name) for name in FILES}
    source = committed(inputs)
    proposal_path = DIRECTORY / "repository-policy-diagnostic-proposal.json"
    prior_path = DIRECTORY / "publication-fence-approved-diagnostic.json"
    proposal = json.loads(proposal_path.read_text())
    prior = json.loads(prior_path.read_text())
    receipt = json.loads((DIRECTORY / "publication-fence-approved-receipt.json").read_text())
    audit = json.loads((DIRECTORY / "publication-fence-approved-independent-audit.json").read_text())
    generated = policies("attachment")
    current = generated["repository"]
    legacy_hashes = []
    for resource in ("*", "arn:aws:ecr:us-east-1:111122223333:repository/old"):
        legacy = deepcopy(current)
        legacy["Statement"][0]["Resource"] = resource
        legacy_hashes.append(checksum(legacy))
    checks = {
        "generated_policy_matches_exact_saved_accepted_request": current == proposal["proposed_policy"],
        "repository_attachment_scope_omits_resource": "Resource" not in current["Statement"][0],
        "identity_barrier_unchanged": generated["identity"]
        == {
            "Version": "2012-10-17",
            "Statement": [{"Sid": "StopPublisher", "Effect": "Deny", "Action": "*", "Resource": "*"}],
        },
        "proposal_and_request_bound_to_saved_execution": receipt["proposal_sha256"]
        == prior["proposal_sha256"]
        == digest(proposal_path)
        and receipt["request_sha256"] == prior["request_sha256"] == proposal["request_sha256"]
        and receipt["target_sha256"] == proposal["target_sha256"]
        and prior["service_id"] == proposal["service_id"],
        "saved_acceptance_is_one_consumed_action": receipt["state"] == "observed"
        and receipt["maximum_calls"] == receipt["dispatch_count"] == prior["policy_write_calls"] == 1
        and prior["repository_policy_accepted"] is True
        and prior["repository_policy_observed"] is True,
        "original_failed_diagnostic_is_preserved": receipt["diagnostic_report_sha256"] == digest(prior_path)
        and prior["success"] is False
        and prior["passing_checks"] == "16/17"
        and prior["checks"]["operator_empty_image_and_layer_reads_available"] is False
        and prior["previous_failed_report_sha256"]
        == digest(DIRECTORY / "publication-fence-read-recovery-check.json"),
        "separate_read_only_audit_bound_to_original_failure": audit["diagnostic_report_sha256"]
        == digest(prior_path)
        and audit["success"] is True
        and audit["diagnostic_success"] is False
        and audit["passing_checks"] == "25/25"
        and audit["empty_repository_reads_verified"] is True,
        "legacy_policy_fingerprints_are_distinct_actions": all(h != checksum(current) for h in legacy_hashes),
        "all_execution_inputs_unchanged": inputs == {name: digest(ROOT / name) for name in FILES},
    }
    require(all(checks.values()), "policy_format_saved_evidence_mismatch")
    result = {
        "classification": "Offline maintained-policy comparison with saved accepted ECR evidence; no new AWS request or inventory",
        "source_commit": source,
        "input_checksums": inputs,
        "started_at": started,
        "observed_at": datetime.now(UTC).isoformat(),
        "original_diagnostic_source": prior["source_commit"],
        "original_diagnostic_success": False,
        "original_diagnostic_checks": "16/17",
        "original_diagnostic_report_sha256": digest(prior_path),
        "saved_read_only_audit_checks": "25/25",
        "repository_policy_sha256": checksum(current),
        "identity_policy_sha256": checksum(generated["identity"]),
        "legacy_policy_fingerprints": legacy_hashes,
        "checks": checks,
        "passing_checks": f"{sum(checks.values())}/{len(checks)}",
        "success": True,
        "aws_calls": 0,
        "policy_writes": 0,
        "existing_action_journal_converted": False,
        "cleanup_performed": False,
        "limits": [
            "This compares source output to saved accepted-request evidence. It does not establish current cloud state or new effectiveness, availability, deployment or removal.",
            "Original diagnostic remains failed 16/17. The separate saved 25/25 audit verified its corrected read response and retention; neither is rerun or relabeled here.",
            "Legacy policy fingerprints remain different actions. Constructor refusal, lost-reply recovery and absent-readback behavior are source tests, not new AWS experiments here.",
            "No existing policy is adopted into a new controller journal, and the consumed one-request approval permits no new mutation or cleanup. Real service and shared project remain retained; final teardown requires explicit owner approval.",
        ],
    }
    REPORT.write_text(json.dumps(result, indent=2) + "\n")
    return result


def show():
    return {k: v for k, v in json.loads(REPORT.read_text()).items() if k not in ("input_checksums", "checks")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "show"))
    args = parser.parse_args()
    print(json.dumps(check() if args.action == "check" else show(), indent=2))
