"""Compose writer checks for a distinct installed successor under a separate live window."""

import re
import ssl

from platform_core.deletion_inventory import checksum, require
from platform_core.publication_closure import PublicationRunReader
from platform_core.runner_drain import RunnerDrainReader
from platform_core.unstarted_pod_custody import UnstartedPodCustody
from platform_core.unstarted_secret_reservation import UnstartedSecretReservation
from platform_core.writer_acknowledged_controller import prepare_acknowledged_holder
from platform_core.writer_acknowledged_window import _private_directory
from platform_core.writer_attach import PodStdioHoldingReader
from platform_core.writer_context import REPOSITORY, REPOSITORY_ID
from platform_core.writer_delivery import PublisherDelivery
from platform_core.writer_kubernetes import OriginalKubernetesClient
from platform_core.writer_mailbox_signing import prepare_mailboxes
from platform_core.writer_messages import _json
from platform_core.writer_preserved_launch import PreservedLaunchPreparation, _read
from platform_core.writer_readers import DeploymentWriterReader
from platform_core.writer_release import HolderReleaseGate
from platform_core.writer_retained_native import _check_delivery_certificate, _wait_for_publisher
from platform_core.writer_retained_verification import _verify_retained_writers
from platform_core.writer_sources import OriginalWriterResources
from platform_core.writer_startup import HolderStartupBudget


class PreservedPublisherDelivery(PublisherDelivery):
    """One new delivery that excludes both the older and late stopped publisher runs."""

    def __init__(self, preparation, creation, github, s3, source, endpoint, ca):
        require(type(preparation) is PreservedLaunchPreparation, "preserved_verification_preparation")
        preparation.match_creation(creation)
        require(preparation._late_delivery is not None, "preserved_verification_late_delivery")
        self.preparation, self.creation = preparation, creation
        self._owners = preparation, creation, preparation._late_delivery
        review, _, _ = preparation._owners
        parent = _read(preparation._late_delivery)
        dispatch = parent["steps"]["dispatch"]
        run = dispatch["response"]["workflow_run_id"]
        self.workflow_id = review._json("review")["scope"]["native"]["workflow_id"]
        history = review.failed_deliveries()
        require(
            dispatch["state"] == "checked"
            and run not in {old_run for old_run, _ in history}
            and parent["nonce"] not in {nonce for _, nonce in history},
            "preserved_verification_late_delivery_history",
        )
        self._history = (*history, (run, parent["nonce"]))
        if preparation.recovery_parent is not None:
            stopped = _read(preparation.stopped.delivery)
            stopped_run = stopped["steps"]["dispatch"]["response"]["workflow_run_id"]
            require(
                stopped_run not in {r for r, _ in self._history}
                and stopped["nonce"] not in {n for _, n in self._history}
                and stopped["binding"] == preparation.binding
                and stopped["scope"]["owner"] == parent["scope"]["owner"]
                and stopped["scope"]["bucket"] == parent["scope"]["bucket"],
                "preserved_verification_stopped_delivery_changed",
            )
            self._history += ((stopped_run, stopped["nonce"]),)
        self._history_pin = checksum(self._history)
        identity = preparation.resources.identity
        bucket, account = identity.foundation["state_bucket_name"], identity.context["account_id"]
        require(
            parent["binding"] == preparation.binding
            and parent["scope"]["bucket"] == bucket
            and parent["scope"]["owner"] == account,
            "preserved_verification_delivery_account_changed",
        )
        super().__init__(
            preparation.selection,
            preparation.catalog,
            github,
            s3,
            bucket,
            account,
            source,
            endpoint,
            ca,
            create=True,
        )
        self.scope.update(
            preserved_installation_sha256=preparation._installed[1].digest,
            late_delivery_sha256=preparation._late_delivery.digest,
            helper_creation_scope=creation.scope,
            workflow_id=self.workflow_id,
        )
        self.scope_hash = checksum(self.scope)
        if preparation.recovery_parent is not None:
            self.scope["stopped_delivery_sha256"] = preparation.stopped.delivery.digest
            self.scope_hash = checksum(self.scope)

    def _directory_path(self, binding):
        require(
            (self.preparation, self.creation, self.preparation._late_delivery) == self._owners
            and self.preparation.binding == binding
            and self.workflow_id == self.scope["workflow_id"]
            and self.scope["late_delivery_sha256"] == self.preparation._late_delivery.digest
            and self.scope["preserved_installation_sha256"] == self.preparation._installed[1].digest
            and checksum(self._history) == self._history_pin,
            "preserved_verification_delivery_changed",
        )
        self.preparation._late_delivery.read()
        self.preparation.match_creation(self.creation)
        if self.preparation.recovery_parent is not None:
            require(
                self.scope["stopped_delivery_sha256"] == self.preparation.stopped.delivery.digest,
                "preserved_verification_stopped_delivery_changed",
            )
            return self.preparation.stopped.path("delivery")
        return self.preparation.directory.with_name(self.preparation.directory.name + ".delivery")

    def _read(self):
        row = super()._read()
        require(
            row["nonce"] not in {nonce for _, nonce in self._history},
            "preserved_verification_delivery_nonce_reused",
        )
        return row

    def _validate_run_id(self, run):
        super()._validate_run_id(run)
        require(run not in {old for old, _ in self._history}, "preserved_verification_run_reused")

    def checked_run(self):
        steps = self._read()["steps"]
        require(
            all(steps.get(k, {}).get("state") == "checked" for k in ("secret", "dispatch")),
            "preserved_verification_dispatch_unchecked",
        )
        run = steps["dispatch"]["response"]["workflow_run_id"]
        self._validate_run_id(run)
        return run

    def __enter__(self):
        try:
            super().__enter__()
            self.preparation.bind_delivery(self)
            return self
        except BaseException:
            self.close()
            raise


