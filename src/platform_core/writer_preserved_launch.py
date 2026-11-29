"""Offline intake for a working-account successor that retains both old objects."""

from copy import deepcopy
from pathlib import Path

from platform_core.deletion_inventory import checksum, object_pin, require
from platform_core.holder_acknowledged_replacement import prepare_preserved_helper
from platform_core.holder_creation import HolderCreationJournal
from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor
from platform_core.writer_attach import _PinnedFile
from platform_core.writer_operator import _private_json
from platform_core.writer_preparation_continuation import OriginalPreparationContinuation
from platform_core.writer_stopped_preparation import StoppedPreparationReview
from platform_core.writer_successor_secret_review import RetainedSecretAcknowledgment


def _read(pin):
    pin.read()
    value, digest = _private_json(pin.path)
    require(digest == pin.digest, "preserved_launch_original_file_changed")
    return value


def _absent(path):
    return not path.exists() and not path.is_symlink()


def _require_absence(status, value, resource, name):
    require(
        status == 404
        and value.get("apiVersion") == "v1"
        and value.get("kind") == "Status"
        and value.get("reason") == "NotFound"
        and value.get("code") == 404
        and value.get("details", {}).get("name") == name
        and value.get("details", {}).get("kind") == resource,
        "preserved_launch_successor_absence_required",
    )


class PreservedLaunchPreparation(OriginalPreparationContinuation):
    """Select a fresh coordinator while borrowing the original locked parent."""

    def __init__(
        self, review, acknowledgment, claim_sha256, plan_sha256, *, stopped=None, recovery_parent=None
    ):
        from platform_core.writer_preserved_stop import PreservedStopCustody

        require(
            type(review) is StoppedPreparationReview
            and type(acknowledgment) is RetainedSecretAcknowledgment
            and acknowledgment.creation.replacement is not None
            and (stopped is None or type(stopped) is PreservedStopCustody and stopped._review is review)
            and (
                recovery_parent is None
                or type(recovery_parent) is PreservedLaunchPreparation
                and stopped is not None
                and recovery_parent.stopped is stopped
                and recovery_parent.acknowledgment is acknowledgment
                and not recovery_parent.create
            ),
            "preserved_launch_original_owners",
        )
        previous = acknowledgment.creation.replacement.writer_preparation
        require(
            type(previous) is AcknowledgedPreparationSuccessor
            and previous.stopped_review is review
            and not previous.create
            and previous._claim is not None,
            "preserved_launch_original_coordinator",
        )
        self.acknowledgment = acknowledgment
        self._owners = review, acknowledgment, previous
        self._installed = None
        self._delivery = None
        self._late_delivery = None
        self.stopped = self._stopped = stopped
        self.recovery_parent = self._recovery_parent = recovery_parent
        self._configuration = None
        self.configuration_custody = None
        self._reviewed_parents = claim_sha256, plan_sha256, previous._claim.digest
        super().__init__(
            previous.resources, previous.hashes, create=stopped is None or recovery_parent is not None
        )
        key = checksum({"binding": self.binding, "reservation_sha256": acknowledgment.pinned.digest})
        self.directory = self.selection.root / ".local/cloud/writer-preserved-preparations" / key
        if recovery_parent is not None:
            self.directory = stopped.path("coordinator")
        self.claim_path = self.directory.with_name(self.directory.name + ".claim.json")
        self.scope = self._original_scope = checksum(self._scope())

    def _scope(self):
        return {
            **super()._scope(),
            "acknowledgment_scope_sha256": self._owners[1].scope,
            "retained_claim_sha256": self._reviewed_parents[0],
            "failed_helper_plan_sha256": self._reviewed_parents[1],
            **(
                {"stopped_writer_manifest_sha256": self.stopped.digest}
                if self.recovery_parent is not None
                else {}
            ),
        }

    @property
    def retained_preparation(self):
        return self._owners[2]

    def _parent_current(self):
        review, acknowledgment, previous = self._owners
        require(
            self.acknowledgment is acknowledgment
            and self.stopped is self._stopped
            and self.recovery_parent is self._recovery_parent
            and previous._view is self._view
            and previous._claim.digest == self._reviewed_parents[2]
            and previous.stopped_review is review,
            "preserved_launch_original_coordinator_changed",
        )
        # The acknowledgment reads the exact original creation and therefore
        # traverses the reopened predecessor and its held root locks.
        acknowledgment.current()
        if self.stopped is not None:
            self.stopped.current()
            if self.recovery_parent is not None:
                self.recovery_parent.current()

    def __enter__(self):
        require(not self.used and not self.closed, "writer_continuation_already_used")
        self.used = True
        self._view = self.retained_preparation._view
        try:
            if not self.create:
                require(
                    self.stopped.claim.path == self.claim_path,
                    "preserved_stop_original_claim_path",
                )
                self._load_claim()
                require(self._claim.digest == self.stopped.claim.digest, "preserved_stop_original_claim")
                self.current()
            else:
                self.unprogressed()
            return self
        except BaseException:
            self.close()
            raise

    def match_creation(self, creation):
        self.match(creation.selection, creation.plan.catalog, creation.binding)
        require(
            self._installed is not None
            and creation is self._installed[0]
            and creation.fd is not None
            and creation.replacement.writer_preparation is (self.recovery_parent or self),
            "preserved_verification_original_installed_creation",
        )
        _, receipt = self._installed
        state = _read(receipt)
        row, active = creation.read_selected_plan()
        require(
            active.selected == state["selected"]
            and row["slots"]["pod"]["acknowledged"]["uid"] == state["selected"]["pod"]["uid"],
            "preserved_verification_installed_selection_changed",
        )

    def bind_delivery(self, delivery):
        from platform_core.writer_preserved_verification import PreservedPublisherDelivery

        self.unprogressed()
        require(
            self._delivery is None
            and type(delivery) is PreservedPublisherDelivery
            and delivery.preparation is self
            and delivery.fd is not None,
            "preserved_verification_original_delivery",
        )
        self.match_creation(delivery.creation)
        self._delivery = delivery

    def match_sources(self, selection, catalog, sources):
        super().match_sources(selection, catalog, sources)
        self.match_creation(sources.runner_holder.client.creation)
        delivery = self._delivery
        require(
            delivery is not None
            and sources.runner_holder.selected == delivery.creation.plan.selected
            and sources.publisher_holder.selected["context"]
            == {
                "source": delivery.scope["source"],
                "run_id": str(delivery.checked_run()),
                "attempt": "1",
            }
            and sources.publisher_holder.selected["workflow_id"] == delivery.workflow_id,
            "preserved_verification_sources_changed",
        )


