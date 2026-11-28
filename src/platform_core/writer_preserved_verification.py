"""Compose writer checks for a distinct installed successor under a separate live window."""

import re
import ssl

from platform_core.deletion_inventory import checksum, require
from platform_core.publication_closure import PublicationRunReader
from platform_core.runner_drain import RunnerDrainReader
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
    return client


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
    parent = preparation.directory.parent
    parent.mkdir(mode=0o700, exist_ok=True)
    _private_directory(parent)
    preparation.directory.mkdir(mode=0o700)
    delivery._directory_path(preparation.binding).mkdir(mode=0o700)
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
    configuration = creation.prepare_secret(sources, delivery.scope["endpoint"], delivery.scope["ca_pem"])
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
