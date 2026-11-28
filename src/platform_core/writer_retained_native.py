"""Concrete account composition for one stopped-helper recovery entry."""

import hashlib
import re
import ssl
import time
from contextlib import ExitStack, contextmanager
from copy import deepcopy
from pathlib import Path

from platform_core.deletion_inventory import checksum, require
from platform_core.holder_acknowledged_replacement import AcknowledgedSuccessorReplacement
from platform_core.holder_creation import HolderCreationJournal
from platform_core.publication_closure import PublicationRunReader
from platform_core.runner_drain import RunnerDrainReader
from platform_core.unstarted_pod_custody import UnstartedPodCustody
from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor
from platform_core.writer_acknowledged_window import _exclusive_json, _private_directory
from platform_core.writer_attach import PodStdioHoldingReader
from platform_core.writer_bootstrap import OriginalWriterOperator
from platform_core.writer_context import REPOSITORY, REPOSITORY_ID, STEP, GithubHoldingReader
from platform_core.writer_custody_walk import custody_read
from platform_core.writer_delivery import PublisherDelivery, matches_retained_delivery_tls
from platform_core.writer_exchange import PROTOCOL, _client_endpoint
from platform_core.writer_kubernetes import OriginalKubernetesClient
from platform_core.writer_mailbox_signing import prepare_mailboxes
from platform_core.writer_operator import _private_json
from platform_core.writer_pod import RunnerHolderPod
from platform_core.writer_preparation_continuation import OriginalPreparationContinuation
from platform_core.writer_prepared_stream import PreparedHolderAttachment
from platform_core.writer_readers import DeploymentWriterReader
from platform_core.writer_retained_account import RetainedAccountObservations
from platform_core.writer_retained_recovery_execution import (
    RetainedRecoveryHooks,
    _require_retained_stage,
    claim_retained_stage,
)
from platform_core.writer_retained_verification import _verify_retained_writers
from platform_core.writer_secret_release import PreparedSecretRelease
from platform_core.writer_sources import OriginalWriterResources
from platform_core.writer_stopped_preparation import StoppedPreparationReview


@contextmanager
def open_stopped_creation(review, context, terminal_pod, terminal_secret, namespace, service_account):
    """Recover existing-only ownership of the original partial coordinator and Pod journal."""
    require(type(review) is StoppedPreparationReview, "retained_native_stopped_review")

    def replacement(preparation):
        if terminal_secret is None:
            return AcknowledgedSuccessorReplacement.from_stopped_review(
                review, context, terminal_pod, preparation
            )
        return AcknowledgedSuccessorReplacement(
            context.acknowledgment,
            terminal_pod,
            terminal_secret,
            writer_preparation=preparation,
            existing_only=True,
        )

    with ExitStack() as stack:
        predecessor = stack.enter_context(
            AcknowledgedPreparationSuccessor(
                context, replacement(context.preparation), create=False, stopped_review=review
            )
        )
        retained_replacement = replacement(predecessor)
        selected = review._json("selection")["selected"]
        plan = RunnerHolderPod(predecessor.catalog, context.creation.plan.image)
        require(
            plan.select(
                namespace,
                service_account,
                review._json("pod"),
                selected["context"]["issuer"],
                reviewed_pod_pin=selected["pod"],
            )
            == selected,
            "retained_native_stopped_creation_selection",
        )
        creation = stack.enter_context(
            HolderCreationJournal(predecessor.selection, plan, replacement=retained_replacement)
        )
        require(
            str(creation.directory) == review.manifest["directories"]["creation"]["path"]
            and creation.pinned.digest == review.manifest["files"]["creation"]["pin"]["sha256"],
            "retained_native_stopped_creation_record",
        )
        yield creation


