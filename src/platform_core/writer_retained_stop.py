"""Read-only custody for a retained attempt that stopped before sending its Secret."""

import json
import os
from copy import deepcopy
from pathlib import Path

from platform_core.deletion_inventory import checksum, require
from platform_core.writer_acknowledged_window import _private_directory
from platform_core.writer_operator import _unique
from platform_core.writer_partial_successor_review import _hash
from platform_core.writer_stopped_preparation import StoppedPreparationReview, file_pin

PURPOSE = "stopped-retained-attempt-custody"
EVIDENCE = {
    "scope": "approved-scope.json",
    "approval": "owner-approval.json",
    "outcome": "verified-outcome.json",
    "readback": "live-readback.json",
    "holding_run": "holding-run.json",
    "job_diagnostic": "holding-job-diagnostic.json",
    "attempt": "attempt-result.json",
}


def original_manifest(value):
    original = value.get("original_manifest")
    require(
        set(value) == {"schema", "purpose", "original_manifest", "attempt"}
        and type(value["schema"]) is int
        and value["schema"] == 1
        and type(original) is dict
        and set(original) == {"path", "sha256"}
        and type(original["path"]) is str
        and _hash(original["sha256"])
        and type(value["attempt"]) is dict,
        "stopped_retained_manifest_shape",
    )
    return Path(original["path"]), original["sha256"]


def _layout(
    plan, evidence, *, acquisition_lock, empty_journals=False, before_delivery=False, pending_job=False
):
    coordinator, configuration, delivery = (
        Path(plan["paths"][name]) for name in ("coordinator", "configuration", "delivery")
    )
    operator = coordinator / "operator"
    prefix = coordinator.parents[1] / f"writer-retained-recovery-{coordinator.name}"
    evidence_keys = (
        ("scope", "approval", "readback", "attempt") if before_delivery or pending_job else EVIDENCE
    )
    files = {key: evidence / EVIDENCE[key] for key in evidence_keys}
    files.update(
        entry=prefix.with_suffix(".entry.json"),
        progress=prefix.with_suffix(".progress.json"),
        coordinator=coordinator / "preparation.json",
    )
    for action in ("apply", "restore"):
        files[f"cache_{action}"] = coordinator / f"cache-{action}.json"
        files[f"cache_{action}_request"] = coordinator / f"cache-{action}-request.json"
    directories = {"coordinator": coordinator, "operator": operator}
    if before_delivery:
        return files, directories

    files.update(
        operator_claim=coordinator / "operator.claim.json",
        operator_lock=operator / "operator.lock",
        operator=operator / "preparation.json",
        publisher_fence=operator / "publisher-fence.json",
        runner_fence=operator / "runner-fence.json",
        reservation=configuration / "reservation.json",
        delivery=delivery / "delivery.json",
        delivery_lock=delivery / "delivery.lock",
    )
    if acquisition_lock:
        files["acquisitions_lock"] = operator / "acquisitions.lock"
    if empty_journals:
        files.update(
            acquisitions=operator / "acquisitions.json",
            remote=operator / "remote-acquisitions.json",
            observations=operator / "holder-observations.json",
            probes=operator / "publisher-probes.json",
        )
    directories.update(configuration=configuration, delivery=delivery)
    return files, directories


def _check_empty_journals(rows, binding, publisher, runner):
    target = rows["publisher_fence"]["component"]["target"]
    targets = checksum(
        {
            "publisher": target,
            "runner": rows["runner_fence"]["target"],
            "contexts": {"publisher": publisher["context"], "runner": runner["context"]},
        }
    )
    common = {"schema": 1, "binding": binding}
    acquisition = {**common, "targets_sha256": targets}
    holder = {
        **acquisition,
        "holder_selection_sha256": checksum(
            {
                "binding": binding,
                "publisher": publisher,
                "runner": runner,
            }
        ),
    }
    expected = {
        "acquisitions": {**acquisition, "slots": {}},
        "observations": {**holder, "observations": {}},
        "remote": {**holder, "requests": {}},
        "probes": {**common, "target_sha256": checksum(target), "requests": {}},
    }
    require(
        all(type(rows[k]["schema"]) is int and rows[k] == v for k, v in expected.items()),
        "stopped_retained_empty_journals_changed",
    )


