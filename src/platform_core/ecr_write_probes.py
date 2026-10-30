"""Prepare genuine ECR requests without confusing malformed requests with denial.

This trusted in-process seam retains actual sessions and upload fixtures. It
does not install policies, ship credentials to an operator or admit SQL proof.
"""

import base64
import hashlib
import io
import json
import re
import subprocess
import tarfile
import time
from uuid import uuid4

from platform_core.deletion_inventory import require
from platform_core.ecr_probe_journal import READS, WRITES, EcrProbeJournal, _digest
from platform_core.runner_contract import Rejected
from platform_core.web_identity import AwsFailure
from platform_core.writer_messages import _json

SIZE = 5 * 1024 * 1024
MEDIA = {"application/vnd.docker.distribution.manifest.v2+json", "application/vnd.oci.image.manifest.v1+json"}
ENDPOINT = "https://api.ecr.us-east-1.amazonaws.com"
COMMANDS = {name: re.sub(r"(?<!^)(?=[A-Z])", "-", name).lower() for name in WRITES | READS}


def _sha(raw):
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _label(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9-]{0,47}", value), "ecr_probe_fixture_name")
    return value


def _layer():
    """One unique, well-formed 5 MiB uncompressed tar, within one ECR part."""
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        item = tarfile.TarInfo("probe-" + uuid4().hex)
        item.size, item.mode, item.mtime = SIZE - 10240, 0o600, 0
        archive.addfile(item, io.BytesIO(bytes(item.size)))
    raw = output.getvalue()
    require(len(raw) == SIZE, "ecr_probe_layer_size")
    return raw


class EcrCli:
    """Fixed regional CLI adapter: frozen credentials, one attempt, bounded wait.

    Construction performs no I/O. Calling this performs the requested real AWS
    operation; wiring it into a live holder needs its reviewed execution scope.
    """

    def __call__(self, operation, request, session, budget):
        require(operation in COMMANDS, "ecr_probe_fixed_operation")
        environment = {
            k: v
            for k, v in session.environment().items()
            if k.lower() not in {"http_proxy", "https_proxy", "all_proxy", "no_proxy"}
        }
        remaining = budget.remaining()
        try:
            result = subprocess.run(
                [
                    "aws",
                    "ecr",
                    COMMANDS[operation],
                    "--region",
                    "us-east-1",
                    "--endpoint-url",
                    ENDPOINT,
                    "--cli-input-json",
                    "file:///dev/stdin",
                    "--cli-binary-format",
                    "base64",
                    "--output",
                    "json",
                    "--no-cli-pager",
                    "--cli-connect-timeout",
                    str(max(1, min(5, int(remaining)))),
                    "--cli-read-timeout",
                    str(max(1, int(remaining))),
                ],
                input=json.dumps(request, separators=(",", ":"), allow_nan=False),
                env=environment,
                capture_output=True,
                text=True,
                timeout=remaining,
            )
        except Exception:
            raise Rejected("ecr_probe_transport_uncertain_no_retry") from None
        require(len(result.stdout) <= 5000000 and len(result.stderr) <= 65536, "ecr_probe_response_size")
        if result.returncode:
            code = re.search(r"An error occurred \(([A-Za-z0-9.]+)\)", result.stderr)
            raise AwsFailure(code[1] if code else "unclassified")
        try:
            return _json(result.stdout)
        except Exception:
            raise Rejected("ecr_probe_invalid_response_no_body_logged") from None


