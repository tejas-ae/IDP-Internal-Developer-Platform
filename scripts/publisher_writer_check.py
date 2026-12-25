"""Show that a publisher session can push, then that the block stops it and a new session.

No credential, token or raw AWS answer is printed or saved. The report holds only results.
"""

import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

from github_identity_check import verified_identity

from platform_core.web_identity import exchange_token
from platform_core.writer_samples import SampleFailure, call, outcome, sample, stamp

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ".github/workflows/writer-check.yml"
UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
PART_BYTES = 5 * 1024 * 1024
# AWS sessions here last 900 seconds. Stop earlier, so a refusal can never be an expiry.
HELD_SECONDS = 720
NEW_SECONDS = 120


class Pushes:
    """The four requests that make up an image push, against one repository."""

    def __init__(self, account, repository, image_digest, tag, directory, *, request=call):
        self.scope = ["--registry-id", account, "--repository-name", repository]
        self.image_digest, self.tag, self.request = image_digest, tag, request
        content = os.urandom(PART_BYTES)
        self.layer = Path(directory) / "layer"
        self.layer.write_bytes(content)
        self.layer_digest = "sha256:" + hashlib.sha256(content).hexdigest()
        self.uploads, self.manifest = {}, None

    def ecr(self, credentials, operation, *arguments):
        return self.request(["ecr", operation, *self.scope, *arguments], credentials)

    def must(self, credentials, operation, *arguments):
        answer, code = self.ecr(credentials, operation, *arguments)
        if code is not None:
            raise SampleFailure("push_was_not_possible_before_the_block")
        return answer

    def upload_part(self, credentials, name):
        return self.ecr(
            credentials,
            "upload-layer-part",
            "--upload-id",
            self.uploads[name],
            "--part-first-byte",
            "0",
            "--part-last-byte",
            str(PART_BYTES - 1),
            "--layer-part-blob",
            "fileb://" + str(self.layer),
        )

    def finish_upload(self, credentials, name):
        return self.ecr(
            credentials,
            "complete-layer-upload",
            "--upload-id",
            self.uploads[name],
            "--layer-digests",
            self.layer_digest,
        )

    def put_image(self, credentials):
        return self.ecr(
            credentials,
            "put-image",
            "--image-tag",
            self.tag,
            "--image-manifest",
            self.manifest["body"],
            "--image-manifest-media-type",
            self.manifest["type"],
        )

    def prepare(self, credentials):
        """Read the published image and leave two uploads open for the requests that must fail later."""
        image = self.must(
            credentials, "batch-get-image", "--image-ids", "imageDigest=" + self.image_digest
        ).get("images", [])
        if (
            len(image) != 1
            or "sha256:" + hashlib.sha256(image[0]["imageManifest"].encode()).hexdigest() != self.image_digest
        ):
            raise SampleFailure("published_image_was_not_found")
        self.manifest = {"body": image[0]["imageManifest"], "type": image[0]["imageManifestMediaType"]}
        for name in ("push", "part", "finish"):
            self.uploads[name] = self.must(credentials, "initiate-layer-upload")["uploadId"]
        if self.upload_part(credentials, "finish")[1] is not None:
            raise SampleFailure("push_was_not_possible_before_the_block")

    def allowed(self, credentials):
        """Push one unused layer and add one extra tag to the published image."""
        self.prepare(credentials)
        return {
            "start_upload": "allowed",
            "upload_part": outcome(self.upload_part(credentials, "push")[1], {None}),
            "finish_upload": outcome(self.finish_upload(credentials, "push")[1], {None}),
            "put_image": outcome(self.put_image(credentials)[1], {None}),
        }

    def attempt(self, credentials):
        """Repeating the finished push changes nothing, so it is safe to use while waiting."""
        results = {"put_image": outcome(self.put_image(credentials)[1], {"ImageAlreadyExistsException"})}
        if results["put_image"] != "refused":
            return results
        return results | {
            "start_upload": outcome(self.ecr(credentials, "initiate-layer-upload")[1], {None}),
            "upload_part": outcome(self.upload_part(credentials, "part")[1], {None}),
            "finish_upload": outcome(self.finish_upload(credentials, "finish")[1], {None}),
        }


def open_session(contract, role, run_id):
    token, claims = verified_identity(contract)
    issued = exchange_token(token, role, "idp-writer-check-" + run_id)
    return {
        "AWS_ACCESS_KEY_ID": issued["AccessKeyId"],
        "AWS_SECRET_ACCESS_KEY": issued["SecretAccessKey"],
        "AWS_SESSION_TOKEN": issued["SessionToken"],
    }, claims


def check(report, save, *, environment=os.environ, open_session=open_session, request=call, **timing):
    service, digest = environment["IDP_SERVICE_ID"], environment["IDP_IMAGE_DIGEST"]
    role = re.fullmatch(
        r"arn:aws:iam::([0-9]{12}):role/(idp-publish-[0-9a-f]{32})", environment["IDP_PUBLISH_ROLE_ARN"]
    )
    if (
        not re.fullmatch(UUID, service)
        or not re.fullmatch(UUID, environment["IDP_CHECK_ID"])
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
        or role is None
        or role[2] != "idp-publish-" + service.replace("-", "")
    ):
        raise SampleFailure("invalid_check_selection")
    contract = json.loads((ROOT / "deploy/ci/trust.json").read_text()) | {"workflow": WORKFLOW}
    run_id = environment["GITHUB_RUN_ID"]
    report.update(
        check_id=environment["IDP_CHECK_ID"],
        service_id=service,
        image_digest=digest,
        image_tag="writer-check-" + run_id,
    )

    def emit(event, **values):
        report["events"].append({"event": event, "at": stamp(), **values})
        save()

    with tempfile.TemporaryDirectory(prefix="idp-writer-check-") as directory:
        pushes = Pushes(
            role[1], "idp/services/" + service, digest, report["image_tag"], directory, request=request
        )
        for kind, seconds in (("held", HELD_SECONDS), ("new", NEW_SECONDS)):
            credentials, claims = open_session(contract, role[0], run_id)
            report["selected_claims"] = claims
            sample(
                kind,
                credentials,
                role[1],
                role[2],
                emit,
                allow=lambda: pushes.allowed(credentials),
                attempt=lambda: pushes.attempt(credentials),
                seconds=seconds,
                request=request,
                **timing,
            )
    report["success"] = True


def main():
    path = ROOT / ".local/ci/writer-check.json"
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    report = {
        "schema": 1,
        "source_commit": os.environ["GITHUB_SHA"],
        "run_id": os.environ["GITHUB_RUN_ID"],
        "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
        "events": [],
        "success": False,
    }

    def save():
        path.write_text(json.dumps(report, indent=2) + "\n")

    try:
        check(report, save)
    except SampleFailure as failure:
        report["reason"] = str(failure)
    except Exception as failure:
        report["reason"] = type(failure).__name__
    save()
    print(json.dumps(report, indent=2))
    return 0 if report["success"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