def _retained_acknowledgment(review, parent, plan, account_review, old_scope):
    """Bind the late send receipt to the stopped execution and original owner."""
    old_sha = checksum(old_scope)
    require(
        old_sha == plan["previous_execution_scope_sha256"]
        and old_scope["manifest_sha256"] == review.digest
        and old_scope["kind"] == "retained-helper-recovery-entry"
        and old_scope["binding"] == parent.binding,
        "preserved_launch_original_acknowledged_stop",
    )
    originals = account_review["parent_digests"]
    cloud = review.runtime / ".local/cloud"
    coordinator, configuration, delivery_directory = (
        Path(old_scope["paths"][key]) for key in ("coordinator", "configuration", "delivery")
    )
    require(
        len(coordinator.name) == 64 and all(c in "0123456789abcdef" for c in coordinator.name),
        "preserved_launch_original_execution_paths",
    )
    require(
        all(
            path == cloud / folder / coordinator.name and path.resolve() == path
            for path, folder in (
                (coordinator, "writer-stopped-preparation-recoveries"),
                (configuration, "writer-stopped-secret-reservations"),
                (delivery_directory, "writer-stopped-delivery-recoveries"),
            )
        ),
        "preserved_launch_original_execution_paths",
    )
    entry = _read(
        _PinnedFile(cloud / f"writer-retained-recovery-{coordinator.name}.entry.json", originals["entry"])
    )
    progress = _read(
        _PinnedFile(
            cloud / f"writer-retained-recovery-{coordinator.name}.progress.json", originals["progress"]
        )
    )
    receipts = progress["receipts"]
    reservation, sent = receipts["reserve_configuration"], receipts["send_configuration"]
    digests = plan["parent_digests"]
    retained = _PinnedFile(configuration / "reservation.json", digests["reservation"])
    config = _read(retained)
    delivery = receipts["prepare_delivery"]
    claim = coordinator / "operator.claim.json"
    _PinnedFile(claim, digests["claim"])
    delivery_path = delivery_directory / "delivery.json"
    delivery_record = _read(_PinnedFile(delivery_path, digests["delivery"]))
    require(
        old_sha == entry["scope_sha256"] == progress["scope_sha256"]
        and entry["approval_sha256"] == progress["approval_sha256"]
        and entry["state"] == "entered"
        and progress["state"] == "stopped_requires_review"
        and progress["failed_stage"] == "verify_writers"
        and progress["configuration_send_entered"] is True
        and progress["writer_verification_complete"] is False
        and progress["cache_restoration"] == "verified"
        and "verify_writers" not in receipts
        and Path(reservation["path"]) == configuration
        and Path(delivery["path"]) == delivery_path.parent
        and delivery_record["binding"] == parent.binding == old_scope["binding"]
        and delivery["run_id"]
        == account_review["holding_run_id"]
        == plan["holding_run_excluded"]
        == delivery_record["steps"]["dispatch"]["response"]["workflow_run_id"]
        and set(delivery_record["steps"]) == {"secret", "dispatch"}
        and delivery_record["steps"]["dispatch"]["state"] == "checked"
        and reservation["record_sha256"] == sent["reservation_sha256"]
        and sent["record_sha256"] == retained.digest == originals["acknowledgment"]
        and delivery["record_sha256"] == digests["delivery"] == originals["delivery"]
        and receipts["prepare_coordinator"]["record_sha256"] == reservation["coordinator_sha256"]
        and reservation["delivery_sha256"] == delivery["record_sha256"]
        and reservation["creation_sha256"] == parent.pinned.digest
        and sent["acknowledged"] is True
        and sent["helper_uid"] == reservation["helper_uid"] == account_review["retained_helper_pin"]["uid"]
        and sent["configuration_name"] == reservation["configuration_name"] == parent.plan.secret_name
        and sent["namespace"] == parent.plan.namespace
        and config["slots"]["secret"]["body_sha256"] == account_review["configuration_body_sha256"],
        "preserved_launch_original_acknowledged_stop",
    )
    return RetainedSecretAcknowledgment(
        parent,
        receipt={**reservation, "record_sha256": retained.digest},
        account_sha256=config["selection"]["retained_account_sha256"],
        body_sha256=account_review["configuration_body_sha256"],
    )


