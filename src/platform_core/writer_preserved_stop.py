"""Read-only intake for the stopped distinct successor and its consumed send."""

import fcntl
import hashlib
import os
from datetime import datetime
from pathlib import Path

from platform_core.deletion_inventory import checksum, require
from platform_core.holder_creation import HolderCreationJournal
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_custody_walk import custody_read
from platform_core.writer_partial_successor_review import _hash
from platform_core.writer_preserved_launch import _absent, _read
from platform_core.writer_stopped_preparation import StoppedPreparationReview


def review_preserved_stop(review, scope, manifest_path, manifest_sha256):
    """Verify the retained late stop and derive separate prospective recovery locations."""
    require(type(review) is StoppedPreparationReview, "preserved_stop_original_review")
    review.current()
    manifest = _PinnedFile(Path(manifest_path), manifest_sha256)
    record = _read(manifest)
    scope_hash = checksum(scope)
    cloud = review.runtime / ".local/cloud"
    require(_hash(scope["installation_receipt_sha256"]), "preserved_stop_installation_pin")
    key = "writer-preserved-window-" + scope["installation_receipt_sha256"]
    prefix = cloud / key
    installed = (
        cloud
        / "holder-creation-replacements"
        / checksum(review.binding)
        / review._json("creation")["scope_sha256"]
    )
    configuration = installed / "creation.json"
    installation = installed.with_name(installed.name + ".installation.json")
    evidence = manifest.path.parent
    restoration = evidence / ("restoration-only-" + scope_hash[:12])
    files = record["pinned_files"]

    def evidence_at(path):
        return _read(_PinnedFile(path, files[str(path)]))

    require(
        record["scope_sha256"] == scope_hash
        and record["execution_ready"]
        is record["automatic_retry"]
        is record["resource_removal"]
        is record["shared_teardown"]
        is False
        and record["original_configuration_claim_consumed"] is record["successor_remains_unstarted"] is True,
        "preserved_stop_original_manifest",
    )
    operator_root = cloud / "writer-preserved-preparations"
    operators = {
        Path(p).parent
        for p in files
        if Path(p).name == "preparation.json" and Path(p).parent.parent == operator_root
    }
    require(len(operators) == 1, "preserved_stop_original_operator")
    operator = operators.pop()
    claim_path = operator.with_name(operator.name + ".claim.json")
    delivery = operator.with_name(operator.name + ".delivery") / "delivery.json"
    state = evidence_at(prefix.with_suffix(".progress.json"))
    entry = evidence_at(prefix.with_suffix(".entry.json"))
    pod_record = evidence_at(configuration)
    install = evidence_at(installation)
    preparation = evidence_at(operator / "preparation.json")
    claim = evidence_at(claim_path)
    delivered = evidence_at(delivery)
    restore = evidence_at(restoration / "result.json")
    observed = evidence_at(evidence / ("independent-post-restoration-readback-" + scope_hash[:12] + ".json"))
    slot = pod_record["slots"]["secret"]
    require(
        entry["scope_sha256"] == state["scope_sha256"] == scope_hash
        and state["state"] == "stopped_requires_review"
        and state["failed_stage"] == "verify_writers"
        and set(state["receipts"]) == {"apply_cache"}
        and _absent(Path(str(prefix) + ".cache") / "cache-restore-request.json")
        and slot["dispatched"] is slot["send_claimed"] is True
        and slot["acknowledged"] is None
        and files[str(installation)] == scope["installation_receipt_sha256"]
        and pod_record["slots"]["pod"]["acknowledged"]["uid"]
        == install["selected"]["pod"]["uid"]
        == scope["successor"]["uid"]
        and preparation["scope_sha256"] == scope["preparation_scope_sha256"]
        and preparation["binding"] == pod_record["binding"] == delivered["binding"] == review.binding
        and {k: v for k, v in claim["receipt"].items() if k != "created_at"}
        == {k: v for k, v in preparation.items() if k != "created_at"}
        and datetime.fromisoformat(claim["receipt"]["created_at"])
        <= datetime.fromisoformat(preparation["created_at"])
        and sorted(p.name for p in operator.iterdir())
        == ["operator.lock", "preparation.json", "publisher-fence.json", "runner-fence.json"]
        and set(delivered["steps"]) == {"secret", "dispatch"}
        and delivered["steps"]["dispatch"]["state"] == "checked"
        and delivered["steps"]["dispatch"]["response"]["workflow_run_id"] == record["failed_holding_run"]
        and record["holding_job_diagnostic"] == "profile_fetch_deadline"
        and observed["successor_identity_matches"] is observed["successor_never_started"] is True
        and observed["successor_configuration_present"] is observed["configuration_acknowledged"] is False
        and observed["configuration_slot_claimed"] is True
        and restore["verified"] is observed["cache_default_ready"] is True
        and observed["cache_generation"]
        == restore["generation"]
        == record["current_cache_generation"]
        == scope["cache"]["default_generation"] + 2,
        "preserved_stop_custody_changed",
    )
    for name, digest in files.items():
        path = Path(name)
        require(path.is_relative_to(cloud) or path.is_relative_to(evidence), "preserved_stop_foreign_file")
        if path == operator / "operator.lock":
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            try:
                fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                info = os.fstat(fd)
                HolderCreationJournal._file(info)
                require(
                    path.resolve() == path
                    and info == path.lstat()
                    and info.st_size == 0
                    and digest == hashlib.sha256(b"").hexdigest(),
                    "preserved_stop_operator_lock_changed",
                )
            finally:
                os.close(fd)
        else:
            _PinnedFile(path, digest)
    seed = checksum(
        {
            "binding": review.binding,
            "claim": files[str(claim_path)],
            "configuration": files[str(configuration)],
            "delivery": files[str(delivery)],
        }
    )
    paths = {
        kind: str(cloud / folder / seed)
        for kind, folder in (
            ("coordinator", "writer-preserved-successor-preparations"),
            ("configuration", "writer-preserved-successor-configurations"),
            ("delivery", "writer-preserved-successor-deliveries"),
        )
    }
    require(
        paths == record["candidate_paths"] and all(_absent(Path(p)) for p in paths.values()),
        "preserved_stop_recovery_paths_changed",
    )
    manifest.read()
    review.current()
    return {
        "paths": paths,
        "failed_run": record["failed_holding_run"],
        "execution_ready": False,
    }


