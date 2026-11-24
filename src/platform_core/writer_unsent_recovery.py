"""Read-only custody and canonical planning after an unsent binding attempt.

No sender, nonce, approval or execution capability is reconstructed here.
"""

import fcntl
import hashlib
import json
import os
import re
import stat
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

from platform_core.deletion_inventory import checksum, require
from platform_core.writer_context import REPOSITORY, REPOSITORY_ID
from platform_core.writer_custody_walk import custody_check
from platform_core.writer_exchange import _canonical
from platform_core.writer_messages import _stamp
from platform_core.writer_operator import _private_json
from platform_core.writer_partial_successor_review import _hash
from platform_core.writer_profile_fetch import FetchGrant


class UnsentBindingRecoveryReview:
    """Hold retained files/empty directories; return observations and paths only."""

    def __init__(
        self, runtime, ledger, manifest_sha256, *, clock=lambda: datetime.now(UTC), preparation=None
    ):
        from platform_core.writer_binding_successor import BindingPreparationSuccessor

        require(_hash(manifest_sha256), "unsent_recovery_manifest_hash")
        if preparation is not None:
            require(type(preparation) is BindingPreparationSuccessor, "unsent_recovery_protocol_owner")
            preparation.current()
        self.runtime, self.ledger = Path(runtime), Path(ledger)
        self.digest, self.clock = manifest_sha256, clock
        self.preparation = preparation
        self._original = self.runtime, self.ledger, self.digest, clock, preparation
        self._fds, self._raw, self._pins, self._dirs = {}, {}, {}, {}
        self.used = self.closed = False

    def __repr__(self):
        return f"UnsentBindingRecoveryReview(open={self.used and not self.closed}, execution=False)"

    def _path(self, path):
        path = Path(path)
        require(
            path.is_absolute()
            and path.resolve() == path
            and any(path.is_relative_to(root) for root in (self.runtime, self.ledger)),
            "unsent_recovery_canonical_path",
        )
        return path

    @staticmethod
    def _file_identity(info):
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "unsent_recovery_regular_file")
        return {
            "device": info.st_dev,
            "inode": info.st_ino,
            "size": info.st_size,
            "mode": stat.S_IMODE(info.st_mode),
            "owner": info.st_uid,
        }

    @classmethod
    def _pin(cls, info, raw):
        return {**cls._file_identity(info), "sha256": hashlib.sha256(raw).hexdigest()}

    def _open(self, path, pin):
        path = self._path(path)
        require(
            type(pin) is dict
            and set(pin) == {"device", "inode", "size", "mode", "owner", "sha256"}
            and all(type(pin[k]) is int for k in pin if k != "sha256")
            and pin["owner"] == os.getuid()
            and pin["mode"] in {0o400, 0o600}
            and 0 <= pin["size"] <= 32 * 1024 * 1024
            and _hash(pin["sha256"]),
            "unsent_recovery_private_pin",
        )
        if path not in self._fds:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            self._fds[path] = fd
            # Existing protocol locks remain owned by the concrete preparation,
            # creation journals and delivery readers. Keep their inode pins;
            # opening a second exclusive description would deadlock the owner.
            if self.preparation is None or path.name not in {
                "operator.lock",
                "acquisitions.lock",
                "creation.lock",
                "delivery.lock",
            }:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(path not in self._pins or self._pins[path] == pin, "unsent_recovery_conflicting_pin")
        self._pins[path] = deepcopy(pin)
        self._read(path)

    def _read(self, path):
        fd = self._fds[path]
        before = os.fstat(fd)
        # These descriptors are regular files. Read at offset zero without
        # changing their position or allocating a second descriptor.
        pin = self._pins[path]
        identity = self._file_identity(before)
        require(before.st_size == pin["size"], "unsent_recovery_file_changed")
        raw = os.pread(fd, before.st_size + 1, 0)
        after = os.fstat(fd)
        named = path.lstat()
        require(not stat.S_ISLNK(named.st_mode), "unsent_recovery_canonical_path")
        require(
            {**identity, "sha256": hashlib.sha256(raw).hexdigest()} == pin
            and len(raw) == pin["size"]
            and all(
                self._file_identity(info) == identity
                and info.st_mtime_ns == before.st_mtime_ns
                and info.st_ctime_ns == before.st_ctime_ns
                for info in (after, named)
            ),
            "unsent_recovery_file_changed",
        )
        self._raw[path] = raw

    def _read_held_files(self):
        # All file names were canonical and inside a reviewed root at open.
        # Recheck each parent once per walk. The file lstat and descriptor pin
        # independently reject a replaced file, including a symlink.
        parents = {path.parent for path in self._fds}
        require(all(parent.resolve() == parent for parent in parents), "unsent_recovery_canonical_path")
        for path in self._fds:
            self._read(path)
        require(all(parent.resolve() == parent for parent in parents), "unsent_recovery_canonical_path")

    def _json(self, path):
        path = Path(path)
        require(path in self._raw, "unsent_recovery_unpinned_input")
        return json.loads(self._raw[path])

    def _directory(self, path, names):
        path = self._path(path)
        info = path.lstat()
        pin = info.st_dev, info.st_ino, stat.S_IMODE(info.st_mode), info.st_uid
        require(
            stat.S_ISDIR(info.st_mode) and pin[2:] == (0o700, os.getuid()),
            "unsent_recovery_private_directory",
        )
        if path not in self._dirs:
            fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
            self._dirs[path] = pin, fd, set(names)
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        original, fd, expected = self._dirs[path]
        opened = os.fstat(fd)
        require(
            pin == original == (opened.st_dev, opened.st_ino, stat.S_IMODE(opened.st_mode), opened.st_uid)
            and set(p.name for p in path.iterdir()) == expected == set(names),
            "unsent_recovery_directory_changed",
        )

    def __enter__(self):
        require(not self.used and not self.closed, "unsent_recovery_used")
        self.used = True
        try:
            manifest_path = self.ledger / "binding-helper-claimed-window-custody.json"
            manifest, digest = _private_json(manifest_path)
            require(digest == self.digest, "unsent_recovery_manifest_hash")
            self._open(manifest_path, self._pin(manifest_path.lstat(), manifest_path.read_bytes()))
            require(
                type(manifest["files"]) is dict and 1 <= len(manifest["files"]) <= 512,
                "unsent_recovery_manifest",
            )
            for name, pin in manifest["files"].items():
                self._open(name, pin)
            self.window = self.ledger / "writer-binding-helper-window"
            self.review = self._json(self.window / "window-review.json")
            self.scope = self.review["scope"]
            intake_path = self.ledger / "binding-recovery-intake/files.json"
            intake, digest = _private_json(intake_path)
            require(digest == self.scope["binding_candidate_sha256"], "unsent_recovery_intake_hash")
            self._open(intake_path, self._pin(intake_path.lstat(), intake_path.read_bytes()))
            require(
                type(intake["retained_files"]) is dict and intake["retained_files"], "unsent_recovery_intake"
            )
            for name, pin in intake["retained_files"].items():
                self._open(name, pin)
            self._pin_scope = checksum({str(p): v for p, v in self._pins.items()})
            self._manifest = manifest
            self._manifest_scope = checksum(manifest)
            self.current()
            return self
        except BaseException:
            self.close()
            raise

    def current(self):
        self._current()

    @custody_check
    def _current(self, owned_preparation=None):
        require(
            self.used
            and not self.closed
            and (self.runtime, self.ledger, self.digest, self.clock, self.preparation) == self._original
            and checksum({str(p): v for p, v in self._pins.items()}) == self._pin_scope,
            "unsent_recovery_components_changed",
        )
        self._read_held_files()
        require(checksum(self._manifest) == self._manifest_scope, "unsent_recovery_manifest_changed")
        review = self._json(self.window / "window-review.json")
        scope = review["scope"]
        require(review == self.review and scope == self.scope, "unsent_recovery_review_changed")
        binding = scope["binding"]
        if self.preparation is not None:
            self.preparation.current()
            require(
                self.preparation.selection.root == self.runtime
                and self.preparation.scope == scope["preparation_scope_sha256"]
                and self.preparation.binding == binding,
                "unsent_recovery_protocol_owner",
            )
        require(
            review["scope_sha256"] == checksum(scope) == self._manifest["scope_sha256"],
            "unsent_recovery_scope",
        )
        state = self._json(self.window / "window-execution.json")
        approval = self._json(self.window / "window-approval.json")
        require(
            approval["scope_sha256"] == review["scope_sha256"]
            and approval["controller_sha256"] == review["controller_sha256"]
            and approval["explicit_owner_approval"] is True,
            "unsent_recovery_historical_approval",
        )
        require(
            state["scope_sha256"] == review["scope_sha256"]
            and state["controller_sha256"] == review["controller_sha256"]
            and state["state"] == "stopped_requires_review"
            and state["stage"] == "verify_writers"
            and state["proofs_admitted"] == state["application_resource_deletions"] == 0
            and state["shared_teardown"] is False,
            "unsent_recovery_consumed_window",
        )
        cache = self._json(self.ledger / "writer-binding-helper-cache/execution.json")
        cache_review = self._json(self.ledger / "writer-binding-helper-cache/review.json")
        apply, restore = cache["stages"]["apply"], cache["stages"]["restore"]
        require(
            apply["result"] == restore["result"] == "verified"
            and type(apply["generation"]) is type(restore["generation"]) is int
            and restore["generation"] == apply["generation"] + 1,
            "unsent_recovery_cache_restoration",
        )
        require(
            cache["scope_sha256"] == cache_review["scope_sha256"] == checksum(cache_review["scope"])
            and json.loads(cache_review["scope"]["original_configuration"]) == {}
            and json.loads(cache_review["scope"]["restore"]["configurationValues"]) == {}
            and apply["generation"] == cache_review["scope"]["original_generation"] + 1,
            "unsent_recovery_default_cache",
        )
        creation_path = self._path(Path(scope["helper"]["creation_directory"]) / "creation.json")
        creation = self._json(creation_path)
        require(
            self._pins[creation_path]["sha256"] == scope["helper"]["creation_record_sha256"]
            and creation["binding"] == binding,
            "unsent_recovery_original_creation",
        )
        reservation_dir = self._path(scope["secret_reservation_directory"])
        reservation = self._json(reservation_dir / "reservation.json")
        selection, slot = reservation["selection"], reservation["slots"]["secret"]
        require(
            set(reservation)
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
            and set(selection)
            == {
                "binding",
                "parent_scope",
                "parent_record_sha256",
                "directory",
                "custody_scope",
                "body_sha256",
            }
            and set(reservation["slots"]) == {"secret"}
            and set(slot) == {"body_sha256", "dispatched", "send_claimed", "acknowledged"}
            and _hash(selection["body_sha256"])
            and reservation["schema"] == 1
            and type(reservation["schema"]) is int
            and reservation["purpose"] == "original-pod-secret-successor-reservation"
            and reservation["state"] == "reserved"
            and reservation["native_send_authorized"] is False
            and reservation["scope_sha256"] == checksum(selection)
            and selection["binding"] == binding
            and selection["parent_scope"] == creation["scope_sha256"]
            and selection["parent_record_sha256"] == scope["helper"]["creation_record_sha256"]
            and selection["directory"] == str(reservation_dir)
            and slot["body_sha256"]
            == selection["body_sha256"]
            == self._json(self.window / "startup-profile-review.json")["secret_body_sha256"]
            and slot["dispatched"] is slot["send_claimed"] is False
            and slot["acknowledged"] is None,
            "unsent_recovery_unsent_reservation",
        )
        pod_uid = scope["helper"]["original_selected"]["pod"]["uid"]
        require(
            reservation["original_pod_uid"] == creation["slots"]["pod"]["acknowledged"]["uid"] == pod_uid
            and creation["slots"]["secret"]["dispatched"] is True
            and creation["slots"]["secret"]["send_claimed"] is True
            and creation["slots"]["secret"]["acknowledged"] is None
            and selection["custody_scope"]
            == checksum(
                {
                    "creation_scope": creation["scope_sha256"],
                    "record_sha256": selection["parent_record_sha256"],
                    "selected": scope["helper"]["original_selected"],
                }
            ),
            "unsent_recovery_original_pod",
        )
        key = checksum(
            {
                "binding": binding,
                "parent_scope": creation["scope_sha256"],
                "parent_record_sha256": selection["parent_record_sha256"],
            }
        )
        require(
            reservation_dir == self.runtime / ".local/cloud/writer-unstarted-secret-reservations" / key,
            "unsent_recovery_reservation_path",
        )
        delivery_dir = self._path(scope["delivery_directory"])
        require(
            delivery_dir
            == self.runtime
            / ".local/cloud/writer-binding-deliveries"
            / checksum(binding)
            / scope["failed_branch_sha256"],
            "unsent_recovery_delivery_path",
        )
        delivery = self._json(delivery_dir / "delivery.json")
        require(
            delivery["scope"]["source"] == approval["published_scope_commit"], "unsent_recovery_failed_source"
        )
        self._failed_delivery(delivery, binding)
        audit = self._json(self.ledger / "binding-helper-claimed-window-readback/result.json")
        require(
            audit["scope_sha256"] == review["scope_sha256"]
            and audit["native_readback_succeeded"] is True
            and audit["helper_phase"] == "Pending"
            and audit["helper_process_started"] is False
            and audit["configuration_secret_absent"] is True
            and audit["cache_ready"] is True
            and audit["cache_generation"] == restore["generation"]
            and audit["application_health"] == "Healthy"
            and audit["application_sync"] == "Synced"
            and set(audit["service_only_deny_policies_present"])
            == {"publisher_identity", "repository", "runner"}
            and all(value is False for value in audit["service_only_deny_policies_present"].values())
            and audit["credential_samples"] == audit["service_policy_installs"] == 0,
            "unsent_recovery_historical_readback",
        )
        operator = self._path(scope["operator_child_directory"])
        intake = self._json(self.ledger / "binding-recovery-intake/files.json")
        operator_key = checksum(
            {"binding": binding, "observed_claim_sha256": intake["observed_operator_claim_sha256"]}
        )
        require(
            operator == self.runtime / ".local/cloud/writer-binding-successors" / operator_key,
            "unsent_recovery_operator_path",
        )
        original_dir = self._manifest["empty_operator_directory"]
        info = operator.lstat()
        require(
            {
                "path": str(operator),
                "device": info.st_dev,
                "inode": info.st_ino,
                "mode": stat.S_IMODE(info.st_mode),
                "owner": info.st_uid,
            }
            == original_dir
            and Path(scope["operator_claim_path"]) == operator.with_name(operator.name + ".claim.json"),
            "unsent_recovery_empty_operator_claim",
        )
        if owned_preparation is None:
            require(
                not Path(scope["operator_claim_path"]).exists()
                and not Path(scope["operator_claim_path"]).is_symlink(),
                "unsent_recovery_empty_operator_claim",
            )
            self._directory(operator, set())
        else:
            from platform_core.writer_completed_observed_review import FILES

            require(
                owned_preparation is self.preparation
                and owned_preparation.create is True
                and owned_preparation._claim is not None
                and owned_preparation.directory == operator
                and owned_preparation.claim_path == Path(scope["operator_claim_path"]),
                "unsent_recovery_owned_initialization",
            )
            owned_preparation.current()
            # The original protocol validates each new journal and its claim.
            # Retain the old empty-directory identity, without relabeling the
            # historical review as an execution capability.
            original, fd, names = self._dirs[operator]
            opened = os.fstat(fd)
            require(
                names == set()
                and original == (opened.st_dev, opened.st_ino, stat.S_IMODE(opened.st_mode), opened.st_uid)
                and set(p.name for p in operator.iterdir()) <= FILES,
                "unsent_recovery_owned_inventory",
            )
        self._directory(reservation_dir, {"reservation.json"})
        self._directory(delivery_dir, {"delivery.lock", "delivery.json"})

    def _failed_delivery(self, row, binding):
        require(
            set(row) == {"schema", "binding", "scope", "nonce", "grant", "steps"}
            and type(row["schema"]) is int
            and row["schema"] == 1
            and set(row["scope"])
            == {
                "bucket",
                "owner",
                "source",
                "endpoint",
                "ca_pem",
                "recovery_parent_sha256",
                "writer_preparation_scope",
                "unissued_parent_sha256",
                "failed_unissued_branch_sha256",
            }
            and type(row["scope"]["source"]) is str
            and re.fullmatch("[a-f0-9]{40}", row["scope"]["source"])
            and row["binding"] == binding
            and set(row["steps"]) == {"secret", "dispatch"}
            and all(
                set(v) == {"state", "request_sha256", "response"}
                and v["state"] == "checked"
                and _hash(v["request_sha256"])
                for v in row["steps"].values()
            )
            and row["steps"]["secret"]["response"] == {"acknowledged": True}
            and row["scope"]["writer_preparation_scope"] == self.scope["preparation_scope_sha256"]
            and row["scope"]["unissued_parent_sha256"] == self.scope["unissued_delivery_record_sha256"]
            and row["scope"]["failed_unissued_branch_sha256"] == self.scope["failed_branch_sha256"],
            "unsent_recovery_failed_delivery",
        )
        grant = FetchGrant(_canonical(row["grant"]), clock=lambda: _stamp(row["grant"]["created_at"]))
        require(
            grant.expires < self.clock()
            and grant["binding_sha256"] == checksum(binding)
            and grant["nonce"] == row["nonce"]
            and grant["bucket"] == row["scope"]["bucket"]
            and grant["owner"] == row["scope"]["owner"],
            "unsent_recovery_expired_grant",
        )
        require(
            grant["certificate_sha256"] == row["scope"]["endpoint"]["certificate_sha256"]
            and grant["ca_sha256"] == hashlib.sha256(row["scope"]["ca_pem"].encode()).hexdigest(),
            "unsent_recovery_failed_tls",
        )
        run = self._json(self.ledger / "binding-helper-claimed-window-readback/current-holding-run.json")
        response = row["steps"]["dispatch"]["response"]
        run_id = response["workflow_run_id"]
        require(
            type(run_id) is int
            and run_id > 0
            and run["id"] == run_id
            and type(run["run_attempt"]) is int
            and run["run_attempt"] == 1
            and run["status"] == "completed"
            and run["conclusion"] == "failure"
            and run["head_sha"] == row["scope"]["source"]
            and run["workflow_id"] == self.scope["workflow_id"]
            and run["path"] == ".github/workflows/writer-probes.yml"
            and run["event"] == "workflow_dispatch"
            and run["head_branch"] == "main"
            and run["repository"]["id"] == REPOSITORY_ID
            and response["run_url"] == f"https://api.github.com/repos/{REPOSITORY}/actions/runs/{run_id}"
            and response["html_url"] == f"https://github.com/{REPOSITORY}/actions/runs/{run_id}",
            "unsent_recovery_historical_job",
        )
        current_path = Path(self.scope["delivery_directory"]) / "delivery.json"
        for path in self._raw:
            if path.name == "delivery.json" and path != current_path:
                ancestor = self._json(path)
                require(row["nonce"] != ancestor["nonce"], "unsent_recovery_reused_nonce")
                dispatched = ancestor.get("steps", {}).get("dispatch", {}).get("response", {})
                require(run_id != dispatched.get("workflow_run_id"), "unsent_recovery_reused_job")

    def plan(self):
        self.current()
        scope = self.scope
        reservation = self._pins[Path(scope["secret_reservation_directory"]) / "reservation.json"]["sha256"]
        delivery = self._pins[Path(scope["delivery_directory"]) / "delivery.json"]["sha256"]
        root = self.runtime / ".local/cloud"
        key = checksum(scope["binding"])
        paths = {
            "secret_successor_directory": root / "writer-unsent-secret-successors" / key / reservation,
            "delivery_successor_directory": root / "writer-binding-delivery-successors" / key / delivery,
            "window_directory": self.ledger
            / "writer-unsent-binding-windows"
            / checksum(
                {"scope": self.review["scope_sha256"], "reservation": reservation, "delivery": delivery}
            ),
        }
        for path in paths.values():
            self._path(path)
            require(not path.exists() and not path.is_symlink(), "unsent_recovery_successor_exists")
        return {
            "schema": 1,
            "consumed_scope_sha256": self.review["scope_sha256"],
            "reservation_sha256": reservation,
            "failed_delivery_sha256": delivery,
            "held_file_count": len(self._fds),
            "held_directory_count": len(self._dirs),
            "paths": {k: str(v) for k, v in paths.items()},
            "existing_empty_operator_directory": scope["operator_child_directory"],
            "historical_readback_only": True,
            "fresh_native_observation": False,
            "execution_ready": False,
            "approval_created": False,
            "native_writes": 0,
            "retry_authorized": False,
            "teardown_authorized": False,
        }

    def close(self):
        for _, fd, _ in self._dirs.values():
            os.close(fd)
        for fd in self._fds.values():
            os.close(fd)
        self._dirs.clear()
        self._fds.clear()
        self.closed = True

    def __exit__(self, *_):
        self.close()
