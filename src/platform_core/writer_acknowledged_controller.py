"""Compose the separate acknowledged-state recovery before releasing its clock.

Trusted execution must first own a separately approved window and a new,
acknowledged Pending helper. Nothing here retires objects, retries a send,
changes the shared cache, dispatches jobs or admits writer proof.
"""

import ssl
from contextlib import ExitStack
from dataclasses import dataclass

from platform_core.deletion_inventory import require
from platform_core.writer_acknowledged_successor import AcknowledgedPreparationSuccessor
from platform_core.writer_bootstrap import OriginalWriterOperator
from platform_core.writer_prepared_stream import PreparedHolderAttachment
from platform_core.writer_preserved_launch import PreservedLaunchPreparation
from platform_core.writer_secret_release import PreparedSecretRelease
from platform_core.writer_sources import OriginalWriterResources


@dataclass(frozen=True, repr=False)
class AcknowledgedHolderPreparation:
    operator: OriginalWriterOperator
    attachment: PreparedHolderAttachment
    tls_context: ssl.SSLContext
    handoff: PreparedSecretRelease
    preparation_budget: object


def prepare_acknowledged_holder(
    *,
    stack,
    client,
    preparation,
    resources,
    sources,
    configuration,
    attachment_options,
    tls_context,
    checkpoint=None,
    preparation_budget=None,
    successor=None,
):
    require(
        isinstance(stack, ExitStack)
        and type(preparation) in {AcknowledgedPreparationSuccessor, PreservedLaunchPreparation}
        and isinstance(resources, OriginalWriterResources)
        and resources.operator is None
        and resources.bundle is sources
        and resources.identity.selection is preparation.selection
        and resources.catalog is preparation.catalog
        and sources.runner_holder.client is client
        and isinstance(tls_context, ssl.SSLContext)
        and tls_context.protocol == ssl.PROTOCOL_TLS_SERVER
        and tls_context.minimum_version == tls_context.maximum_version == ssl.TLSVersion.TLSv1_3
        and tls_context.keylog_filename is None,
        "writer_acknowledged_controller_original_components",
    )
    require(checkpoint is None or callable(checkpoint), "writer_acknowledged_controller_checkpoint")
    preparation.match_creation(client.creation)
    preparation.match_sources(preparation.selection, preparation.catalog, sources)
    require(
        (successor is not None)
        == (type(preparation) is PreservedLaunchPreparation and preparation.recovery_parent is not None),
        "writer_acknowledged_controller_recovery_reservation",
    )
    require(
        (preparation_budget is not None) == (type(preparation) is PreservedLaunchPreparation),
        "writer_acknowledged_controller_original_budget",
    )
    if preparation_budget is None:
        preparation_budget = sources.publisher_holder.bootstrap_budget()
    else:
        preparation_budget.remaining(sources.publisher_holder.scope)
    attachment = PreparedHolderAttachment(
        sources.runner_holder,
        startup=client.startup,
        **attachment_options,
    )
    handoff = PreparedSecretRelease(
        client,
        sources,
        configuration,
        preparation=preparation,
        preparation_budget=preparation_budget,
        **({"successor": successor} if successor is not None else {}),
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
    return AcknowledgedHolderPreparation(operator, attachment, tls_context, handoff, preparation_budget)
