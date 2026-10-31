"""Retain the verified image selection alongside the original Secret attempt.

The creation scope and Pod acknowledgement stay original. Restoring this
metadata restores history, not a fresh Pending observation or startup window.
"""

import os
import re
import stat
from copy import deepcopy

from platform_core.deletion_inventory import checksum, require
from platform_core.holder_creation import HolderCreationJournal
from platform_core.holder_image_revision import _version
from platform_core.holder_image_update import HolderImageUpdateJournal
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_operator import _private_json
from platform_core.writer_pod import RunnerHolderPod


class UpdatedHolderSelection:
    """Read-only evidence and a new plan; no Secret or startup permission."""

    @classmethod
    def from_update(cls, creation, update, **observations):
        require(
            isinstance(update, HolderImageUpdateJournal) and update.creation is creation,
            "holder_selection_original_update",
        )
        record = update._read()
        require(
            update._acknowledged(record["returned"])
            and record["observation"] is not None
            and record["observation"]["update_delivery_verified"] is True,
            "holder_selection_verified_delivery_required",
        )
        observed = update.revision.inspect_updated(**observations)
        require(
            observed["selected"] == record["observation"]["selected"], "holder_selection_fresh_read_changed"
        )
        selection = cls(
            creation,
            {
                "schema": 1,
                "review": deepcopy(update.revision._scope()),
                "update_sha256": update.pinned.digest,
                "selected": deepcopy(observed["selected"]),
            },
        )
        selection.current()
        return selection

    def __init__(self, creation, record):
        require(
            isinstance(creation, HolderCreationJournal) and creation.fd is not None,
            "holder_selection_original_creation",
        )
        self.creation = self._creation = creation
        self.record = deepcopy(record)
        require(
            isinstance(record, dict)
            and set(record) == {"schema", "review", "update_sha256", "selected"}
            and type(record["schema"]) is int
            and record["schema"] == 1
            and isinstance(record["review"], dict)
            and set(record["review"])
            == {
                "binding",
                "creation_scope",
                "creation_record",
                "before",
                "namespace",
                "service_account",
                "issuer",
                "image",
                "expected",
                "patch",
            }
            and isinstance(record["update_sha256"], str)
            and re.fullmatch(r"[a-f0-9]{64}", record["update_sha256"]),
            "holder_selection_retained_record",
        )
        self.scope = checksum(self.record)
        review = self.record["review"]
        original = creation.plan
        require(
            original.selected is not None
            and review["binding"] == creation.binding
            and review["creation_scope"] == creation.scope
            and checksum(self._original_record()) == review["creation_record"],
            "holder_selection_original_history",
        )
        repository = original.image.split("@", 1)[0]
        require(
            re.fullmatch(
                r"[0-9]{12}\.dkr\.ecr\.us-east-1\.amazonaws\.com/idp/holders/"
                + re.escape(creation.binding["action_id"]),
                repository,
            )
            and isinstance(review["image"], str)
            and re.fullmatch(re.escape(repository) + r"@sha256:[a-f0-9]{64}", review["image"])
            and review["image"] != original.image,
            "holder_selection_image_repository",
        )
        old = RunnerHolderPod(original.catalog, original.image)
        before = review["before"]
        selected = old.select(
            review["namespace"],
            review["service_account"],
            before,
            review["issuer"],
            reviewed_pod_pin=original.selected["pod"],
        )
        require(selected == original.selected, "holder_selection_original_identity")
        version = _version(before)
        patch = [
            {"op": "test", "path": "/metadata/uid", "value": selected["pod"]["uid"]},
            {"op": "test", "path": "/metadata/resourceVersion", "value": version},
            {"op": "test", "path": "/spec/containers/0/image", "value": original.image},
            {"op": "replace", "path": "/spec/containers/0/image", "value": review["image"]},
        ]
        require(review["patch"] == patch, "holder_selection_reviewed_patch")
        path = (
            creation.selection.root
            / ".local/cloud/holder-image-updates"
            / checksum(creation.binding)
            / "update.json"
        )
        self.update = _PinnedFile(path, self.record["update_sha256"])
        self.directory_identity = self._directory()
        update, digest = _private_json(path)
        require(
            digest == self.update.digest
            and isinstance(update, dict)
            and set(update)
            == {
                "schema",
                "binding",
                "revision_scope_sha256",
                "request",
                "dispatched",
                "send_claimed",
                "returned",
                "observation",
            }
            and type(update["schema"]) is int
            and update["schema"] == 1
            and update["binding"] == creation.binding
            and update["revision_scope_sha256"] == checksum(review)
            and update["request"]
            == {
                "method": "PATCH",
                "path": f"/api/v1/namespaces/{original.namespace}/pods/{original.name}",
                "content_type": "application/json-patch+json",
                "body": patch,
            }
            and update["dispatched"] is True
            and update["send_claimed"] is True,
            "holder_selection_original_delivery_record",
        )
        returned = update["returned"]
        require(
            isinstance(returned, dict)
            and set(returned)
            == {"status_code", "body_sha256", "body_complete", "pod", "resource_version", "never_started"}
            and type(returned["status_code"]) is int
            and returned["status_code"] == 200
            and returned["body_complete"] is True
            and returned["never_started"] is True
            and returned["pod"] == review["expected"]
            and isinstance(returned["body_sha256"], str)
            and re.fullmatch(r"[a-f0-9]{64}", returned["body_sha256"])
            and _version({"metadata": {"resourceVersion": returned["resource_version"]}}) != version,
            "holder_selection_acknowledged_delivery",
        )
        updated = deepcopy(before)
        updated["spec"]["containers"][0]["image"] = review["image"]
        updated["metadata"]["resourceVersion"] = returned["resource_version"]
        self.plan = self._plan = RunnerHolderPod(original.catalog, review["image"])
        new_selected = self.plan.select(
            review["namespace"],
            review["service_account"],
            updated,
            review["issuer"],
            reviewed_pod_pin=review["expected"],
        )
        require(
            new_selected == self.record["selected"]
            and update["observation"]
            == {
                "selected": new_selected,
                "revision_scope_sha256": checksum(review),
                "same_pod_uid": True,
                "scheduled_never_started": True,
                "secret_observed_absent": True,
                "update_delivery_verified": True,
                "startup_authorized": False,
            },
            "holder_selection_verified_observation",
        )
        self.current()

    def __repr__(self):
        return "UpdatedHolderSelection(retained_history=True, startup_authorized=False)"

    def _original_record(self):
        record = self.creation._read()
        pod = record["slots"]["pod"]
        require(
            pod is not None
            and pod["acknowledged"] is not None
            and self.creation.plan.selected is not None
            and pod["acknowledged"]["uid"] == self.creation.plan.selected["pod"]["uid"],
            "holder_selection_original_acknowledgement",
        )
        secret = record["slots"]["secret"]
        require(
            secret is None or secret.get("holder_update") == self.record,
            "holder_selection_configuration_binding",
        )
        original = deepcopy(record)
        original["slots"]["secret"] = None
        return original

    def _directory(self):
        path = self.update.path.parent
        require(path.resolve() == path, "holder_selection_original_update_directory")
        info = path.lstat()
        require(
            stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.getuid()
            and stat.S_IMODE(info.st_mode) == 0o700
            and {p.name for p in path.iterdir()} == {"update.json"},
            "holder_selection_private_update_directory",
        )
        return info.st_dev, info.st_ino

    def current(self):
        require(
            self.creation is self._creation
            and self.plan is self._plan
            and checksum(self.record) == self.scope
            and self.creation.binding == self.record["review"]["binding"]
            and self.creation.scope == self.record["review"]["creation_scope"]
            and checksum(self._original_record()) == self.record["review"]["creation_record"]
            and self.plan.catalog is self.creation.plan.catalog
            and self.plan.image == self.record["review"]["image"]
            and self.plan.selected == self.record["selected"]
            and self.update.digest == self.record["update_sha256"]
            and self._directory() == self.directory_identity,
            "holder_selection_original_scope",
        )
        self.update.read()
        self.plan._current()
        return self.plan
