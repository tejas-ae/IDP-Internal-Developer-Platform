"""A distinct delivery while the consumed, acknowledged history stays locked.

The concrete recovery context owns the ancestor locks. Reacquiring them would
deadlock or obscure ownership. This class owns only its new delivery journal;
it neither retires a helper nor grants permission for a live attempt.
"""

import json
from pathlib import Path

from platform_core.deletion_inventory import checksum, require
from platform_core.holder_creation import HolderCreationJournal
from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor
from platform_core.writer_context import REPOSITORY, REPOSITORY_ID
from platform_core.writer_delivery import PublisherDelivery
from platform_core.writer_exchange import _canonical
from platform_core.writer_messages import _stamp
from platform_core.writer_profile_fetch import FetchGrant


class AcknowledgedPublisherDelivery(PublisherDelivery):
    def __init__(self, *args, preparation, creation, **kwargs):
        require(
            type(preparation) is AcknowledgedPreparationSuccessor and type(creation) is HolderCreationJournal,
            "publisher_acknowledged_original_components",
        )
        self.preparation = self._original_preparation = preparation
        self.creation = self._original_creation = creation
        preparation.match_creation(creation)
        context = preparation.context
        self.parent_path = Path(context.review.scope["delivery_directory"]) / "delivery.json"
        self.parent_digest = context.review._pins[self.parent_path]["sha256"]
        self._parent_identity = self.parent_path, self.parent_digest
        super().__init__(*args, **kwargs)
        preparation.match(self.selection, self.catalog, creation.binding)
        self.scope.update(
            acknowledged_parent_delivery_sha256=self.parent_digest,
            writer_preparation_scope=preparation.scope,
            helper_creation_scope=creation.scope,
        )
        self.scope_hash = checksum(self.scope)
        self._parent_guard()

    def _parent_guard(self):
        require(
            self.preparation is self._original_preparation
            and self.creation is self._original_creation
            and (self.parent_path, self.parent_digest) == self._parent_identity,
            "publisher_acknowledged_components_changed",
        )
        self.preparation.match_creation(self.creation)
        review = self.preparation.context.review
        require(
            review._pins[self.parent_path]["sha256"] == self.parent_digest
            and self.scope["acknowledged_parent_delivery_sha256"] == self.parent_digest
            and self.scope["writer_preparation_scope"] == self.preparation.scope
            and self.scope["helper_creation_scope"] == self.creation.scope,
            "publisher_acknowledged_original_scope",
        )
        row = review._json(self.parent_path)
        grant = FetchGrant(_canonical(row["grant"]), clock=lambda: _stamp(row["grant"]["created_at"]))
        require(
            grant.expires < self.catalog.clock()
            and row["scope"]["bucket"] == self.scope["bucket"]
            and row["scope"]["owner"] == self.scope["owner"],
            "publisher_acknowledged_expired_parent_required",
        )

    def _history(self):
        self._parent_guard()
        review = self.preparation.context.review
        nonces, runs = set(), {}
        for path in review._raw:
            if path.name != "delivery.json":
                continue
            row = review._json(path)
            require(row["nonce"] not in nonces, "publisher_acknowledged_duplicate_nonce")
            nonces.add(row["nonce"])
            step = row["steps"].get("dispatch")
            if step is not None:
                run = step["response"]["workflow_run_id"]
                require(run not in runs, "publisher_acknowledged_duplicate_run")
                runs[run] = row["scope"]["source"]
        require(bool(nonces) and bool(runs), "publisher_acknowledged_missing_history")
        return nonces, runs

    def _directory_path(self, binding):
        self._parent_guard()
        require(binding == self.creation.binding, "publisher_acknowledged_original_binding")
        return (
            self.selection.root
            / ".local/cloud/writer-acknowledged-delivery-successors"
            / checksum(binding)
            / self.parent_digest
        )

    def _current(self):
        self._parent_guard()
        super()._current()

    def _source(self):
        super()._source()
        _, runs = self._history()
        for run, source in sorted(runs.items()):
            observed = json.loads(
                self.github._run(
                    [
                        "api",
                        "--method",
                        "GET",
                        f"repos/{REPOSITORY}/actions/runs/{run}",
                        "--hostname",
                        "github.com",
                    ]
                )
            )
            require(
                observed.get("id") == run
                and type(observed.get("run_attempt")) is int
                and observed["run_attempt"] == 1
                and observed.get("status") == "completed"
                and observed.get("conclusion") == "failure"
                and observed.get("head_sha") == source
                and observed.get("head_branch") == "main"
                and observed.get("event") == "workflow_dispatch"
                and observed.get("path") == ".github/workflows/writer-probes.yml"
                and observed.get("workflow_id") == self.preparation.context.review.scope["workflow_id"]
                and observed.get("repository", {}).get("id") == REPOSITORY_ID,
                "publisher_acknowledged_run_not_failed",
            )
        self._parent_guard()

    def _read(self):
        row = super()._read()
        nonces, _ = self._history()
        require(row["nonce"] not in nonces, "publisher_acknowledged_nonce_reused")
        return row

    def _validate_run_id(self, run):
        super()._validate_run_id(run)
        _, runs = self._history()
        require(run not in runs, "publisher_acknowledged_run_reply_reused")

    def _creation_gate(self):
        self._parent_guard()
        self.preparation.unprogressed()

    def prepare_grant(self, **kwargs):
        self._creation_gate()
        return super().prepare_grant(**kwargs)

    def install_secret(self):
        self._creation_gate()
        return super().install_secret()

    def dispatch(self):
        self._creation_gate()
        return super().dispatch()

    def __enter__(self):
        try:
            super().__enter__()
            if self.create:
                self.preparation.bind_delivery(self)
            return self
        except BaseException:
            self.close()
            raise
