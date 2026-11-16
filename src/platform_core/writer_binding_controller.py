"""Trusted one-use composition; no CLI, owner approval or automatic retry."""

import ssl
from contextlib import ExitStack
from dataclasses import dataclass

from platform_core.deletion_inventory import checksum, require
from platform_core.unstarted_pod_custody import UnstartedPodCustody
from platform_core.unstarted_secret_reservation import UnstartedSecretReservation
from platform_core.writer_binding_successor import BindingPreparationSuccessor
from platform_core.writer_bootstrap import OriginalWriterOperator
from platform_core.writer_prepared_stream import PreparedHolderAttachment
from platform_core.writer_secret_release import PreparedSecretRelease
from platform_core.writer_sources import OriginalWriterResources


@dataclass(frozen=True, repr=False)
class BindingHolderPreparation:
    operator: OriginalWriterOperator
    attachment: PreparedHolderAttachment
    tls_context: ssl.SSLContext
    reservation: UnstartedSecretReservation


def prepare_binding_holder(
    *,
    stack,
    client,
    custody,
    preparation,
    resources,
    sources,
    configuration,
    expected_reservation_directory,
    attachment_options,
    tls_context,
    recovery=None,
    checkpoint=None,
):
    """Bind adapters before one separately reserved send; retain every failure.

    The caller must already own the reviewed window, empty successor directory
    and original native clients. This function never starts an attachment,
    dispatches a publisher, changes cache settings or admits a writer proof.
    """
    require(
        isinstance(stack, ExitStack)
        and type(custody) is UnstartedPodCustody
        and type(preparation) is BindingPreparationSuccessor
        and isinstance(resources, OriginalWriterResources)
        and resources.operator is None
        and resources.bundle is sources
        and resources.identity.selection is preparation.selection
        and resources.catalog is preparation.catalog
        and custody.creation is client.creation
        and sources.runner_holder.client is client
        and isinstance(tls_context, ssl.SSLContext)
        and tls_context.protocol == ssl.PROTOCOL_TLS_SERVER
        and tls_context.minimum_version == tls_context.maximum_version == ssl.TLSVersion.TLSv1_3
        and tls_context.keylog_filename is None,
        "writer_binding_controller_original_components",
    )
    require(checkpoint is None or callable(checkpoint), "writer_binding_controller_checkpoint")
    preparation.match_creation(custody.creation)
    preparation.match_sources(preparation.selection, preparation.catalog, sources)
    custody.observe()
    attachment = PreparedHolderAttachment(sources.runner_holder, startup=client.startup, **attachment_options)
    if recovery is None:
        reservation = UnstartedSecretReservation(custody, checksum(configuration))
    else:
        from platform_core.writer_unsent_binding import UnsentBindingRecovery, UnsentBindingSecretReservation

        require(type(recovery) is UnsentBindingRecovery, "writer_binding_controller_recovery_type")
        recovery.match(preparation, custody.creation)
        require(recovery.custody is custody, "writer_binding_controller_recovery_custody")
        recovery.match_sources(sources)
        reservation = UnsentBindingSecretReservation(recovery, checksum(configuration))
    require(
        reservation.directory == expected_reservation_directory, "writer_binding_controller_reservation_path"
    )
    reservation.reserve()
    handoff = PreparedSecretRelease(
        client, sources, configuration, preparation=preparation, successor=reservation
    ).reserve()
    operator = stack.enter_context(
        OriginalWriterOperator(
            preparation.selection,
            preparation.catalog,
            sources,
            create=True,
            startup=client.startup,
            continuation=preparation,
            pre_release=handoff,
        )
    )
    if checkpoint is not None:
        checkpoint("operator_assembled")
    resources.bind(operator)
    if checkpoint is not None:
        checkpoint("resources_bound_before_release")
    client.release_prepared_holder(handoff)
    return BindingHolderPreparation(operator, attachment, tls_context, reservation)


def prepare_binding_delivery(*args, recovery, **kwargs):
    """Select the exact retained branch; this creates no journal or remote job."""
    from platform_core.writer_unsent_binding import RecoveredBindingPublisherDelivery, UnsentBindingRecovery

    require(type(recovery) is UnsentBindingRecovery, "writer_binding_controller_recovery_type")
    recovery.current()
    return RecoveredBindingPublisherDelivery(*args, recovery=recovery, **kwargs)
