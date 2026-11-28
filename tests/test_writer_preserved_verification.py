"""Offline writer flow with provider operations replaced at their existing boundaries."""

import ssl
from contextlib import ExitStack
from types import SimpleNamespace

import pytest

from platform_core import writer_preserved_verification as verification
from platform_core.runner_contract import Rejected


@pytest.mark.parametrize("expired", [False, True])
def test_preserved_flow_uses_installed_pod_and_original_publisher_deadline(tmp_path, monkeypatch, expired):
    work = []
    selection = {"pod": {"name": "distinct"}}
    replacement = object()
    clock = object()
    catalog = SimpleNamespace(clock=clock, guard=object())
    identity = object()

    class Preparation:
        binding = {"action_id": "original"}
        directory = tmp_path / "operator"
        catalog = None

        def unprogressed(self):
            pass

        def match_creation(self, child):
            assert child is creation

    preparation = Preparation()
    preparation.catalog = catalog

    class Creation:
        plan = SimpleNamespace(selected=selection)
        replacement = None

        def prepare_secret(self, sources, endpoint, ca):
            assert sources.runner_holder.client is client
            assert sources.runner_holder.selected == selection
            assert endpoint == {"address": "127.0.0.1"} and ca == "fixture CA"
            work.append("configuration")
            return {"name": "distinct-secret"}

    creation = Creation()
    creation.replacement = replacement

    class Client:
        def _pending_holder(self):
            work.append("pending")

        def _absent_creation(self, kind):
            assert kind == "secret"
            work.append("absence")

    client = Client()
    client.creation, client.identity, client.authenticated = creation, identity, True
    client.startup = SimpleNamespace(state="prepared", preserved_replacement=replacement)
    client.release = SimpleNamespace(state="prepared")

    class Resources:
        operator = bundle = selected = None
        backend, account = {"bucket": "original"}, "original"
        identity = catalog = None

        def select_publisher(self):
            work.append("publisher_identity")

        def select(self):
            work.append("writer_targets")

        def sources(self, publisher, runner, *rest):
            return SimpleNamespace(publisher_holder=publisher, runner_holder=runner)

    resources = Resources()
    resources.catalog, resources.identity = catalog, identity

    class Deployment:
        selected = object()

        def collect(self):
            work.append("deployment")

    deployment = Deployment()
    deployment.client = client

    class Delivery:
        used = False
        scope = {"endpoint": {"address": "127.0.0.1"}, "ca_pem": "fixture CA", "source": "a" * 40}
        github = s3 = object()
        workflow_id = 7

        def _directory_path(self, binding):
            assert binding == preparation.binding
            return tmp_path / "delivery"

        def __enter__(self):
            work.append("journal")
            return self

        def __exit__(self, *args):
            return False

        def prepare_grant(self):
            work.append("grant")

        def install_secret(self):
            work.append("fetch_secret")

        def dispatch(self):
            work.append("dispatch")

        def checked_run(self):
            return 17

    delivery = Delivery()
    delivery.preparation, delivery.creation = preparation, creation

    class Clock:
        def remaining(self, scope):
            assert scope == "publisher"
            work.append("deadline")
            if expired:
                raise Rejected("fixture_publisher_expired")

    budget = Clock()
    publisher = SimpleNamespace(bootstrap_budget=lambda: budget, scope="publisher", reader=object())

    def wait_for_publisher(account, actual_catalog, run):
        assert actual_catalog is catalog and run == 17
        assert account._expected["run"]["workflow_id"] == 7
        assert work[-1] == "dispatch"
        return publisher

    def release(**kwargs):
        assert kwargs["configuration"] == {"name": "distinct-secret"}
        assert kwargs["preparation_budget"] is budget
        work.append("release")
        return SimpleNamespace(operator="operator", attachment="attachment")

    def verify(
        stack, operator, attachment, tls, current_delivery, current_resources, deadline, fixture, **kwargs
    ):
        assert current_delivery is delivery and current_resources is resources
        assert deadline is budget and operator == "operator" and attachment == "attachment"
        assert kwargs["mailboxes"] == "mailboxes"
        work.append("verify")
        return {"credential_samples": 4}

    doubles = {
        "OriginalKubernetesClient": Client,
        "OriginalWriterResources": Resources,
        "DeploymentWriterReader": Deployment,
        "PreservedPublisherDelivery": Delivery,
        "_check_delivery_certificate": lambda *_: work.append("tls"),
        "_private_directory": lambda _: None,
        "_wait_for_publisher": wait_for_publisher,
        "prepare_mailboxes": lambda *args, **kwargs: work.append("sign_mailboxes") or "mailboxes",
        "PodStdioHoldingReader": lambda binding, selected, client, *args, **kwargs: SimpleNamespace(
            selected=selected, client=client
        ),
        "PublicationRunReader": lambda *_: None,
        "RunnerDrainReader": lambda *_: None,
        "prepare_acknowledged_holder": release,
        "_verify_retained_writers": verify,
    }
    for name, fake in doubles.items():
        monkeypatch.setattr(verification, name, fake)
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = tls.maximum_version = ssl.TLSVersion.TLSv1_3
    with ExitStack() as stack:

        def run():
            return verification.verify_preserved_writers(
                stack,
                client,
                resources,
                deployment,
                delivery,
                attachment_options={},
                tls_context=tls,
                fixture="sha256:" + "b" * 64,
                cache_guard=lambda: work.append("cache_read"),
            )

        if expired:
            with pytest.raises(Rejected, match="fixture_publisher_expired"):
                run()
            assert "configuration" not in work and "release" not in work and "verify" not in work
        else:
            assert run() == {"credential_samples": 4}
            assert work[-4:] == ["deadline", "configuration", "release", "verify"]
    assert (
        work.index("tls") < work.index("sign_mailboxes") < work.index("fetch_secret") < work.index("dispatch")
    )


