"""Authenticate the retained runner and observe the bounded writer checks."""

import time

from platform_core.deletion_inventory import require
from platform_core.publisher_probe_handoff import OperatorPublisherProbes
from platform_core.runner_state_probe import OperatorRunnerStateProbe, RunnerStateControl
from platform_core.runner_state_sources import OriginalRunnerStateReader
from platform_core.writer_mailbox import MailboxPlan, S3MailboxSocket
from platform_core.writer_mailbox_signing import prepare_mailboxes
from platform_core.writer_runtime import OperatorHolderConnection
from platform_core.writer_startup_connection import prepared_runner_connection

SAMPLES = ("old", "later")
PUBLISHER_BARRIERS = ("identity", "repository")
PUBLISHER_OPERATIONS = (
    ("InitiateLayerUpload", "begin"),
    ("UploadLayerPart", "part"),
    ("CompleteLayerUpload", "complete"),
    ("PutImage", "manifest"),
)


def _verify_retained_writers(
    stack, operator, attachment, tls_context, delivery, resources, budget, fixture, *, cache_guard=None
):
    require(
        resources.operator is operator
        and operator.pre_release is not None
        and operator.pre_release._phase == "released"
        and operator.sources.runner_holder is attachment.reader
        and operator.pre_release.preparation_budget is budget
        and attachment.preparation_budget is budget
        and delivery.catalog is operator.catalog
        and delivery.binding == operator.binding
        and delivery.scope["owner"] == resources.account
        and delivery.scope["bucket"] == resources.backend["bucket"],
        "retained_verification_original_components",
    )
    publisher_scope = operator.sources.publisher_holder.scope
    budget.remaining(publisher_scope)
    stack.enter_context(attachment)
    runner = prepared_runner_connection(
        operator.remote, operator.observations, attachment, tls_context, operator=operator
    )
    stack.callback(runner.close)
    runner.open()
    budget.remaining(publisher_scope)
    mailboxes = prepare_mailboxes(
        operator.binding,
        resources.backend["bucket"],
        resources.account,
        operator.guard,
        delivery.s3,
        clock=operator.catalog.clock,
    )
    budget.remaining(publisher_scope)
    delivery.publish(operator, mailboxes.holder, preparation_budget=budget)
    relay = stack.enter_context(
        S3MailboxSocket(
            MailboxPlan(mailboxes.operator, operator.binding, "operator", clock=operator.catalog.clock)
        )
    )
    publisher = OperatorHolderConnection(
        operator.remote, operator.observations, "publisher", relay.connection, tls_context
    )
    stack.callback(publisher.close)
    publisher.open()

    def acquire_runner(sample):
        if cache_guard is not None:
            cache_guard()
        runner.acquire(sample)
        if cache_guard is not None:
            cache_guard()

    publisher.acquire("old")
    acquire_runner("old")

    state = OperatorRunnerStateProbe(
        runner, RunnerStateControl(operator.observations, OriginalRunnerStateReader(resources))
    )
    require(state.baseline()["outcome"] == "allowed", "retained_verification_state_baseline")
    probes = OperatorPublisherProbes(publisher, operator.probes)
    probes.prepare_layer("baseline", stage_part=True, complete=True)
    probes.prepare_manifest("baseline", fixture)
    require(
        probes.publish_baseline_manifest("baseline")["outcome"] == "allowed",
        "retained_verification_publisher_baseline",
    )
    for barrier in PUBLISHER_BARRIERS:
        for sample in SAMPLES:
            prefix = f"{barrier}-{sample}"
            probes.prepare_layer(prefix + "-part")
            probes.prepare_layer(prefix + "-complete", stage_part=True)
            probes.prepare_manifest(prefix + "-manifest", fixture)

    publisher_denials = 0
    for barrier in PUBLISHER_BARRIERS:
        require(operator.publisher.install(barrier) is True, "retained_verification_publisher_policy")
        time.sleep(10)
        if barrier == "identity":
            publisher.acquire("later")
        for sample in SAMPLES:
            for operation, suffix in PUBLISHER_OPERATIONS:
                result = probes.deny(operation, f"{barrier}-{sample}-{suffix}", sample=sample)
                require(result["outcome"] == "denied", "retained_verification_publisher_denial")
                publisher_denials += 1

    require(operator.runner.install() is True, "retained_verification_runner_policy")
    time.sleep(10)
    acquire_runner("later")
    for sample in SAMPLES:
        require(state.deny(sample)["outcome"] == "denied", "retained_verification_runner_denial")
    for holder in (publisher, runner):
        for sample in SAMPLES:
            holder.observe(sample)
    operator.barriers.observe()
    if cache_guard is not None:
        cache_guard()
    for holder in (publisher, runner):
        holder.finish()
    return {"credential_samples": 4, "publisher_denials": publisher_denials, "runner_state_denials": 2}
