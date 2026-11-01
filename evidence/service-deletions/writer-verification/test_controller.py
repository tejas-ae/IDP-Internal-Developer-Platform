"""Isolated stop/restore checks for the one-shot operational recovery controller."""

import importlib.util
import json
from contextlib import contextmanager
from pathlib import Path

import pytest

from platform_core.deletion_inventory import checksum


@pytest.fixture
def case(tmp_path, monkeypatch):
    here = Path(__file__).with_name("live-window.py")
    spec = importlib.util.spec_from_file_location("recovery_window_under_test", here)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    window, cache = tmp_path / "window", tmp_path / "cache"
    window.mkdir(mode=0o700)
    cache.mkdir(mode=0o700)
    for name, value in [("ROOT", tmp_path), ("FOLDER", window), ("CACHE", cache)]:
        monkeypatch.setattr(m, name, value)
    binding = {"retained": "test-original"}
    parent = tmp_path / ".local/cloud/writer-delivery" / checksum(binding) / "delivery.json"
    parent.parent.mkdir(parents=True, mode=0o700)
    parent.write_bytes(b"unchanged-original-record\n")
    continuation_base = tmp_path / ".local/cloud/writer-delivery-continuations"
    continuation_base.mkdir(parents=True, mode=0o700)
    (continuation_base / checksum(binding)).mkdir(mode=0o700)
    retained_parents = [{"sha256": m.digest(parent)}]
    for index, prior in enumerate(m.parent_paths(binding)[1:]):
        prior.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        prior.write_bytes(f"unchanged-prior-recovery-record-{index}\n".encode())
        retained_parents.append({"sha256": m.digest(prior)})
    scope = {
        "retained_parents": retained_parents,
        "binding": binding,
        "recovery_parent": {"sha256": m.digest(parent)},
        "cache_scope_sha256": "a" * 64,
        "cache_controller_sha256": "b" * 64,
    }
    approval = {
        "scope_sha256": checksum(scope),
        "controller_sha256": m.digest(m.HERE),
        "explicit_owner_approval": True,
    }
    calls = []

    @contextmanager
    def stopped():
        calls.append("original")
        raise RuntimeError("isolated_native_gate_stop")
        yield

    monkeypatch.setattr(m, "original", stopped)

    def cache_step(stage):
        calls.append(stage)
        if stage == "apply":
            m.durable_save(cache / "execution.json", {"stages": {"apply": {"result": "verified"}}})
        else:
            row = json.loads((cache / "execution.json").read_bytes())
            row["stages"]["restore"] = {"result": "verified"}
            m.durable_save(cache / "execution.json", row)

    monkeypatch.setattr(m, "cache", cache_step)
    return m, scope, approval, calls, parent


def test_native_stop_restores_verified_apply_and_preserves_parent(case):
    m, s, a, c, p = case
    before = p.read_bytes()
    with pytest.raises(RuntimeError, match="isolated_native_gate_stop"):
        m.run(s, a)
    assert c == ["apply", "original", "restore"] and p.read_bytes() == before
    assert json.loads((m.FOLDER / "window-execution.json").read_bytes())["state"] == "stopped_requires_review"
    assert json.loads((m.CACHE / "approval.json").read_bytes()) == {
        "scope_sha256": s["cache_scope_sha256"],
        "controller_sha256": s["cache_controller_sha256"],
        "approved_operations": ["apply", "restore"],
        "explicit_owner_approval": True,
    }


def test_consumed_window_is_never_replayed(case):
    m, s, a, c, p = case
    with pytest.raises(RuntimeError):
        m.run(s, a)
    first = list(c)
    with pytest.raises(AssertionError):
        m.run(s, a)
    assert c == first


@pytest.mark.parametrize("result", [None, "returned", "dispatched"])
def test_uncertain_apply_is_retained_without_restore_or_retry(case, monkeypatch, result):
    m, s, a, c, p = case

    def uncertain(stage):
        c.append(stage)
        m.durable_save(
            m.CACHE / "execution.json", {"stages": {"apply": {"result": result, "send_claimed": True}}}
        )
        raise RuntimeError("unknown_provider_reply")

    monkeypatch.setattr(m, "cache", uncertain)
    with pytest.raises(RuntimeError, match="unknown_provider_reply"):
        m.run(s, a)
    assert c == ["apply"]
    row = json.loads((m.CACHE / "execution.json").read_bytes())
    assert row["stages"]["apply"]["send_claimed"] and "restore" not in row["stages"]


