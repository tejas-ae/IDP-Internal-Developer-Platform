"""Validate one owned immutable holder repository and its returned image manifest."""

import base64
import hashlib
import json
import re
from copy import deepcopy
from datetime import UTC, datetime

from platform_core.delete_guard import validate_binding
from platform_core.deletion_inventory import checksum, require

MEDIA = (
    "application/vnd.docker.distribution.manifest.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
)


def registry_auth(target, response, now=None):
    now = now or datetime.now(UTC)
    entries = response.get("authorizationData", [])
    require(len(entries) == 1, "holder_registry_one_authorization")
    value = entries[0]
    require(
        value.get("proxyEndpoint") == "https://" + target["registry"]
        and isinstance(value.get("authorizationToken"), str)
        and isinstance(value.get("expiresAt"), datetime)
        and (value["expiresAt"] - now).total_seconds() > 600,
        "holder_registry_login_scope",
    )
    decoded = base64.b64decode(value["authorizationToken"], validate=True)
    user, password = decoded.split(b":", 1)
    require(user == b"AWS" and bool(password), "holder_registry_login_response")
    return {"auths": {target["registry"]: {"auth": value["authorizationToken"]}}}


def publication_target(binding, account, image):
    validate_binding(binding)
    require(
        binding["step"] == "writers_fenced"
        and binding["evidence_mode"] == "aws"
        and re.fullmatch(r"[0-9]{12}", account)
        and re.fullmatch(r"[a-f0-9]{40}", image.get("source_commit", ""))
        and re.fullmatch(r"sha256:[a-f0-9]{64}", image.get("image_id", ""))
        and image.get("success") is True
        and image.get("registry_upload_performed") is False
        and image.get("holders_installed") == 0
        and image.get("runtime_ready") is False
        and len(image.get("checks", {})) == 22
        and all(value is True for value in image["checks"].values()),
        "holder_registry_verified_local_image",
    )
    name = "idp/holders/" + binding["action_id"]
    registry = account + ".dkr.ecr.us-east-1.amazonaws.com"
    return {
        "binding": deepcopy(binding),
        "account": account,
        "region": "us-east-1",
        "repository": name,
        "repository_arn": f"arn:aws:ecr:us-east-1:{account}:repository/{name}",
        "repository_uri": registry + "/" + name,
        "registry": registry,
        "tag": "source-" + image["source_commit"],
        "image_id": image["image_id"],
        "image_source": image["source_commit"],
        "tags": {
            "Project": "internal-developer-platform",
            "Purpose": "writer-holder",
            "ServiceId": binding["service_id"],
            "WriterAction": binding["action_id"],
            "SourceCommit": image["source_commit"],
        },
    }


def repository_identity(target, value):
    require(
        value.get("registryId") == target["account"]
        and value.get("repositoryName") == target["repository"]
        and value.get("repositoryArn") == target["repository_arn"]
        and value.get("repositoryUri") == target["repository_uri"]
        and value.get("imageTagMutability") == "IMMUTABLE"
        and value.get("encryptionConfiguration") == {"encryptionType": "AES256"}
        and isinstance(value.get("createdAt"), datetime)
        and value["createdAt"].tzinfo is not None
        and not value.get("imageTagMutabilityExclusionFilters"),
        "holder_registry_owned_repository",
    )
    return {
        "arn": value["repositoryArn"],
        "created_at": value["createdAt"].astimezone(UTC).isoformat(),
        "definition_sha256": checksum(
            {
                key: value[key]
                for key in (
                    "registryId",
                    "repositoryName",
                    "repositoryArn",
                    "repositoryUri",
                    "imageTagMutability",
                    "encryptionConfiguration",
                )
            }
        ),
    }


def create_request(target):
    return {
        "repositoryName": target["repository"],
        "imageTagMutability": "IMMUTABLE",
        "encryptionConfiguration": {"encryptionType": "AES256"},
        "tags": [{"Key": key, "Value": value} for key, value in target["tags"].items()],
    }


def manifest_identity(target, response):
    require(
        not response.get("failures") and len(response.get("images", [])) == 1,
        "holder_registry_one_returned_image",
    )
    value = response["images"][0]
    raw, media = value.get("imageManifest"), value.get("imageManifestMediaType")
    require(
        value.get("registryId") == target["account"]
        and value.get("repositoryName") == target["repository"]
        and value.get("imageId", {}).get("imageTag") == target["tag"]
        and isinstance(raw, str)
        and 0 < len(raw.encode()) <= 4 * 1024 * 1024
        and media in MEDIA,
        "holder_registry_image_scope",
    )
    digest = "sha256:" + hashlib.sha256(raw.encode()).hexdigest()
    manifest = json.loads(raw)
    require(
        value["imageId"].get("imageDigest") == digest
        and manifest.get("schemaVersion") == 2
        and manifest.get("mediaType") == media
        and manifest.get("config", {}).get("digest") == target["image_id"]
        and isinstance(manifest.get("layers"), list)
        and bool(manifest["layers"]),
        "holder_registry_manifest_matches_local_config",
    )
    return {"manifest_digest": digest, "image": target["repository_uri"] + "@" + digest}


class PublicationAttempt:
    """One invocation for each external write; failed or unknown writes are retained."""

    def __init__(self, target, save, guard, record=None):
        self.target, self.save, self.guard = deepcopy(target), save, guard
        self.scope = checksum(target)
        self.record = (
            deepcopy(record)
            if record is not None
            else {
                "schema": 1,
                "target": deepcopy(target),
                "target_sha256": self.scope,
                "steps": {},
            }
        )
        require(
            self.record.get("schema") == 1
            and self.record.get("target") == target
            and self.record.get("target_sha256") == self.scope,
            "holder_registry_original_attempt",
        )
        self.poisoned = False
        if record is None:
            self._save()

    def _current(self):
        require(not self.poisoned and checksum(self.target) == self.scope, "holder_registry_attempt_changed")
        self.guard(self.target["binding"])

    def _save(self):
        self._current()
        try:
            self.save(deepcopy(self.record))
        except BaseException:
            self.poisoned = True
            raise
        self._current()

    def dispatch(self, kind):
        self._current()
        steps = self.record["steps"]
        require(kind in {"repository", "push"} and kind not in steps, "holder_registry_no_resend")
        if kind == "push":
            require("acknowledged" in steps.get("repository", {}), "holder_registry_repository_required")
        steps[kind] = {"dispatched": True}
        self._save()

    def acknowledge(self, kind, value):
        self._current()
        step = self.record["steps"].get(kind)
        require(
            kind in {"repository", "push"} and step == {"dispatched": True},
            "holder_registry_original_dispatch_required",
        )
        pin = (
            repository_identity(self.target, value)
            if kind == "repository"
            else manifest_identity(self.target, value)
        )
        step["acknowledged"] = pin
        self._save()
        return deepcopy(pin)
