# ruff: noqa: F401, F811
"""Actual owned child, marker, binary transport, TLS and mocked TokenReview."""

import hashlib
import json
from pathlib import Path
from textwrap import dedent
from types import SimpleNamespace

import pytest
import test_writer_attach
from test_writer_context import setup as base_context_case
from test_writer_startup_runtime import (
    acquisition_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    case,
    certificates,
    issuer_case,
    policy_case,
    publication_case,
    remote_case,
    runtime_case,
    setup,
)

from platform_core.runner_contract import Rejected
from platform_core.writer_attach import PodStdioHoldingReader
from platform_core.writer_bootstrap import OriginalWriterOperator
from platform_core.writer_prepared_stream import PreparedHolderAttachment
from platform_core.writer_startup_connection import prepared_runner_connection


@pytest.fixture
def context_case(base_context_case, certificates, tmp_path):
    return test_writer_attach.setup.__wrapped__(base_context_case, certificates, tmp_path)


def attachment_for(s, certificates, tmp_path):
    context = s["verifier"].contexts.runner
    # The actual context fixture owns the mocked Kubernetes client. Its added
    # tools/configuration come from the same attachment builder as default tests.
    cli = tmp_path / "kubectl"
    ca = tmp_path / "holder-ca.pem"
    ca.write_text(certificates["ca"])
    ca.chmod(0o600)
    binding = s["remote_acquisition"].binding
    token = s["sign"]("runner")
    cli.write_text(
        dedent(f"""\
        #!{__import__("sys").executable}
        import sys
        sys.path.insert(0, {str(Path(__file__).resolve().parents[1] / "src")!r})
        from platform_core.writer_stdio import StdioSocket
        from platform_core.writer_remote import HeldWriterAcquisitions
        from platform_core.writer_runtime import HolderRuntime
        def no_acquisition(*args, **kwargs):
            raise RuntimeError("No credential acquisition in startup test")
        with StdioSocket(0, 1, side="holder") as stream:
            holder = HeldWriterAcquisitions({binding!r}, {s["verifier"].scope!r}, "runner", no_acquisition)
            with open({str(ca)!r}) as source:
                runtime = HolderRuntime(holder,
                    {{"address":"127.0.0.1","port":12345,"server_name":"operator.test",
                     "certificate_sha256":{certificates["pin"]!r}}}, source.read(),
                    lambda audience: {token!r}, connected_socket=stream.connection)
            runtime.run()
        """)
    )
    cli.chmod(0o700)
    aws, kube = tmp_path / "aws", tmp_path / "kubeconfig.json"
    return PreparedHolderAttachment(
        context,
        kubectl=cli,
        kubectl_sha256=hashlib.sha256(cli.read_bytes()).hexdigest(),
        aws=aws,
        aws_sha256=hashlib.sha256(aws.read_bytes()).hexdigest(),
        kubeconfig=kube,
        kubeconfig_sha256=hashlib.sha256(kube.read_bytes()).hexdigest(),
        startup=s["startup"],
    )


@pytest.mark.parametrize(
    ("observe_release", "operator_reader"), [(False, False), (True, False), (True, True)]
)
def test_original_attachment_factory_completes_real_child_tls_authentication(
    setup, certificates, tmp_path, observe_release, operator_reader, context_case
):
    s = setup
    if observe_release:
        from platform_core.writer_release import HolderReleaseGate

        reader = s["verifier"].contexts.runner
        reader.client.release = HolderReleaseGate(s["startup"]).start()
    else:
        s["startup"].start()
    attachment = attachment_for(s, certificates, tmp_path)
    operator = None
    if operator_reader:
        source = attachment.reader
        operator = object.__new__(OriginalWriterOperator)
        operator.startup, operator.guard = s["startup"], source.guard
        operator.remote, operator.observations = s["remote_acquisition"], s["journal"]
        operator.sources = SimpleNamespace(runner_holder=source)
        operator.contexts = s["verifier"].contexts
        operator.pre_release = SimpleNamespace(_operator=operator, _phase="released")
        operator.contexts.runner = PodStdioHoldingReader(
            source.binding,
            source.selected,
            source.client,
            operator.guard,
            clock=source.clock,
        )
    context_case["kube_calls"].clear()
    with attachment:
        assert len(context_case["kube_calls"]) == (13 if observe_release else 12)
        assert not attachment.stream.started
        if operator_reader:
            for offered in (None, object()):
                with pytest.raises(Rejected, match="original_attachment"):
                    prepared_runner_connection(
                        s["remote_acquisition"],
                        s["journal"],
                        attachment,
                        certificates["server"](),
                        operator=offered,
                    )
            operator.pre_release._phase = "ready"
            with pytest.raises(Rejected, match="original_attachment"):
                prepared_runner_connection(
                    s["remote_acquisition"],
                    s["journal"],
                    attachment,
                    certificates["server"](),
                    operator=operator,
                )
            operator.pre_release._phase = "released"
        connection = prepared_runner_connection(
            s["remote_acquisition"],
            s["journal"],
            attachment,
            certificates["server"](),
            operator=operator,
        )
        assert not attachment.stream.started and s["startup"].state == "active"
        with pytest.raises(Rejected, match="original_attachment"):
            prepared_runner_connection(
                s["remote_acquisition"], s["journal"], attachment, certificates["server"]()
            )
        assert not attachment.stream.started and s["startup"].state == "active"
        try:
            assert connection.open() is connection
            assert connection.open_diagnostic["outcome"] == "complete"
            assert s["startup"].state == "completed"
            connection.finish()
        finally:
            connection.close()
    assert not s["driver"].held and not s["issuer"].requests
    assert not attachment.stderr_thread.is_alive()


