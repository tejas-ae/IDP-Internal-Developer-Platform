"""Authenticate a selected hosted artifact before constrained catalog admission."""

import hashlib
import io
import json
import os
import re
import subprocess
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from platform_core.ci_contract import identity_receipt
from platform_core.publication import build_request, validate_candidate
from platform_core.runner_contract import Rejected

PUBLISHED = {
    "signed_github_execution_verified",
    "exact_source_checks_already_passed",
    "exact_aws_publisher_role",
    "owned_immutable_repository",
    "iam_administration_denied",
    "service_state_read_denied",
    "other_repository_read_denied",
    "other_repository_upload_denied",
    "image_deletion_denied",
    "wrong_audience_assumption_denied",
    "registry_manifest_digest_matches",
    "registry_image_is_the_tested_image",
}
REQUIRED_CHECKS = PUBLISHED | {"linux_amd64_nonroot_image", "tested_image_matches_selected_request"}
# An app of a developer was built and tested by another job. This one compares, and never starts it.
APP_CHECKS = PUBLISHED | {"linux_amd64_image", "app_build_run_verified", "app_image_is_the_tested_one"}


class GithubReader:
    def __init__(self, repository):
        if repository != "tejas-ae/IDP-Internal-Developer-Platform":
            raise Rejected("untrusted_build_repository")
        self.repository = repository

    def read(self, path, binary=False):
        if not re.fullmatch(r"actions/[A-Za-z0-9_./?=&-]+", path) or ".." in path:
            raise Rejected("unexpected_github_read_path")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "TF_"))}
        response = subprocess.run(
            [
                "gh",
                "api",
                "--method",
                "GET",
                "repos/" + self.repository + "/" + path,
                "--hostname",
                "github.com",
            ],
            capture_output=True,
            timeout=60,
            env=env,
        )
        if response.returncode:
            raise RuntimeError("github_build_read_failed_no_raw_response_logged")
        return response.stdout if binary else json.loads(response.stdout)


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Rejected("duplicate_receipt_json_key")
        result[key] = value
    return result


def decode_receipt(data):
    if len(data) > 1000000:
        raise Rejected("publication_archive_too_large")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            files = [x for x in archive.infolist() if not x.is_dir()]
            if len(files) != 1:
                raise Rejected("unexpected_publication_archive_members")
            entry = files[0]
            path = Path(entry.filename)
            if (
                path.is_absolute()
                or ".." in path.parts
                or path.name != "publication.json"
                or entry.file_size > 128000
            ):
                raise Rejected("unsafe_publication_archive_member")
            body = archive.read(entry)

        def bad_constant(value):
            raise Rejected("nonfinite_receipt_json")

        receipt = json.loads(body, object_pairs_hook=_object, parse_constant=bad_constant)
    except (zipfile.BadZipFile, UnicodeError, ValueError, RuntimeError) as error:
        if isinstance(error, Rejected):
            raise
        raise Rejected("invalid_publication_archive") from None
    if not isinstance(receipt, dict):
        raise Rejected("publication_receipt_object_required")
    return receipt, hashlib.sha256(body).hexdigest()


