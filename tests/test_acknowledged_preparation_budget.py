"""Offline composition contract; real deadline and simulated construction edges."""

import ssl
import threading
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from platform_core import writer_acknowledged_controller as controller
from platform_core.runner_contract import Rejected
from platform_core.writer_bootstrap_deadline import PublisherBootstrapDeadline
from platform_core.writer_secret_release import PreparedSecretRelease


@pytest.mark.parametrize("fault", [None, "expired", "operator"])
def test_acknowledged_path_carries_one_original_budget_to_reservation_and_attachment(monkeypatch, fault):
    calls = []
    now = [datetime(2026, 11, 21, 18, 0, tzinfo=UTC)]
    budget = PublisherBootstrapDeadline("a" * 64, now[0].isoformat(), lambda: now[0], monotonic=lambda: 0.0)
    client = SimpleNamespace(startup=object())

    def release(value):
        calls.append("release")

    client.release_prepared_holder = release
    sources = SimpleNamespace(runner_holder=SimpleNamespace(client=client))

    def original_budget():
        calls.append("budget")
        return budget

    sources.publisher_holder = SimpleNamespace(bootstrap_budget=original_budget)

    class Preparation:
        selection = object()
        catalog = object()

        def match_creation(self, value):
            calls.append("creation")

        def match_sources(self, *args):
            calls.append("sources")

    cap = Preparation()
    client.creation = object()

    class Resources:
        operator = None
        bundle = sources
        identity = SimpleNamespace(selection=cap.selection)
        catalog = cap.catalog

        def bind(self, value):
            calls.append("bind")

    class Attachment:
        def __init__(self, reader, *, startup, preparation_budget, **options):
            assert preparation_budget is budget and reader is sources.runner_holder
            calls.append("attachment")

    class Release:
        def __init__(self, *args, preparation, preparation_budget):
            assert preparation is cap and preparation_budget is budget

        def reserve(self):
            calls.append("reserve")
            if fault == "expired":
                now[0] += timedelta(seconds=121)
            budget.remaining("a" * 64)
            return self

    class Operator:
        def __init__(self, *args, pre_release, **kwargs):
            self.handoff = pre_release

        def __enter__(self):
            calls.append("operator")
            if fault == "operator":
                raise RuntimeError("simulated local failure")
            return self

        def __exit__(self, *args):
            calls.append("close")

    for name, value in dict(
        AcknowledgedPreparationSuccessor=Preparation,
        OriginalWriterResources=Resources,
        PreparedHolderAttachment=Attachment,
        PreparedSecretRelease=Release,
        OriginalWriterOperator=Operator,
    ).items():
        monkeypatch.setattr(controller, name, value)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = tls.maximum_version = ssl.TLSVersion.TLSv1_3
    with ExitStack() as stack:
        args = dict(
            stack=stack,
            client=client,
            preparation=cap,
            resources=Resources(),
            sources=sources,
            configuration={},
            attachment_options={},
            tls_context=tls,
            checkpoint=calls.append,
        )
        if fault:
            with pytest.raises(Rejected if fault == "expired" else RuntimeError):
                controller.prepare_acknowledged_holder(**args)
            assert "release" not in calls and "bind" not in calls
        else:
            result = controller.prepare_acknowledged_holder(**args)
            assert result.preparation_budget is budget
            assert calls == [
                "creation",
                "sources",
                "budget",
                "attachment",
                "reserve",
                "operator",
                "operator_assembled",
                "bind",
                "resources_bound_before_release",
                "release",
            ]
    assert calls.count("reserve") == 1


def test_expired_publisher_cannot_authorize_configuration_at_the_request_boundary():
    now = datetime(2026, 11, 21, 18, 0, tzinfo=UTC)
    tick = [0.0]
    budget = PublisherBootstrapDeadline("a" * 64, now.isoformat(), lambda: now, monotonic=lambda: tick[0])
    release = object.__new__(PreparedSecretRelease)
    release._mutex = threading.RLock()
    release.client = object()
    release._phase, release._authorized, release._body = "sending", False, {"fixture": True}
    release.startup, release.release = SimpleNamespace(state="prepared"), SimpleNamespace(state="waiting")
    release.sources = SimpleNamespace(publisher_holder=SimpleNamespace(scope=budget.selection_scope))
    release.preparation_budget = release._original_preparation_budget = budget
    release._current = lambda: {"dispatched": True, "send_claimed": True, "acknowledged": None}
    tick[0] = 120.0
    with pytest.raises(Rejected, match="publisher_bootstrap_preparation_expired"):
        release._authorize(release.client, release._body)
    assert release._authorized is False
