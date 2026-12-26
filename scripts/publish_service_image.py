"""Use a verified GitHub identity to publish one tested image; never print credentials."""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import httpx
from github_identity_check import verified_identity

from platform_core.own_app import ARCHIVE_BYTES, IMAGE, REPORT, artifact, build_report, image_identity
from platform_core.publication import build_request
from platform_core.web_identity import AwsFailure, exchange_token

ROOT = Path(__file__).resolve().parents[1]


def aws(args, env):
    response = subprocess.run(
        ["aws", *args, "--region", "us-east-1", "--output", "json", "--no-cli-pager"],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if response.returncode:
        match = re.search(r"An error occurred \(([^)]+)\)", response.stderr)
        raise AwsFailure(match[1] if match else "unclassified")
    return json.loads(response.stdout) if response.stdout.strip() else {}


def assume(token, arn):
    return exchange_token(token, arn, "idp-publish-" + os.environ["GITHUB_RUN_ID"])


def require(report, name, condition):
    report["checks"][name] = bool(condition)
    if not condition:
        raise RuntimeError("unproven_" + name)


def publisher_role(configured, service_id):
    """The secret only says which account. The role follows from the service, so several can publish."""
    match = re.fullmatch(r"arn:aws:iam::([0-9]{12}):role/idp-publish-[0-9a-f]{32}", configured)
    if not match or not re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", service_id):
        raise RuntimeError("publisher_account_not_configured")
    return match[1], f"arn:aws:iam::{match[1]}:role/idp-publish-" + service_id.replace("-", "")


def github(path, output=None):
    """Read from this repository with the short-lived token of this job. A file goes straight to the disk."""
    command = ["gh", "api", "--method", "GET", f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"]
    if output:
        with output.open("wb") as target:
            response = subprocess.run(command, stdout=target, stderr=subprocess.DEVNULL, timeout=300)
    else:
        response = subprocess.run(command, capture_output=True, timeout=60)
    if response.returncode:
        raise RuntimeError("github_read_failed")
    return None if output else json.loads(response.stdout)


def tested_app(run_id, request, repository_id, private, docker, report):
    """Load the image that another job built and tested. This job never starts it."""
    if not re.fullmatch(r"[1-9][0-9]{0,19}", run_id):
        raise RuntimeError("app_run_required")
    run = github("actions/runs/" + run_id)
    inventory = github(f"actions/runs/{run_id}/artifacts?per_page=100")
    record = artifact(inventory, run, REPORT, 100_000)
    packed = private / "report.zip"
    github(f"actions/artifacts/{record['id']}/zip", packed)
    wanted = {key: request[key] for key in ("service_id", "operation_id", "generation")}
    built = build_report(run, record, packed.read_bytes(), wanted, repository_id)
    require(report, "app_build_run_verified", built["passed"])
    report.update(app_repository=built["repository"], app_commit=built["app_commit"], app_run_id=run_id)
    record = artifact(inventory, run, IMAGE, ARCHIVE_BYTES)
    packed = private / "image.zip"
    github(f"actions/artifacts/{record['id']}/zip", packed)
    with packed.open("rb") as data:
        unchanged = "sha256:" + hashlib.file_digest(data, "sha256").hexdigest() == record["digest"]
    image = private / (IMAGE + ".tar.gz")
    with zipfile.ZipFile(packed) as archive:
        entries = archive.infolist()
        if [e.filename for e in entries] != [image.name] or entries[0].file_size > ARCHIVE_BYTES:
            raise RuntimeError("unexpected_image_artifact")
        with archive.open(entries[0]) as source, image.open("wb") as target:
            shutil.copyfileobj(source, target, 1 << 20)
    packed.unlink()
    with image.open("rb") as data:
        unchanged &= "sha256:" + hashlib.file_digest(data, "sha256").hexdigest() == built["archive_sha256"]
    tag, identity, configuration = image_identity(image)
    require(report, "app_image_is_the_tested_one", unchanged and identity == built["image_config_digest"])
    system = json.loads(configuration)
    require(report, "linux_amd64_image", (system.get("os"), system.get("architecture")) == ("linux", "amd64"))
    docker(["load", "--quiet", "--input", str(image)])
    image.unlink()
    report["image_config_digest"] = identity
    return tag


def tested_template(request, private, docker, report):
    """Build the web service that comes with the platform, and see it answer with its own identity."""
    version = "build-" + request["source_commit"][:12]
    local = "idp-publish-check:" + request["run_id"] + "-" + request["run_attempt"]
    container = "idp-publish-check-" + request["run_id"]
    context = private / "context"
    context.mkdir(mode=0o700)
    for name in ["Dockerfile", "app.py"]:
        shutil.copyfile(ROOT / "templates/python-http" / name, context / name)
    docker(
        [
            "build",
            "--platform",
            "linux/amd64",
            "--build-arg",
            "APP_VERSION=" + version,
            "--label",
            "org.opencontainers.image.revision=" + request["source_commit"],
            "--label",
            "idp.operation=" + request["operation_id"],
            "-t",
            local,
            str(context),
        ]
    )
    image = json.loads(docker(["image", "inspect", local]))[0]
    report["image_config_digest"] = image["Id"]
    require(
        report,
        "linux_amd64_nonroot_image",
        image["Os"] == "linux"
        and image["Architecture"] == "amd64"
        and image["Config"]["User"] == "10001:10001",
    )
    docker(
        [
            "run",
            "-d",
            "--name",
            container,
            "--label",
            "PublicationRun=" + request["run_id"],
            "--network",
            "none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--memory=128m",
            "--pids-limit=64",
            "-e",
            "SERVICE_ID=" + request["service_id"],
            "-e",
            "SERVICE_GENERATION=" + str(request["generation"]),
            local,
        ]
    )
    try:
        probe = "import http.client,json,os; c=http.client.HTTPConnection('127.0.0.1',8080,timeout=3); c.request('GET','/version'); r=c.getresponse(); print(json.dumps({'status':r.status,'uid':os.getuid(),'body':json.loads(r.read())}))"
        for _ in range(20):
            result = subprocess.run(
                ["docker", "exec", container, "python", "-c", probe],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                break
            time.sleep(0.3)
        else:
            raise RuntimeError("tested_image_endpoint_not_ready")
        observed = json.loads(result.stdout)
        require(
            report,
            "tested_image_matches_selected_request",
            observed
            == {
                "status": 200,
                "uid": 10001,
                "body": {
                    "service_id": request["service_id"],
                    "generation": request["generation"],
                    "version": version,
                },
            },
        )
    finally:
        docker(["rm", "-f", container])
    return local


def check():
    directory = ROOT / ".local/ci"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    request = build_request(
        os.environ["IDP_SERVICE_ID"],
        os.environ["IDP_OPERATION_ID"],
        os.environ["IDP_GENERATION"],
        os.environ["GITHUB_SHA"],
        os.environ["GITHUB_RUN_ID"],
        os.environ["GITHUB_RUN_ATTEMPT"],
    )
    mode = os.environ["IDP_PUBLICATION_MODE"]
    contract = json.loads((ROOT / "deploy/ci/trust.json").read_text())
    contract["workflow"] = ".github/workflows/publish.yml"
    if mode == "denied-ref":
        contract["ref"] = "refs/heads/idp-publish-denial-" + request["service_id"].replace("-", "")[:12]
    elif mode != "publish":
        raise RuntimeError("unsupported_publication_mode")
    account, role = publisher_role(os.environ["IDP_PUBLISH_ROLE_ARN"], request["service_id"])
    env = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")}
    env.update(
        AWS_CONFIG_FILE=os.devnull,
        AWS_SHARED_CREDENTIALS_FILE=os.devnull,
        AWS_EC2_METADATA_DISABLED="true",
        AWS_DEFAULT_REGION="us-east-1",
    )
    report = {
        **request,
        "mode": mode,
        "started_at": datetime.now(UTC).isoformat(),
        "checks": {},
        "denial_codes": {},
        "success": False,
        "application_deployment_verified": False,
        "aws_session_credentials_written_to_disk": False,
        "raw_oidc_token_stored": False,
    }
    app_run = os.environ.get("IDP_APP_RUN", "")
    local = None
    config_directory = None

    def docker(args, config=None, stdin=None):
        command = ["docker"] + (["--config", config] if config else []) + args
        response = subprocess.run(command, input=stdin, capture_output=True, text=True, timeout=300)
        if response.returncode:
            raise RuntimeError("docker_publication_step_failed_no_raw_response_logged")
        return response.stdout

    try:
        token, claims = verified_identity(contract)
        report["selected_claims"] = claims
        require(report, "signed_github_execution_verified", True)
        if mode == "denied-ref":
            try:
                assume(token, role)
            except AwsFailure as error:
                report["denial_code"] = error.code
                require(report, "foreign_ref_assumption_denied", error.code == "AccessDenied")
            else:
                raise RuntimeError("foreign_ref_unexpectedly_received_credentials")
            del token
            report["success"] = all(report["checks"].values())
            return report
        with httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as client:
            response = client.get(
                "https://api.github.com/repos/"
                + contract["repository"]
                + "/actions/workflows/verify.yml/runs",
                params={"head_sha": request["source_commit"], "per_page": 30},
                headers={
                    "Authorization": "Bearer " + os.environ["GH_TOKEN"],
                    "Accept": "application/vnd.github+json",
                },
            )
            if response.status_code != 200:
                raise RuntimeError("verification_run_read_failed")
            runs = response.json()["workflow_runs"]
        verified = [
            r
            for r in runs
            if r["head_sha"] == request["source_commit"]
            and r["head_branch"] == "main"
            and str(r["repository"]["id"]) == contract["repository_id"]
            and str(r["head_repository"]["id"]) == contract["repository_id"]
            and r["path"] == ".github/workflows/verify.yml"
            and r["status"] == "completed"
            and r["conclusion"] == "success"
            and r["event"] in {"push", "workflow_dispatch"}
        ]
        require(report, "exact_source_checks_already_passed", bool(verified))
        report["verification_run_id"] = verified[0]["id"]
        with tempfile.TemporaryDirectory(prefix="idp-publication-") as temp:
            private = Path(temp)
            private.chmod(0o700)
            config = private / "docker"
            config.mkdir(mode=0o700)
            config_directory = config
            local = (
                tested_app(app_run, request, contract["repository_id"], private, docker, report)
                if app_run
                else tested_template(request, private, docker, report)
            )
            for _ in range(20):
                try:
                    credentials = assume(token, role)
                    break
                except AwsFailure as error:
                    if error.code not in {"AccessDenied", "InvalidIdentityToken", "IDPCommunicationError"}:
                        raise
                    time.sleep(3)
            else:
                raise RuntimeError("publisher_assumption_not_ready")
            del token
            env.update(
                AWS_ACCESS_KEY_ID=credentials["AccessKeyId"],
                AWS_SECRET_ACCESS_KEY=credentials["SecretAccessKey"],
                AWS_SESSION_TOKEN=credentials["SessionToken"],
            )
            del credentials
            actual = aws(["sts", "get-caller-identity"], env)
            require(
                report,
                "exact_aws_publisher_role",
                actual["Account"] == account
                and actual["Arn"]
                == f"arn:aws:sts::{account}:assumed-role/idp-publish-{request['service_id'].replace('-', '')}/idp-publish-{request['run_id']}",
            )
            report["principal_incarnation_sha256"] = hashlib.sha256(
                actual["UserId"].split(":")[0].encode()
            ).hexdigest()
            repo = request["repository_name"]
            own = aws(["ecr", "describe-repositories", "--repository-names", repo], env)["repositories"][0]
            tags = aws(["ecr", "list-tags-for-resource", "--resource-arn", own["repositoryArn"]], env)["tags"]
            require(
                report,
                "owned_immutable_repository",
                own["repositoryName"] == repo
                and own["imageTagMutability"] == "IMMUTABLE"
                and {t["Key"]: t["Value"] for t in tags}
                == {"Project": "idp", "ServiceId": request["service_id"], "ManagedBy": "terraform"},
            )
            denied_repo = os.environ["IDP_PUBLISH_DENIED_REPOSITORY"]
            bucket = os.environ["IDP_PUBLISH_STATE_BUCKET"]
            if (
                not re.fullmatch(r"idp/services/[0-9a-f-]{36}", denied_repo)
                or denied_repo == repo
                or not re.fullmatch(r"idp-state-[a-z0-9]{12,40}", bucket)
            ):
                raise RuntimeError("denial_fixture_not_selected")
            negatives = [
                ("iam_administration_denied", ["iam", "list-roles"], {"AccessDenied"}),
                (
                    "service_state_read_denied",
                    [
                        "s3api",
                        "head-object",
                        "--bucket",
                        bucket,
                        "--key",
                        f"services/{request['service_id']}/terraform.tfstate",
                    ],
                    {"403", "AccessDenied"},
                ),
                (
                    "other_repository_read_denied",
                    ["ecr", "describe-repositories", "--repository-names", denied_repo],
                    {"AccessDeniedException", "AccessDenied"},
                ),
                (
                    "other_repository_upload_denied",
                    ["ecr", "initiate-layer-upload", "--repository-name", denied_repo],
                    {"AccessDeniedException", "AccessDenied"},
                ),
                (
                    "image_deletion_denied",
                    [
                        "ecr",
                        "batch-delete-image",
                        "--repository-name",
                        repo,
                        "--image-ids",
                        "imageDigest=sha256:" + "0" * 64,
                    ],
                    {"AccessDeniedException", "AccessDenied"},
                ),
            ]
            for name, args, codes in negatives:
                try:
                    aws(args, env)
                except AwsFailure as error:
                    report["denial_codes"][name] = error.code
                    require(report, name, error.code in codes)
                else:
                    raise RuntimeError("unexpected_permission_" + name)
            wrong = dict(contract, audience="idp-denied-audience")
            wrong_token, _ = verified_identity(wrong)
            try:
                assume(wrong_token, role)
            except AwsFailure as error:
                report["denial_codes"]["wrong_audience_assumption_denied"] = error.code
                require(
                    report,
                    "wrong_audience_assumption_denied",
                    error.code in {"InvalidIdentityToken", "AccessDenied"},
                )
            else:
                raise RuntimeError("wrong_audience_received_credentials")
            del wrong_token
            auth = aws(["ecr", "get-authorization-token"], env)["authorizationData"][0]
            import base64

            login = base64.b64decode(auth["authorizationToken"]).decode().split(":", 1)
            registry = f"{account}.dkr.ecr.us-east-1.amazonaws.com"
            if auth["proxyEndpoint"] != "https://" + registry or login[0] != "AWS":
                raise RuntimeError("registry_login_endpoint_mismatch")
            docker(["login", "--username", "AWS", "--password-stdin", registry], str(config), login[1])
            del auth, login
            remote = registry + "/" + repo + ":" + request["image_tag"]
            docker(["tag", local, remote])
            docker(["push", remote], str(config))
            detail = aws(
                [
                    "ecr",
                    "describe-images",
                    "--repository-name",
                    repo,
                    "--image-ids",
                    "imageTag=" + request["image_tag"],
                ],
                env,
            )["imageDetails"][0]
            digest = detail["imageDigest"]
            manifest = aws(
                ["ecr", "batch-get-image", "--repository-name", repo, "--image-ids", "imageDigest=" + digest],
                env,
            )["images"][0]
            body = manifest["imageManifest"]
            require(
                report,
                "registry_manifest_digest_matches",
                manifest["imageId"]["imageDigest"]
                == digest
                == "sha256:" + hashlib.sha256(body.encode()).hexdigest(),
            )
            require(
                report,
                "registry_image_is_the_tested_image",
                json.loads(body)["config"]["digest"] == report["image_config_digest"],
            )
            report["image_digest"] = digest
            docker(["image", "rm", remote])
        report["success"] = all(report["checks"].values())
    except Exception as error:
        report["failure_type"] = type(error).__name__
        report["failure_step"] = (
            str(error) if isinstance(error, (RuntimeError, ValueError)) else "publication_step_failed"
        )
    finally:
        try:
            if local:
                docker(["image", "rm", local])
        except Exception:
            report["success"] = False
            report["cleanup_requires_review"] = True
        report["finished_at"] = datetime.now(UTC).isoformat()
        report["temporary_docker_login_removed"] = config_directory is None or not config_directory.exists()
        names = [
            "scripts/publish_service_image.py",
            "scripts/github_identity_check.py",
            "src/platform_core/publication.py",
            "src/platform_core/own_app.py",
            "src/platform_core/web_identity.py",
            "src/platform_core/ci_contract.py",
            ".github/workflows/publish.yml",
            "templates/python-http/Dockerfile",
            "templates/python-http/app.py",
        ]
        report["input_checksums"] = {n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in names}
        (directory / "publication.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    try:
        report = check()
    except Exception:
        raise SystemExit("Publication setup failed; no raw credential responses logged") from None
    raise SystemExit(0 if report["success"] else 1)
