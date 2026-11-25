"""Read-only custody of an acknowledged Pod with an unresolved Secret send.

This produces observations only. It neither restores a sender nor grants a
replacement/deletion capability.
"""

from copy import deepcopy

from platform_core.delete_guard import fresh
from platform_core.deletion_inventory import checksum, require
from platform_core.holder_creation import HolderCreationJournal
from platform_core.writer_kubernetes import OriginalKubernetesClient
from platform_core.writer_partial_successor_review import _hash


class UnstartedPodCustody:
    def __init__(self, creation, client, expected_record_hash):
        require(
            isinstance(creation, HolderCreationJournal)
            and isinstance(client, OriginalKubernetesClient)
            and _hash(expected_record_hash)
            and creation.fd is not None
            and client.creation is creation
            and client.catalog is creation.plan.catalog
            and client.startup is None
            and client.release is None,
            "unstarted_pod_original_reader",
        )
        self.creation, self.client = creation, client
        self.expected_record_hash = expected_record_hash
        self.selected = deepcopy(creation.active_plan().selected)
        self._original = creation, client
        self.scope = self._scope = checksum(self._selection())
        self.current()

    def _selection(self):
        return {
            "creation_scope": self.creation.scope,
            "record_sha256": self.expected_record_hash,
            "selected": self.selected,
        }

    def current(self):
        require(
            self.creation is self._original[0]
            and self.client is self._original[1]
            and self.client.creation is self.creation
            and self.client.catalog is self.creation.plan.catalog
            and self.client.startup is None
            and self.client.release is None
            and self.client.authenticated is True
            and not self.client.poisoned
            and not self.client.is_closed
            and self.scope == self._scope == checksum(self._selection()),
            "unstarted_pod_reader_changed",
        )
        record, active_plan = self.creation.read_selected_plan()
        require(
            self.creation.pinned.digest == self.expected_record_hash
            and active_plan.selected == self.selected
            and self.selected is not None,
            "unstarted_pod_record_changed",
        )
        pod, secret = record["slots"]["pod"], record["slots"]["secret"]
        require(
            pod is not None
            and pod["acknowledged"] is not None
            and pod["acknowledged"]["uid"] == self.selected["pod"]["uid"]
            and secret is not None
            and secret["dispatched"] is True
            and secret["send_claimed"] is True
            and secret["acknowledged"] is None,
            "unstarted_pod_reserved_send_required",
        )

    def observe(self):
        started = self.client.clock()
        self.current()
        self.client._pending_holder()
        self.client._absent_creation("secret")
        self.current()
        observed = self.client.clock()
        fresh(started.isoformat(), observed)
        return {
            "schema": 1,
            "scope_sha256": self.scope,
            "started_at": started.isoformat(),
            "observed_at": observed.isoformat(),
            "original_pod_never_started": True,
            "secret_absent": True,
            "new_pod_created": False,
            "sender_restored": False,
            "retry_authorized": False,
        }
