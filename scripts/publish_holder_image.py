"""Prepare or publish the checked local holder image to one new action-owned ECR repository."""

import argparse
import base64
import fcntl
import hashlib
import json
import os
import ssl
import stat
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import boto3
import certifi
from botocore import session as botocore_session
from botocore.config import Config
from botocore.exceptions import ClientError
from psycopg_pool import ConnectionPool

from platform_core.cloud_bootstrap import ROOT
from platform_core.cloud_foundation import committed
from platform_core.config import Settings
from platform_core.deletion_inventory import checksum, require
from platform_core.holder_registry import (
    MEDIA,
    PublicationAttempt,
    create_request,
    local_artifact,
    publication_target,
    registry_auth,
    repository_identity,
)
from platform_core.publication_fence import durable_save
from platform_core.writer_connections import OriginalAwsReads, RetainedAwsIdentity
from platform_core.writer_mailbox import quiet_http
from platform_core.writer_operator import RetainedWriterSelection, _private_json

FILES = ["scripts/publish_holder_image.py", "src/platform_core/holder_registry.py"]


def docker(args, *, timeout=30):
    result = subprocess.run(["docker", *args], capture_output=True, timeout=timeout, close_fds=True)
    if result.returncode != 0:
        diagnostic = result.stderr
        if "--config" in args:
            config = json.loads((Path(args[args.index("--config") + 1]) / "config.json").read_bytes())
            for value in config.get("auths", {}).values():
                token = value.get("auth")
                if token:
                    decoded = base64.b64decode(token, validate=True)
                    diagnostic = diagnostic.replace(token.encode(), b"[REDACTED]").replace(
                        decoded, b"[REDACTED]"
                    )
                    if b":" in decoded:
                        diagnostic = diagnostic.replace(decoded.split(b":", 1)[1], b"[REDACTED]")
        durable_save(
            ROOT / ".local/ci/holder-registry-diagnostics" / (uuid4().hex + ".json"),
            {"returncode": result.returncode, "sanitized_stderr": diagnostic.decode(errors="replace")[:4096]},
        )
    require(result.returncode == 0, "holder_registry_docker_step_unresolved")
    return result.stdout


def image_report(path):
    path = path.absolute()
    require(
        path.resolve() == path and path.is_relative_to(ROOT / ".local/ci"),
        "holder_registry_original_build_report",
    )
    before = path.lstat()
    require(
        stat.S_ISREG(before.st_mode)
        and before.st_uid == os.getuid()
        and before.st_nlink == 1
        and before.st_mode & 0o777 in {0o600, 0o644}
        and 0 < before.st_size <= 1024 * 1024,
        "holder_registry_build_report_file",
    )
    raw = path.read_bytes()
    after = path.lstat()
    require(
        all(
            getattr(before, key) == getattr(after, key)
            for key in ("st_dev", "st_ino", "st_mode", "st_size", "st_mtime_ns", "st_ctime_ns")
        ),
        "holder_registry_build_report_changed",
    )
    value, digest = json.loads(raw), hashlib.sha256(raw).hexdigest()
    require(value.get("input_checksums"), "holder_registry_image_inputs")
    for name, expected in value["input_checksums"].items():
        candidate = Path(name)
        require(not candidate.is_absolute() and ".." not in candidate.parts, "holder_registry_source_path")
        raw = (ROOT / name).read_bytes()
        original = subprocess.check_output(["git", "show", value["source_commit"] + ":" + name], cwd=ROOT)
        require(
            raw == original and hashlib.sha256(raw).hexdigest() == expected, "holder_registry_source_changed"
        )
    actual = json.loads(docker(["image", "inspect", value["image_id"]]))[0]
    require(
        actual["Id"] == value["image_id"]
        and actual["Architecture"] == "amd64"
        and actual["Os"] == "linux"
        and actual["Config"]["Labels"]["org.opencontainers.image.revision"] == value["source_commit"]
        and actual["Config"]["Labels"]["idp.local/holder-image-check"] == value["fixture_id"],
        "holder_registry_original_local_image",
    )
    with tempfile.TemporaryDirectory(prefix="idp-holder-identity-") as directory:
        archive = Path(directory) / "image.tar"
        docker(["image", "save", "--output", str(archive), value["image_id"]], timeout=120)
        value["artifact_identity"] = local_artifact(actual, archive)
    return value, digest


