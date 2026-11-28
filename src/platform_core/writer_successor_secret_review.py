"""Read-only acknowledgment custody; never restore a configuration sender."""

import os
import stat
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.holder_creation import HolderCreationJournal
from platform_core.runner_contract import Rejected
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_custody_walk import custody_check
from platform_core.writer_operator import _private_json
from platform_core.writer_partial_successor_review import _hash


class SuccessorSecretAcknowledgment:
    def __init__(self, creation, *, parent_record_sha256, reservation_sha256, body_sha256):
        require(
            isinstance(creation, HolderCreationJournal)
            and creation.fd is not None
            and all(_hash(v) for v in (parent_record_sha256, reservation_sha256, body_sha256)),
            "successor_ack_original_inputs",
        )
        self.creation = self._creation = creation
        self.parent_record_sha256 = parent_record_sha256
        self.body_sha256 = body_sha256
        self.selected = deepcopy(creation.active_plan().selected)
        require(self.selected is not None, "successor_ack_selected_original_pod")
        binding = deepcopy(creation.binding)
        self.directory = self._reservation_directory(binding)
        self.selection = {
            "binding": binding,
            "parent_scope": creation.scope,
            "parent_record_sha256": parent_record_sha256,
            "directory": str(self.directory),
            "custody_scope": checksum(
                {
                    "creation_scope": creation.scope,
                    "record_sha256": parent_record_sha256,
                    "selected": self.selected,
                }
            ),
            "body_sha256": body_sha256,
            **self._selection_additions(),
        }
        self.scope = self._scope = checksum(self.selection)
        info = self.directory.lstat()
        self._directory_identity = info.st_dev, info.st_ino, info.st_mode, info.st_uid
        self.pinned = self._pinned = _PinnedFile(self.directory / "reservation.json", reservation_sha256)
        self._original = creation, parent_record_sha256, body_sha256, self.directory, reservation_sha256
        self.current()

    def _reservation_directory(self, binding):
        key = checksum(
            {
                "binding": binding,
                "parent_scope": self.creation.scope,
                "parent_record_sha256": self.parent_record_sha256,
            }
        )
        return self.creation.selection.root / ".local/cloud/writer-unstarted-secret-reservations" / key

    def _selection_additions(self):
        return {}

    def _extra_current(self):
        pass

    @custody_check
    def current(self):
        self._extra_current()
        require(
            self.creation is self._creation
            and self.pinned is self._pinned
            and self.scope == self._scope == checksum(self.selection)
            and (
                self.creation,
                self.parent_record_sha256,
                self.body_sha256,
                self.directory,
                self.pinned.digest,
            )
            == self._original,
            "successor_ack_components_changed",
        )
        parent, plan = self.creation.read_selected_plan()
        require(
            self.creation.pinned.digest == self.parent_record_sha256 and plan.selected == self.selected,
            "successor_ack_parent_changed",
        )
        old = parent["slots"]["secret"]
        require(
            old is not None
            and old["dispatched"] is True
            and old["send_claimed"] is True
            and old["acknowledged"] is None
            and parent["slots"]["pod"]["acknowledged"]["uid"] == self.selected["pod"]["uid"],
            "successor_ack_unresolved_original_required",
        )
        info = self.directory.lstat()
        require(
            self.directory.resolve() == self.directory
            and stat.S_ISDIR(info.st_mode)
            and stat.S_IMODE(info.st_mode) == 0o700
            and info.st_uid == os.getuid()
            and (info.st_dev, info.st_ino, info.st_mode, info.st_uid) == self._directory_identity
            and {p.name for p in self.directory.iterdir()} == {"reservation.json"},
            "successor_ack_directory_changed",
        )
        self.pinned.read()
        value, digest = _private_json(self.pinned.path)
        require(
            digest == self.pinned.digest
            and type(value) is dict
            and set(value)
            == {
                "schema",
                "purpose",
                "selection",
                "scope_sha256",
                "original_pod_uid",
                "observed_at",
                "state",
                "native_send_authorized",
                "slots",
            }
            and type(value["schema"]) is int
            and value["schema"] == 1
            and value["purpose"] == "original-pod-secret-successor-reservation"
            and value["selection"] == self.selection
            and value["scope_sha256"] == self.scope
            and value["original_pod_uid"] == self.selected["pod"]["uid"]
            and value["native_send_authorized"] is False
            and value["state"] == "reserved"
            and type(value["slots"]) is dict
            and set(value["slots"]) == {"secret"},
            "successor_ack_record_changed",
        )
        try:
            observed = datetime.fromisoformat(value["observed_at"])
            require(
                observed.tzinfo is not None and observed <= self.creation.plan.catalog.clock(),
                "successor_ack_observation_time",
            )
        except ValueError, TypeError:
            raise Rejected("successor_ack_observation_time") from None
        slot = value["slots"]["secret"]
        require(
            type(slot) is dict
            and set(slot) == {"body_sha256", "dispatched", "send_claimed", "acknowledged"}
            and slot["body_sha256"] == self.body_sha256
            and slot["dispatched"] is True
            and slot["send_claimed"] is True
            and type(slot["acknowledged"]) is dict,
            "successor_ack_original_response_required",
        )
        pin = self.creation._pin("secret", slot["acknowledged"])
        return deepcopy(pin)