def preserved_startup_client(stack, reader, creation, preparation):
    """Use the recorded successor selection and an independent runner clock."""
    preparation.match_creation(creation)
    require(
        type(reader) is OriginalKubernetesClient
        and reader.creation is None
        and reader.authenticated is True
        and reader.catalog is preparation.catalog
        and reader.identity.selection is preparation.selection,
        "preserved_verification_original_reader",
    )
    reader._current()
    startup = HolderStartupBudget(
        preparation.binding,
        creation.plan.selected,
        preparation.catalog.guard,
        preserved_replacement=creation.replacement,
    )
    client = stack.enter_context(
        OriginalKubernetesClient(
            reader.reads,
            reader.aws.path,
            reader.aws.digest,
            reader.config.digest,
            catalog=preparation.catalog,
            creation=creation,
            startup=startup,
            release=HolderReleaseGate(startup, seconds=240),
            local_signing=reader.local_signing,
        )
    )
    require(
        client.selected_base_url == reader.selected_base_url and client.ca_hashes == reader.ca_hashes,
        "preserved_verification_client_origin_changed",
    )
    client._pending_holder()
    client._absent_creation("secret")
    if preparation.recovery_parent is not None:
        custody_reader = stack.enter_context(
            OriginalKubernetesClient(
                reader.reads,
                reader.aws.path,
                reader.aws.digest,
                reader.config.digest,
                catalog=preparation.catalog,
                creation=creation,
                local_signing=reader.local_signing,
            )
        )
        require(
            custody_reader.selected_base_url == reader.selected_base_url
            and custody_reader.ca_hashes == reader.ca_hashes,
            "preserved_verification_client_origin_changed",
        )
        preparation.configuration_custody = UnstartedPodCustody(
            creation,
            custody_reader,
            preparation.stopped.creation.digest,
        )
    return client


class PreservedConfigurationReservation(UnstartedSecretReservation):
    """A new body and one send slot, owned by the new coordinator."""

    def __init__(self, preparation, sources, body, budget):
        custody = preparation.configuration_custody
        require(
            preparation.recovery_parent is not None
            and type(custody) is UnstartedPodCustody
            and preparation._configuration is None,
            "preserved_verification_configuration_inputs",
        )
        preparation.match_creation(custody.creation)
        preparation.match_sources(preparation.selection, preparation.catalog, sources)
        body_sha256 = checksum(body)
        require(
            body_sha256 != custody.creation._read()["slots"]["secret"]["body_sha256"],
            "preserved_verification_configuration_reused",
        )
        self.preparation = preparation
        self._render_inputs = sources, sources.scope(), budget
        super().__init__(custody, body_sha256)
        self.directory = self._directory = preparation.stopped.path("configuration")
        self.scope = self._scope = checksum(self._selection())

    def _selection(self):
        return {
            **super()._selection(),
            "stopped_writer_manifest_sha256": self.preparation.stopped.digest,
            "new_preparation_scope_sha256": self.preparation.scope,
        }

    def match_render_inputs(self, sources, budget):
        require(
            self.preparation._configuration is self
            and sources is self._render_inputs[0]
            and sources.scope() == self._render_inputs[1]
            and budget is self._render_inputs[2],
            "preserved_verification_configuration_render_changed",
        )


