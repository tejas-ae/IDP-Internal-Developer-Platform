import json
from pathlib import Path

import pytest

from platform_core.ci_contract import Rejected, identity_receipt

CONTRACT = json.loads((Path(__file__).resolve().parents[1] / "deploy/ci/trust.json").read_text())
SOURCE = "a" * 40


def claims():
    return {
        "iss": CONTRACT["issuer"],
        "aud": CONTRACT["audience"],
        "sub": CONTRACT["subject_prefix"] + ":ref:refs/heads/main",
        "repository": CONTRACT["repository"],
        "repository_id": CONTRACT["repository_id"],
        "repository_owner_id": CONTRACT["repository_owner_id"],
        "ref": "refs/heads/main",
        "ref_type": "branch",
        "sha": SOURCE,
        "workflow_sha": SOURCE,
        "workflow_ref": CONTRACT["repository"] + "/" + CONTRACT["workflow"] + "@refs/heads/main",
        "run_id": "123",
        "run_attempt": "1",
        "event_name": "workflow_dispatch",
        "runner_environment": "github-hosted",
    }


def test_exact_execution_and_selected_claims_only():
    token = claims() | {"actor": "not-needed", "jti": "not-needed", "exp": 9999999999}
    assert identity_receipt(token, CONTRACT, SOURCE, "123", "1") == claims()


@pytest.mark.parametrize("key", list(claims()))
def test_other_identity_or_execution_is_rejected(key):
    token = claims()
    token[key] = "different"
    with pytest.raises(Rejected, match="identity_mismatch"):
        identity_receipt(token, CONTRACT, SOURCE, "123", "1")


def test_legacy_subject_cannot_replace_immutable_repository_identity():
    token = claims() | {"sub": "repo:" + CONTRACT["repository"] + ":ref:refs/heads/main"}
    with pytest.raises(Rejected):
        identity_receipt(token, CONTRACT, SOURCE, "123", "1")


@pytest.mark.parametrize(
    "source,run,attempt", [("main", "123", "1"), (SOURCE, "0", "1"), (SOURCE, "123", "0")]
)
def test_invalid_expected_run_rejected(source, run, attempt):
    with pytest.raises(Rejected, match="invalid_expected_run"):
        identity_receipt(claims(), CONTRACT, source, run, attempt)
