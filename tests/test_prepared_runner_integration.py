# ruff: noqa: F401, F811
"""Actual owned child, marker, binary transport, TLS and mocked TokenReview."""

import hashlib
import json
from pathlib import Path
from textwrap import dedent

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


def test_original_attachment_factory_completes_real_child_tls_authentication(setup, certificates, tmp_path):
    s = setup
    s["startup"].start()
    attachment = attachment_for(s, certificates, tmp_path)
    with attachment:
        assert not attachment.stream.started
        connection = prepared_runner_connection(
            s["remote_acquisition"], s["journal"], attachment, certificates["server"]()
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