def test_startup_client_uses_installed_selection_and_checks_secret_absence(tmp_path, monkeypatch):
    from contextlib import contextmanager

    from platform_core import writer_acknowledged_native as native

    catalog, selection, replacement = object(), object(), object()
    creation = SimpleNamespace(plan=SimpleNamespace(selected=selection), replacement=replacement)
    prepared = SimpleNamespace(catalog=SimpleNamespace(guard=catalog), selection=object(), binding={})
    prepared.match_creation = lambda actual: actual is creation
    events = []

    class Client:
        selected_base_url = "https://fixture.invalid/"
        ca_hashes = ["fixture"]
        authenticated = True
        creation = None

        def __init__(self, *args, **kwargs):
            if kwargs:
                assert kwargs["catalog"] is prepared.catalog
                assert kwargs["creation"] is creation
                assert kwargs["startup"].selected is selection
                assert kwargs["release"] == (kwargs["startup"], 240)

        def __enter__(self):
            events.append("open client")
            return self

        def __exit__(self, *args):
            events.append("close client")

        def _current(self):
            events.append("check reader")

        def _pending_holder(self):
            events.append("read pending")

        def _absent_creation(self, kind):
            assert kind == "secret"
            events.append("read absence")

    reader = Client()
    reader.catalog = prepared.catalog
    reader.identity = SimpleNamespace(selection=prepared.selection)
    reader.reads = object()
    reader.aws = SimpleNamespace(path=tmp_path / "aws", digest="fixture")
    reader.config = SimpleNamespace(digest="fixture")
    reader.local_signing = True

    def budget(binding, selected, guard, *, preserved_replacement):
        assert binding == {} and guard is catalog and preserved_replacement is replacement
        return SimpleNamespace(selected=selected)

    @contextmanager
    def review(*args, installed, **kwargs):
        assert installed == "receipt pins"
        yield creation, prepared

    monkeypatch.setattr(native, "review_preserved_account", review)
    monkeypatch.setattr(verification, "OriginalKubernetesClient", Client)
    monkeypatch.setattr(verification, "HolderStartupBudget", budget)
    monkeypatch.setattr(verification, "HolderReleaseGate", lambda startup, *, seconds: (startup, seconds))
    with native.open_preserved_writer_account(
        None, None, None, None, reader=reader, installed="receipt pins"
    ) as (preparation, client):
        assert preparation is prepared and type(client) is Client
        assert events == ["check reader", "open client", "read pending", "read absence"]
    assert events[-1] == "close client"
