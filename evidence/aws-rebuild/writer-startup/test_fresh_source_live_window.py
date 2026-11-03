"""Isolated successor window checks; external services and holder sessions are simulated."""

import importlib.util
import json
from contextlib import contextmanager
from pathlib import Path

import pytest

from platform_core.deletion_inventory import checksum


@pytest.fixture
def case(tmp_path, monkeypatch):
    monkeypatch.setenv("IDP_WRITER_LEDGER", str(tmp_path / "private-ledger"))
    spec = importlib.util.spec_from_file_location(
        "new_writer_window_under_test", Path(__file__).with_name("fresh-source-live-window.py")
    )
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    window, cache, connection = [tmp_path / name for name in ("window", "cache", "connection")]
    for p in (window, cache, connection):
        p.mkdir(mode=0o700)
    for name, value in [("ROOT", tmp_path), ("FOLDER", window), ("CACHE", cache), ("CONNECTION", connection)]:
        monkeypatch.setattr(m, name, value)
    historical = tmp_path / "historical-account-record"
    historical.write_bytes(b"unchanged-original-record\n")
    scope = {
        "binding": {"retained": "new-account-original"},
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

    def cache_step(stage, controller_sha):
        assert controller_sha == scope["cache_controller_sha256"]
        calls.append(stage)
        if stage == "apply":
            m.durable_save(cache / "execution.json", {"stages": {"apply": {"result": "verified"}}})
        else:
            row = json.loads((cache / "execution.json").read_bytes())
            row["stages"]["restore"] = {"result": "verified"}
            m.durable_save(cache / "execution.json", row)

    m.checked_cache = m.cache
    monkeypatch.setattr(m, "cache", cache_step)
    return m, scope, approval, calls, historical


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

    def uncertain(stage, controller_sha):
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


def test_uncertain_restore_is_not_resent(case, monkeypatch):
    m, s, a, c, p = case

    def interrupted(stage, controller_sha):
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
    assert c == [] and list(m.FOLDER.iterdir()) == [] and (list(m.CACHE.iterdir()) == [])


def test_existing_cache_approval_is_not_reused(case):
    m, s, a, c, p = case
    m.durable_save(m.CACHE / "approval.json", a)
    with pytest.raises(AssertionError):
        m.run(s, a)
    assert c == [] and (not (m.FOLDER / "window-execution.json").exists())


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
    scope["binding"]["service_id"] = "11111111-1111-4111-8111-111111111111"
    (m.CONNECTION / "tls").mkdir(mode=0o700)
    ca = "simulated-public-ca"
    (m.CONNECTION / "tls/ca.pem").write_text(ca)
    scope.update(
        delivery_parent_sha256="c" * 64,
        delivery_recovery_chain=["d" * 64],
        delivery_directory="unused",
        resource_targets={"test": "original-resources"},
        workflow_id=123,
        fixture_manifest_digest="sha256:" + "a" * 64,
    )
    approval["scope_sha256"] = m.checksum(scope)
    binding = scope["binding"]
    scope["delivery_directory"] = str(
        m.ROOT / ".local/cloud/writer-delivery-continuations" / m.checksum(binding) / ("d" * 64)
    )
    approval["scope_sha256"] = m.checksum(scope)
    monkeypatch.setattr(m, "empty_new_history", lambda binding, parent_sha, chain: None)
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
    release = instance(m.HolderReleaseGate)
    release.remaining.return_value = 240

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
    now = catalog.clock().isoformat()
    sources = SimpleNamespace(
        runner_selected={"selected_at": now, "state_observation": {"started_at": now, "observed_at": now}},
        publisher_selected={"original": "publisher"},
        deployment_selection={"original": "deployment"},
        publisher_holder=SimpleNamespace(selected={"original": "publisher-job"}),
        runner_holder=SimpleNamespace(selected={"original": "runner-pod"}),
    )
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
                "release": release,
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
                    "attach_kubeconfig": "/simulated/attach-kubeconfig",
                },
            }

    monkeypatch.setattr(m, "original", prepared)
    milestones = []
    resources.select.side_effect = lambda: milestones.append("fresh_resources") or scope["resource_targets"]
    deployment.collect.side_effect = lambda: milestones.append("deployment_observed")
    underlying_cache = m.cache

    def cache_transition(stage, controller_sha):
        milestones.append(stage)
        return underlying_cache(stage, controller_sha)

    monkeypatch.setattr(m, "cache", cache_transition)

    def prepared_secret(*args):
        milestones.append("prepare_secret")
        return secret

    creation.prepare_secret.side_effect = prepared_secret
    client.create_holder.side_effect = lambda *args: milestones.append("create_secret")
    release.observe_running.side_effect = lambda pod: milestones.append("running_observed")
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
        "deployment_observed",
        "fresh_resources",
        "prepare_secret",
        "create_secret",
        "running_observed",
        "fresh_resources",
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
    assert resources.select.call_count == 2 and resources.sources.call_count == 2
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