class RetainedPreparation(OriginalPreparationContinuation):
    """One local successor with a separate, later-claimed operator directory."""

    def __init__(self, account, custody):
        require(
            type(account) is RetainedAccountObservations and type(custody) is UnstartedPodCustody,
            "retained_native_preparation_owners",
        )
        require(custody.creation.replacement is not None, "retained_native_previous_creation")
        previous = custody.creation.replacement.writer_preparation
        review, scope = account._review, account._scope
        require(
            type(previous) is AcknowledgedPreparationSuccessor
            and not previous.create
            and previous.stopped_review is review
            and previous._claim is not None
            and previous._claim.digest == scope["parent_digests"]["coordinator_claim"]
            and str(previous.directory) == review.manifest["directories"]["coordinator"]["path"]
            and previous.scope == review._json("coordinator_receipt")["scope_sha256"],
            "retained_native_previous_preparation",
        )
        self.account, self.custody, self.predecessor = account, custody, previous
        self._owners = account, custody, previous
        self._entry_scope = checksum(scope)
        self._delivery = None
        super().__init__(previous.resources, previous.hashes, create=True)
        self.directory = Path(scope["paths"]["coordinator"]) / "operator"
        self.claim_path = self.directory.with_name(self.directory.name + ".claim.json")
        self.scope = self._original_scope = checksum(self._scope())

    def _scope(self):
        return {**super()._scope(), "retained_entry_sha256": self._entry_scope}

    def _parent_current(self):
        require(
            (self.account, self.custody, self.predecessor) == self._owners
            and self._view is self.predecessor._view
            and checksum(self.account._scope) == self._entry_scope
            and self.predecessor._claim.digest == self.account._scope["parent_digests"]["coordinator_claim"],
            "retained_native_preparation_changed",
        )
        # Custody includes the selected creation, which holds the predecessor
        # coordinator and the very same original root lock view.
        self.custody.current()
        self.account._review.current()

    def match_creation(self, creation):
        self.match(creation.selection, creation.plan.catalog, creation.binding)
        require(creation is self.custody.creation, "retained_native_creation_changed")

    def bind_delivery(self, delivery):
        self.unprogressed()
        require(
            self._delivery is None
            and type(delivery) is RetainedPublisherDelivery
            and delivery.account is self.account
            and delivery.fd is not None,
            "retained_native_delivery_owner",
        )
        self._delivery = delivery

    @custody_read
    def match_sources(self, selection, catalog, sources):
        super().match_sources(selection, catalog, sources)
        require(
            self._delivery is not None
            and sources.runner_holder.client.creation is self.custody.creation
            and sources.runner_holder.selected == self.custody.selected
            and sources.publisher_holder.selected["context"]
            == {
                "source": self._delivery.scope["source"],
                "run_id": str(self._delivery.checked_run()),
                "attempt": "1",
            }
            and sources.publisher_holder.selected["workflow_id"]
            == self.account._expected["run"]["workflow_id"],
            "retained_native_preparation_sources_changed",
        )

    def __enter__(self):
        require(not self.used and not self.closed, "writer_continuation_already_used")
        self.used = True
        try:
            self._view = self.predecessor._view
            self.unprogressed()
            return self
        except BaseException:
            self.close()
            raise


def _check_delivery_connection(account, endpoint, ca):
    identity = account._kube.identity
    original = account._review._json("delivery")["scope"]
    require(
        matches_retained_delivery_tls(original, endpoint, ca, account._scope.get("delivery_tls"))
        and original["owner"] == identity.context["account_id"]
        and original["bucket"] == identity.foundation["state_bucket_name"],
        "retained_native_delivery_connection_changed",
    )


