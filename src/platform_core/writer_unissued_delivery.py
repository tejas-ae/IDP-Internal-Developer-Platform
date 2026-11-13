"""A distinct delivery branch after a journal with no grant or remote sends.

The unused journal stays locked and byte-pinned. It is not a failed workflow
ancestor, and its nonce is never reused. This class is not execution approval.
"""

from platform_core.delete_guard import canonical_uuid
from platform_core.deletion_inventory import checksum, require
from platform_core.writer_delivery_recovery import RecoveredPublisherDelivery, _RetainedParent
from platform_core.writer_partial_successor_review import _hash


class UnissuedPublisherDelivery(RecoveredPublisherDelivery):
    def __init__(self, *args, unissued_sha256, **kwargs):
        require(_hash(unissued_sha256), "publisher_unissued_expected_hash")
        super().__init__(*args, **kwargs)
        root = self.selection.root / ".local/cloud"
        key = checksum(self.creation.binding)
        directory = (
            root / "writer-delivery-continuations" / key / self.recovery_chain[-1]
            if self.recovery_chain
            else root / "writer-delivery-recovery" / key
        )
        self.unissued = _RetainedParent(directory, unissued_sha256)
        self._original_unissued = self.unissued
        self._unissued_digest = unissued_sha256
        self.scope["unissued_parent_sha256"] = unissued_sha256
        self.scope_hash = checksum(self.scope)

    def _parent_guard(self):
        super()._parent_guard()
        require(
            self.unissued is self._original_unissued
            and self.unissued.pinned.digest == self._unissued_digest
            and self.scope.get("unissued_parent_sha256") == self._unissued_digest,
            "publisher_unissued_parent_changed",
        )
        self.unissued.guard(self.creation)
        row = self.unissued.record
        expected_scope = {
            "bucket",
            "owner",
            "source",
            "endpoint",
            "ca_pem",
            "recovery_parent_sha256",
        }
        if self.writer_preparation is not None:
            expected_scope.add("writer_preparation_scope")
        require(
            set(row) == {"schema", "binding", "scope", "nonce", "grant", "steps"}
            and type(row["schema"]) is int
            and row["schema"] == 1
            and row["binding"] == self.creation.binding
            and canonical_uuid(row["nonce"])
            and row["grant"] is None
            and row["steps"] == {}
            and set(row["scope"]) == expected_scope
            and row["scope"]["bucket"] == self.scope["bucket"]
            and row["scope"]["owner"] == self.scope["owner"]
            and row["scope"]["recovery_parent_sha256"] == self.scope["recovery_parent_sha256"]
            and (
                self.writer_preparation is None
                or row["scope"]["writer_preparation_scope"] == self.writer_preparation.scope
            ),
            "publisher_unissued_empty_attempt_required",
        )

    def _prepare_parents(self):
        self.unissued.open()
        super()._prepare_parents()

    def _directory_path(self, binding):
        self._parent_guard()
        require(binding == self.creation.binding, "publisher_unissued_original_binding")
        return (
            self.selection.root
            / ".local/cloud/writer-delivery-unissued-successors"
            / checksum(binding)
            / self._unissued_digest
        )

    def _read(self):
        row = super()._read()
        require(row["nonce"] != self.unissued.record["nonce"], "publisher_unissued_nonce_reused")
        return row

    def close(self):
        try:
            super().close()
        finally:
            self.unissued.close()