def retain_failed_parent(m, binding):
    h = checksum(binding)
    operator = m.ROOT / ".local/cloud/writer-actions" / h
    parent = m.ROOT / ".local/cloud/writer-delivery" / h
    operator.mkdir(parents=True, mode=0o700)
    parent.mkdir(parents=True, mode=0o700)
    (parent / "delivery.lock").touch(mode=0o600)
    m.durable_save(parent / "delivery.json", {"retained_failed_delivery": True})
    return operator, parent, m.digest(parent / "delivery.json")


def test_original_delivery_is_preserved_while_successor_history_stays_absent(case):
    m, scope, approval, calls, historical = case
    operator, parent, parent_sha = retain_failed_parent(m, scope["binding"])
    before = (parent / "delivery.json").read_bytes()
    m.empty_new_history(scope["binding"], parent_sha)
    assert (parent / "delivery.json").read_bytes() == before and not any(operator.iterdir())
    assert calls == []


@pytest.mark.parametrize(
    "fault",
    ["operator_progress", "parent_changed", "new_recovery", "new_continuation", "operator_permissions"],
)
def test_changed_or_progressed_history_refuses_new_attempt(case, fault):
    m, scope, approval, calls, historical = case
    operator, parent, parent_sha = retain_failed_parent(m, scope["binding"])
    if fault == "operator_progress":
        (operator / "acquisitions.json").write_text("existing-session")
    elif fault == "parent_changed":
        m.durable_save(parent / "delivery.json", {"changed": True})
    elif fault == "operator_permissions":
        operator.chmod(0o755)
    else:
        name = "writer-delivery-recovery" if fault == "new_recovery" else "writer-delivery-continuations"
        (m.ROOT / ".local/cloud" / name / checksum(scope["binding"])).mkdir(parents=True, mode=0o700)
    with pytest.raises(AssertionError):
        m.empty_new_history(scope["binding"], parent_sha)
    assert calls == []


def test_cache_driver_cannot_change_along_with_its_private_review(case):
    m, scope, approval, calls, historical = case
    driver = m.CACHE / "cache-window.py"
    driver.write_text("reviewed-cache-driver")
    approved_sha = m.digest(driver)
    driver.write_text("changed-cache-driver")
    m.durable_save(m.CACHE / "review.json", {"controller_sha256": m.digest(driver)})
    with pytest.raises(AssertionError):
        m.checked_cache("apply", approved_sha)
    assert calls == [] and not (m.FOLDER / "cache-apply.stdout").exists()


@pytest.mark.parametrize(
    "mode", ["running", "terminated", "expired", "observation_expired", "pending_expired"]
)
def test_running_observation_precedes_collection_and_cannot_renew_time(case, monkeypatch, mode):
    from types import SimpleNamespace
    from unittest.mock import create_autospec

    m, scope, approval, calls, historical = case
    release = create_autospec(m.HolderReleaseGate, instance=True)
    runner = create_autospec(m.PodStdioHoldingReader, instance=True)
    client = create_autospec(m.OriginalKubernetesClient, instance=True)
    active = SimpleNamespace(namespace="selected", name="original-holder")
    body = {
        "status": {
            "phase": "Failed"
            if mode == "terminated"
            else "Pending"
            if mode == "pending_expired"
            else "Running"
        }
    }
    client.get.return_value = SimpleNamespace(status_code=200, json=lambda: body)
    release.remaining.return_value = 0.2
    sleeps = []
    monkeypatch.setattr(m.time, "sleep", sleeps.append)
    live = {"release": release, "client": client, "active": active}
    if mode == "expired":
        release.remaining.side_effect = RuntimeError("expired")
    elif mode == "pending_expired":
        release.remaining.side_effect = [1, 0.2, RuntimeError("expired")]
    elif mode == "observation_expired":
        release.observe_running.side_effect = RuntimeError("expired")
    if mode == "running":
        events = []
        release.observe_running.side_effect = lambda observed: events.append("native_start_charged")
        runner.collect.side_effect = lambda: events.append("collect")
        m.wait_for_runner(live, runner)
        assert events == ["native_start_charged", "collect"]
        release.observe_running.assert_called_once_with(body)
    else:
        with pytest.raises((AssertionError, RuntimeError)):
            m.wait_for_runner(live, runner)
        runner.collect.assert_not_called()
        if mode == "expired":
            client.get.assert_not_called()
        if mode == "pending_expired":
            assert sleeps == [0.2]


def test_evidence_is_loaded_from_committed_git_bytes_without_a_runtime_copy(case, monkeypatch):
    from unittest.mock import Mock

    m, scope, approval, calls, historical = case
    read = Mock(return_value=b'{"verified": true}')
    monkeypatch.setattr(m.subprocess, "check_output", read)
    path = "evidence/aws-rebuild/writer-startup/recovery-image-compatibility.json"
    assert not (m.ROOT / path).exists()
    assert m.committed_json("a" * 40, path) == {"verified": True}
    read.assert_called_once_with(["git", "show", "a" * 40 + ":" + path], cwd=m.LEDGER.parents[2])