def _check_delivery_certificate(tls_context, endpoint, ca):
    """Verify the actual server context using the holder's trust rules without a socket."""
    _, trust = _client_endpoint(endpoint, ca)
    tls_context.set_alpn_protocols([PROTOCOL])
    server_in, server_out, client_in, client_out = (ssl.MemoryBIO() for _ in range(4))
    server = tls_context.wrap_bio(server_in, server_out, server_side=True)
    client = trust.wrap_bio(client_in, client_out, server_hostname=endpoint["server_name"])
    pending = [(client, client_out, server_in), (server, server_out, client_in)]
    for _ in range(12):
        waiting = []
        for stream, outgoing, peer in pending:
            try:
                stream.do_handshake()
            except ssl.SSLWantReadError:
                waiting.append((stream, outgoing, peer))
            if outgoing.pending:
                peer.write(outgoing.read())
        pending = waiting
        if not pending:
            break
    require(
        not pending
        and client.version() == server.version() == "TLSv1.3"
        and client.selected_alpn_protocol() == server.selected_alpn_protocol() == PROTOCOL
        and hashlib.sha256(client.getpeercert(binary_form=True)).hexdigest()
        == endpoint["certificate_sha256"],
        "retained_native_delivery_certificate_changed",
    )


class RetainedPublisherDelivery(PublisherDelivery):
    """Use the original single-send delivery journal at the separately reviewed path."""

    def __init__(self, account, creation, endpoint, ca):
        self.account = self._original_account = account
        scope = account._scope
        kube = account._kube
        identity = kube.identity
        _check_delivery_connection(account, endpoint, ca)
        self._entry_scope = checksum(scope)
        self._failed_deliveries = account._review.failed_deliveries()
        super().__init__(
            creation.selection,
            creation.plan.catalog,
            account._github,
            kube.reads.clients["s3"],
            identity.foundation["state_bucket_name"],
            identity.context["account_id"],
            scope["source_commit"],
            endpoint,
            ca,
            create=True,
        )
        self.scope["retained_delivery_sha256"] = scope["parent_digests"]["delivery"]
        self.scope_hash = checksum(self.scope)

    def _directory_path(self, binding):
        require(
            self.account is self._original_account
            and self.account._scope["binding"] == binding
            and checksum(self.account._scope) == self._entry_scope,
            "retained_native_delivery_scope_changed",
        )
        return Path(self.account._scope["paths"]["delivery"])

    def _read(self):
        row = super()._read()
        require(
            row["nonce"] not in {nonce for _, nonce in self._failed_deliveries},
            "retained_native_delivery_nonce_reused",
        )
        return row

    def _validate_run_id(self, run):
        super()._validate_run_id(run)
        require(
            run not in {old_run for old_run, _ in self._failed_deliveries},
            "retained_native_delivery_run_reused",
        )

    def checked_run(self):
        steps = self._read()["steps"]
        require(
            all(steps.get(name, {}).get("state") == "checked" for name in ("secret", "dispatch"))
            and ("publish" not in steps or self.account._scope["publisher_payload_writes"] == 1),
            "retained_native_delivery_unchecked",
        )
        run = steps["dispatch"]["response"]["workflow_run_id"]
        self._validate_run_id(run)
        return run

    def publish(self, operator, mailbox, *, preparation_budget=None):
        account = self.account
        _require_retained_stage(account._review, account._scope, "verify_writers", claimed=True)
        require(
            account._scope["publisher_payload_writes"] == 1
            and account._prepared is not None
            and preparation_budget is account._prepared[0],
            "retained_native_bootstrap_scope",
        )
        return super().publish(operator, mailbox, preparation_budget=preparation_budget)


class _GithubHoldingMetadata:
    repository = REPOSITORY

    def __init__(self, account):
        self.account = account

    def read(self, path):
        require(
            re.fullmatch(r"actions/[A-Za-z0-9_./?=&-]+", path) and ".." not in path,
            "retained_native_github_read_path",
        )
        return self.account._github_get(path)


