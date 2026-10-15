import hashlib
import io
import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from test_publication import candidate

from platform_core.build_admission import REQUIRED_CHECKS, GithubReader, decode_receipt, verify_selected_build

TRUST = json.loads((Path(__file__).resolve().parents[1] / "deploy/ci/trust.json").read_text())


def zipped(body, name="publication.json"):
    out = io.BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as z:
        z.writestr(name, body)
    return out.getvalue()


class Reader:
    def __init__(self, run, artifact, jobs, data):
        self.run = run
        self.artifact = artifact
        self.jobs = jobs
        self.data = data

    def read(self, path, binary=False):
        if binary:
            return self.data
        if path.endswith("/artifacts?per_page=100"):
            return {"total_count": 1, "artifacts": [deepcopy(self.artifact)]}
        if path.endswith("/jobs?per_page=100"):
            return {"total_count": 1, "jobs": deepcopy(self.jobs)}
        return deepcopy(self.run)


def fixture():
    request, receipt, run, current = candidate()
    now = datetime.now(UTC)
    selected = request | {
        "repository_id": TRUST["repository_id"],
        "publisher_principal_sha256": "d" * 64,
        "expires_at": (now + timedelta(minutes=20)).isoformat(),
        "created_at": (now - timedelta(seconds=120)).isoformat(),
        "service_generation": 1,
        "state": "accepted",
        "desired_state": "present",
    }
    receipt.update(
        mode="publish",
        checks={k: True for k in REQUIRED_CHECKS},
        raw_oidc_token_stored=False,
        aws_session_credentials_written_to_disk=False,
        temporary_docker_login_removed=True,
        application_deployment_verified=False,
        image_config_digest="sha256:" + "c" * 64,
        principal_incarnation_sha256="d" * 64,
    )
    receipt["selected_claims"] = {
        "iss": TRUST["issuer"],
        "aud": TRUST["audience"],
        "sub": TRUST["subject_prefix"] + ":ref:" + TRUST["ref"],
        "repository": TRUST["repository"],
        "repository_id": TRUST["repository_id"],
        "repository_owner_id": TRUST["repository_owner_id"],
        "ref": TRUST["ref"],
        "ref_type": "branch",
        "sha": request["source_commit"],
        "workflow_ref": TRUST["repository"] + "/.github/workflows/publish.yml@" + TRUST["ref"],
        "workflow_sha": request["source_commit"],
        "run_id": "123",
        "run_attempt": "1",
        "event_name": "workflow_dispatch",
        "runner_environment": "github-hosted",
    }
    data = zipped(json.dumps(receipt))
    artifact = {
        "id": 987,
        "name": "publication-123-1",
        "expired": False,
        "created_at": (now - timedelta(seconds=45)).isoformat(),
        "size_in_bytes": len(data),
        "workflow_run": {"id": 123, "head_sha": request["source_commit"]},
        "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
    }
    jobs = [
        {
            "name": "Scoped publication",
            "conclusion": "success",
            "started_at": (now - timedelta(seconds=60)).isoformat(),
            "completed_at": (now - timedelta(seconds=30)).isoformat(),
        }
    ]
    return selected, receipt, Reader(run, artifact, jobs, data)


def replace_receipt(reader, receipt):
    reader.data = zipped(json.dumps(receipt))
    reader.artifact["size_in_bytes"] = len(reader.data)
    reader.artifact["digest"] = "sha256:" + hashlib.sha256(reader.data).hexdigest()


def test_verified_artifact_yields_only_selected_digest_proof():
    selected, receipt, reader = fixture()
    proof = verify_selected_build(selected, reader, TRUST)
    assert proof["image_digest"] == receipt["image_digest"]
    assert proof["artifact_id"] == "987" and proof["run_attempt"] == "1"
    assert "selected_claims" not in proof and "checks" not in proof
    assert len(proof["receipt_sha256"]) == 64