class _PublisherObservation:
    def __init__(self, delivery):
        self._github = delivery.github
        self._scope = {"source_commit": delivery.scope["source"]}
        self._expected = {"run": {"workflow_id": delivery.workflow_id}}

    def _github_get(self, path):
        return _json(
            self._github._run(
                [
                    "api",
                    "--method",
                    "GET",
                    f"repos/{REPOSITORY}/{path}",
                    "--hostname",
                    "github.com",
                    "--header",
                    "X-GitHub-Api-Version: 2026-03-10",
                ]
            )
        )


def verify_preserved_writers(
    stack,
    client,
    resources,
    deployment,
    delivery,
    *,
    attachment_options,
    tls_context,
    fixture,
    cache_guard,
):
    """Stage hook for a separately authorized writer window; no installation or cache mutation."""
    require(
        type(delivery) is PreservedPublisherDelivery and callable(cache_guard),
        "preserved_verification_stage_inputs",
    )
    preparation = delivery.preparation
    creation = delivery.creation
    preparation.unprogressed()
    preparation.match_creation(creation)
    require(
        type(client) is OriginalKubernetesClient
        and isinstance(resources, OriginalWriterResources)
        and type(deployment) is DeploymentWriterReader
        and client.creation is creation
        and client.startup.preserved_replacement is creation.replacement
        and client.startup.state == client.release.state == "prepared"
        and client.authenticated is True
        and client.identity is resources.identity
        and resources.catalog is preparation.catalog
        and resources.operator is resources.bundle is resources.selected is None
        and deployment.client is client
        and not delivery.used,
        "preserved_verification_original_components",
    )
    require(
        isinstance(tls_context, ssl.SSLContext)
        and tls_context.protocol == ssl.PROTOCOL_TLS_SERVER
        and tls_context.minimum_version == tls_context.maximum_version == ssl.TLSVersion.TLSv1_3
        and tls_context.keylog_filename is None
        and isinstance(fixture, str)
        and re.fullmatch(r"sha256:[a-f0-9]{64}", fixture),
        "preserved_verification_tls_and_fixture_required",
    )
    _check_delivery_certificate(tls_context, delivery.scope["endpoint"], delivery.scope["ca_pem"])
    client._pending_holder()
    client._absent_creation("secret")
    deployment.collect()
    resources.select_publisher()
    delivery_path = delivery._directory_path(preparation.binding)
    for location in (preparation.directory, delivery_path):
        location.parent.mkdir(mode=0o700, exist_ok=True)
        _private_directory(location.parent)
        location.mkdir(mode=0o700)
    stack.enter_context(delivery)
    delivery.prepare_grant()
    mailboxes = prepare_mailboxes(
        preparation.binding,
        resources.backend["bucket"],
        resources.account,
        resources.catalog.guard,
        delivery.s3,
        clock=resources.catalog.clock,
    )
    cache_guard()
    delivery.install_secret()
    delivery.dispatch()
    publisher = _wait_for_publisher(
        _PublisherObservation(delivery), preparation.catalog, delivery.checked_run()
    )
    budget = publisher.bootstrap_budget()
    resources.select()
    budget.remaining(publisher.scope)
    runner = PodStdioHoldingReader(
        preparation.binding,
        creation.plan.selected,
        client,
        preparation.catalog.guard,
        clock=preparation.catalog.clock,
    )
    sources = resources.sources(
        publisher,
        runner,
        PublicationRunReader(publisher.reader, str(REPOSITORY_ID)),
        RunnerDrainReader(client),
        deployment.selected,
        deployment.collect,
    )
    endpoint, ca = delivery.scope["endpoint"], delivery.scope["ca_pem"]
    reservation = None
    if preparation.recovery_parent is None:
        configuration = creation.prepare_secret(sources, endpoint, ca)
    else:
        configuration = creation.active_plan().configuration(sources, endpoint, ca)
        reservation = PreservedConfigurationReservation(preparation, sources, configuration, budget)
        budget.remaining(publisher.scope)
        reservation.reserve()
        preparation._configuration = reservation
        budget.remaining(publisher.scope)
    handoff = prepare_acknowledged_holder(
        stack=stack,
        client=client,
        preparation=preparation,
        resources=resources,
        sources=sources,
        configuration=configuration,
        attachment_options=attachment_options,
        tls_context=tls_context,
        preparation_budget=budget,
        **({"successor": reservation} if reservation is not None else {}),
    )
    return _verify_retained_writers(
        stack,
        handoff.operator,
        handoff.attachment,
        tls_context,
        delivery,
        resources,
        budget,
        fixture,
        mailboxes=mailboxes,
        cache_guard=cache_guard,
    )