def _wait_for_publisher(account, catalog, run):
    reader = _GithubHoldingMetadata(account)
    workflow = account._expected["run"]["workflow_id"]
    source = account._scope["source_commit"]
    deadline = time.monotonic() + 150
    run_path = f"actions/runs/{run}"
    while time.monotonic() < deadline:
        catalog.guard(catalog.binding)
        execution = reader.read(run_path)
        require(
            type(execution.get("run_attempt")) is int
            and execution["run_attempt"] == 1
            and execution.get("head_sha") == source
            and execution.get("status") in {"queued", "in_progress"},
            "retained_native_delivery_holding_ended",
        )
        jobs = reader.read(run_path + "/attempts/1/jobs?per_page=100&page=1")
        require(
            type(jobs["total_count"]) is int
            and 0 <= jobs["total_count"] <= 1
            and len(jobs["jobs"]) == jobs["total_count"],
            "retained_native_delivery_holding_jobs",
        )
        if jobs["jobs"]:
            job = jobs["jobs"][0]
            if any(step.get("name") == STEP and step.get("status") == "in_progress" for step in job["steps"]):
                require(time.monotonic() < deadline, "retained_native_delivery_holding_deadline")
                return GithubHoldingReader(
                    catalog.binding,
                    {
                        "context": {"source": source, "run_id": str(run), "attempt": "1"},
                        "workflow_id": workflow,
                        "job_id": job["id"],
                    },
                    reader,
                    catalog.guard,
                    clock=catalog.clock,
                )
        time.sleep(2)
    require(False, "retained_native_delivery_holding_deadline")