@pytest.mark.parametrize(
    "field,value",
    [
        ("generation", True),
        ("mode", "denied-ref"),
        ("raw_oidc_token_stored", True),
        ("aws_session_credentials_written_to_disk", True),
        ("temporary_docker_login_removed", False),
        ("application_deployment_verified", True),
        ("success", False),
        ("principal_incarnation_sha256", "e" * 64),
        ("image_config_digest", "tag:latest"),
        ("image_digest", "tag:latest"),
        ("operation_id", "f4f61d41-83c1-4a7f-a332-28bf685b0797"),
    ],
)
def test_receipt_cannot_substitute_identity_result_or_credentials_claim(field, value):
    selected, receipt, reader = fixture()
    receipt[field] = value
    replace_receipt(reader, receipt)
    with pytest.raises(ValueError):
        verify_selected_build(selected, reader, TRUST)


@pytest.mark.parametrize(
    "field,value",
    [
        ("sha", "b" * 40),
        ("run_attempt", "2"),
        ("sub", "repo:untrusted:ref:refs/heads/main"),
        ("workflow_sha", "b" * 40),
    ],
)
def test_selected_claims_stay_bound_to_actual_execution(field, value):
    selected, receipt, reader = fixture()
    receipt["selected_claims"][field] = value
    replace_receipt(reader, receipt)
    with pytest.raises(ValueError):
        verify_selected_build(selected, reader, TRUST)


@pytest.mark.parametrize("value", [False, 1, None])
def test_every_required_publication_check_is_a_boolean_true(value):
    selected, receipt, reader = fixture()
    receipt["checks"]["exact_aws_publisher_role"] = value
    replace_receipt(reader, receipt)
    with pytest.raises(ValueError):
        verify_selected_build(selected, reader, TRUST)


@pytest.mark.parametrize(
    "field,value",
    [
        ("head_sha", "b" * 40),
        ("head_branch", "foreign"),
        ("event", "pull_request"),
        ("run_attempt", 2),
        ("status", "in_progress"),
        ("conclusion", "failure"),
    ],
)
def test_actual_run_must_match_selection(field, value):
    selected, _, reader = fixture()
    reader.run[field] = value
    with pytest.raises(ValueError):
        verify_selected_build(selected, reader, TRUST)


@pytest.mark.parametrize(
    "field,value",
    [
        ("digest", "sha256:" + "0" * 64),
        ("expired", True),
        ("name", "publication-123-2"),
        ("size_in_bytes", 1000001),
        ("created_at", "2000-01-01T00:00:00Z"),
    ],
)
def test_artifact_requires_original_attempt_time_and_digest(field, value):
    selected, _, reader = fixture()
    reader.artifact[field] = value
    with pytest.raises(ValueError):
        verify_selected_build(selected, reader, TRUST)


@pytest.mark.parametrize(
    "body,name",
    [
        (b'{"success":true,"success":false}', "publication.json"),
        (b'{"x":NaN}', "publication.json"),
        (b"[]", "publication.json"),
        (b"{}", "../publication.json"),
        (b"{}", "/publication.json"),
        (b"x" * 128001, "publication.json"),
    ],
)
def test_ambiguous_or_unsafe_archive_is_not_a_receipt(body, name):
    with pytest.raises(ValueError):
        decode_receipt(zipped(body, name))


def test_stale_snapshot_rejected_before_database_admission():
    selected, _, reader = fixture()
    selected["service_generation"] = 2
    with pytest.raises(ValueError):
        verify_selected_build(selected, reader, TRUST)


def test_github_reader_does_not_offer_mutation_or_arbitrary_repository():
    with pytest.raises(ValueError):
        GithubReader("foreign/repository")
    reader = GithubReader(TRUST["repository"])
    with pytest.raises(ValueError):
        reader.read("https://foreign.invalid/token")
    with pytest.raises(ValueError):
        reader.read("actions/../secrets")
