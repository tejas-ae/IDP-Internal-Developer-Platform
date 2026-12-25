"""Use append-only owner SQL journals for one reservation shared across hosts.

The operator launcher shares the catalog admission lock and durable journals.
state_handoff gives a held reservation to one removal run. Credential enforcement
and SQL fencing admission remain separate. All participating controllers must use
the same durable catalog.
"""

from copy import deepcopy

from psycopg.types.json import Jsonb

from platform_core.delete_guard import validate_binding
from platform_core.deletion_inventory import require
from platform_core.state_reservation import StateReservation, _scope


class SharedReservationJournal:
    """A committed revision is consumed once, even when its acknowledgement is lost.

    A database exception poisons this store. Reopen with a fresh store and load
    the committed record rather than retrying an uncertain compare-and-set.
    There is no expiry, deletion or takeover API. Database owners remain trusted.
    """

    def __init__(self, pool, binding, backend):
        validate_binding(binding)
        require(
            binding["evidence_mode"] == "aws" and binding["step"] == "writers_fenced",
            "shared_reservation_live_action_required",
        )
        _scope(backend, binding["service_id"])
        self.pool, self.binding, self.backend = pool, deepcopy(binding), deepcopy(backend)
        self.revision, self.loaded, self.poisoned = None, False, False

    def load(self):
        require(not self.poisoned, "shared_reservation_restart_required")
        require(not self.loaded, "shared_reservation_already_loaded")
        with self.pool.connection() as c, c.transaction():
            row = c.execute(
                "SELECT catalog.read_state_reservation(%s,%s)",
                (Jsonb(self.binding), Jsonb(self.backend)),
            ).fetchone()[0]
        self.revision, self.loaded = (row["revision"] if row else 0), True
        if row is not None:
            require(
                row["journal"]["binding"] == self.binding
                and row["journal"]["selected"]["backend"] == self.backend,
                "shared_reservation_foreign_record",
            )
        return deepcopy(row["journal"]) if row else None

    def save(self, journal):
        require(not self.poisoned, "shared_reservation_restart_required")
        require(self.loaded and type(self.revision) is int, "shared_reservation_load_required")
        require(
            isinstance(journal, dict)
            and journal.get("binding") == self.binding
            and journal.get("selected", {}).get("backend") == self.backend,
            "shared_reservation_foreign_record",
        )
        self.poisoned = True
        # Advance memory only after both transaction and connection contexts commit.
        with self.pool.connection() as c, c.transaction():
            row = c.execute(
                "SELECT catalog.save_state_reservation(%s,%s,%s,%s)",
                (Jsonb(self.binding), Jsonb(self.backend), self.revision, Jsonb(journal)),
            ).fetchone()[0]
        require(row["revision"] == self.revision + 1, "shared_reservation_revision_changed")
        self.revision, self.poisoned = row["revision"], False


def open_shared_reservation(pool, binding, backend, api, guard, *, selected=None):
    """Load the original selection/journal; fresh controllers cannot overwrite it.

    selected must come from the existing trusted current-state selector. It is
    required for an empty store and must match the original when supplied later.
    An old file journal cannot be imported or rewritten into this catalog.
    """
    store = SharedReservationJournal(pool, binding, backend)
    journal = store.load()
    if journal is not None:
        require(journal["status"] != "claimed", "shared_reservation_already_handed_over")
        require(selected is None or selected == journal["selected"], "shared_reservation_selection_changed")
        selected = journal["selected"]
    require(
        isinstance(selected, dict) and selected.get("backend") == backend,
        "shared_reservation_selection_required",
    )
    return StateReservation(binding, selected, api, guard, store.save, journal=journal)
