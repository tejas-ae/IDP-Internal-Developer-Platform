"""Let one removal run take over the Terraform lock that was held while the writers were blocked.

The writers are proven blocked first. The catalog then gives the held reservation to one
removal id, and from that point it accepts Terraform launches for this service only with
that id and only for the removal step that is due. The lock object is deleted right before
the service's own state is destroyed, because Terraform needs the same object for its own
lock. Native locking stays on, and nothing here forces a lock open.
"""

from datetime import UTC, datetime
from subprocess import TimeoutExpired

from psycopg.types.json import Jsonb

from platform_core.cloud_foundation import serialized
from platform_core.delete_guard import canonical_uuid
from platform_core.deletion_inventory import require
from platform_core.operator_admission import OperatorAdmission
from platform_core.operator_process import launch_lock, process_record
from platform_core.publication_fence import durable_save
from platform_core.runner_contract import Rejected
from platform_core.state_reservation import AwsStateReservationApi, _object, _window


def claim(pool, binding, backend, removal):
    """Give the held lock to one removal run.

    Save the id before the first call. After a lost reply, asking again with the same id
    returns the same claim. Any other id is refused from then on.
    """
    require(canonical_uuid(removal), "state_handoff_removal_id")
    with pool.connection() as c, c.transaction():
        row = c.execute(
            "SELECT catalog.claim_state_handoff(%s,%s,%s)", (Jsonb(binding), Jsonb(backend), removal)
        ).fetchone()[0]
    journal = row["journal"]
    require(
        journal["status"] == "claimed"
        and journal["removal_id"] == removal
        and journal["binding"] == binding
        and journal["selected"]["backend"] == backend,
        "state_handoff_reply_changed",
    )
    return journal


class AwsStateHandoffApi(AwsStateReservationApi):
    """The reservation reads plus one delete that names the exact lock contents."""

    def delete(self, etag):
        self._call(
            [
                "delete-object",
                "--bucket",
                self.backend["bucket"],
                "--key",
                self.backend["key"] + ".tflock",
                "--if-match",
                etag,
            ]
        )


def release_lock(api, journal, attempts=3):
    """Delete the reserved lock object, and no other, so that Terraform can lock for itself.

    The reserved contents hold a random id and never return once deleted, so sending the
    conditional delete again cannot remove somebody else's lock.
    """
    require(journal["status"] == "claimed", "state_handoff_claim_required")
    for _ in range(attempts):
        current = api.read()
        _window(current)
        if current["lock_before"] is None:
            return
        lock, receipt = _object(current["lock_before"])
        require(lock == journal["lock"] and receipt == journal["lock_receipt"], "state_handoff_lock_replaced")
        try:
            api.delete(receipt["etag"])
        except Rejected, TimeoutExpired:
            # The next read shows whether it arrived.
            continue
    current = api.read()
    _window(current)
    require(current["lock_before"] is None, "state_handoff_lock_still_present")


def close_interrupted(pool, backend, removal, folder):
    """Finish the records of a launch whose observer was interrupted.

    `backend` is the service's own state backend and `folder` maps a profile to its private
    directory. The caller plans again afterwards, from the state that Terraform left behind.
    Without a removal, the catalog accepts this only for a service that comes from a template.
    """
    launch = OperatorAdmission.reopen(pool, backend, removal)
    if launch is None:
        return None
    directory = folder(launch.journal["binding"]["profile"])
    # Refuses while Terraform or one of its providers is still running.
    with launch_lock(directory):
        record = process_record(directory)
        if record is None or record.get("attempt") != launch.journal["attempt"]:
            # The process record is saved before the program starts, so nothing ran.
            launch.abandon()
        elif record["status"] == "stopped":
            if launch.journal["status"] == "starting":
                launch.running(record["pid"])
            launch.finish(record["returncode"])
        else:
            durable_save(
                directory / "process.json",
                {**record, "status": "lost", "finished_at": datetime.now(UTC).isoformat()},
            )
            launch.abandon()
    return launch.journal["status"]


settle = serialized(close_interrupted)