@contextmanager
def locked(directory):
    require(directory.resolve() == directory, "holder_registry_original_directory")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    info = directory.lstat()
    require(info.st_uid == os.getuid() and info.st_mode & 0o777 == 0o700, "holder_registry_private_directory")
    path = directory / "publication.lock"
    original_directory = (info.st_dev, info.st_ino)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, 0o600)
    try:
        info = os.fstat(fd)
        require(
            stat.S_ISREG(info.st_mode)
            and info.st_uid == os.getuid()
            and info.st_nlink == 1
            and info.st_mode & 0o777 == 0o600
            and info.st_size == 0,
            "holder_registry_private_lock",
        )
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

        def owned():
            actual, opened, named = directory.lstat(), os.fstat(fd), path.lstat()
            require(
                directory.resolve() == directory
                and (actual.st_dev, actual.st_ino) == original_directory
                and actual.st_uid == os.getuid()
                and actual.st_mode & 0o777 == 0o700,
                "holder_registry_directory_changed",
            )
            require(
                (opened.st_dev, opened.st_ino) == (named.st_dev, named.st_ino)
                and stat.S_ISREG(named.st_mode)
                and named.st_uid == os.getuid()
                and named.st_nlink == 1
                and named.st_mode & 0o777 == 0o600
                and named.st_size == 0,
                "holder_registry_lock_changed",
            )
            require(
                {p.name for p in directory.iterdir()}
                <= {"publication.lock", "plan.json", "attempt.json", "result.json"},
                "holder_registry_preserve_unknown_files",
            )

        owned()
        yield owned
    finally:
        os.close(fd)