def test_parent_change_does_not_skip_cache_restoration(case, monkeypatch):
    m, s, a, c, p = case

    @contextmanager
    def changed():
        p.write_bytes(b"changed-under-test\n")
        raise RuntimeError("isolated_native_gate_stop")
        yield

    monkeypatch.setattr(m, "original", changed)
    with pytest.raises(AssertionError, match="original_delivery_changed"):
        m.run(s, a)
    assert c == ["apply", "restore"]


def test_uncertain_restore_is_not_resent(case, monkeypatch):
    m, s, a, c, p = case

    def interrupted(stage):
        c.append(stage)
        if stage == "apply":
            m.durable_save(m.CACHE / "execution.json", {"stages": {"apply": {"result": "verified"}}})
        else:
            m.durable_save(
                m.CACHE / "execution.json",
                {
                    "stages": {
                        "apply": {"result": "verified"},
                        "restore": {"send_claimed": True, "result": "returned"},
                    }
                },
            )
            raise RuntimeError("restore_requires_review")

    monkeypatch.setattr(m, "cache", interrupted)
    with pytest.raises(RuntimeError, match="restore_requires_review"):
        m.run(s, a)
    assert c == ["apply", "original", "restore"]
    with pytest.raises(AssertionError):
        m.run(s, a)
    assert c == ["apply", "original", "restore"]


def test_unapproved_controller_makes_no_claim_or_cache_request(case):
    m, s, a, c, p = case
    a["explicit_owner_approval"] = False
    with pytest.raises(AssertionError):
        m.run(s, a)
    assert c == [] and list(m.FOLDER.iterdir()) == [] and list(m.CACHE.iterdir()) == []


def test_existing_cache_approval_is_not_reused(case):
    m, s, a, c, p = case
    m.durable_save(m.CACHE / "approval.json", a)
    with pytest.raises(AssertionError):
        m.run(s, a)
    assert c == [] and not (m.FOLDER / "window-execution.json").exists()


@pytest.mark.parametrize("mutation", ["history", "permissions", "symlink", "child"])
def test_progressed_or_untrusted_history_is_rejected(case, mutation):
    m, s, a, c, p = case
    directory = m.ROOT / ".local/cloud/writer-actions" / checksum(s["binding"])
    directory.mkdir(parents=True, mode=0o700)
    m.empty_history(s["binding"])
    if mutation == "history":
        (directory / "remote.json").write_text("{}")
    elif mutation == "permissions":
        directory.chmod(0o755)
    elif mutation == "symlink":
        directory.rename(directory.with_name("retained-original"))
        directory.symlink_to(directory.with_name("retained-original"), target_is_directory=True)
    else:
        child = m.continuation_directory(s["binding"])
        child.mkdir(parents=True, mode=0o700)
    with pytest.raises(AssertionError):
        m.empty_history(s["binding"])


def test_run_read_uses_only_two_pinned_get_targets(case):
    m, s, a, c, p = case

    class Reader:
        def _run(self, args):
            c.append(args)
            return b'{"id":41225625475}'

    assert m.checked_run(Reader(), 41225625475) == {"id": 41225625475}
    assert c == [
        [
            "api",
            "--method",
            "GET",
            f"repos/{m.REPOSITORY}/actions/runs/41225625475",
            "--hostname",
            "github.com",
        ]
    ]
    with pytest.raises(AssertionError):
        m.checked_run(Reader(), 1)
    assert len(c) == 1


def test_publication_factory_uses_the_real_decimal_string_contract(case):
    m, s, a, calls, parent = case
    reader = m.publication_reader()
    assert reader.reader.repository == m.REPOSITORY
    assert reader.repository_id == str(m.REPOSITORY_ID)
    assert isinstance(reader.repository_id, str) and calls == []


def test_original_integer_call_is_still_rejected_by_strict_api(case):
    m, s, a, calls, parent = case
    from platform_core.runner_contract import Rejected

    with pytest.raises(Rejected, match="publication_closure_reader_scope"):
        m.PublicationRunReader(m.GithubReader(m.REPOSITORY), m.REPOSITORY_ID)
    assert calls == []