def review_preserved_working_account(
    stack,
    code,
    review,
    parent,
    *,
    plan_path,
    plan_sha256,
    old_scope,
    originals,
    successor_absence,
    creator,
    installed=None,
    stopped=None,
):
    """Compose the account-specific launch proposal from independently supplied snapshots."""
    from platform_core.writer_acknowledged_native import VerifiedWorkingCode

    require(
        type(code) is VerifiedWorkingCode
        and type(review) is StoppedPreparationReview
        and type(parent) is HolderCreationJournal
        and parent.fd is not None
        and parent.selection.root == review.runtime
        and parent.binding == review.binding,
        "preserved_launch_original_components",
    )
    code.current()
    require(
        code.file("src/platform_core/writer_preserved_launch.py") == Path(__file__).resolve(),
        "preserved_launch_foreign_source",
    )
    review.current()
    pin = _PinnedFile(Path(plan_path), plan_sha256)
    plan = _read(pin)
    account_review = _read(_PinnedFile(pin.path.with_name("review-scope.json"), plan["review_scope_sha256"]))
    classification = _read(
        _PinnedFile(Path(account_review["paths"]["recovery_classification"]), plan["classification_sha256"])
    )
    require(
        plan["kind"] == "failed-helper-recovery-plan"
        and plan["execution_ready"] is plan["live_retry_authorized"] is False
        and plan["resource_deletions"] == plan["cache_changes"] == 0
        and plan["previous_execution_scope_sha256"] == account_review["previous_scope_sha256"]
        and review.digest == account_review["previous_manifest_sha256"]
        and classification["review_scope_sha256"] == checksum(account_review)
        and classification["consumed_configuration_preserved"] is True
        and classification["new_execution_authorized"] is False
        and plan["preserved_objects"]
        == {
            "pod": account_review["retained_helper_pin"],
            "secret": account_review["acknowledged_secret_pin"],
        },
        "preserved_launch_original_failed_helper_review",
    )
    ack = _retained_acknowledgment(review, parent, plan, account_review, old_scope)
    require(
        ack.selected["pod"] == account_review["retained_helper_pin"]
        and ack.current() == account_review["acknowledged_secret_pin"],
        "preserved_launch_original_object_pins",
    )
    preparation = stack.enter_context(
        PreservedLaunchPreparation(review, ack, plan["parent_digests"]["claim"], pin.digest, stopped=stopped)
    )
    if installed is not None:
        preparation._late_delivery = _PinnedFile(
            Path(old_scope["paths"]["delivery"]) / "delivery.json", plan["parent_digests"]["delivery"]
        )
        child, preparation = _open_installed(
            stack, preparation, ack, originals, installed, pin.digest, plan["previous_execution_scope_sha256"]
        )
        if stopped is not None:
            recovered = stack.enter_context(
                PreservedLaunchPreparation(
                    review,
                    ack,
                    plan["parent_digests"]["claim"],
                    pin.digest,
                    stopped=stopped,
                    recovery_parent=preparation,
                )
            )
            recovered._installed = preparation._installed
            recovered._late_delivery = preparation._late_delivery
            recovered.match_creation(child)
            return child, recovered
        return child, preparation
    require(stopped is None, "preserved_stop_installed_pins_required")
    policy, binding = originals["policy"], originals["binding"]
    reviewed_pins = {
        key: object_pin(obj, obj["kind"], obj["metadata"]["name"], None)
        for key, obj in (("policy", policy), ("binding", binding))
    }
    child, admission = prepare_preserved_helper(
        ack,
        originals["pod"],
        originals["secret"],
        writer_preparation=preparation,
        policy=policy,
        binding=binding,
        creator=creator,
        reviewed_pins=reviewed_pins,
    )
    namespace = child.plan.namespace
    require(
        object_pin(originals["namespace"], "Namespace", namespace, None) == ack.selected["namespace"]
        and object_pin(originals["account"], "ServiceAccount", "terraform", namespace)
        == ack.selected["service_account"],
        "preserved_launch_original_surroundings",
    )
    # Absence observations are explicit name-bound Kubernetes Status replies.
    # A permission denial, wrong route or existing object never proves absence.
    names = {"Pod": child.plan.name, "Secret": child.plan.secret_name}
    for kind, name in names.items():
        _require_absence(*successor_absence[kind], {"Pod": "pods", "Secret": "secrets"}[kind], name)
    require(
        all(_absent(path) for path in (child.directory, preparation.directory, preparation.claim_path)),
        "preserved_launch_child_already_exists",
    )
    scope = {
        "schema": 1,
        "source_commit": code.source_commit,
        "previous_scope_sha256": plan["previous_execution_scope_sha256"],
        "failed_helper_plan_sha256": pin.digest,
        "binding": deepcopy(child.binding),
        "preserved_objects": deepcopy(plan["preserved_objects"]),
        "successor_names": names,
        "creation_scope_sha256": child.scope,
        "preparation_scope_sha256": preparation.scope,
        "creator": creator,
        "policy_resource_version": policy["metadata"]["resourceVersion"],
        "admission_pins": deepcopy(reviewed_pins),
        "policy_change_sha256": admission["policy_change_sha256"],
        "pod_manifest_sha256": checksum(child.plan.manifest()),
        "execution_authorized": False,
        "policy_updates": 1,
        "successor_pod_creates": 1,
        "configuration_sends": 0,
        "helper_removals": 0,
        "cache_changes": 0,
        "shared_teardown": False,
    }
    review.current()
    pin.read()
    return child, admission, scope


