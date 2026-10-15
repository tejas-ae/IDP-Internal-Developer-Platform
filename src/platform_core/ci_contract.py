"""Bind a verified GitHub token to one trusted workflow execution."""

import re


class Rejected(ValueError):
    pass


def identity_receipt(claims, contract, source, run_id, attempt):
    if not re.fullmatch(r"[0-9a-f]{40}", source) or not all(
        re.fullmatch(r"[1-9][0-9]*", value) for value in (run_id, attempt)
    ):
        raise Rejected("invalid_expected_run")
    workflow_ref = contract["repository"] + "/" + contract["workflow"] + "@" + contract["ref"]
    expected = {
        "iss": contract["issuer"],
        "aud": contract["audience"],
        "sub": contract["subject_prefix"] + ":ref:" + contract["ref"],
        "repository": contract["repository"],
        "repository_id": contract["repository_id"],
        "repository_owner_id": contract["repository_owner_id"],
        "ref": contract["ref"],
        "ref_type": "branch",
        "sha": source,
        "workflow_ref": workflow_ref,
        "workflow_sha": source,
        "run_id": run_id,
        "run_attempt": attempt,
        "event_name": "workflow_dispatch",
        "runner_environment": "github-hosted",
    }
    if any(claims.get(key) != value for key, value in expected.items()):
        raise Rejected("github_execution_identity_mismatch")
    return expected
