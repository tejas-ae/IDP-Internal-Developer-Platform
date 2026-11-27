"""Offline custody and a canonical plan after a claimed, unacknowledged send.

This opens existing files/locks only. It creates no directory, reservation,
approval, sender, client or execution lease. Historical absence is not current
native proof and can never authorize a resend of the original claim.
"""

import fcntl
import hashlib
import json
import os
import stat
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.writer_custody_walk import custody_read
from platform_core.writer_operator import _private_json
from platform_core.writer_partial_successor_review import _hash
from platform_core.writer_pod import validate_pending_holder

FILES = {
    "review",
    "approval",
    "entry",
    "launch",
    "execution",
    "assembled",
    "creation",
    "pod",
    "selection",
    "coordinator_claim",
    "coordinator_receipt",
    "coordinator_lock",
    "delivery",
    "delivery_lock",
    "cache_review",
    "cache_execution",
    "startup_profile",
    "diagnostics",
    "observed_outcome",
}
DIRECTORIES = {"creation", "coordinator", "delivery", "review", "execution"}


def file_pin(info, raw):
    return dict(
        device=info.st_dev,
        inode=info.st_ino,
        mode=stat.S_IMODE(info.st_mode),
        owner=info.st_uid,
        links=info.st_nlink,
        size=info.st_size,
        sha256=hashlib.sha256(raw).hexdigest(),
    )