class RetainedAccountRecovery:
    """Supply native hooks to the existing approval and one-use execution boundary."""

    def __init__(
        self,
        stack,
        account,
        custody,
        client,
        resources,
        deployment,
        *,
        endpoint,
        ca,
        attachment_options,
        tls_context,
    ):
        require(
            isinstance(stack, ExitStack)
            and type(account) is RetainedAccountObservations
            and type(custody) is UnstartedPodCustody
            and type(client) is OriginalKubernetesClient
            and isinstance(resources, OriginalWriterResources)
            and resources.operator is resources.bundle is resources.selected is None
            and resources.identity is account._kube.identity
            and resources.catalog is account._kube.catalog is client.catalog
            and type(deployment) is DeploymentWriterReader
            and deployment.client is client
            and deployment.binding == account._scope["binding"]
            and client.creation is custody.creation
            and client.identity is resources.identity
            and client.authenticated is True
            and not client.poisoned
            and not client.is_closed
            and client.startup is not None
            and client.release is not None
            and client.startup.state == client.release.state == "prepared"
            and client.startup.selected == custody.selected
            and isinstance(tls_context, ssl.SSLContext)
            and tls_context.protocol == ssl.PROTOCOL_TLS_SERVER
            and tls_context.minimum_version == tls_context.maximum_version == ssl.TLSVersion.TLSv1_3
            and tls_context.keylog_filename is None,
            "retained_native_original_components",
        )
        self._stack, self._account, self._custody, self._client, self._resources = (
            stack,
            account,
            custody,
            client,
            resources,
        )
        self._deployment = deployment
        self._endpoint, self._ca = deepcopy(endpoint), ca
        self._attachment_options = dict(attachment_options)
        self.tls_context = tls_context
        self._check_delivery_tls()
        self._preparation = self._delivery = self._handoff = self.attachment = self.operator = None
        self._mailboxes = self._mailbox_pin = None
        self.hooks = RetainedRecoveryHooks(
            account.observe,
            self.prepare_coordinator,
            self.prepare_delivery,
            self.reserve_configuration,
            self.send_configuration,
            self.verify_writers if "writer_verification" in account._scope else None,
            self.apply_cache if account._cache_window is not None else None,
            self.restore_cache if account._cache_window is not None else None,
        )

    def _check_delivery_tls(self):
        _check_delivery_connection(self._account, self._endpoint, self._ca)
        if "delivery_tls" in self._account._scope:
            _check_delivery_certificate(self.tls_context, self._endpoint, self._ca)

    def _claim(self, scope, name, receipts):
        claim_retained_stage(self._account._review, scope, name, receipts)
        self._account._current(scope)

    def prepare_coordinator(self, scope, receipts):
        self._claim(scope, "prepare_coordinator", receipts)
        preparation = RetainedPreparation(self._account, self._custody)
        preparation.directory.parent.parent.mkdir(mode=0o700, exist_ok=True)
        _private_directory(preparation.directory.parent.parent)
        preparation.directory.parent.mkdir(mode=0o700)
        preparation.directory.mkdir(mode=0o700)
        self._preparation = self._stack.enter_context(preparation)
        path = preparation.directory.parent / "preparation.json"
        pin = {"path": str(path.parent), "helper_uid": self._custody.selected["pod"]["uid"]}
        _exclusive_json(
            path, {**pin, "scope_sha256": checksum(scope), "operator_scope_sha256": preparation.scope}
        )
        return {**pin, "record_sha256": _private_json(path)[1]}

    def apply_cache(self, scope, receipts):
        self._check_delivery_tls()
        return self._update_cache(scope, receipts, "apply")

    def restore_cache(self, scope, receipts):
        return self._update_cache(scope, receipts, "restore")

    def _update_cache(self, scope, receipts, operation):
        stage = f"{operation}_cache"
        self._claim(scope, stage, receipts)
        return self._account._cache_window.update(scope, operation, receipts)

    def prepare_delivery(self, scope, receipts):
        self._claim(scope, "prepare_delivery", receipts)
        self._preparation.unprogressed()
        # These independent reads can finish before the publisher's fetch clock starts.
        self._deployment.collect()
        if self._account._cache_window is not None:
            self._account._cache_window.applied_observation(scope)
        # Publisher role and repository identity are independent of the holding job.
        # Runner state and association timestamps are collected after the job starts.
        self._resources.select_publisher()
        delivery = RetainedPublisherDelivery(self._account, self._custody.creation, self._endpoint, self._ca)
        path = Path(scope["paths"]["delivery"])
        path.parent.mkdir(mode=0o700, exist_ok=True)
        _private_directory(path.parent)
        path.mkdir(mode=0o700)
        self._delivery = self._stack.enter_context(delivery)
        delivery.prepare_grant()
        if "writer_verification" in scope:
            # Sign locally before starting the holding job's fetch clock.
            self._mailboxes = prepare_mailboxes(
                scope["binding"],
                self._resources.backend["bucket"],
                self._resources.account,
                self._resources.catalog.guard,
                delivery.s3,
                clock=self._resources.catalog.clock,
            )
            self._mailbox_pin = checksum([self._mailboxes.operator, self._mailboxes.holder])
        delivery.install_secret()
        delivery.dispatch()
        run = delivery.checked_run()
        self._preparation.bind_delivery(delivery)
        return {
            "path": str(path),
            "source_commit": scope["source_commit"],
            "run_id": run,
            "attempt": 1,
            "record_sha256": _private_json(path / "delivery.json")[1],
        }

    def reserve_configuration(self, scope, receipts):
        account, client, resources = self._account, self._client, self._resources
        # The reservation owner consumes this lease once its inputs are ready.
        _require_retained_stage(account._review, scope, "reserve_configuration", receipts)
        preparation = self._preparation
        preparation.unprogressed()
        publisher = _wait_for_publisher(account, resources.catalog, self._delivery.checked_run())
        # Polling identifies the first-attempt job. Rendering the configuration
        # verifies its full metadata after resource selection and before a claim.
        resources.select()
        runner = PodStdioHoldingReader(
            scope["binding"],
            self._custody.selected,
            client,
            resources.catalog.guard,
            clock=resources.catalog.clock,
        )
        sources = resources.sources(
            publisher,
            runner,
            PublicationRunReader(publisher.reader, str(REPOSITORY_ID)),
            RunnerDrainReader(client),
            self._deployment.selected,
            self._deployment.collect,
        )
        receipt = account.reserve_configuration(
            scope,
            receipts,
            custody=self._custody,
            sources=sources,
            endpoint=self._endpoint,
            ca=self._ca,
        )
        budget, _ = account._prepared
        reservation, body = account._configuration
        self.attachment = PreparedHolderAttachment(
            runner,
            startup=client.startup,
            **self._attachment_options,
        )
        self._handoff = PreparedSecretRelease(
            client,
            sources,
            body,
            preparation=preparation,
            successor=reservation,
            preparation_budget=budget,
        ).reserve()
        self.operator = self._stack.enter_context(
            OriginalWriterOperator(
                preparation.selection,
                preparation.catalog,
                sources,
                create=True,
                startup=client.startup,
                continuation=preparation,
                pre_release=self._handoff,
            )
        )
        resources.bind(self.operator)
        budget.remaining(publisher.scope)
        return {**receipt, "record_sha256": reservation.pinned.digest}

    def send_configuration(self, scope, receipts):
        self._claim(scope, "send_configuration", receipts)
        reservation, _ = self._account._configuration
        pinned = receipts["reserve_configuration"]
        require(
            self._handoff is not None
            and self._handoff.successor is reservation
            and self._resources.operator is self.operator
            and self._handoff._operator is self.operator
            and self.attachment is not None
            and reservation.pinned.digest == pinned["record_sha256"],
            "retained_native_sender_changed",
        )
        self._client.release_prepared_holder(self._handoff)
        require(
            reservation._read()["slots"]["secret"]["acknowledged"] is not None,
            "retained_native_configuration_unacknowledged",
        )
        helper = scope["retained_helper_pin"]
        return {
            "helper_uid": helper["uid"],
            "namespace": helper["namespace"],
            "configuration_name": pinned["configuration_name"],
            "reservation_sha256": pinned["record_sha256"],
            "acknowledged": True,
            "record_sha256": reservation.pinned.digest,
        }

    def verify_writers(self, scope, receipts):
        self._claim(scope, "verify_writers", receipts)
        verification = scope["writer_verification"]
        require(
            self._handoff is not None
            and self._handoff._phase == "released"
            and self._handoff._operator is self.operator
            and self._delivery.checked_run() == receipts["prepare_delivery"]["run_id"]
            and self._mailboxes is not None
            and self._mailbox_pin == checksum([self._mailboxes.operator, self._mailboxes.holder]),
            "retained_native_verification_original_release",
        )
        budget, publisher = self._account._prepared
        require(self.operator.sources.publisher_holder is publisher, "retained_native_verification_publisher")
        cache_window = self._account._cache_window

        def check_cache():
            _require_retained_stage(self._account._review, scope, "verify_writers", receipts, claimed=True)
            cache_window.applied_observation(scope)

        with ExitStack() as verification_stack:
            counts = _verify_retained_writers(
                verification_stack,
                self.operator,
                self.attachment,
                self.tls_context,
                self._delivery,
                self._resources,
                budget,
                verification["fixture_manifest_digest"],
                mailboxes=self._mailboxes,
                cache_guard=check_cache if cache_window is not None else None,
            )
        delivery, delivery_sha = _private_json(self._delivery.directory / "delivery.json")
        require(
            delivery["steps"].get("publish", {}).get("state") == "checked",
            "retained_native_bootstrap_unchecked",
        )
        record = {
            "scope_sha256": checksum(scope),
            "run_id": self._delivery.checked_run(),
            "configuration_sha256": receipts["send_configuration"]["record_sha256"],
            "published_delivery_sha256": delivery_sha,
            **counts,
            "proofs_admitted": 0,
        }
        path = Path(scope["paths"]["coordinator"]) / "writer-verification.json"
        _exclusive_json(path, record)
        return {**record, "record_sha256": _private_json(path)[1]}