class RetainedSecretAcknowledgment(SuccessorSecretAcknowledgment):
    """Reopen an acknowledged stopped-delivery reservation for offline review."""

    def __init__(self, creation, *, receipt, account_sha256, body_sha256):
        keys = {
            "path",
            "helper_uid",
            "configuration_name",
            "creation_sha256",
            "coordinator_sha256",
            "delivery_sha256",
            "record_sha256",
        }
        require(
            type(creation) is HolderCreationJournal
            and type(receipt) is dict
            and set(receipt) == keys
            and isinstance(receipt["path"], str)
            and all(_hash(receipt[key]) for key in ("coordinator_sha256", "delivery_sha256"))
            and _hash(account_sha256),
            "retained_ack_reviewed_receipt_required",
        )
        self._receipt = deepcopy(receipt)
        self._account_sha256 = account_sha256
        self._receipt_sha256 = checksum([receipt, account_sha256])
        super().__init__(
            creation,
            parent_record_sha256=receipt["creation_sha256"],
            reservation_sha256=receipt["record_sha256"],
            body_sha256=body_sha256,
        )

    def _reservation_directory(self, binding):
        path = Path(self._receipt["path"])
        require(
            path.parent == self.creation.selection.root / ".local/cloud/writer-stopped-secret-reservations"
            and _hash(path.name)
            and self._receipt["helper_uid"] == self.selected["pod"]["uid"]
            and self._receipt["configuration_name"] == self.creation.plan.secret_name,
            "retained_ack_original_reservation",
        )
        return path

    def _selection_additions(self):
        return {
            "stopped_configuration": {
                key: value for key, value in self._receipt.items() if key != "record_sha256"
            },
            "retained_account_sha256": self._account_sha256,
        }

    def _extra_current(self):
        require(
            checksum([self._receipt, self._account_sha256]) == self._receipt_sha256
            and self._reservation_directory(self.creation.binding) == self.directory
            and all(self.selection.get(key) == value for key, value in self._selection_additions().items()),
            "retained_ack_receipt_changed",
        )


def failed_holder_termination(pod, now):
    status = pod.get("status", {})
    containers = status.get("containerStatuses", [])
    require(
        status.get("phase") == "Failed"
        and len(containers) == 1
        and not status.get("initContainerStatuses")
        and not status.get("ephemeralContainerStatuses")
        and containers[0].get("name") == "holder"
        and type(containers[0].get("restartCount")) is int
        and containers[0]["restartCount"] == 0
        and not containers[0].get("lastState")
        and set(containers[0].get("state", {})) == {"terminated"},
        "successor_ack_failed_unrestarted_holder",
    )
    ended = containers[0]["state"]["terminated"]
    require(
        type(ended.get("exitCode")) is int
        and ended["exitCode"] != 0
        and isinstance(ended.get("startedAt"), str)
        and isinstance(ended.get("finishedAt"), str),
        "successor_ack_failed_process",
    )
    try:
        started = datetime.fromisoformat(ended["startedAt"].replace("Z", "+00:00"))
        finished = datetime.fromisoformat(ended["finishedAt"].replace("Z", "+00:00"))
        require(
            started.tzinfo is not None and finished.tzinfo is not None and started <= finished <= now,
            "successor_ack_terminal_times",
        )
    except ValueError, TypeError:
        raise Rejected("successor_ack_terminal_times") from None
    return {key: ended.get(key) for key in ("exitCode", "reason", "startedAt", "finishedAt")}


def review_failed_successor_holder(acknowledgment, pod, secret):
    """Compare supplied snapshots, without claiming authenticated native reads.

    A future live reviewer must independently supply fresh authenticated native
    observations. This report provides no sender, deletion or creation gate.
    """
    from platform_core.writer_binding_recovery import BindingSecretAcknowledgment

    require(
        type(acknowledgment)
        in {
            SuccessorSecretAcknowledgment,
            BindingSecretAcknowledgment,
            RetainedSecretAcknowledgment,
        },
        "successor_ack_concrete_review",
    )
    ack = acknowledgment.current()
    creation = acknowledgment.creation
    plan = creation.active_plan()
    require(
        object_pin(pod, "Pod", plan.name, plan.namespace) == acknowledgment.selected["pod"]
        and object_pin(secret, "Secret", plan.secret_name, plan.namespace) == ack
        and secret.get("immutable") is True,
        "successor_ack_native_incarnations",
    )
    body = {key: secret[key] for key in ("apiVersion", "kind", "type", "immutable", "data")}
    body["metadata"] = {
        k: secret["metadata"][k]
        for k in ("name", "namespace", "labels", "annotations", "ownerReferences", "finalizers")
        if k in secret["metadata"]
    }
    require(checksum(body) == acknowledgment.body_sha256, "successor_ack_configuration_changed")
    failed_holder_termination(pod, creation.plan.catalog.clock())
    acknowledgment.current()
    return {
        "schema": 1,
        "acknowledgment_scope_sha256": acknowledgment.scope,
        "provided_snapshots_match": True,
        "failed_unrestarted_process": True,
        "original_send_preserved": True,
        "sender_restored": False,
        "authenticated_native_read_performed": False,
        "remote_credentials_absent_proven": False,
        "retry_authorized": False,
        "creation_authorized": False,
        "deletion_authorized": False,
    }