def verify_selected_build(selected, reader, trust):
    if selected is None or selected["repository_id"] != trust["repository_id"]:
        raise Rejected("unknown_or_untrusted_build_selection")
    if datetime.fromisoformat(selected["expires_at"]) <= datetime.now(UTC):
        raise Rejected("build_selection_expired")
    if type(selected["generation"]) is not int:
        raise Rejected("integer_build_generation_required")
    request = build_request(
        selected["service_id"],
        selected["operation_id"],
        str(selected["generation"]),
        selected["source_commit"],
        selected["run_id"],
        selected["run_attempt"],
    )
    run_path = "actions/runs/" + request["run_id"]
    run = reader.read(run_path + "/attempts/" + request["run_attempt"])
    current = {k: selected[k] for k in ["service_id", "operation_id", "state", "desired_state"]}
    current["generation"] = selected["service_generation"]
    inventory = reader.read(run_path + "/artifacts?per_page=100")
    if inventory["total_count"] != len(inventory["artifacts"]):
        raise Rejected("incomplete_build_artifact_inventory")
    name = "publication-" + request["run_id"] + "-" + request["run_attempt"]
    records = [a for a in inventory["artifacts"] if a["name"] == name and a["expired"] is False]
    if len(records) != 1:
        raise Rejected("missing_or_ambiguous_build_artifact")
    record = records[0]
    if (
        record["size_in_bytes"] > 1000000
        or record["workflow_run"]["id"] != run["id"]
        or record["workflow_run"]["head_sha"] != request["source_commit"]
    ):
        raise Rejected("build_artifact_execution_mismatch")
    jobs = reader.read(run_path + "/attempts/" + request["run_attempt"] + "/jobs?per_page=100")
    if jobs["total_count"] != len(jobs["jobs"]) or len(jobs["jobs"]) != 1:
        raise Rejected("unexpected_build_jobs")
    job = jobs["jobs"][0]
    if datetime.fromisoformat(selected["created_at"]) > datetime.fromisoformat(job["started_at"]) + timedelta(
        seconds=1
    ):
        raise Rejected("build_selection_postdates_attempt")
    if (
        job["name"] != "Scoped publication"
        or job["conclusion"] != "success"
        or not datetime.fromisoformat(job["started_at"])
        <= datetime.fromisoformat(record["created_at"])
        <= datetime.fromisoformat(job["completed_at"])
    ):
        raise Rejected("artifact_outside_successful_build_attempt")
    data = reader.read("actions/artifacts/" + str(record["id"]) + "/zip", binary=True)
    digest = "sha256:" + hashlib.sha256(data).hexdigest()
    if digest != record["digest"]:
        raise Rejected("build_artifact_archive_digest_changed")
    receipt, receipt_sha = decode_receipt(data)
    app = selected.get("app")
    if (
        type(receipt.get("generation")) is not int
        or receipt.get("mode") != "publish"
        or receipt.get("checks") != dict.fromkeys(APP_CHECKS if app else REQUIRED_CHECKS, True)
        or any(type(v) is not bool for v in receipt["checks"].values())
    ):
        raise Rejected("publication_checks_incomplete")
    if (
        receipt.get("raw_oidc_token_stored") is not False
        or receipt.get("aws_session_credentials_written_to_disk") is not False
        or receipt.get("temporary_docker_login_removed") is not True
        or receipt.get("application_deployment_verified") is not False
    ):
        raise Rejected("unexpected_publication_credential_or_deployment_claim")
    contract = dict(trust, workflow=".github/workflows/publish.yml")
    identity_receipt(
        receipt.get("selected_claims", {}),
        contract,
        request["source_commit"],
        request["run_id"],
        request["run_attempt"],
    )
    image = validate_candidate(request, receipt, run, current, trust["repository_id"])
    principal = receipt.get("principal_incarnation_sha256")
    config = receipt.get("image_config_digest", "")
    if principal != selected["publisher_principal_sha256"] or not re.fullmatch(
        r"sha256:[a-f0-9]{64}", config
    ):
        raise Rejected("publisher_principal_or_image_config_changed")
    version = {}
    if app:
        # The catalog knows which build passed. Exactly that image has to be the published one.
        version = {k: receipt.get(k) for k in ("app_repository", "app_commit", "app_run_id")}
        if version | {"image": config} != {
            "app_repository": app["repository"],
            "app_commit": app["commit"],
            "app_run_id": app["run_id"],
            "image": app["image_config_digest"],
        }:
            raise Rejected("published_app_is_not_the_tested_one")
    return version | {
        **{
            k: request[k]
            for k in [
                "service_id",
                "operation_id",
                "generation",
                "source_commit",
                "run_id",
                "run_attempt",
                "image_tag",
            ]
        },
        "repository_id": trust["repository_id"],
        "publisher_principal_sha256": principal,
        "image_digest": image,
        "image_config_digest": config,
        "artifact_id": str(record["id"]),
        "archive_sha256": digest,
        "receipt_sha256": receipt_sha,
        "workflow_path": contract["workflow"],
        "ref": contract["ref"],
    }


class BuildCatalog:
    def __init__(self, pool):
        self.pool = pool

    def snapshot(self, operation_id):
        with self.pool.connection() as connection:
            return connection.execute("SELECT catalog.build_snapshot(%s)", (operation_id,)).fetchone()[0]

    def admit(self, operation_id, proof):
        with self.pool.connection() as connection:
            return connection.execute(
                "SELECT catalog.admit_build_result(%s,%s::jsonb)", (operation_id, json.dumps(proof))
            ).fetchone()[0]

    def verify_and_admit(self, operation_id, reader, trust):
        proof = verify_selected_build(self.snapshot(operation_id), reader, trust)
        # The database rechecks current intent after all network reads.
        return self.admit(operation_id, proof), proof