def test_publication_contract_is_checked_before_native_preflight(case, monkeypatch):
    m, s, a, calls, parent = case
    from platform_core.runner_contract import Rejected

    # Restore the actual preflight instead of the isolated stop installed by case.
    spec = importlib.util.spec_from_file_location("actual_recovery_preflight", m.HERE)
    actual = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(actual)
    monkeypatch.setattr(actual, "REPOSITORY", "foreign/repository")

    def unexpected_read(name):
        calls.append(name)
        raise AssertionError("native_read_before_reader_contract")

    monkeypatch.setattr(actual, "read", unexpected_read)
    with pytest.raises(Rejected, match="untrusted_build_repository"):
        with actual.original():
            raise AssertionError("unexpected_live_context")
    assert calls == []


def test_failed_recovery_change_does_not_skip_restoration(case, monkeypatch):
    m, s, a, calls, parent = case

    @contextmanager
    def changed():
        m.parent_paths(s["binding"])[1].write_bytes(b"changed-prior-under-test\n")
        raise RuntimeError("isolated_native_gate_stop")
        yield

    monkeypatch.setattr(m, "original", changed)
    with pytest.raises(AssertionError, match="recovery_delivery_changed"):
        m.run(s, a)
    assert calls == ["apply", "restore"]


def test_complete_controller_call_sequence_uses_real_api_signatures(case, monkeypatch):
    """Exercise the whole controller; every provider/holder operation is a spec-bound spy."""
    from contextlib import ExitStack
    from datetime import UTC, datetime
    from types import SimpleNamespace
    from unittest.mock import call, create_autospec

    from platform_core.ecr_probe_journal import EcrProbeJournal
    from platform_core.publication_action import ActionPublicationFence
    from platform_core.runner_fence import RunnerFence
    from platform_core.writer_barriers import WriterBarriers
    from platform_core.writer_messages import HolderObservationJournal
    from platform_core.writer_remote import RemoteWriterAcquisitions

    m, scope, approval, events, parent = case
    previous_binding_hash = m.checksum(scope["binding"])
    scope["binding"]["service_id"] = "11111111-1111-4111-8111-111111111111"
    binding_hash = m.checksum(scope["binding"])
    for kind in ("writer-delivery", "writer-delivery-recovery", "writer-delivery-continuations"):
        base = m.ROOT / ".local/cloud" / kind
        if (base / previous_binding_hash).exists():
            (base / previous_binding_hash).rename(base / binding_hash)
    operator_dir = m.ROOT / ".local/cloud/writer-actions" / binding_hash
    operator_dir.mkdir(parents=True, mode=0o700)
    (m.FOLDER / "tls").mkdir(mode=0o700)
    ca = "simulated-public-ca"
    (m.FOLDER / "tls/ca.pem").write_text(ca)
    scope.update(
        recovery_chain=list(m.RECOVERY_CHAIN),
        resource_targets={"test": "original-resources"},
        workflow_id=123,
        fixture_manifest_digest="sha256:" + "a" * 64,
    )
    approval["scope_sha256"] = m.checksum(scope)
    binding = scope["binding"]
    endpoint = {"address": "127.0.0.1", "port": 19545, "server_name": "test.internal"}
    catalog = SimpleNamespace(
        binding=binding,
        clock=lambda: datetime.now(UTC),
        guard=lambda current: {"execution": {"plan": {"ownership": {"branch": "service-test"}}}},
    )

    def instance(cls):
        result = create_autospec(cls, instance=True)
        if hasattr(result, "__enter__"):
            result.__enter__.return_value = result
            result.__exit__.return_value = False
        return result

    def replace_constructor(name, result):
        constructor = create_autospec(getattr(m, name), return_value=result)
        monkeypatch.setattr(m, name, constructor)
        return constructor

    # Autospec follows the production decorators' __wrapped__ metadata, so the
    # actual three-argument prepare_secret contract is enforced here.
    creation = instance(m.HolderCreationJournal)
    secret = {"apiVersion": "v1", "kind": "Secret", "metadata": {"name": "simulated-profile"}}
    creation.prepare_secret.return_value = secret
    active = instance(m.RunnerHolderPod)
    active.namespace = "idp-run-" + binding["service_id"].replace("-", "")
    active.name = "writer-holder-test"
    active.selected = {"pod": {"uid": "22222222-2222-4222-8222-222222222222"}}
    budget = instance(m.HolderStartupBudget)
    budget.remaining.return_value = 60
    budget.state = "simulated-authenticated"
    client = instance(m.OriginalKubernetesClient)

    def native_response(path):
        body = (
            {
                "apiVersion": "argoproj.io/v1alpha1",
                "kind": "Application",
                "metadata": {
                    "name": m.service_name(binding["service_id"]),
                    "namespace": "argocd",
                    "uid": "33333333-3333-4333-8333-333333333333",
                    "creationTimestamp": "2026-10-01T00:00:00Z",
                    "resourceVersion": "1",
                },
                "spec": {"source": {"targetRevision": "service-test"}},
            }
            if "/applications/" in path
            else {"status": {"phase": "Running"}}
        )
        return SimpleNamespace(status_code=200, json=lambda: body)

    client.get.side_effect = native_response
    resources = instance(m.OriginalWriterResources)
    resources.select.return_value = scope["resource_targets"]
    sources = object()
    resources.sources.return_value = sources
    resources.backend = {"bucket": "idp-state-abcdefghijklmnop"}
    resources.account = "111122223333"
    replace_constructor("OriginalWriterResources", resources)
    delivery = instance(m.RecoveredPublisherDelivery)
    delivery.dispatch.return_value = {"workflow_run_id": 126}
    replace_constructor("RecoveredPublisherDelivery", delivery)
    publisher = instance(m.GithubHoldingReader)
    publisher.selected = {"job_id": 456}
    waiting = create_autospec(m.wait_for_job, return_value=publisher)
    monkeypatch.setattr(m, "wait_for_job", waiting)
    runner = instance(m.PodStdioHoldingReader)
    replace_constructor("PodStdioHoldingReader", runner)
    deployment = instance(m.DeploymentWriterReader)
    replace_constructor("DeploymentWriterReader", deployment)
    operator = instance(m.OriginalWriterOperator)
    operator.remote = instance(RemoteWriterAcquisitions)
    operator.remote.read.return_value = {"simulated": True}
    operator.observations = instance(HolderObservationJournal)
    operator.observations._load.return_value = {"simulated": True}
    operator.probes = instance(EcrProbeJournal)
    operator.probes._load.return_value = {"simulated": True}
    operator.publisher = instance(ActionPublicationFence)
    operator.publisher.install.return_value = True
    operator.runner = instance(RunnerFence)
    operator.runner.install.return_value = True
    operator.barriers = instance(WriterBarriers)
    operator.barriers.observe.return_value = {"simulated": True}
    replace_constructor("OriginalWriterOperator", operator)
    attachment = instance(m.KubectlHolderAttachment)
    attachment.connection = object()
    replace_constructor("KubectlHolderAttachment", attachment)
    relay = instance(m.S3MailboxSocket)
    relay.connection = object()
    replace_constructor("S3MailboxSocket", relay)
    runner_connection = instance(m.OperatorHolderConnection)
    publisher_connection = instance(m.OperatorHolderConnection)
    connection_constructor = create_autospec(
        m.OperatorHolderConnection, side_effect=[runner_connection, publisher_connection]
    )
    monkeypatch.setattr(m, "OperatorHolderConnection", connection_constructor)
    state = instance(m.OperatorRunnerStateProbe)
    replace_constructor("OperatorRunnerStateProbe", state)
    state_control = instance(m.RunnerStateControl)
    replace_constructor("RunnerStateControl", state_control)
    state_reader = instance(m.OriginalRunnerStateReader)
    replace_constructor("OriginalRunnerStateReader", state_reader)
    probes = instance(m.OperatorPublisherProbes)
    replace_constructor("OperatorPublisherProbes", probes)
    pair = SimpleNamespace(operator={"simulated": "operator"}, holder={"simulated": "holder"})
    signing = create_autospec(m.prepare_mailboxes, return_value=pair)
    monkeypatch.setattr(m, "prepare_mailboxes", signing)
    plan = instance(m.MailboxPlan)
    replace_constructor("MailboxPlan", plan)
    monkeypatch.setattr(m, "server_context", lambda: object())
    monkeypatch.setattr(m.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(
        m.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0, stdout="b" * 40 + "\trefs/heads/service-test\n"
        ),
    )
    publications = m.publication_reader()
    identity = SimpleNamespace(
        foundation={"state_bucket_name": resources.backend["bucket"]},
        context={"account_id": resources.account},
    )

    @contextmanager
    def prepared():
        with ExitStack() as stack:
            yield {
                "scope": scope,
                "catalog": catalog,
                "selection": object(),
                "stack": stack,
                "creation": creation,
                "active": active,
                "budget": budget,
                "client": client,
                "github": object(),
                "reads": SimpleNamespace(clients={"s3": object()}),
                "identity": identity,
                "source": "a" * 40,
                "publications": publications,
                "tls": {"endpoint": endpoint},
                "tools": {"aws": Path("/simulated/aws"), "kubectl": Path("/simulated/kubectl")},
                "installed": {
                    "aws_binary_sha256": "a" * 64,
                    "kubectl_binary_sha256": "b" * 64,
                    "kubeconfig_sha256": "c" * 64,
                },
            }

    monkeypatch.setattr(m, "original", prepared)
    milestones = []
    underlying_cache = m.cache

    def cache_transition(stage):
        milestones.append(stage)
        return underlying_cache(stage)

    monkeypatch.setattr(m, "cache", cache_transition)

    def prepared_secret(*args):
        milestones.append("prepare_secret")
        return secret

    creation.prepare_secret.side_effect = prepared_secret
    client.create_holder.side_effect = lambda *args: milestones.append("create_secret")
    runner_connection.open.side_effect = lambda: milestones.append("runner_auth")
    delivery.publish.side_effect = lambda *args: milestones.append("publish_profile")
    publisher_connection.open.side_effect = lambda: milestones.append("publisher_auth")
    state.baseline.side_effect = lambda: milestones.append("state_baseline")
    probes.publish_baseline_manifest.side_effect = lambda name: milestones.append("ecr_baseline")

    def publication_policy(kind):
        milestones.append("policy_" + kind)
        return True

    operator.publisher.install.side_effect = publication_policy

    def runner_policy():
        milestones.append("policy_runner")
        return True

    operator.runner.install.side_effect = runner_policy
    state.deny.side_effect = lambda sample: milestones.append("state_deny_" + sample)

    def observed_barriers():
        milestones.append("barriers_observed")
        return {"simulated": True}

    operator.barriers.observe.side_effect = observed_barriers
    publisher_connection.finish.side_effect = lambda: milestones.append("finish_publisher")
    runner_connection.finish.side_effect = lambda: milestones.append("finish_runner")
    m.run(scope, approval)
    assert milestones == [
        "apply",
        "prepare_secret",
        "create_secret",
        "runner_auth",
        "publish_profile",
        "publisher_auth",
        "state_baseline",
        "ecr_baseline",
        "policy_identity",
        "policy_repository",
        "policy_runner",
        "state_deny_old",
        "state_deny_later",
        "barriers_observed",
        "finish_publisher",
        "finish_runner",
        "restore",
    ]
    creation.prepare_secret.assert_called_once_with(sources, endpoint, ca)
    active.configuration.assert_not_called()
    client.create_holder.assert_called_once_with("secret", secret)
    delivery.publish.assert_called_once_with(operator, pair.holder)
    assert operator.publisher.install.call_args_list == [call("identity"), call("repository")]
    operator.runner.install.assert_called_once_with()
    state.baseline.assert_called_once_with()
    assert state.deny.call_args_list == [call("old"), call("later")]
    assert probes.deny.call_count == 16
    for connection in (runner_connection, publisher_connection):
        assert connection.acquire.call_args_list == [call("old"), call("later")]
        assert connection.observe.call_args_list == [call("old"), call("later")]
        connection.finish.assert_called_once_with()
    assert events == ["apply", "restore"]
    assert json.loads((m.FOLDER / "window-execution.json").read_bytes())["state"] == "verified"
    assert json.loads((m.FOLDER / "window-result.json").read_bytes())["resource_deletions"] == 0


def test_latest_retained_parent_change_does_not_skip_restoration(case, monkeypatch):
    m, scope, approval, calls, parent = case

    @contextmanager
    def changed():
        m.parent_paths(scope["binding"])[-1].write_bytes(b"changed-latest-parent-under-test\n")
        raise RuntimeError("isolated_native_gate_stop")
        yield

    monkeypatch.setattr(m, "original", changed)
    with pytest.raises(AssertionError, match="recovery_delivery_changed"):
        m.run(scope, approval)
    assert calls == ["apply", "restore"]