@pytest.mark.parametrize("fault", ["metadata", "reader", "expired", "secret_file"])
def test_factory_refuses_substituted_or_unavailable_attachment_before_marker(
    setup, certificates, tmp_path, fault
):
    s = setup
    s["startup"].start()
    attachment = attachment_for(s, certificates, tmp_path)
    with pytest.raises(Rejected, match="attach_unresolved_no_retry"):
        with attachment:
            selected = attachment
            if fault == "metadata":
                selected = {"prepared": True}
            elif fault == "reader":
                attachment.reader = object()
            elif fault == "expired":
                attachment.expired = True
            else:
                (tmp_path / "kubeconfig.json").write_text("changed after attachment preparation")
            with pytest.raises(Rejected):
                prepared_runner_connection(
                    s["remote_acquisition"], s["journal"], selected, certificates["server"]()
                )
            assert not attachment.stream.started and attachment.stream.thread is None


@pytest.mark.parametrize(
    "fault",
    [
        "missing_release",
        "foreign_budget",
        "uid",
        "definition",
        "restart",
        "stale",
        "failed",
        "http_status",
        "pending_expiry",
        "changed_after_poll",
    ],
)
def test_direct_release_observation_refuses_drift_before_starting_attachment(
    setup, certificates, tmp_path, context_case, fault
):
    from copy import deepcopy
    from datetime import timedelta
    from uuid import uuid4

    from platform_core.writer_release import HolderReleaseGate
    from platform_core.writer_startup import HolderStartupBudget

    s = setup
    reader = s["verifier"].contexts.runner
    release = HolderReleaseGate(s["startup"]).start()
    reader.client.release = release
    attachment = attachment_for(s, certificates, tmp_path)
    pod = context_case["objects"]["pod"]
    if fault == "missing_release":
        del reader.client.release
    elif fault == "foreign_budget":
        other = HolderStartupBudget(reader.binding, reader.selected, reader.guard, clock=reader.clock)
        reader.client.release = HolderReleaseGate(other).start()
    elif fault == "uid":
        pod["metadata"]["uid"] = str(uuid4())
    elif fault == "definition":
        pod["spec"]["containers"][0]["image"] = "foreign:latest"
    elif fault == "restart":
        pod["status"]["containerStatuses"][0]["restartCount"] = 1
    elif fault == "stale":
        pod["status"]["containerStatuses"][0]["state"]["running"]["startedAt"] = (
            s["issuer"].clock() - timedelta(seconds=61)
        ).isoformat()
    elif fault == "failed":
        pod["status"]["phase"] = "Failed"
    elif fault == "http_status":
        context_case["status"] = 403
    elif fault == "pending_expiry":
        pod["status"]["phase"] = "Pending"

        def expire(key):
            s["issuer"].now += timedelta(seconds=241)
            s["ticks"]["startup"] += 241

        context_case["kube_hook"] = expire
    else:

        def change_after_poll(key):
            if key == "namespace":
                context_case["objects"]["service_account"]["metadata"]["uid"] = str(uuid4())

        context_case["kube_hook"] = change_after_poll
    with pytest.raises(Rejected):
        with attachment:
            pytest.fail("An invalid original holder must never release an attachment child")
    assert attachment.child is None and s["startup"].state == "failed"
    assert not s["issuer"].requests and not s["driver"].held
    with pytest.raises(Rejected, match="already_used"):
        attachment.__enter__()


@pytest.mark.parametrize("controller_file", ["observed-recovery-window.py", "pending-helper-window.py"])
def test_observed_recovery_controller_opens_real_child_without_extra_running_collection(
    setup, certificates, tmp_path, context_case, monkeypatch, controller_file
):
    import importlib.util
    from contextlib import ExitStack
    from types import SimpleNamespace

    from platform_core.writer_release import HolderReleaseGate

    for key in ["IDP_WRITER_LEDGER", "IDP_RETAINED_RUNTIME", "IDP_VERIFIED_CODE"]:
        monkeypatch.setenv(key, str(tmp_path))
    path = Path(__file__).resolve().parents[1] / "evidence/aws-rebuild/writer-startup" / controller_file
    spec = importlib.util.spec_from_file_location("observed_startup_flow", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    milestones = []
    monkeypatch.setattr(module, "startup_checkpoint", lambda live, name: milestones.append(name))
    s = setup
    reader = s["verifier"].contexts.runner
    release = HolderReleaseGate(s["startup"]).start()
    reader.client.release = release
    attachment = attachment_for(s, certificates, tmp_path)
    context_case["kube_calls"].clear()
    with ExitStack() as stack:
        live = {
            "stack": stack,
            "budget": s["startup"],
            "release": release,
            "prepared_attachment": attachment,
            "runner_tls_context": certificates["server"](),
        }
        operator = SimpleNamespace(remote=s["remote_acquisition"], observations=s["journal"])
        connection = module.open_prepared_runner(live, operator)
        assert s["startup"].state == "completed" and connection.open_diagnostic["outcome"] == "complete"
        assert milestones == ["runner_observed_running", "attachment_opened", "runner_authenticated"]
        connection.finish()
    assert not s["issuer"].requests and not s["driver"].held
    assert not attachment.stderr_thread.is_alive()