def ecr_client(identity):
    quiet_http()
    require(
        not os.environ.get("SSLKEYLOGFILE") and not os.environ.get("AWS_DATA_PATH"),
        "holder_registry_ambient_instrumentation",
    )
    identity.current()
    frozen = identity._credentials.get_frozen_credentials()
    session = botocore_session.Session()
    session.get_component("config_store").set_config_variable("profile", None)
    session.set_config_variable("config_file", os.devnull)
    session.set_config_variable("credentials_file", os.devnull)
    client = boto3.Session(
        botocore_session=session,
        aws_access_key_id=frozen.access_key,
        aws_secret_access_key=frozen.secret_key,
        region_name="us-east-1",
    ).client(
        "ecr",
        endpoint_url="https://api.ecr.us-east-1.amazonaws.com",
        verify=True,
        config=Config(proxies={}, retries={"total_max_attempts": 1}, connect_timeout=3, read_timeout=15),
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_verify_locations(cafile=certifi.where())
    client._endpoint.http_session._manager.connection_pool_kw["ssl_context"] = context
    return client


def repository_absent(client, target):
    try:
        client.describe_repositories(registryId=target["account"], repositoryNames=[target["repository"]])
    except ClientError as error:
        require(
            error.response["Error"]["Code"] == "RepositoryNotFoundException",
            "holder_registry_absence_unresolved",
        )
    else:
        raise RuntimeError("holder_registry_preexisting_repository_requires_review")


def execute(args):
    selection = RetainedWriterSelection(ROOT, preparation=args.preparation)
    identity = RetainedAwsIdentity(selection)
    settings = replace(Settings.load(ROOT), database=selection.expected["database"])
    require(settings.host == "127.0.0.1", "holder_registry_original_local_catalog")
    source = committed({name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in FILES})
    image, image_sha = image_report(args.image_report)
    with ConnectionPool(settings.conninfo("owner"), min_size=1, max_size=1) as pool:
        catalog = selection.catalog(pool, settings)
        require(catalog.inspect()["current_action_observed"], "holder_registry_original_action_required")
        target = publication_target(catalog.binding, identity.context["account_id"], image)
        directory = ROOT / ".local/cloud/holder-images" / checksum(catalog.binding)
        with locked(directory) as owned:
            client = ecr_client(identity)
            try:
                reads = OriginalAwsReads(identity, services=("sts",))
                try:
                    actor = reads._call("sts", "get_caller_identity")
                finally:
                    reads.close()
                require(
                    actor["Account"] == target["account"]
                    and actor["Arn"] == identity.context["principal_arn"],
                    "holder_registry_original_actor",
                )

                plan_pin = None

                def guard(binding):
                    owned()
                    if plan_pin is not None:
                        require(
                            _private_json(directory / "plan.json")[1] == plan_pin,
                            "holder_registry_plan_file_changed",
                        )
                    identity.current()
                    selection.current()
                    catalog.guard(binding)

                guard(target["binding"])
                if args.prepare:
                    require(
                        not (directory / "plan.json").exists() and not (directory / "attempt.json").exists(),
                        "holder_registry_preserve_original_plan",
                    )
                    repository_absent(client, target)
                    plan = {
                        "target": target,
                        "publisher_source": source,
                        "image_report_sha256": image_sha,
                        "preparation": args.preparation,
                        "selection_scope_sha256": selection.scope,
                        "prepared_at": datetime.now(UTC).isoformat(),
                    }
                    durable_save(directory / "plan.json", plan)
                    print(
                        json.dumps(
                            {
                                "prepared": True,
                                "review_sha256": checksum(plan),
                                "repository": target["repository"],
                                "image_source": target["image_source"],
                                "cloud_changes": 0,
                            }
                        )
                    )
                    return
                plan, plan_pin = _private_json(directory / "plan.json")
                require(
                    plan["target"] == target
                    and plan["publisher_source"] == source
                    and plan["image_report_sha256"] == image_sha
                    and plan["preparation"] == args.preparation
                    and plan["selection_scope_sha256"] == selection.scope
                    and checksum(plan) == args.publish,
                    "holder_registry_review_changed",
                )
                require(
                    not (directory / "attempt.json").exists() and not (directory / "result.json").exists(),
                    "holder_registry_no_republish",
                )
                age = (datetime.now(UTC) - datetime.fromisoformat(plan["prepared_at"])).total_seconds()
                require(0 <= age <= 1800, "holder_registry_review_expired")
                repository_absent(client, target)
                attempt_pin = None

                def save_attempt(record):
                    nonlocal attempt_pin
                    path = directory / "attempt.json"
                    if attempt_pin is not None:
                        require(_private_json(path)[1] == attempt_pin, "holder_registry_attempt_file_changed")
                    else:
                        require(not path.exists(), "holder_registry_preserve_original_attempt")
                    durable_save(path, record)
                    saved, attempt_pin = _private_json(path)
                    require(saved == record, "holder_registry_attempt_readback_changed")

                attempt = PublicationAttempt(target, save_attempt, guard)
                attempt.dispatch("repository")
                created = client.create_repository(**create_request(target))["repository"]
                pin = attempt.acknowledge("repository", created)
                fresh = client.describe_repositories(
                    registryId=target["account"], repositoryNames=[target["repository"]]
                )["repositories"]
                require(
                    len(fresh) == 1 and repository_identity(target, fresh[0]) == pin,
                    "holder_registry_repository_readback_changed",
                )
                tags = client.list_tags_for_resource(resourceArn=target["repository_arn"])["tags"]
                require(
                    {t["Key"]: t["Value"] for t in tags} == target["tags"], "holder_registry_tags_changed"
                )
                guard(target["binding"])
                # ECR authorization stays in memory and the owned temporary Docker config only.
                authorization = registry_auth(target, client.get_authorization_token())
                with tempfile.TemporaryDirectory(prefix="idp-holder-registry-") as config:
                    prefix = ["--config", config]
                    durable_save(Path(config) / "config.json", authorization)
                    tag = target["repository_uri"] + ":" + target["tag"]
                    docker([*prefix, "tag", target["image_id"], tag])
                    require(
                        json.loads(docker([*prefix, "image", "inspect", tag]))[0]["Id"] == target["image_id"],
                        "holder_registry_local_tag_changed",
                    )
                    attempt.dispatch("push")
                    docker([*prefix, "push", "--platform", "linux/amd64", tag], timeout=300)
                guard(target["binding"])
                observed = client.batch_get_image(
                    registryId=target["account"],
                    repositoryName=target["repository"],
                    imageIds=[{"imageTag": target["tag"]}],
                    acceptedMediaTypes=list(MEDIA),
                )
                result = attempt.acknowledge("push", observed)
                durable_save(
                    directory / "result.json",
                    {
                        "observed_at": datetime.now(UTC).isoformat(),
                        "publisher_source": source,
                        "image_source": target["image_source"],
                        "image_report_sha256": image_sha,
                        "target_sha256": checksum(target),
                        **result,
                    },
                )
                print(
                    json.dumps(
                        {
                            "published": True,
                            "repository": target["repository"],
                            "manifest_digest": result["manifest_digest"],
                            "holders_installed": 0,
                            "proofs_admitted": 0,
                            "shared_teardown": False,
                        }
                    )
                )
            finally:
                client.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare", action="store_true")
    action.add_argument("--publish", metavar="REVIEW_SHA256")
    parser.add_argument("--image-report", required=True, type=Path)
    parser.add_argument(
        "--preparation",
        choices=["recovery", "initial"],
        default="recovery",
        help="Select the genuine original preparation; no fallback",
    )
    execute(parser.parse_args(argv))


if __name__ == "__main__":
    main()
