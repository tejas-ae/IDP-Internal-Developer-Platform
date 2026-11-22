from contextlib import ExitStack, nullcontext
from types import SimpleNamespace

import pytest

from platform_core import writer_retained_verification as verification
from platform_core.runner_contract import Rejected


@pytest.mark.parametrize(
    "fault",
    [
        None,
        "runner_authentication",
        "bootstrap_deadline",
        "bootstrap_reply",
        "baseline",
        "unexpected_allow",
        "cache_reuse",
        "cache_drift",
        "cache_guard_ok",
    ],
)
def test_writer_verification_uses_the_original_staged_order_and_fails_closed(monkeypatch, fault):
    calls = []
    fixture = "sha256:" + "a" * 64
    proof = object()
    runner_reader = object()
    tls = object()

    def deadline(scope):
        assert scope == "publisher"
        if fault == "bootstrap_deadline" and calls[-1:] == ["runner:open"]:
            raise Rejected("publisher_bootstrap_preparation_expired")

    budget = SimpleNamespace(remaining=deadline)
    attachment = nullcontext()
    attachment.reader, attachment.preparation_budget = runner_reader, budget
    operator = SimpleNamespace(
        binding={"fixture": True},
        catalog=SimpleNamespace(clock=object()),
        pre_release=SimpleNamespace(_phase="released", preparation_budget=budget),
        sources=SimpleNamespace(
            runner_holder=runner_reader, publisher_holder=SimpleNamespace(scope="publisher")
        ),
        remote=object(),
        observations=object(),
        probes=proof,
        guard=object(),
        publisher=SimpleNamespace(install=lambda barrier: calls.append("policy:" + barrier) or True),
        runner=SimpleNamespace(install=lambda: calls.append("policy:runner") or True),
        barriers=SimpleNamespace(observe=lambda: calls.append("barriers:observe")),
    )
    resources = SimpleNamespace(
        operator=operator, backend={"bucket": "fixture-bucket"}, account="fixture-account"
    )
    delivery = SimpleNamespace(
        catalog=operator.catalog,
        binding=operator.binding,
        s3=object(),
        scope={"bucket": "fixture-bucket", "owner": "fixture-account"},
    )

    def publish(selected, mailbox, *, preparation_budget):
        assert selected is operator and mailbox == "holder-box" and preparation_budget is budget
        calls.append("bootstrap:publish")
        if fault == "bootstrap_reply":
            raise TimeoutError("simulated lost bootstrap reply")

    delivery.publish = publish

    class Connection:
        def __init__(self, kind):
            self.kind = kind

        def open(self):
            calls.append(self.kind + ":open")
            if self.kind == "runner" and fault == "runner_authentication":
                raise Rejected("holder_runtime_open_unresolved_no_retry")

        def acquire(self, sample):
            calls.append(f"{self.kind}:acquire:{sample}")
            if self.kind == "runner" and sample == "later" and fault == "cache_reuse":
                raise Rejected("writer_acquisition_previous_or_cached_session")

        def observe(self, sample):
            calls.append(f"{self.kind}:observe:{sample}")

        def finish(self):
            calls.append(self.kind + ":finish")

        def close(self):
            calls.append(self.kind + ":close")

    def connect_runner(remote, journal, attached, context, *, operator):
        assert remote is operator.remote and journal is operator.observations
        assert attached is attachment and context is tls
        return Connection("runner")

    def connect_publisher(remote, journal, kind, socket, context):
        assert (remote, journal, kind, socket, context) == (
            operator.remote,
            operator.observations,
            "publisher",
            proof,
            tls,
        )
        return Connection("publisher")

    def prepare(binding, bucket, account, guard, s3, *, clock):
        assert (binding, bucket, account) == (operator.binding, "fixture-bucket", "fixture-account")
        assert (guard, s3, clock) == (operator.guard, delivery.s3, operator.catalog.clock)
        calls.append("bootstrap:presign")
        return SimpleNamespace(holder="holder-box", operator="operator-box")

    def relay(plan):
        assert plan == ("operator-box", operator.binding, "operator")
        return nullcontext(SimpleNamespace(connection=proof))

    class State:
        def __init__(self, runner, control):
            assert runner.kind == "runner" and control == (operator.observations, resources)

        def baseline(self):
            calls.append("state:baseline")
            return {"outcome": "denied" if fault == "baseline" else "allowed"}

        def deny(self, sample):
            calls.append("state:deny:" + sample)
            return {"outcome": "denied"}

    class PublisherProbes:
        def __init__(self, conn, journal):
            assert conn.kind == "publisher" and journal is proof

        def prepare_layer(self, name, **flags):
            calls.append(("prepare_layer", name, flags))

        def prepare_manifest(self, name, digest):
            assert digest == fixture
            calls.append(("prepare_manifest", name))

        def publish_baseline_manifest(self, name):
            assert name == "baseline"
            calls.append("registry:baseline")
            return {"outcome": "allowed"}

        def deny(self, operation, name, *, sample):
            calls.append(("deny", operation, name, sample))
            return {"outcome": "allowed" if fault == "unexpected_allow" else "denied"}

    overrides = {
        "prepared_runner_connection": connect_runner,
        "OperatorHolderConnection": connect_publisher,
        "prepare_mailboxes": prepare,
        "MailboxPlan": lambda *new, **kwargs: new,
        "S3MailboxSocket": relay,
        "OperatorRunnerStateProbe": State,
        "OriginalRunnerStateReader": lambda owner: owner,
        "RunnerStateControl": lambda journal, reader: (journal, reader),
        "OperatorPublisherProbes": PublisherProbes,
        "time": SimpleNamespace(sleep=lambda seconds: calls.append(("wait", seconds))),
    }
    for name, implementation in overrides.items():
        monkeypatch.setattr(verification, name, implementation)

    def cache_guard():
        calls.append("cache:check")
        if fault == "cache_drift" and calls[-2] == "runner:acquire:later":
            raise Rejected("retained_cache_owned_apply_drifted")

    with ExitStack() as stack:
        args = (stack, operator, attachment, tls, delivery, resources, budget, fixture)
        kwargs = {"cache_guard": cache_guard} if fault in {"cache_drift", "cache_guard_ok"} else {}
        if fault in {None, "cache_guard_ok"}:
            result = verification._verify_retained_writers(*args, **kwargs)
            assert result == {"credential_samples": 4, "publisher_denials": 16, "runner_state_denials": 2}
        else:
            with pytest.raises((Rejected, TimeoutError)):
                verification._verify_retained_writers(*args, **kwargs)

    if fault in {"runner_authentication", "bootstrap_deadline"}:
        assert calls == ["runner:open", "runner:close"]
    elif fault == "bootstrap_reply":
        assert calls == ["runner:open", "bootstrap:presign", "bootstrap:publish", "runner:close"]
    elif fault == "baseline":
        assert "policy:identity" not in calls
    elif fault == "unexpected_allow":
        assert "policy:identity" in calls and "policy:repository" not in calls
        assert len([event for event in calls if isinstance(event, tuple) and event[0] == "deny"]) == 1
    elif fault in {"cache_drift", "cache_guard_ok"}:
        for sample in ("old", "later"):
            index = calls.index(f"runner:acquire:{sample}")
            assert calls[index - 1] == calls[index + 1] == "cache:check"
        if fault == "cache_guard_ok":
            assert calls[calls.index("barriers:observe") + 1] == "cache:check"
        else:
            assert "state:deny:old" not in calls and "barriers:observe" not in calls
    elif fault == "cache_reuse":
        assert "policy:runner" in calls and "state:deny:old" not in calls and "barriers:observe" not in calls
    else:
        assert calls[:7] == [
            "runner:open",
            "bootstrap:presign",
            "bootstrap:publish",
            "publisher:open",
            "publisher:acquire:old",
            "runner:acquire:old",
            "state:baseline",
        ]
        assert (
            calls.index("registry:baseline")
            < calls.index("policy:identity")
            < calls.index("publisher:acquire:later")
        )
        assert len([event for event in calls if isinstance(event, tuple) and event[0] == "deny"]) == 16
        assert calls[-11:] == [
            "state:deny:old",
            "state:deny:later",
            "publisher:observe:old",
            "publisher:observe:later",
            "runner:observe:old",
            "runner:observe:later",
            "barriers:observe",
            "publisher:finish",
            "runner:finish",
            "publisher:close",
            "runner:close",
        ]