class PreservedStopCustody:
    """Keep the consumed artifacts available to the separate recovery owners."""

    def __init__(self, review, scope, manifest_path, manifest_sha256):
        self._manifest = _PinnedFile(Path(manifest_path), manifest_sha256)
        plan = review_preserved_stop(review, scope, self._manifest.path, self._manifest.digest)
        record = _read(self._manifest)
        self._review = review
        self._paths = plan["paths"]
        self._paths_hash = checksum(self._paths)
        cloud = review.runtime / ".local/cloud"
        files = record["pinned_files"]
        key = "writer-preserved-window-" + scope["installation_receipt_sha256"]
        operator = next(
            Path(p).parent
            for p in files
            if Path(p).name == "preparation.json"
            and Path(p).parent.parent == cloud / "writer-preserved-preparations"
        )
        creation = (
            cloud
            / "holder-creation-replacements"
            / checksum(review.binding)
            / review._json("creation")["scope_sha256"]
            / "creation.json"
        )
        delivery = operator.with_name(operator.name + ".delivery") / "delivery.json"
        claim = operator.with_name(operator.name + ".claim.json")
        self.claim = _PinnedFile(claim, files[str(claim)])
        self.creation = _PinnedFile(creation, files[str(creation)])
        self.delivery = _PinnedFile(delivery, files[str(delivery)])
        self._progress = _PinnedFile(
            cloud / (key + ".progress.json"), files[str(cloud / (key + ".progress.json"))]
        )
        self._pins = self._manifest, self.claim, self.creation, self.delivery, self._progress

    @property
    def digest(self):
        return self._manifest.digest

    def path(self, kind):
        require(checksum(self._paths) == self._paths_hash, "preserved_stop_paths_changed")
        return Path(self._paths[kind])

    @custody_read
    def current(self):
        require(
            (self._manifest, self.claim, self.creation, self.delivery, self._progress) == self._pins,
            "preserved_stop_pins_changed",
        )
        for pin in self._pins:
            pin.read()