class StoppedPreparationReview:
    def __init__(self, manifest_path, manifest_sha256):
        require(_hash(manifest_sha256), "stopped_preparation_manifest_hash")
        self.path, self.digest = Path(manifest_path), manifest_sha256
        self._original = self.path, self.digest
        self.used = self.closed = False
        self._fds, self._raw = {}, {}
        self._attempts = []
        self._wrappers = {}

    def __repr__(self):
        return "StoppedPreparationReview(execution=False, sender=False, retry=False)"

    def _path(self, value):
        path = Path(value)
        require(
            path.is_absolute()
            and path.resolve() == path
            and (path.is_relative_to(self.runtime / ".local/cloud") or path.is_relative_to(self.ledger)),
            "stopped_preparation_original_path",
        )
        return path

    def _read(self, name):
        expected = self.manifest["files"][name]
        self._read_file(name, self._path(expected["path"]), expected["pin"])

    def _read_file(self, name, path, expected):
        if name not in self._fds:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
            self._fds[name] = fd
            if path.name.endswith(".lock"):
                fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        fd = self._fds[name]
        before = os.fstat(fd)
        require(
            stat.S_ISREG(before.st_mode)
            and before.st_uid == os.getuid()
            and before.st_nlink == 1
            and stat.S_IMODE(before.st_mode) in {0o400, 0o600}
            and 0 <= before.st_size <= 2 * 1024 * 1024,
            "stopped_preparation_private_file",
        )
        os.lseek(fd, 0, os.SEEK_SET)
        with os.fdopen(os.dup(fd), "rb") as source:
            raw = source.read(2 * 1024 * 1024 + 1)
        require(
            len(raw) == before.st_size
            and file_pin(before, raw)
            == file_pin(os.fstat(fd), raw)
            == file_pin(path.lstat(), raw)
            == expected,
            "stopped_preparation_file_changed",
        )
        self._raw[name] = raw
        return raw

    def _json(self, name):
        # The descriptor read verifies identity/bytes; this reader rejects duplicate JSON keys too.
        value, digest = _private_json(self._path(self.manifest["files"][name]["path"]))
        require(digest == hashlib.sha256(self._raw[name]).hexdigest(), "stopped_preparation_json_changed")
        return value

    def __enter__(self):
        require(not self.used and not self.closed, "stopped_preparation_already_used")
        self.used = True
        try:
            value, digest = _private_json(self.path)
            require(type(value) is dict and digest == self.digest, "stopped_preparation_manifest_hash")
            self._manifest_path, self._manifest_digest = self.path, self.digest
            attempts = []
            while value.get("purpose") == "stopped-retained-attempt-custody":
                from platform_core.writer_retained_stop import original_manifest

                require(self._manifest_path not in self._wrappers, "stopped_preparation_manifest_cycle")
                self._wrappers[self._manifest_path] = self._manifest_digest
                self._manifest_path, self._manifest_digest = original_manifest(value)
                attempts.append((value["attempt"], self._manifest_digest))
                value, digest = _private_json(self._manifest_path)
                require(digest == self._manifest_digest, "stopped_preparation_manifest_hash")
            require(
                value["schema"] == 1
                and type(value["schema"]) is int
                and value["purpose"] == "stopped-writer-preparation-custody"
                and set(value["files"]) == FILES
                and set(value["directories"]) == DIRECTORIES,
                "stopped_preparation_manifest_shape",
            )
            self.manifest = deepcopy(value)
            self.runtime, self.ledger = Path(value["runtime"]), Path(value["ledger"])
            require(
                all(p.is_absolute() and p.resolve() == p for p in (self.runtime, self.ledger))
                and self._manifest_path.is_relative_to(self.ledger),
                "stopped_preparation_roots",
            )
            self._manifest_scope = checksum(value)
            self.current()
            for stopped_attempt, parent_digest in reversed(attempts):
                from platform_core.writer_retained_stop import StoppedRetainedAttempt

                self._attempts.append(StoppedRetainedAttempt(self, stopped_attempt, parent_digest))
            return self
        except BaseException:
            self.close()
            raise

    @custody_read
    def current(self):
        require(
            self.used
            and not self.closed
            and (self.path, self.digest) == self._original
            and checksum(self.manifest) == self._manifest_scope,
            "stopped_preparation_closed_or_changed",
        )
        current, digest = _private_json(self._manifest_path)
        require(
            current == self.manifest and digest == self._manifest_digest,
            "stopped_preparation_manifest_changed",
        )
        for wrapper, expected in self._wrappers.items():
            _, digest = _private_json(wrapper)
            require(digest == expected, "stopped_preparation_manifest_changed")
        for label, expected in self.manifest["directories"].items():
            path = self._path(expected["path"])
            info = path.lstat()
            require(
                stat.S_ISDIR(info.st_mode)
                and info.st_uid == os.getuid()
                and stat.S_IMODE(info.st_mode) == 0o700
                and [info.st_dev, info.st_ino] == expected["identity"]
                and sorted(p.name for p in path.iterdir()) == expected["names"],
                "stopped_preparation_directory_changed",
            )
        for name in FILES:
            self._read(name)
        self._validate()
        for attempt in self._attempts:
            attempt.check()

    def _validate(self):
        v = {name: self._json(name) for name in FILES if not name.endswith("lock")}
        review, execution = v["review"], v["execution"]
        scope, binding = review["scope"], review["scope"]["binding"]
        scope_hash = checksum(scope)
        require(
            review["scope_sha256"] == scope_hash == v["assembled"]["scope_sha256"]
            and v["assembled"]["scope"] == scope
            and review["controller_sha256"] == scope["controller_sha256"]
            and review["execution_authorized"] is False,
            "stopped_preparation_original_scope",
        )
        approval = v["approval"]
        require(
            set(approval)
            == {"scope_sha256", "controller_sha256", "published_scope_commit", "explicit_owner_approval"}
            and approval["scope_sha256"] == scope_hash
            and approval["controller_sha256"] == review["controller_sha256"]
            and approval["explicit_owner_approval"] is True
            and len(approval["published_scope_commit"]) == 40
            and all(c in "0123456789abcdef" for c in approval["published_scope_commit"]),
            "stopped_preparation_consumed_approval",
        )
        require(
            v["entry"]["state"] == execution["state"] == "stopped_requires_review"
            and v["entry"]["publication"] == approval["published_scope_commit"]
            and v["entry"]["automatic_retry"] is False
            and v["entry"]["scope_sha256"]
            == v["launch"]["scope_sha256"]
            == execution["scope_sha256"]
            == scope_hash
            and execution["controller_sha256"] == review["controller_sha256"]
            and execution["stage"] == "verify_writers"
            and execution["stages"]
            == dict(
                replace_helper="returned",
                prepare_delivery="returned",
                apply_cache="returned",
                verify_writers="entered",
            )
            and execution["cache_restoration"] == "owned_hook_returned"
            and execution["proofs_admitted"] == execution["application_resource_deletions"] == 0
            and execution["shared_teardown"] is False,
            "stopped_preparation_consumed_window",
        )
        plan = v["assembled"]["recovery_plan"]
        require(checksum(plan) == scope["recovery_plan_sha256"], "stopped_preparation_original_plan")
        paths = self.manifest["directories"]
        expected_files = {
            "review": Path(paths["review"]["path"]) / "window-review.json",
            "approval": Path(paths["review"]["path"]) / "window-approval.json",
            "entry": Path(paths["review"]["path"]) / "bounded-entry.json",
            "launch": Path(paths["review"]["path"]) / "launch-entry.json",
            "execution": Path(paths["execution"]["path"]) / "window-execution.json",
            "creation": Path(paths["creation"]["path"]) / "creation.json",
            "pod": Path(paths["execution"]["path"]) / "helper/successor-pod.json",
            "selection": Path(paths["execution"]["path"]) / "helper/successor-selection.json",
            "coordinator_receipt": Path(paths["coordinator"]["path"]) / "preparation.json",
            "coordinator_lock": Path(paths["coordinator"]["path"]) / "operator.lock",
            "delivery": Path(paths["delivery"]["path"]) / "delivery.json",
            "delivery_lock": Path(paths["delivery"]["path"]) / "delivery.lock",
            "startup_profile": Path(paths["execution"]["path"]) / "startup-profile-review.json",
            "diagnostics": Path(paths["execution"]["path"]) / "startup-diagnostics.json",
        }
        require(
            paths["creation"]["path"] == scope["native"]["helper"]["canonical_child_directory"]
            and paths["coordinator"]["path"] == plan["paths"]["coordinator_review"]
            and paths["delivery"]["path"] == plan["paths"]["delivery_review"]
            and paths["execution"]["path"] == plan["paths"]["window_review"]
            and self.manifest["files"]["review"]["path"]
            == str(Path(paths["review"]["path"]) / "window-review.json"),
            "stopped_preparation_original_locations",
        )
        require(
            all(self.manifest["files"][name]["path"] == str(path) for name, path in expected_files.items()),
            "stopped_preparation_file_locations",
        )
        creation, pod, selected = v["creation"], v["pod"], v["selection"]["selected"]
        validate_pending_holder(pod)
        slots = creation["slots"]
        require(
            creation["binding"] == v["selection"]["binding"] == binding
            and set(slots) == {"pod", "secret"}
            and slots["pod"]["acknowledged"]["uid"] == pod["metadata"]["uid"] == selected["pod"]["uid"]
            and object_pin(pod, "Pod", pod["metadata"]["name"], pod["metadata"]["namespace"])
            == selected["pod"]
            and pod["metadata"]["name"] == scope["native"]["helper"]["new_pod_manifest"]["metadata"]["name"]
            and pod["metadata"]["namespace"]
            == scope["native"]["helper"]["new_pod_manifest"]["metadata"]["namespace"]
            and pod["spec"]["containers"][0]["image"]
            == v["selection"]["image"]
            == scope["native"]["helper"]["new_pod_manifest"]["spec"]["containers"][0]["image"]
            and slots["secret"]["dispatched"] is True
            and slots["secret"]["send_claimed"] is True
            and slots["secret"]["acknowledged"] is None
            and slots["secret"]["body_sha256"] == v["startup_profile"]["secret_body_sha256"],
            "stopped_preparation_original_configuration_claim",
        )
        root = Path(paths["coordinator"]["path"])
        claim, prepared = v["coordinator_claim"], v["coordinator_receipt"]
        require(
            paths["coordinator"]["names"] == ["operator.lock", "preparation.json"]
            and claim["directory_identity"] == paths["coordinator"]["identity"]
            and {k: val for k, val in claim["receipt"].items() if k != "created_at"}
            == {k: val for k, val in prepared.items() if k != "created_at"}
            and prepared["binding"] == binding
            and prepared["directory"] == str(root)
            and prepared["scope_sha256"] == scope["preparation_scope_sha256"]
            and self.manifest["files"]["coordinator_claim"]["path"]
            == str(root.with_name(root.name + ".claim.json"))
            and not self._raw["coordinator_lock"]
            and not self._raw["delivery_lock"],
            "stopped_preparation_partial_coordinator",
        )
        claimed_at = datetime.fromisoformat(claim["receipt"]["created_at"])
        prepared_at = datetime.fromisoformat(prepared["created_at"])
        require(
            claimed_at.tzinfo is not None and prepared_at.tzinfo is not None and claimed_at <= prepared_at,
            "stopped_preparation_receipt_times",
        )
        delivery, outcome = v["delivery"], v["observed_outcome"]
        require(
            delivery["binding"] == binding
            and set(delivery["steps"]) == {"secret", "dispatch"}
            and all(s["state"] == "checked" for s in delivery["steps"].values())
            and delivery["scope"]["source"] == scope["source_commit"]
            and outcome["approved_entry_publication"] == approval["published_scope_commit"]
            and outcome["scope_sha256"] == scope_hash
            and outcome["verification_complete"] is False
            and outcome["holding_job"]["conclusion"] == "failure"
            and outcome["holding_job"]["run_id"]
            == delivery["steps"]["dispatch"]["response"]["workflow_run_id"],
            "stopped_preparation_failed_delivery",
        )
        cache, cache_review = v["cache_execution"], v["cache_review"]
        apply, restore = cache["stages"]["apply"], cache["stages"]["restore"]
        require(
            cache["scope_sha256"]
            == cache_review["scope_sha256"]
            == checksum(cache_review["scope"])
            == scope["native"]["cache"]["scope_sha256"]
            and apply["result"] == restore["result"] == "verified"
            and type(apply["generation"]) is type(restore["generation"]) is int
            and restore["generation"] == apply["generation"] + 1
            and apply["generation"] == cache_review["scope"]["original_generation"] + 1
            and json.loads(cache_review["scope"]["restore"]["configurationValues"]) == {},
            "stopped_preparation_owned_cache_restoration",
        )
        self.binding = deepcopy(binding)

    @property
    def continues_stopped_attempt(self):
        return bool(self._attempts)

    @property
    def stopped_attempt_count(self):
        return len(self._attempts)

    def failed_job(self):
        for attempt in reversed(self._attempts):
            if attempt.job is not None:
                return deepcopy(attempt.job)
        return self._json("observed_outcome")["holding_job"]

    def default_cache_generation(self):
        if self._attempts:
            return self._attempts[-1].cache_generation
        return self._json("cache_execution")["stages"]["restore"]["generation"]

    def failed_deliveries(self):
        original = self._json("delivery")
        previous = ((original["steps"]["dispatch"]["response"]["workflow_run_id"], original["nonce"]),)
        return previous + tuple(item.delivery for item in self._attempts if item.delivery is not None)

    def consumed_body_hashes(self):
        original = self._json("creation")["slots"]["secret"]["body_sha256"]
        return (original,) + tuple(
            item.body_sha256 for item in self._attempts if item.body_sha256 is not None
        )

    def _plan(self, additional_parents=None):
        digests = {
            k: self.manifest["files"][k]["pin"]["sha256"]
            for k in ("entry", "creation", "coordinator_claim", "delivery")
        }
        if additional_parents is not None:
            digests.update(additional_parents)
        key = checksum({"binding": self.binding, "parents": digests})
        paths = {
            "coordinator": self.runtime / ".local/cloud/writer-stopped-preparation-recoveries" / key,
            "configuration": self.runtime / ".local/cloud/writer-stopped-secret-reservations" / key,
            "delivery": self.runtime / ".local/cloud/writer-stopped-delivery-recoveries" / key,
        }
        return dict(
            schema=1,
            binding=deepcopy(self.binding),
            retained_helper_pin=deepcopy(self._json("selection")["selected"]["pod"]),
            parent_digests=digests,
            paths={k: str(v) for k, v in paths.items()},
            reuse_retained_helper=True,
            original_configuration_claim_consumed=True,
            resend_authorized=False,
            native_observation_required=True,
            historical_absence_is_current_proof=False,
            sender_restored=False,
            execution_ready=False,
            live_retry_authorized=False,
            helper_replacement_authorized=False,
            proof_admission_authorized=False,
            teardown=False,
        )

    def retained_plan(self):
        return self._plan(self._attempts[-1].parents if self._attempts else None)

    def plan(self):
        self.current()
        plan = self.retained_plan()
        paths = {key: Path(value) for key, value in plan["paths"].items()}
        key = paths["coordinator"].name
        require(
            all(
                not p.exists() and not p.is_symlink()
                for p in (*paths.values(), paths["coordinator"].with_name(key + ".claim.json"))
            ),
            "stopped_preparation_recovery_already_started",
        )
        return plan

    def close(self):
        self.closed = True
        for fd in self._fds.values():
            os.close(fd)
        self._fds.clear()

    def __exit__(self, *_):
        try:
            self.current()
        finally:
            self.close()