class PublisherWriteProbes:
    def __init__(self, journal, old_session, *, api, monotonic=None):
        from platform_core.publisher_probe_handoff import HeldProbeJournal

        require(
            isinstance(journal, (EcrProbeJournal, HeldProbeJournal)) and callable(api),
            "ecr_probe_original_components",
        )
        self.journal, self.old, self.api = journal, old_session, api
        self.monotonic = monotonic or time.monotonic
        self.scope = {
            "registryId": journal.target["repository"]["arn"].split(":")[4],
            "repositoryName": journal.target["repository"]["name"],
        }
        self.fixtures, self.manifests = {}, {}
        self.poisoned = False

    def _call(self, session, sample, operation, label, body, expected, validate, *, mode):
        require(not self.poisoned, "ecr_probe_fixture_uncertain_no_retry")
        self.poisoned = True
        receipt = self.journal.perform(
            session,
            sample,
            operation,
            label,
            self.scope | body,
            expected,
            self.api,
            validate,
            mode=mode,
            monotonic=self.monotonic,
        )
        self.poisoned = False
        return receipt

    def _before_barriers(self):
        from platform_core.publisher_probe_handoff import HeldProbeJournal

        if isinstance(self.journal, HeldProbeJournal):
            self.journal.before_barriers()
            return
        c = self.journal.coordinator
        with c._lock():
            _, publisher, runner = c._current("publisher")
            require(
                not c.publisher.journal["steps"]
                and publisher["identity_fence"] is None
                and publisher["repository_fence"] is None
                and c.runner.journal["state"] == "prepared"
                and runner["runner_fence"] is None,
                "ecr_probe_prepare_before_barriers",
            )

    def _prepare_call(self, operation, label, body, expected, validate):
        self._before_barriers()
        return self._call(self.old, "old", operation, label, body, expected, validate, mode="prepare")

    def _returned_scope(self, raw):
        require(
            isinstance(raw, dict) and all(raw.get(k) == v for k, v in self.scope.items()),
            "ecr_probe_response_scope",
        )

    def _validate_write(self, operation, body, value):
        if operation == "InitiateLayerUpload":
            require(
                isinstance(value, dict) and set(value) == {"uploadId", "partSize"},
                "ecr_probe_initiate_response",
            )
            return {"upload_id": value["uploadId"], "part_size": value["partSize"]}
        self._returned_scope(value if operation != "PutImage" else value.get("image"))
        if operation == "UploadLayerPart":
            require(
                value.get("uploadId") == body["uploadId"]
                and value.get("lastByteReceived") == body["partLastByte"],
                "ecr_probe_part_response",
            )
            return {"upload_id": value["uploadId"], "last_byte": value["lastByteReceived"]}
        if operation == "CompleteLayerUpload":
            require(
                value.get("uploadId") == body["uploadId"]
                and value.get("layerDigest") == body["layerDigests"][0],
                "ecr_probe_complete_response",
            )
            return {"upload_id": value["uploadId"], "layer_digest": value["layerDigest"]}
        image = value["image"]
        require(
            image.get("imageId")
            == {"imageDigest": _sha(body["imageManifest"].encode()), "imageTag": body["imageTag"]}
            and image.get("imageManifest") == body["imageManifest"]
            and image.get("imageManifestMediaType") == body["imageManifestMediaType"],
            "ecr_probe_put_response",
        )
        return {"image_digest": image["imageId"]["imageDigest"], "image_tag": image["imageId"]["imageTag"]}

    def prepare_layer(self, name, *, stage_part=False, complete=False):
        """Keep separate open uploads for part/completion probes; never reuse one."""
        _label(name)
        require(
            type(stage_part) is bool and type(complete) is bool and (not complete or stage_part),
            "ecr_probe_fixture_mode",
        )
        require(name not in self.fixtures and len(self.fixtures) < 12, "ecr_probe_fixture_capacity_or_replay")
        raw = _layer()
        self.fixtures[name] = f = {"raw": raw, "digest": _sha(raw), "state": "pending"}

        def initiated(value):
            return self._validate_write("InitiateLayerUpload", {}, value)

        result = self._prepare_call("InitiateLayerUpload", name + "-begin", {}, "allowed", initiated)
        f.update(upload_id=result["response"]["upload_id"], state="open")
        if stage_part:
            body = self._part(f)

            def uploaded(value):
                return self._validate_write("UploadLayerPart", body, value)

            self._prepare_call("UploadLayerPart", name + "-part", body, "allowed", uploaded)
            f["state"] = "staged"
        if complete:

            def completed(value):
                return self._validate_write("CompleteLayerUpload", self._completion(f), value)

            self._prepare_call(
                "CompleteLayerUpload", name + "-complete", self._completion(f), "allowed", completed
            )
            f["state"] = "completed"
        return {"name": name, "state": f["state"], "size": SIZE, "layer_digest": f["digest"]}

    @staticmethod
    def _part(f):
        return {
            "uploadId": f["upload_id"],
            "partFirstByte": 0,
            "partLastByte": len(f["raw"]) - 1,
            "layerPartBlob": base64.b64encode(f["raw"]).decode("ascii"),
        }

    @staticmethod
    def _completion(f):
        return {"uploadId": f["upload_id"], "layerDigests": [f["digest"]]}

    def prepare_manifest(self, name, digest):
        """Read an already accepted selected-repository image and reserve a new tag."""
        _label(name)
        require(
            _digest(digest) and name not in self.manifests and len(self.manifests) < 8,
            "ecr_probe_manifest_selection",
        )
        tag = "idp-probe-" + uuid4().hex
        self.manifests[name] = f = {"state": "pending", "tag": tag}

        def accepted(value):
            require(
                isinstance(value, dict)
                and not value.get("failures")
                and isinstance(value.get("images"), list)
                and len(value["images"]) == 1,
                "ecr_probe_selected_image_missing",
            )
            image = value["images"][0]
            self._returned_scope(image)
            raw, media = image.get("imageManifest"), image.get("imageManifestMediaType")
            require(
                isinstance(raw, str)
                and 0 < len(raw.encode()) <= 4194304
                and _sha(raw.encode()) == digest
                and media in MEDIA
                and image.get("imageId", {}).get("imageDigest") == digest,
                "ecr_probe_manifest_digest",
            )
            manifest = _json(raw)
            require(
                isinstance(manifest, dict)
                and type(manifest.get("schemaVersion")) is int
                and manifest["schemaVersion"] == 2
                and manifest.get("mediaType", media) == media
                and isinstance(manifest.get("config"), dict)
                and isinstance(manifest.get("layers"), list)
                and 0 < len(manifest["layers"]) <= 128,
                "ecr_probe_manifest_shape",
            )
            for descriptor in [manifest["config"], *manifest["layers"]]:
                require(
                    isinstance(descriptor, dict)
                    and _digest(descriptor.get("digest"))
                    and type(descriptor.get("size")) is int
                    and descriptor["size"] > 0
                    and isinstance(descriptor.get("mediaType"), str)
                    and 0 < len(descriptor["mediaType"]) <= 128
                    and not descriptor.get("urls"),
                    "ecr_probe_manifest_descriptor",
                )
            f.update(raw=raw, media=media, digest=digest)
            return {"image_digest": digest, "image_tag": None}

        self._prepare_call(
            "BatchGetImage",
            name + "-read",
            {"imageIds": [{"imageDigest": digest}], "acceptedMediaTypes": sorted(MEDIA)},
            "allowed",
            accepted,
        )

        def existing(value):
            require(
                isinstance(value, dict)
                and isinstance(value.get("imageDetails"), list)
                and len(value["imageDetails"]) == 1,
                "ecr_probe_existing_tag_response",
            )
            item = value["imageDetails"][0]
            self._returned_scope(item)
            require(
                item.get("imageTags") == [tag] and _digest(item.get("imageDigest")),
                "ecr_probe_existing_tag_response",
            )
            return {"image_digest": item["imageDigest"], "image_tag": tag}

        self._prepare_call(
            "DescribeImages", name + "-unused", {"imageIds": [{"imageTag": tag}]}, "absent", existing
        )
        f["state"] = "ready"
        return {"name": name, "image_digest": digest, "image_tag": tag}

    def publish_baseline_manifest(self, name):
        """Consume a separate prepared tag to demonstrate an allowed PutImage."""
        _label(name)
        f = self.manifests.get(name, {})
        require(f.get("state") == "ready", "ecr_probe_accepted_manifest_required")
        body = {"imageManifest": f["raw"], "imageManifestMediaType": f["media"], "imageTag": f["tag"]}
        f["state"] = "consumed"
        return self._prepare_call(
            "PutImage",
            name + "-baseline",
            body,
            "allowed",
            lambda value: self._validate_write("PutImage", body, value),
        )

    def deny(self, operation, name, *, session, sample):
        """Run one fixed request; only an explicit AWS access-denied code matches."""
        _label(name)
        require(operation in WRITES and sample in {"old", "later"}, "ecr_probe_denial_selection")
        from platform_core.publisher_probe_handoff import HeldProbeJournal

        if isinstance(self.journal, HeldProbeJournal):
            self.journal.denial_allowed()
        else:
            c = self.journal.coordinator
            with c._lock():
                c._current("publisher")
                require(
                    c.publisher.journal["steps"].get("identity", {}).get("state") == "observed",
                    "ecr_probe_denial_requires_barrier",
                )
        if operation == "InitiateLayerUpload":
            body = {}
        elif operation in {"UploadLayerPart", "CompleteLayerUpload"}:
            f = self.fixtures.get(name, {})
            require(
                f.get("state") == ("open" if operation == "UploadLayerPart" else "staged"),
                "ecr_probe_unconsumed_fixture_required",
            )
            body = self._part(f) if operation == "UploadLayerPart" else self._completion(f)
            f["state"] = "consumed"
        else:
            f = self.manifests.get(name, {})
            require(f.get("state") == "ready", "ecr_probe_accepted_manifest_required")
            body = {"imageManifest": f["raw"], "imageManifestMediaType": f["media"], "imageTag": f["tag"]}
            f["state"] = "consumed"
        return self._call(
            session,
            sample,
            operation,
            name + "-denial",
            body,
            "denied",
            lambda value: self._validate_write(operation, body, value),
            mode="denial",
        )