def _open_installed(stack, preparation, ack, originals, installed, plan_digest, old_scope_digest):
    """Reopen only the acknowledged distinct Pod; the original configuration stays held."""
    from platform_core.holder_acknowledged_replacement import AcknowledgedSuccessorReplacement
    from platform_core.writer_pod import RunnerHolderPod

    scope_path, scope_digest, receipt_digest, creation_digest = installed
    scope = _read(_PinnedFile(Path(scope_path), scope_digest))
    replacement = AcknowledgedSuccessorReplacement(
        ack,
        originals["pod"],
        originals["secret"],
        writer_preparation=preparation,
        existing_only=not preparation.create,
        preserve_predecessor=True,
    )
    parent = ack.creation
    plan = RunnerHolderPod(parent.plan.catalog, parent.plan.image, preserved_replacement=replacement)
    child = HolderCreationJournal(parent.selection, plan, replacement=replacement)
    receipt = _PinnedFile(
        child.directory.with_name(child.directory.name + ".installation.json"), receipt_digest
    )
    state = _read(receipt)
    policy, binding = originals["policy"], originals["binding"]
    pins = scope["admission_pins"]
    require(
        scope["failed_helper_plan_sha256"] == plan_digest
        and scope["previous_scope_sha256"] == old_scope_digest
        and scope["creation_scope_sha256"] == child.scope
        and scope["preparation_scope_sha256"] == preparation.scope
        and scope["binding"] == child.binding
        and scope["preserved_objects"]
        == {"pod": replacement.review["pod"], "secret": replacement.review["secret"]}
        and scope["successor_names"] == {"Pod": plan.name, "Secret": plan.secret_name}
        and scope["pod_manifest_sha256"] == checksum(plan.manifest())
        and state["scope_sha256"] == checksum(scope)
        and state["stage"] == "scheduled_pending_secret_absent"
        and state["policy_updates"] == state["pod_creates"] == 1,
        "preserved_verification_installation_receipt_changed",
    )
    require(
        object_pin(policy, pins["policy"]["kind"], pins["policy"]["name"], None)["uid"]
        == pins["policy"]["uid"]
        and checksum({"before": pins["policy"], "after": policy["spec"]}) == scope["policy_change_sha256"]
        and policy["metadata"]["generation"] == policy["status"]["observedGeneration"]
        and isinstance(policy["status"]["typeChecking"], dict)
        and not policy["status"]["typeChecking"].get("expressionWarnings")
        and object_pin(binding, pins["binding"]["kind"], pins["binding"]["name"], None) == pins["binding"],
        "preserved_verification_installed_policy_changed",
    )
    selected = plan.select(
        originals["namespace"],
        originals["account"],
        originals["successor_pod"],
        ack.selected["context"]["issuer"],
        reviewed_pod_pin=state["selected"]["pod"],
    )
    require(selected == state["selected"], "preserved_verification_installed_selection_changed")
    _require_absence(*originals["successor_secret_absence"], "secrets", plan.secret_name)
    stack.enter_context(child)
    slot = child._read()["slots"]["secret"]
    stopped = preparation.stopped
    require(
        child.pinned.digest == creation_digest
        and (
            slot is None
            if stopped is None
            else child.pinned.path == stopped.creation.path
            and child.pinned.digest == stopped.creation.digest
            and slot is not None
            and slot["dispatched"] is slot["send_claimed"] is True
            and slot["acknowledged"] is None
        ),
        "preserved_verification_configuration_already_prepared",
    )
    preparation._installed = child, receipt
    preparation.match_creation(child)
    return child, preparation