def _directory_pin(path, files, directories):
    _private_directory(path)
    info = path.lstat()
    members = {p.name for p in (*files.values(), *directories.values()) if p.parent == path}
    require({p.name for p in path.iterdir()} == members, "stopped_retained_inventory_changed")
    return [info.st_dev, info.st_ino]


def _pin_attempt(review, evidence, *, before_delivery, send_started, pending_job=False):
    _private_directory(evidence)
    completed_deliveries = len(review.failed_deliveries()) - 1
    files, directories = _layout(
        review.retained_plan(),
        evidence,
        acquisition_lock=send_started or completed_deliveries > 0,
        empty_journals=send_started or completed_deliveries >= 2,
        before_delivery=before_delivery,
        pending_job=pending_job,
    )
    expected = {
        "directory": str(evidence),
        "files": {},
        "directories": {name: _directory_pin(path, files, directories) for name, path in directories.items()},
    }
    if before_delivery:
        expected["before_delivery"] = True
    if send_started:
        expected["send_started"] = True
    for name, path in files.items():
        require(path.resolve() == path, "stopped_retained_original_file_path")
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            info = os.fstat(fd)
            require(0 <= info.st_size <= 2 * 1024 * 1024, "stopped_retained_file_size")
            raw = os.pread(fd, info.st_size + 1, 0)
            expected["files"][name] = file_pin(info, raw)
        finally:
            os.close(fd)
    return StoppedRetainedAttempt(review, expected, review.digest, pending_job=pending_job)


def freeze_continuation(manifest, manifest_sha256, evidence, *, before_delivery=False, send_started=False):
    """Return an offline manifest value. The caller can save it in a fresh private path."""
    require(
        type(before_delivery) is type(send_started) is bool and not (before_delivery and send_started),
        "stopped_retained_attempt_shape",
    )
    with StoppedPreparationReview(manifest, manifest_sha256) as review:
        attempt = _pin_attempt(
            review, Path(evidence), before_delivery=before_delivery, send_started=send_started
        )
        return {
            "schema": 1,
            "purpose": PURPOSE,
            "original_manifest": {"path": str(review.path), "sha256": review.digest},
            "attempt": deepcopy(attempt.expected),
        }


def inspect_send_stop(manifest, manifest_sha256, evidence):
    """Derive offline candidate paths while terminal holding-job evidence is outstanding."""
    with StoppedPreparationReview(manifest, manifest_sha256) as review:
        attempt = _pin_attempt(
            review, Path(evidence), before_delivery=False, send_started=True, pending_job=True
        )
        plan = review._plan(attempt.parents)
        require(
            all(not os.path.lexists(path) for path in plan["paths"].values()),
            "stopped_retained_successor_paths_used",
        )
        return {
            "plan": plan,
            "holding_run_id": attempt.delivery[0],
            "default_cache_generation": attempt.cache_generation,
            "local_file_count": len(attempt.files),
            "terminal_job_verification_required": True,
        }


