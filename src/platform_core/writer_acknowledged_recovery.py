"""Locked planning for a completed coordinator and acknowledged helper send.

Historical local/native records never restore a sender, startup deadline,
session or permission to replace, resume or remove the retained helper.
"""

import hashlib
import math
import os
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

from platform_core.deletion_inventory import checksum, require
from platform_core.writer_completed_observed_review import FILES
from platform_core.writer_context import REPOSITORY, REPOSITORY_ID
from platform_core.writer_custody_walk import custody_check
from platform_core.writer_exchange import _canonical
from platform_core.writer_messages import _stamp
from platform_core.writer_operator import _private_json
from platform_core.writer_partial_successor_review import _hash, _journals
from platform_core.writer_profile_fetch import FetchGrant
from platform_core.writer_unsent_recovery import UnsentBindingRecoveryReview


class AcknowledgedBindingRecoveryReview(UnsentBindingRecoveryReview):
    """Reuse only the pin/lock utilities; no unsent execution adapter accepts this type."""

    def __init__(
        self,
        runtime,
        ledger,
        manifest_sha256,
        *,
        clock=lambda: datetime.now(UTC),
        preparation=None,
        creation=None,
    ):
        super().__init__(runtime, ledger, manifest_sha256, clock=clock)
        self._protocol = self._original_protocol = (preparation, creation)
        require((preparation is None) == (creation is None), "acknowledged_recovery_protocol_pair")
        if preparation is not None:
            self._protocol_current()

    def _protocol_current(self):
        from platform_core.holder_creation import HolderCreationJournal
        from platform_core.writer_binding_successor import BindingPreparationSuccessor

        require(self._protocol == self._original_protocol, "acknowledged_recovery_protocol_changed")
        preparation, creation = self._protocol
        require(
            type(preparation) is BindingPreparationSuccessor and isinstance(creation, HolderCreationJournal),
            "acknowledged_recovery_concrete_protocol",
        )
        preparation.current()
        preparation._complete_child()
        creation._read()
        require(
            preparation._claim is not None
            and creation.fd is not None
            and preparation.selection is creation.selection
            and preparation.catalog is creation.plan.catalog
            and preparation.binding == creation.binding
            and preparation.selection.root == self.runtime
            and creation.replacement is not None
            and creation.replacement.writer_preparation is preparation.retained_preparation,
            "acknowledged_recovery_protocol_lineage",
        )

    def _open(self, path, pin):
        # Concrete owners retain their own ancestor/creation locks. The new
        # review still locks the complete child's files and every delivery.
        path = self._path(path)
        preparation, creation = self._protocol
        skip = False
        if preparation is not None:
            if path.name in {"operator.lock", "acquisitions.lock"}:
                node = preparation
                for _ in range(16):
                    if path.parent != preparation.directory and path.parent in {
                        node.parent,
                        node._view.directory,
                    }:
                        skip = True
                    node = getattr(node, "_retained_preparation", None)
                    if node is None:
                        break
                    if path.parent != preparation.directory and path.parent == node.directory:
                        skip = True
            elif path.name == "creation.lock":
                node = creation
                for _ in range(8):
                    if node.fd is not None and path.parent == node.directory:
                        skip = True
                    node = None if node.replacement is None else node.replacement.parent
                    if node is None:
                        break
        if skip and path not in self._fds:
            self._fds[path] = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        super()._open(path, pin)

    def __repr__(self):
        return f"AcknowledgedBindingRecoveryReview(open={self.used and not self.closed}, execution=False)"

    def _local(self, path):
        path = self._path(path)
        value, _ = _private_json(path)
        self._open(path, self._pin(path.lstat(), path.read_bytes()))
        return value

    def __enter__(self):
        require(not self.used and not self.closed, "acknowledged_recovery_used")
        self.used = True
        try:
            if self._protocol[0] is not None:
                self._protocol_current()
            manifest_path = self.ledger / "unsent-window-stopped-attempt-custody.json"
            manifest = self._local(manifest_path)
            require(self._pins[manifest_path]["sha256"] == self.digest, "acknowledged_recovery_manifest_hash")
            old = self._local(self.ledger / "binding-helper-claimed-window-custody.json")
            intake = self._local(self.ledger / "binding-recovery-intake/files.json")
            for pins in (manifest["files"], old["files"], intake["retained_files"]):
                require(type(pins) is dict and 1 <= len(pins) <= 512, "acknowledged_recovery_manifest")
                for name, pin in pins.items():
                    self._open(name, pin)
            approvals = [Path(n) for n in manifest["files"] if Path(n).name == "window-approval.json"]
            require(len(approvals) == 1, "acknowledged_recovery_approval_selection")
            self.review_directory = approvals[0].parent
            require(
                self.review_directory.parent == self.ledger
                and self.review_directory.name.startswith("writer-unsent-review-"),
                "acknowledged_recovery_review_path",
            )
            self.review = self._local(self.review_directory / "window-review.json")
            self.scope = deepcopy(self.review["scope"])
            self.manifest = manifest
            self.audit_directory = self.ledger / "unsent-window-approved-independent-readback"
            for name in ("result.json", "secret-native-metadata.json", "holding-run.json"):
                self._local(self.audit_directory / name)
            self._pin_scope = checksum({str(p): v for p, v in self._pins.items()})
            self._selection = checksum({"review": self.review, "scope": self.scope, "manifest": manifest})
            self.current()
            return self
        except BaseException:
            self.close()
            raise

    @custody_check
    def current(self):
        require(
            self.used
            and not self.closed
            and self.preparation is None
            and (self.runtime, self.ledger, self.digest, self.clock, None) == self._original
            and checksum({str(p): v for p, v in self._pins.items()}) == self._pin_scope
            and checksum({"review": self.review, "scope": self.scope, "manifest": self.manifest})
            == self._selection,
            "acknowledged_recovery_components_changed",
        )
        if self._protocol[0] is not None:
            self._protocol_current()
        for path in self._fds:
            self._read(path)
        s = self.scope
        if self._protocol[0] is not None:
            preparation, creation = self._protocol
            require(
                preparation.directory == Path(s["operator_child_directory"])
                and preparation.claim_path == Path(s["operator_claim_path"])
                and preparation.scope == s["preparation_scope_sha256"]
                and creation.directory == Path(s["helper"]["creation_directory"])
                and creation.pinned.digest == s["helper"]["creation_record_sha256"],
                "acknowledged_recovery_protocol_selection",
            )
        require(
            self.review == self._json(self.review_directory / "window-review.json")
            and self.review["scope_sha256"] == checksum(s) == self.manifest["scope_sha256"],
            "acknowledged_recovery_scope",
        )
        plan = s["unsent_binding_plan"]
        key = checksum(
            {k: plan[k] for k in ("consumed_scope_sha256", "reservation_sha256", "failed_delivery_sha256")}
        )
        require(
            self.review_directory == self.ledger / ("writer-unsent-review-" + key),
            "acknowledged_recovery_review_path",
        )
        window = self._path(s["window_directory"])
        require(
            window
            == self.ledger
            / "writer-unsent-binding-windows"
            / checksum(
                {
                    "scope": plan["consumed_scope_sha256"],
                    "reservation": plan["reservation_sha256"],
                    "delivery": plan["failed_delivery_sha256"],
                }
            ),
            "acknowledged_recovery_window_path",
        )
        approval = self._json(self.review_directory / "window-approval.json")
        require(
            set(approval)
            == {"scope_sha256", "controller_sha256", "published_scope_commit", "explicit_owner_approval"}
            and approval["scope_sha256"] == self.review["scope_sha256"]
            and approval["controller_sha256"] == self.review["controller_sha256"]
            and approval["explicit_owner_approval"] is True,
            "acknowledged_recovery_consumed_approval",
        )
        execution = self._json(window / "window-execution.json")
        require(
            execution["scope_sha256"] == self.review["scope_sha256"]
            and execution["controller_sha256"] == approval["controller_sha256"]
            and execution["state"] == "stopped_requires_review"
            and execution["stage"] == "verify_writers"
            and type(execution["proofs_admitted"]) is int
            and execution["proofs_admitted"] == 0
            and type(execution["application_resource_deletions"]) is int
            and execution["application_resource_deletions"] == 0
            and execution["shared_teardown"] is False,
            "acknowledged_recovery_stopped_window",
        )
        cache = self.ledger / ("writer-unsent-cache-" + key)
        ce = self._json(cache / "execution.json")
        require(
            ce["scope_sha256"] == s["cache"]["scope_sha256"]
            and ce["stages"]["apply"]["result"] == ce["stages"]["restore"]["result"] == "verified"
            and ce["stages"]["apply"]["generation"] == s["cache"]["generation"] + 1
            and ce["stages"]["restore"]["generation"] == s["cache"]["generation"] + 2,
            "acknowledged_recovery_restoration",
        )
        operator = self._path(s["operator_child_directory"])
        claim_path = self._path(s["operator_claim_path"])
        receipt = self._json(operator / "preparation.json")
        claim = self._json(claim_path)
        require(
            claim_path == operator.with_name(operator.name + ".claim.json")
            and set(claim) == {"schema", "receipt", "directory_identity"}
            and type(claim["schema"]) is int
            and claim["schema"] == 1
            and {k: v for k, v in claim["receipt"].items() if k != "created_at"}
            == {k: v for k, v in receipt.items() if k != "created_at"}
            and set(receipt)
            == {"schema", "binding", "scope_sha256", "parent", "parent_hashes", "directory", "created_at"}
            and type(receipt["schema"]) is int
            and receipt["schema"] == 1
            and receipt["binding"] == s["binding"]
            and receipt["scope_sha256"] == s["preparation_scope_sha256"]
            and receipt["directory"] == str(operator)
            and operator
            == self.runtime
            / ".local/cloud/writer-binding-successors"
            / checksum(
                {
                    "binding": s["binding"],
                    "observed_claim_sha256": self._json(self.ledger / "binding-recovery-intake/files.json")[
                        "observed_operator_claim_sha256"
                    ],
                }
            )
            and claim["directory_identity"] == [operator.stat().st_dev, operator.stat().st_ino]
            and _stamp(claim["receipt"]["created_at"]) <= _stamp(receipt["created_at"]) <= self.clock(),
            "acknowledged_recovery_complete_claim",
        )
        parent = self._path(receipt["parent"])
        require(
            set(receipt["parent_hashes"])
            == {"operator.lock", "acquisitions.lock", "publisher-fence.json", "runner-fence.json"}
            and all(self._pins[parent / n]["sha256"] == d for n, d in receipt["parent_hashes"].items()),
            "acknowledged_recovery_original_parent",
        )
        values = {
            name: self._json(operator / name)
            for name in FILES
            if name.endswith(".json") and name != "preparation.json"
        }
        ancestor = SimpleNamespace(
            _view=SimpleNamespace(
                publisher=self._json(parent / "publisher-fence.json"),
                runner=self._json(parent / "runner-fence.json"),
            )
        )
        _journals(values, s["binding"], ancestor)
        probes = values["publisher-probes.json"]
        require(
            set(probes) == {"schema", "binding", "target_sha256", "requests"}
            and type(probes["schema"]) is int
            and probes["schema"] == 1
            and probes["binding"] == s["binding"]
            and probes["target_sha256"] == checksum(values["publisher-fence.json"]["component"]["target"])
            and probes["requests"] == {},
            "acknowledged_recovery_probe_progress",
        )
        self._directory(operator, FILES)
        reservation = self._path(s["secret_reservation_directory"])
        record = self._json(reservation / "reservation.json")
        selected = record["selection"]
        creation_path = self._path(Path(s["helper"]["creation_directory"]) / "creation.json")
        creation = self._json(creation_path)
        require(
            self._pins[creation_path]["sha256"] == s["helper"]["creation_record_sha256"]
            and creation["binding"] == s["binding"]
            and creation["scope_sha256"] == selected["parent_scope"]
            and creation["slots"]["secret"]["dispatched"]
            is creation["slots"]["secret"]["send_claimed"]
            is True
            and creation["slots"]["secret"]["acknowledged"] is None
            and creation["slots"]["pod"]["acknowledged"]["uid"] == record["original_pod_uid"]
            and selected["custody_scope"]
            == checksum(
                {
                    "creation_scope": creation["scope_sha256"],
                    "record_sha256": s["helper"]["creation_record_sha256"],
                    "selected": s["helper"]["original_selected"],
                }
            ),
            "acknowledged_recovery_creation_parent",
        )
        require(
            reservation
            == self.runtime
            / ".local/cloud/writer-unsent-secret-successors"
            / checksum(s["binding"])
            / plan["reservation_sha256"]
            and set(record)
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
            and type(record["schema"]) is int
            and record["schema"] == 1
            and record["purpose"] == "original-pod-secret-successor-reservation"
            and record["state"] == "reserved"
            and record["native_send_authorized"] is False
            and record["scope_sha256"] == checksum(selected)
            and set(selected)
            == {
                "binding",
                "body_sha256",
                "custody_scope",
                "directory",
                "parent_record_sha256",
                "parent_scope",
                "recovery_scope_sha256",
                "unsent_parent_sha256",
            }
            and selected["directory"] == str(reservation)
            and selected["binding"] == s["binding"]
            and selected["unsent_parent_sha256"] == plan["reservation_sha256"]
            and selected["recovery_scope_sha256"] == s["unsent_binding_recovery_scope"]
            and selected["parent_record_sha256"] == s["helper"]["creation_record_sha256"]
            and record["original_pod_uid"] == s["helper"]["original_selected"]["pod"]["uid"]
            and set(record["slots"]) == {"secret"},
            "acknowledged_recovery_reservation",
        )
        slot = record["slots"]["secret"]
        ack = slot["acknowledged"]
        metadata = self._json(self.audit_directory / "secret-native-metadata.json")
        names = [
            v["secret"]["secretName"]
            for v in s["helper"]["new_pod_manifest"]["spec"]["volumes"]
            if "secret" in v
        ]
        require(
            set(slot) == {"body_sha256", "dispatched", "send_claimed", "acknowledged"}
            and slot["dispatched"] is slot["send_claimed"] is True
            and type(ack) is dict
            and set(ack) == {"kind", "name", "namespace", "uid", "definition_sha256"}
            and ack["kind"] == "Secret"
            and len(names) == 1
            and ack["name"] == names[0]
            and ack["namespace"] == s["helper"]["original_selected"]["namespace"]["name"]
            and _hash(ack["definition_sha256"])
            and slot["body_sha256"]
            == selected["body_sha256"]
            == self._json(window / "startup-profile-review.json")["secret_body_sha256"]
            and metadata["status"] == 200
            and all(ack[k] == metadata["metadata"][k] for k in ("name", "namespace", "uid")),
            "acknowledged_recovery_acknowledgment",
        )
        self._directory(reservation, {"reservation.json"})
        delivery_dir = self._path(s["delivery_directory"])
        delivery = self._json(delivery_dir / "delivery.json")
        require(
            delivery_dir
            == self.runtime
            / ".local/cloud/writer-binding-delivery-successors"
            / checksum(s["binding"])
            / plan["failed_delivery_sha256"]
            and set(delivery) == {"schema", "binding", "scope", "nonce", "grant", "steps"}
            and type(delivery["schema"]) is int
            and delivery["schema"] == 1
            and delivery["binding"] == s["binding"]
            and set(delivery["scope"])
            == {
                "bucket",
                "ca_pem",
                "endpoint",
                "failed_binding_parent_sha256",
                "failed_unissued_branch_sha256",
                "owner",
                "recovery_parent_sha256",
                "source",
                "unissued_parent_sha256",
                "unsent_binding_recovery_scope",
                "writer_preparation_scope",
            }
            and delivery["scope"]["source"] == approval["published_scope_commit"]
            and delivery["scope"]["writer_preparation_scope"] == s["preparation_scope_sha256"]
            and delivery["scope"]["endpoint"] == s["tls"]
            and hashlib.sha256(delivery["scope"]["ca_pem"].encode()).hexdigest() == s["ca_sha256"]
            and delivery["scope"]["failed_binding_parent_sha256"] == plan["failed_delivery_sha256"]
            and delivery["scope"]["unsent_binding_recovery_scope"] == s["unsent_binding_recovery_scope"]
            and set(delivery["steps"]) == {"secret", "dispatch"}
            and all(
                set(v) == {"state", "request_sha256", "response"}
                and v["state"] == "checked"
                and _hash(v["request_sha256"])
                for v in delivery["steps"].values()
            )
            and delivery["steps"]["secret"]["response"] == {"acknowledged": True},
            "acknowledged_recovery_delivery",
        )
        grant = FetchGrant(
            _canonical(delivery["grant"]), clock=lambda: _stamp(delivery["grant"]["created_at"])
        )
        require(
            grant["nonce"] == delivery["nonce"]
            and grant["binding_sha256"] == checksum(s["binding"])
            and grant["bucket"] == delivery["scope"]["bucket"]
            and grant["owner"] == delivery["scope"]["owner"]
            and grant["certificate_sha256"] == s["tls"]["certificate_sha256"]
            and grant["ca_sha256"] == s["ca_sha256"],
            "acknowledged_recovery_delivery_grant",
        )
        run_id = delivery["steps"]["dispatch"]["response"]["workflow_run_id"]
        for path in self._raw:
            if path.name == "delivery.json" and path != delivery_dir / "delivery.json":
                old = self._json(path)
                require(
                    old["nonce"] != delivery["nonce"]
                    and old.get("steps", {}).get("dispatch", {}).get("response", {}).get("workflow_run_id")
                    != run_id,
                    "acknowledged_recovery_reused_delivery",
                )
        run = self._json(self.audit_directory / "holding-run.json")
        require(
            type(run_id) is int
            and run_id > 0
            and run["id"] == run_id
            and type(run["run_attempt"]) is int
            and run["run_attempt"] == 1
            and run["status"] == "completed"
            and run["conclusion"] == "failure"
            and run["head_sha"] == delivery["scope"]["source"]
            and run["workflow_id"] == s["workflow_id"]
            and run["repository"]["id"] == REPOSITORY_ID
            and run["path"] == ".github/workflows/writer-probes.yml"
            and run["head_branch"] == "main"
            and run["event"] == "workflow_dispatch"
            and delivery["steps"]["dispatch"]["response"]["run_url"]
            == f"https://api.github.com/repos/{REPOSITORY}/actions/runs/{run_id}",
            "acknowledged_recovery_failed_job",
        )
        self._directory(delivery_dir, {"delivery.json", "delivery.lock"})
        trace = self._json(window / "startup-diagnostics.json")
        events = trace["checkpoints"]
        require(
            trace["outcome"] == "stopped"
            and [v["milestone"] for v in events]
            == ["publisher_ready", "deployment_observed", "sources_prepared"]
            and all(
                type(v["elapsed_seconds"]) in (int, float)
                and math.isfinite(v["elapsed_seconds"])
                and v["elapsed_seconds"] >= 0
                for v in events
            )
            and [v["elapsed_seconds"] for v in events] == sorted(v["elapsed_seconds"] for v in events),
            "acknowledged_recovery_diagnostic_history",
        )
        audit = self._json(self.audit_directory / "result.json")
        require(
            audit["scope_sha256"] == self.review["scope_sha256"]
            and audit["native_readback_succeeded"] is True
            and audit["original_helper_identity_verified"] is True
            and audit["configuration_secret_present"] is True
            and audit["helper_process_started"] is True
            and audit["runner_authenticated"] is False
            and audit["helper_phase"] in {"Running", "Failed", "Succeeded"}
            and audit["cache_generation"] == ce["stages"]["restore"]["generation"]
            and audit["cache_ready"] is audit["cache_default_configuration"] is True
            and audit["application_health"] == "Healthy"
            and audit["application_sync"] == "Synced"
            and audit["credential_samples"] == audit["policy_installs"] == audit["sql_proofs_admitted"] == 0
            and set(audit["service_only_deny_policies_present"])
            == {"publisher_identity", "repository", "runner"}
            and all(v is False for v in audit["service_only_deny_policies_present"].values()),
            "acknowledged_recovery_historical_readback",
        )

    def plan(self):
        self.current()
        s = self.scope
        digests = {
            "claim": self._pins[Path(s["operator_claim_path"])]["sha256"],
            "reservation": self._pins[Path(s["secret_reservation_directory"]) / "reservation.json"]["sha256"],
            "delivery": self._pins[Path(s["delivery_directory"]) / "delivery.json"]["sha256"],
        }
        key = checksum({"scope": self.review["scope_sha256"], **digests})
        paths = {
            "coordinator_review": self.runtime
            / ".local/cloud/writer-acknowledged-binding-successors"
            / checksum(s["binding"])
            / digests["claim"],
            "delivery_review": self.runtime
            / ".local/cloud/writer-acknowledged-delivery-successors"
            / checksum(s["binding"])
            / digests["delivery"],
            "window_review": self.ledger / "writer-acknowledged-binding-windows" / key,
        }
        for path in paths.values():
            self._path(path)
            require(not path.exists() and not path.is_symlink(), "acknowledged_recovery_candidate_exists")
        return {
            "schema": 1,
            "consumed_scope_sha256": self.review["scope_sha256"],
            "parent_digests": digests,
            "paths": {k: str(v) for k, v in paths.items()},
            "held_file_count": len(self._fds),
            "held_directory_count": len(self._dirs),
            "coordinator": "complete, locally unacquired; retained read-only",
            "configuration": "acknowledged; original send consumed",
            "helper": "started; retain until fresh authenticated state review",
            "historical_helper_phase": self._json(self.audit_directory / "result.json")["helper_phase"],
            "fresh_native_observation": False,
            "native_configuration_body_verified": False,
            "remote_credentials_absent_proven": False,
            "sender_restored": False,
            "startup_deadline_restored": False,
            "new_journals_created": 0,
            "execution_ready": False,
            "retry_authorized": False,
            "replacement_authorized": False,
            "deletion_authorized": False,
            "teardown_authorized": False,
        }
