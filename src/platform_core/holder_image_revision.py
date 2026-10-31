"""Review an image-only change to the original, scheduled, never-started Pod.

This component renders a conditional request and checks independent observations.
It sends nothing, consumes no write slot and does not authorize Secret creation.
"""

import re
from copy import deepcopy

from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.holder_creation import HolderCreationJournal
from platform_core.writer_pod import RunnerHolderPod


def _version(pod):
    value = pod["metadata"]["resourceVersion"]
    require(
        isinstance(value, str) and 0 < len(value) <= 128 and not any(c.isspace() for c in value),
        "holder_revision_resource_version",
    )
    return value


class HolderImageRevision:
    """Preserve the original creation acknowledgement while reviewing a new image.

    Observations must come from trusted original-operator reads. Passing None for
    the Secret represents an observed absence, not permission to skip that read.
    Publication provenance and durable one-shot delivery are separate contracts.
    """

    def __init__(self, creation, image, namespace, service_account, pod, issuer, *, secret):
        require(isinstance(creation, HolderCreationJournal), "holder_revision_original_creation")
        self.creation = creation
        self.original = creation.plan
        self.original._current()
        require(self.original.selected is not None, "holder_revision_original_selection")
        self.binding = deepcopy(creation.binding)
        old_image = self.original.image
        repository = old_image.split("@", 1)[0]
        require(
            re.fullmatch(
                r"[0-9]{12}\.dkr\.ecr\.us-east-1\.amazonaws\.com/idp/holders/"
                + re.escape(self.binding["action_id"]),
                repository,
            )
            and isinstance(image, str)
            and re.fullmatch(re.escape(repository) + r"@sha256:[a-f0-9]{64}", image)
            and image != old_image,
            "holder_revision_same_action_repository",
        )
        self.image = image
        self.before = deepcopy(pod)
        self.namespace, self.service_account = deepcopy(namespace), deepcopy(service_account)
        self.issuer = issuer
        self._original_record = checksum(self._creation_record())
        selected = self._select(old_image, namespace, service_account, pod, issuer, secret)
        require(selected == self.original.selected, "holder_revision_original_observation")
        version = _version(pod)
        expected = deepcopy(pod)
        expected["spec"]["containers"][0]["image"] = image
        self.expected = object_pin(expected, "Pod", self.original.name, self.original.namespace)
        self._patch = [
            {"op": "test", "path": "/metadata/uid", "value": selected["pod"]["uid"]},
            {"op": "test", "path": "/metadata/resourceVersion", "value": version},
            {"op": "test", "path": "/spec/containers/0/image", "value": old_image},
            {"op": "replace", "path": "/spec/containers/0/image", "value": image},
        ]
        self.scope = checksum(self._scope())
        self._current()

    def __repr__(self):
        return "HolderImageRevision(in_memory_only=True, update_approved=False)"

    def _creation_record(self):
        record = self.creation._read()
        slot = record["slots"]["pod"]
        require(
            slot is not None
            and slot["acknowledged"] is not None
            and slot["acknowledged"]["uid"] == self.original.selected["pod"]["uid"]
            and record["slots"]["secret"] is None,
            "holder_revision_acknowledged_unstarted_creation",
        )
        return record

    def _scope(self):
        return {
            "binding": self.binding,
            "creation_scope": self.creation.scope,
            "creation_record": self._original_record,
            "before": self.before,
            "namespace": self.namespace,
            "service_account": self.service_account,
            "issuer": self.issuer,
            "image": self.image,
            "expected": self.expected,
            "patch": self._patch,
        }

    def _current(self):
        self.original._current()
        require(
            self.creation.plan is self.original
            and self.creation.binding == self.binding
            and checksum(self._creation_record()) == self._original_record
            and checksum(self._scope()) == self.scope,
            "holder_revision_review_changed",
        )

    def _select(self, image, namespace, service_account, pod, issuer, secret):
        require(secret is None, "holder_revision_secret_must_be_absent")
        plan = RunnerHolderPod(self.original.catalog, image)
        return plan.select(
            namespace,
            service_account,
            pod,
            issuer,
            reviewed_pod_pin=object_pin(pod, "Pod", plan.name, plan.namespace),
        )

    def request(self):
        """Return reviewable bytes; the caller still needs approval and a journal."""
        self._current()
        return {
            "method": "PATCH",
            "path": f"/api/v1/namespaces/{self.original.namespace}/pods/{self.original.name}",
            "content_type": "application/json-patch+json",
            "body": deepcopy(self._patch),
        }

    def check_before_send(self, namespace, service_account, pod, issuer, *, secret):
        """A fresh changed resourceVersion invalidates the proposal, even after drift back."""
        self._current()
        selected = self._select(self.original.image, namespace, service_account, pod, issuer, secret)
        require(
            selected == self.original.selected and _version(pod) == _version(self.before),
            "holder_revision_fresh_observation_changed",
        )
        self._current()

    def inspect_updated(self, namespace, service_account, pod, issuer, *, secret):
        """Validate a readback; this does not acknowledge dispatch or enable startup."""
        self._current()
        require(
            object_pin(pod, "Pod", self.original.name, self.original.namespace) == self.expected
            and _version(pod) != _version(self.before),
            "holder_revision_updated_definition",
        )
        selected = self._select(self.image, namespace, service_account, pod, issuer, secret)
        require(
            all(
                selected[k] == self.original.selected[k] for k in ("context", "namespace", "service_account")
            ),
            "holder_revision_identity_changed",
        )
        self._current()
        return {
            "selected": selected,
            "revision_scope_sha256": self.scope,
            "same_pod_uid": True,
            "scheduled_never_started": True,
            "secret_observed_absent": True,
            "update_delivery_verified": False,
            "startup_authorized": False,
        }