class StoppedRetainedAttempt:
    """Pin the newest consumed claim and its unchanged ancestors before deriving paths."""

    def __init__(self, review, expected, parent_digest, *, pending_job=False):
        keys = {"directory", "files", "directories"}
        require(
            set(expected) == keys
            or set(expected) == keys | {"before_delivery"}
            and expected["before_delivery"] is True
            or set(expected) == keys | {"send_started"}
            and expected["send_started"] is True,
            "stopped_retained_attempt_shape",
        )
        self.before_delivery = expected.get("before_delivery", False)
        self.send_started = expected.get("send_started", False)
        self.pending_job = pending_job
        require(not pending_job or self.send_started, "stopped_retained_attempt_shape")
        self.review = review
        self.expected = deepcopy(expected)
        self._pin = checksum(self.expected)
        self.evidence = Path(expected["directory"])
        self.parent_digest = parent_digest
        self.plan = review.retained_plan()
        completed_deliveries = len(review.failed_deliveries()) - 1
        self.acquisition_lock = self.send_started or completed_deliveries > 0
        self.empty_journals = self.send_started or completed_deliveries >= 2
        self.files, self.directories = _layout(
            self.plan,
            self.evidence,
            acquisition_lock=self.acquisition_lock,
            empty_journals=self.empty_journals,
            before_delivery=self.before_delivery,
            pending_job=self.pending_job,
        )
        require(
            set(expected["files"]) == self.files.keys()
            and set(expected["directories"]) == self.directories.keys(),
            "stopped_retained_attempt_inventory",
        )
        self.check()
        rows = {
            name: json.loads(review._raw[f"{self._pin}:{name}"], object_pairs_hook=_unique)
            for name in self.files
            if not name.endswith("_lock")
        }
        self._validate(rows)
        # A send-stage path is keyed by the original local entry and progress.
        # Adding terminal GitHub evidence binds the manifest without moving those paths.
        path_pin = self._pin
        if self.send_started:
            path_pin = checksum([parent_digest, expected["files"]["entry"], expected["files"]["progress"]])
        self.parents = {"stopped_retained_attempt_sha256": path_pin}
        if self.before_delivery:
            self.parents.update(
                stopped_retained_entry_sha256=expected["files"]["entry"]["sha256"],
                stopped_retained_cache_restore_sha256=expected["files"]["cache_restore"]["sha256"],
            )
        else:
            self.parents.update(
                consumed_configuration_sha256=expected["files"]["reservation"]["sha256"],
                partial_operator_claim_sha256=expected["files"]["operator_claim"]["sha256"],
            )
        self._selection = checksum(
            [
                self.parents,
                self.body_sha256,
                self.cache_generation,
                self.delivery,
                self.job,
                self.plan,
                self.parent_digest,
                self.acquisition_lock,
            ]
        )
        self.check()

    def check(self):
        require(
            checksum(self.expected) == self._pin
            and self.evidence == Path(self.expected["directory"])
            and self.before_delivery is self.expected.get("before_delivery", False)
            and self.send_started is self.expected.get("send_started", False)
            and (self.files, self.directories)
            == _layout(
                self.plan,
                self.evidence,
                acquisition_lock=self.acquisition_lock,
                empty_journals=self.empty_journals,
                before_delivery=self.before_delivery,
                pending_job=self.pending_job,
            ),
            "stopped_retained_attempt_changed",
        )
        if hasattr(self, "_selection"):
            require(
                checksum(
                    [
                        self.parents,
                        self.body_sha256,
                        self.cache_generation,
                        self.delivery,
                        self.job,
                        self.plan,
                        self.parent_digest,
                        self.acquisition_lock,
                    ]
                )
                == self._selection,
                "stopped_retained_selection_changed",
            )
        _private_directory(self.evidence)
        for key, path in self.directories.items():
            require(
                _directory_pin(path, self.files, self.directories) == self.expected["directories"][key],
                "stopped_retained_directory_changed",
            )
        if self.before_delivery:
            require(
                all(not os.path.lexists(self.plan["paths"][name]) for name in ("delivery", "configuration")),
                "stopped_retained_pre_delivery_paths_changed",
            )
        for key, path in self.files.items():
            require(path.resolve() == path, "stopped_retained_original_file_path")
            raw = self.review._read_file(f"{self._pin}:{key}", path, self.expected["files"][key])
            if key.endswith("_lock"):
                require(not raw, "stopped_retained_lock_changed")

    def _validate(self, rows):
        from platform_core.writer_recovery_driver import _expectations
        from platform_core.writer_retained_cache import cache_scope
        from platform_core.writer_retained_recovery_execution import _receipt

        plan, review = self.plan, self.review
        scope, approval, entry, progress = (rows[key] for key in ("scope", "approval", "entry", "progress"))
        expected = _expectations(review, plan)
        scope_sha = checksum(scope)
        failed_stage = (
            "send_configuration"
            if self.send_started
            else "prepare_delivery"
            if self.before_delivery
            else "reserve_configuration"
        )
        source = scope["source_commit"]
        fixture = review._json("review")["scope"]["native"]["fixture_manifest_digest"]
        require(
            isinstance(source, str)
            and len(source) == 40
            and all(c in "0123456789abcdef" for c in source)
            and _hash(scope["controller_sha256"])
            and scope["kind"] == "retained-helper-recovery-entry"
            and scope["manifest_sha256"] == self.parent_digest
            and scope["plan_sha256"] == checksum(plan)
            and scope["observations_sha256"] == checksum(expected)
            and all(
                scope[key] == plan[key]
                for key in ("binding", "paths", "parent_digests", "retained_helper_pin")
            )
            and scope["writer_verification"]["fixture_manifest_digest"] == fixture
            and scope["writer_verification"]["credential_cache_updates"] == 2
            and scope["configuration_sends"] == scope["holding_workflow_dispatches"] == 1
            and scope["helper_replacements"] == scope["proof_admissions"] == scope["resource_deletions"] == 0
            and scope["teardown"] is False
            and scope["credential_cache"]
            == cache_scope(
                {k: v for k, v in scope.items() if k != "credential_cache"},
                review._json("cache_review")["scope"],
                expected["cache_generation"],
            ),
            "stopped_retained_previous_scope",
        )
        require(
            approval
            == {
                "scope_sha256": scope_sha,
                "controller_sha256": scope["controller_sha256"],
                "published_scope_commit": source,
                "explicit_owner_approval": True,
            }
            and approval["explicit_owner_approval"] is True
            and entry
            == {
                "approval_sha256": self.expected["files"]["approval"]["sha256"],
                "configuration_send_entered": False,
                "receipts": {},
                "scope_sha256": scope_sha,
                "stage": "read_only_preflight",
                "state": "entered",
                "writer_verification_complete": False,
            }
            and progress["scope_sha256"] == entry["scope_sha256"]
            and progress["approval_sha256"] == entry["approval_sha256"]
            and progress["state"] == "stopped_requires_review"
            and progress["failed_stage"] == failed_stage
            and progress["stage"] == "restore_cache"
            and progress["cache_restoration"] == "verified"
            and progress["configuration_send_entered"] is self.send_started
            and progress["writer_verification_complete"] is False,
            "stopped_retained_pre_send_stop_required",
        )
        receipts = progress["receipts"]
        stages = {
            "prepare_coordinator": "coordinator",
            "apply_cache": "cache_apply",
            "restore_cache": "cache_restore",
        }
        if not self.before_delivery:
            stages["prepare_delivery"] = "delivery"
        if self.send_started:
            stages["reserve_configuration"] = "reservation"
        require(set(receipts) == stages.keys(), "stopped_retained_partial_receipts")
        for stage, name in stages.items():
            require(
                receipts[stage]["record_sha256"] == self.expected["files"][name]["sha256"],
                "stopped_retained_receipt_changed",
            )
            _receipt(stage, receipts[stage], scope, expected, receipts)
        self.cache_generation = receipts["restore_cache"]["generation"]
        if self.before_delivery:
            coordinator = rows["coordinator"]
            require(
                coordinator
                == {
                    "path": self.plan["paths"]["coordinator"],
                    "helper_uid": expected["pod"]["uid"],
                    "scope_sha256": scope_sha,
                    "operator_scope_sha256": coordinator.get("operator_scope_sha256"),
                }
                and _hash(coordinator["operator_scope_sha256"]),
                "stopped_retained_partial_coordinator",
            )
            self.body_sha256 = self.delivery = self.job = None
            self._validate_readback(rows, scope_sha, source)
            return
        self._validate_operator_and_reservation(rows, expected, scope_sha, receipts)
        self._validate_delivery(rows, expected, source, receipts)
        if self.pending_job:
            for name, key in (
                ("acquisitions", "slots"),
                ("observations", "observations"),
                ("remote", "requests"),
                ("probes", "requests"),
            ):
                require(rows[name][key] == {}, "stopped_retained_empty_journals_changed")
        elif self.empty_journals:
            selected = review._json("selection")["selected"]
            publisher = {
                "context": {"source": source, "run_id": str(self.job["run_id"]), "attempt": "1"},
                "workflow_id": expected["run"]["workflow_id"],
                "job_id": self.job["job_id"],
            }
            _check_empty_journals(rows, self.plan["binding"], publisher, selected)
        self._validate_readback(rows, scope_sha, source)

    def _validate_operator_and_reservation(self, rows, expected, scope_sha, receipts):
        coordinator, operator, claim = (rows[key] for key in ("coordinator", "operator", "operator_claim"))
        common = self.review._json("coordinator_receipt")
        require(
            coordinator
            == {
                "path": self.plan["paths"]["coordinator"],
                "helper_uid": expected["pod"]["uid"],
                "scope_sha256": scope_sha,
                "operator_scope_sha256": operator["scope_sha256"],
            }
            and _hash(operator["scope_sha256"])
            and claim["schema"] == 1
            and claim["directory_identity"] == self.expected["directories"]["operator"]
            and {k: v for k, v in claim["receipt"].items() if k != "created_at"}
            == {k: v for k, v in operator.items() if k != "created_at"}
            and operator["binding"] == self.plan["binding"]
            and operator["directory"] == str(self.directories["operator"])
            and all(operator[key] == common[key] for key in ("parent", "parent_hashes"))
            and rows["publisher_fence"]["binding"] == rows["runner_fence"]["binding"] == self.plan["binding"]
            and rows["publisher_fence"]["component"]["steps"] == {}
            and rows["runner_fence"]["state"] == "prepared",
            "stopped_retained_partial_operator",
        )
        reservation = rows["reservation"]
        selected, slot = reservation["selection"], reservation["slots"]["secret"]
        self.body_sha256 = slot["body_sha256"]
        creation = self.review._json("creation")
        creation_sha = self.plan["parent_digests"]["creation"]
        require(
            reservation["schema"] == 1
            and reservation["purpose"] == "original-pod-secret-successor-reservation"
            and reservation["state"] == "reserved"
            and reservation["native_send_authorized"] is False
            and reservation["original_pod_uid"] == expected["pod"]["uid"]
            and reservation["scope_sha256"] == checksum(selected)
            and set(reservation["slots"]) == {"secret"}
            and slot["dispatched"] is True
            and slot["send_claimed"] is True
            and slot["acknowledged"] is None
            and _hash(self.body_sha256)
            and self.body_sha256 not in self.review.consumed_body_hashes()
            and selected["body_sha256"] == self.body_sha256
            and selected["binding"] == self.plan["binding"]
            and selected["parent_scope"] == creation["scope_sha256"]
            and selected["parent_record_sha256"] == creation_sha
            and selected["retained_account_sha256"]
            == checksum([rows["scope"], expected, self.review._json("cache_review")["scope"]])
            and selected["custody_scope"]
            == checksum(
                {
                    "creation_scope": creation["scope_sha256"],
                    "record_sha256": creation_sha,
                    "selected": self.review._json("selection")["selected"],
                }
            )
            and selected["directory"] == self.plan["paths"]["configuration"]
            and selected["stopped_configuration"]
            == {
                "path": selected["directory"],
                "helper_uid": expected["pod"]["uid"],
                "configuration_name": expected["secret_name"],
                "creation_sha256": creation_sha,
                "coordinator_sha256": receipts["prepare_coordinator"]["record_sha256"],
                "delivery_sha256": receipts["prepare_delivery"]["record_sha256"],
            },
            "stopped_retained_consumed_configuration",
        )

    def _validate_delivery(self, rows, expected, source, receipts):
        delivery = rows["delivery"]
        from platform_core.writer_delivery import matches_retained_delivery_tls

        previous = self.review._json("delivery")
        run = receipts["prepare_delivery"]["run_id"]
        require(
            delivery["binding"] == self.plan["binding"]
            and all(
                delivery["nonce"] != nonce and run != old_run
                for old_run, nonce in self.review.failed_deliveries()
            )
            and delivery["scope"]["source"] == source
            and all(delivery["scope"].get(key) == previous["scope"].get(key) for key in ("owner", "bucket"))
            and matches_retained_delivery_tls(
                previous["scope"],
                delivery["scope"].get("endpoint"),
                delivery["scope"].get("ca_pem"),
                rows["scope"].get("delivery_tls"),
            )
            and set(delivery["steps"]) == {"secret", "dispatch"}
            and all(step["state"] == "checked" for step in delivery["steps"].values())
            and delivery["steps"]["dispatch"]["response"]["workflow_run_id"] == run
            and run != expected["run"]["id"],
            "stopped_retained_failed_delivery",
        )
        self.delivery = run, delivery["nonce"]
        self.job = None
        if self.pending_job:
            return
        holding, diagnostic = rows["holding_run"], rows["job_diagnostic"]
        require(
            holding["databaseId"] == run
            and holding["headSha"] == source
            and holding["headBranch"] == "main"
            and holding["event"] == "workflow_dispatch"
            and holding["status"] == "completed"
            and holding["conclusion"] == "failure"
            and type(holding["attempt"]) is int
            and holding["attempt"] == 1
            and len(holding["jobs"]) == 1,
            "stopped_retained_failed_delivery",
        )
        job = holding["jobs"][0]
        require(
            job["name"] == "Hold writer credentials"
            and job["status"] == "completed"
            and job["conclusion"] == "failure"
            and type(job["databaseId"]) is int
            and job["databaseId"] > 0
            and diagnostic["run_id"] == run
            and diagnostic["job_id"] == job["databaseId"]
            and diagnostic["allowlisted_codes"] == ["profile_fetch_deadline"]
            and _hash(diagnostic["raw_log_sha256"]),
            "stopped_retained_failed_job",
        )
        self.job = dict(run_id=run, source=source, attempt=1, job_id=job["databaseId"], conclusion="failure")

    def _validate_readback(self, rows, scope_sha, source):
        readback, attempt = (rows[key] for key in ("readback", "attempt"))
        failed_stage = (
            "send_configuration"
            if self.send_started
            else "prepare_delivery"
            if self.before_delivery
            else "reserve_configuration"
        )
        reason = (
            "retained_native_delivery_connection_changed"
            if self.before_delivery
            else "publisher_bootstrap_preparation_expired"
        )
        expected_cache = dict(mode="default", generation=self.cache_generation, ready=True)
        requests = {
            operation: {
                "state": "returned",
                "send_claimed": True,
                "update_id": rows[f"cache_{operation}"]["update_id"],
            }
            for operation in ("apply", "restore")
        }
        require(
            readback["scope_sha256"] == scope_sha
            and readback["verified"] is True
            and readback["persistent_cloud_writes"] == 0
            and readback["entry_exists"] is True
            and readback["controller_state"] == "stopped_requires_review"
            and readback["failed_stage"] == failed_stage
            and readback["configuration_send_entered"] is self.send_started
            and readback["configuration_secret_present"] is False
            and readback["writer_verification_complete"] is False
            and readback["helper_same_uid"] is True
            and readback["helper_phase"] == "Pending"
            and readback["cache_restoration"] == "verified"
            and readback["cache_requests"] == requests
            and attempt["execution_requested"] is True
            and attempt["verified"] is False
            and attempt["failure"] == "retained_recovery_stopped_requires_review"
            and any(
                row.get("stage") == failed_stage and row.get("code") == reason
                for row in attempt["diagnostics"]
            )
            and readback["cache"] == {**expected_cache, "observed_generation": self.cache_generation}
            and all(
                readback[key] is False
                for key in (
                    "publisher_deny_present",
                    "runner_deny_present",
                    "service_repository_policy_present",
                )
            ),
            "stopped_retained_readback_mismatch",
        )
        if self.before_delivery or self.pending_job:
            return
        outcome = rows["outcome"]
        require(
            outcome["scope_sha256"] == scope_sha
            and outcome["controller_attempt_stopped_at"] == failed_stage
            and outcome["approved_source"] == source
            and outcome["approval_entry_consumed"] is True
            and outcome["local_secret_slot_send_claimed"] is True
            and outcome["local_secret_slot_acknowledged"] is False
            and outcome["kubernetes_configuration_send_stage_entered"] is self.send_started
            and outcome["credential_agent"] == readback["cache"]
            and outcome["publisher_failure_code"] == "profile_fetch_deadline"
            and outcome["holding_job_conclusion"] == "failure"
            and outcome["resource_deletions"] == 0
            and outcome["teardown"] is False
            and all(
                outcome["input_sha256"][EVIDENCE[key]] == self.expected["files"][key]["sha256"]
                for key in ("readback", "attempt", "job_diagnostic")
            ),
            "stopped_retained_readback_mismatch",
        )