@pytest.mark.parametrize(
    "fault",
    [None, "target", "state", "role", "holder", "deployment", "stale_role", "stale_state", "deadline"],
)
def test_post_release_collection_reads_new_evidence_without_changing_identity_or_deadlines(
    case, monkeypatch, fault
):
    """Model a 125-second Pending wait against the real 30-second freshness guard."""
    from copy import deepcopy
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace
    from unittest.mock import Mock

    from platform_core.delete_guard import fresh
    from platform_core.runner_contract import Rejected

    m, scope, approval, calls, parent = case
    now = datetime.now(UTC)
    before_wait = (now - timedelta(seconds=125)).isoformat()
    old = SimpleNamespace(
        publisher_selected={"role": {"id": "original-publisher"}},
        runner_selected={
            "role": {"id": "original-runner"},
            "state_serial": 2,
            "selected_at": before_wait,
            "state_observation": {"started_at": before_wait, "observed_at": before_wait},
        },
        deployment_selection={"head": "a" * 40},
        publisher_holder=SimpleNamespace(selected={"job_id": 456}),
        runner_holder=SimpleNamespace(selected={"pod_uid": "original-pod"}),
    )
    original = deepcopy(vars(old))
    new = deepcopy(old)
    new.runner_selected["selected_at"] = now.isoformat()
    new.runner_selected["state_observation"] = {"started_at": now.isoformat(), "observed_at": now.isoformat()}
    if fault == "state":
        new.runner_selected["state_serial"] = 3
    elif fault == "role":
        new.runner_selected["role"]["id"] = "replacement-role"
    elif fault == "holder":
        new.runner_holder.selected["pod_uid"] = "replacement-pod"
    elif fault == "deployment":
        new.deployment_selection["head"] = "b" * 40
    elif fault == "stale_role":
        new.runner_selected["selected_at"] = before_wait
    elif fault == "stale_state":
        new.runner_selected["state_observation"]["started_at"] = before_wait
    resources = SimpleNamespace(select=Mock(return_value={"original": True}), sources=Mock(return_value=new))
    if fault == "target":
        resources.select.return_value = {"replacement": True}
    constructor = Mock(return_value=resources)
    monkeypatch.setattr(m, "OriginalWriterResources", constructor)
    remaining = Mock(
        side_effect=[60, RuntimeError("authentication_deadline")] if fault == "deadline" else None,
        return_value=60,
    )
    scope["resource_targets"] = {"original": True}
    live = {
        "catalog": SimpleNamespace(clock=lambda: now),
        "scope": scope,
        "budget": SimpleNamespace(remaining=remaining),
        "identity": object(),
        "tools": {"aws": Path("/simulated/aws")},
        "installed": {"aws_binary_sha256": "a" * 64},
        "publications": object(),
        "client": object(),
    }
    monkeypatch.setattr(m, "RunnerDrainReader", Mock(return_value=object()))
    with pytest.raises(Rejected, match="stale_observation"):
        fresh(old.runner_selected["selected_at"], now)
    if fault:
        with pytest.raises((AssertionError, Rejected, RuntimeError)):
            m.collect_sources(
                live,
                object(),
                object(),
                old.deployment_selection,
                SimpleNamespace(collect=Mock()),
                previous=old,
            )
    else:
        result, sources = m.collect_sources(
            live, object(), object(), old.deployment_selection, SimpleNamespace(collect=Mock()), previous=old
        )
        assert result is resources and sources is new and remaining.call_count == 2
    assert vars(old) == original
    resources.select.assert_called_once_with()
    if fault == "target":
        resources.sources.assert_not_called()


@pytest.mark.parametrize(
    "fault", [None, "changed_parent", "unknown_file", "continuation_exists", "unselected_chain"]
)
def test_retained_failed_recovery_is_pinned_and_never_reused(case, fault):
    m, scope, approval, calls, historical = case
    operator, original, original_sha = retain_failed_parent(m, scope["binding"])
    recovery = m.ROOT / ".local/cloud/writer-delivery-recovery" / checksum(scope["binding"])
    recovery.mkdir(parents=True, mode=0o700)
    (recovery / "delivery.lock").touch(mode=0o600)
    m.durable_save(recovery / "delivery.json", {"retained": "second-failed-job"})
    digest = m.digest(recovery / "delivery.json")
    before = (original / "delivery.json").read_bytes()
    if fault == "changed_parent":
        m.durable_save(recovery / "delivery.json", {"changed": True})
    elif fault == "unknown_file":
        (recovery / "unknown.json").touch()
    elif fault == "continuation_exists":
        (m.ROOT / ".local/cloud/writer-delivery-continuations" / checksum(scope["binding"])).mkdir(
            parents=True
        )
    chain = () if fault == "unselected_chain" else (digest,)
    if fault:
        with pytest.raises(AssertionError):
            m.empty_new_history(scope["binding"], original_sha, chain)
    else:
        m.empty_new_history(scope["binding"], original_sha, chain)
    assert before == (original / "delivery.json").read_bytes() and not any(operator.iterdir())
    assert calls == []
