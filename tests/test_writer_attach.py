# ruff: noqa: F401, F811
"""Actual owned subprocess/pipes; original catalog and Kubernetes responses simulated."""

import base64
import hashlib
import json
import os
import sys
from copy import deepcopy

import pytest
from test_writer_context import (
    acquisition_case,
    barriers_case,
    case,
    issuer_case,
    policy_case,
    publication_case,
)
from test_writer_context import setup as context_case
from test_writer_exchange import certificates

from platform_core import writer_attach as attach
from platform_core.deletion_inventory import checksum
from platform_core.runner_contract import Rejected
from platform_core.writer_context import WriterHoldingContexts
from platform_core.writer_stdio import MAGIC


@pytest.fixture
def setup(context_case, certificates, tmp_path):
    s = context_case
    a = s["acquisition"]
    pod = s["objects"]["pod"]
    c = pod["spec"]["containers"][0]
    c.update(
        command=deepcopy(attach.HOLDER_COMMAND),
        args=deepcopy(attach.HOLDER_ARGS),
        stdin=True,
        stdinOnce=True,
        tty=False,
    )
    c["volumeMounts"] = [
        {"name": "holder-purpose", "mountPath": attach.HOLDER_DIRECTORY, "readOnly": True},
        *[
            {
                "name": "holder-config",
                "mountPath": attach.CONFIG_DIRECTORY + "/" + name,
                "subPath": name,
                "readOnly": True,
            }
            for name in ("profile.json", "ca.pem")
        ],
    ]
    pod["spec"]["volumes"] = [
        {
            "name": "holder-purpose",
            "projected": {
                "defaultMode": 0o440,
                "sources": [
                    {
                        "serviceAccountToken": {
                            "audience": "urn:idp:writer-holder:" + checksum(a["s"]["binding"]),
                            "expirationSeconds": 600,
                            "path": "token",
                        }
                    },
                ],
            },
        },
        {"name": "holder-config", "secret": {"secretName": "writer-holder-config"}},
    ]

    def reader():
        return attach.PodStdioHoldingReader(
            a["s"]["binding"],
            s["selection"](),
            s["client"],
            a["s"]["publisher"].guard,
            clock=a["issuer"].clock,
        )

    s["reader"] = reader
    s["runner"] = reader()
    kubectl, aws, config = [tmp_path / name for name in ("kubectl", "aws", "kubeconfig.json")]
    aws.write_text("#!/bin/sh\nexit 87\n")
    aws.chmod(0o700)

    def child(mode="echo"):
        kubectl.write_text(f"""#!{sys.executable}
import os, sys, time
mode = {mode!r}
if mode == "noisy":
    sys.stderr.buffer.write(b"private-stderr" * 6000)
    sys.stderr.buffer.flush()
if mode == "hang":
    time.sleep(30)
    sys.exit(0)
magic = bytearray()
while len(magic) < {len(MAGIC)}:
    block = os.read(0, {len(MAGIC)} - len(magic))
    if not block:
        sys.exit(8)
    magic.extend(block)
assert magic == b"idp-holder-stream/1\\n", repr(magic)
if mode == "fail":
    sys.exit(7)
sys.stderr.write("private-stderr")
sys.stderr.flush()
while block := os.read(0, 4096):
    os.write(1, block)
""")
        kubectl.chmod(0o700)

    child()
    value = {
        "apiVersion": "v1",
        "kind": "Config",
        "preferences": {},
        "current-context": "idp-aws",
        "clusters": [
            {
                "name": "idp-development",
                "cluster": {
                    "server": "https://eks.invalid",
                    "certificate-authority-data": base64.b64encode(certificates["ca"].encode()).decode(),
                },
            }
        ],
        "contexts": [{"name": "idp-aws", "context": {"cluster": "idp-development", "user": "idp-operator"}}],
        "users": [
            {
                "name": "idp-operator",
                "user": {
                    "exec": {
                        "apiVersion": "client.authentication.k8s.io/v1beta1",
                        "command": str(aws),
                        "args": [
                            "--region",
                            "us-east-1",
                            "eks",
                            "get-token",
                            "--cluster-name",
                            "idp-development",
                            "--output",
                            "json",
                        ],
                        "interactiveMode": "Never",
                        "provideClusterInfo": False,
                    }
                },
            }
        ],
    }

    def save_config():
        config.write_text(json.dumps(value))
        config.chmod(0o600)

    save_config()

    def make(**options):
        paths = s["files"]
        return attach.KubectlHolderAttachment(
            s["runner"],
            **paths,
            **{
                name + "_sha256": hashlib.sha256(path.read_bytes()).hexdigest()
                for name, path in paths.items()
            },
            **options,
        )

    s.update(
        make=make,
        child=child,
        config=value,
        save_config=save_config,
        files={"kubectl": kubectl, "aws": aws, "kubeconfig": config},
    )
    return s


def test_attach_reader_composes_with_original_contexts(setup):
    reader = setup["runner"]
    contexts = WriterHoldingContexts(setup["publisher"], reader)
    assert contexts("runner")["context"] == reader.selected["context"]
    assert reader.last_observation["permission_denial_verified"] is False
    assert reader.last_observation["bridge_message_authenticated"] is False


@pytest.mark.parametrize(
    "field,value",
    [
        ("command", ["/bin/sh"]),
        ("args", ["--check"]),
        ("stdin", False),
        ("stdinOnce", False),
        ("stdinOnce", 1),
        ("tty", True),
        ("lifecycle", {"postStart": {"exec": {"command": ["sh"]}}}),
        ("envFrom", [{"secretRef": {"name": "other"}}]),
        ("env", [{"name": "OTHER", "valueFrom": {"fieldRef": {"fieldPath": "metadata.name"}}}]),
    ],
)
def test_reviewed_but_wrong_main_process_contract_refuses(setup, field, value):
    setup["objects"]["pod"]["spec"]["containers"][0][field] = value
    with pytest.raises(Rejected, match="holder_attach_main_process"):
        setup["reader"]().collect()


@pytest.mark.parametrize(
    "field,value",
    [
        ("audience", "other"),
        ("expirationSeconds", 3600),
        ("path", "elsewhere"),
    ],
)
def test_wrong_original_purpose_projection_refuses(setup, field, value):
    setup["objects"]["pod"]["spec"]["volumes"][0]["projected"]["sources"][0]["serviceAccountToken"][field] = (
        value
    )
    with pytest.raises(Rejected, match="purpose_projection"):
        setup["reader"]().collect()


@pytest.mark.parametrize(
    "mutation", ["writable", "shadow", "subpath", "missing", "hostpath", "token_file", "profile_file"]
)
def test_token_mount_cannot_be_writable_shadowed_or_host_supplied(setup, mutation):
    spec = setup["objects"]["pod"]["spec"]
    mounts = spec["containers"][0]["volumeMounts"]
    if mutation == "writable":
        mounts[0]["readOnly"] = False
    elif mutation == "shadow":
        mounts.append({"name": "other", "mountPath": "/var/run/secrets"})
    elif mutation == "subpath":
        mounts[0]["subPath"] = "token"
    elif mutation == "missing":
        del mounts[0]
    elif mutation == "token_file":
        mounts.append({"name": "other", "mountPath": str(attach.PROJECTED_TOKEN)})
    elif mutation == "profile_file":
        mounts.append({"name": "other", "mountPath": attach.CONFIG_DIRECTORY + "/profile.json"})
    else:
        spec["volumes"].append({"name": "other", "hostPath": {"path": "/"}})
    with pytest.raises(Rejected, match="purpose_mount"):
        setup["reader"]().collect()


def test_actual_child_transfers_binary_bytes_and_closes_only_owned_process(setup, capsys):
    process = setup["make"]()
    with process:
        process.connection.settimeout(3)
        payload = bytes(range(256)) * 200
        process.connection.sendall(payload)
        result = bytearray()
        while len(result) < len(payload):
            result.extend(process.connection.recv(len(payload) - len(result)))
        assert result == payload
        assert len(setup["kube_calls"]) == 12
    assert process.child.returncode == 0 and not process.expired
    assert process.stderr_bytes == len(b"private-stderr")
    assert not process.stderr_thread.is_alive() and not process.timer.is_alive()
    assert not process.stream.thread.is_alive()
    assert all(p.closed for p in (process.child.stdin, process.child.stdout, process.child.stderr))
    assert "private-stderr" not in repr(capsys.readouterr())
    with pytest.raises(Rejected, match="already_used"):
        process.__enter__()


def test_exact_command_and_child_environment_ignore_ambient_overrides(setup, monkeypatch):
    process = setup["make"]()
    for key in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "SSLKEYLOGFILE",
        "KUBECONFIG",
        "KUBECTL_KUBERC",
        "AWS_ENDPOINT_URL",
        "AWS_ENDPOINT_URL_EKS",
        "AWS_CA_BUNDLE",
        "AWS_ROLE_ARN",
    ):
        monkeypatch.setenv(key, "unreviewed")
    env = process._environment()
    assert env["KUBECTL_KUBERC"] == "false" and env["AWS_MAX_ATTEMPTS"] == "1"
    assert not any(value == "unreviewed" for value in env.values())
    c = setup["runner"].selected["context"]
    assert process._command() == [
        str(setup["files"]["kubectl"]),
        "--kubeconfig",
        str(setup["files"]["kubeconfig"]),
        "--context",
        "idp-aws",
        "--namespace",
        c["namespace"],
        "--request-timeout=900s",
        "attach",
        c["pod_name"],
        "--container=holder",
        "--stdin=true",
        "--tty=false",
        "--quiet=true",
        "--pod-running-timeout=1s",
    ]


@pytest.mark.parametrize("name", ["kubectl", "aws", "kubeconfig"])
def test_file_changed_after_review_stops_before_pod_read_or_child(setup, name):
    process = setup["make"]()
    path = setup["files"][name]
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(Rejected, match="file_changed"):
        process.__enter__()
    assert process.child is None and not setup["kube_calls"]


def test_equal_bytes_at_replaced_inode_are_not_the_reviewed_file(setup):
    process = setup["make"]()
    path = setup["files"]["kubeconfig"]
    replacement = path.with_suffix(".replacement")
    replacement.write_bytes(path.read_bytes())
    replacement.chmod(0o600)
    replacement.replace(path)
    with pytest.raises(Rejected, match="file_changed"):
        process.__enter__()
    assert process.child is None


@pytest.mark.parametrize("mode", [0o644, 0o666, 0o400])
def test_config_must_be_private_writable_only_by_owner(setup, mode):
    setup["files"]["kubeconfig"].chmod(mode)
    with pytest.raises(Rejected, match="file_permissions"):
        setup["make"]()


@pytest.mark.parametrize(
    "mutation", ["server", "insecure", "proxy", "extra_context", "exec", "args", "exec_env", "bool"]
)
def test_pinned_but_unreviewed_cluster_or_exec_profile_refuses(setup, mutation):
    c = setup["config"]
    cluster = c["clusters"][0]["cluster"]
    exe = c["users"][0]["user"]["exec"]
    if mutation == "server":
        cluster["server"] = "https://elsewhere.invalid"
    elif mutation == "insecure":
        cluster["insecure-skip-tls-verify"] = True
    elif mutation == "proxy":
        cluster["proxy-url"] = "https://elsewhere.invalid"
    elif mutation == "extra_context":
        c["contexts"].append(deepcopy(c["contexts"][0]))
    elif mutation == "exec":
        exe["command"] = "/bin/sh"
    elif mutation == "args":
        exe["args"] += ["--role-arn", "arn:aws:iam::123456789012:role/other"]
    elif mutation == "exec_env":
        exe["env"] = [{"name": "AWS_PROFILE", "value": "other"}]
    else:
        exe["provideClusterInfo"] = 0
    setup["save_config"]()
    with pytest.raises(Rejected, match="configuration"):
        setup["make"]()


def test_duplicate_json_keys_refuse_even_with_matching_digest(setup):
    path = setup["files"]["kubeconfig"]
    path.write_text(
        path.read_text().replace('"apiVersion": "v1"', '"apiVersion":"other","apiVersion":"v1"', 1)
    )
    with pytest.raises(Rejected, match="duplicate_configuration_key"):
        setup["make"]()


def test_pod_replacement_during_attach_stops_child_before_marker(setup, monkeypatch):
    process = setup["make"]()
    real_popen = attach.subprocess.Popen

    def replaced(*args, **kwargs):
        child = real_popen(*args, **kwargs)
        setup["objects"]["pod"]["metadata"]["uid"] = "00000000-0000-4000-8000-000000000001"
        return child

    monkeypatch.setattr(attach.subprocess, "Popen", replaced)
    with pytest.raises(Rejected, match="object_incarnation"):
        process.__enter__()
    assert process.stream is None and process.child.poll() is not None
    assert not process.stderr_thread.is_alive()


def test_expiry_stops_only_owned_child_and_refuses_success(setup):
    setup["child"]("hang")
    process = setup["make"](seconds=1)
    with pytest.raises(Rejected, match="unresolved_no_retry"):
        with process:
            process.connection.settimeout(3)
            assert process.connection.recv(1) == b""
    assert (process.expired or process.stream.error) and process.child.poll() is not None


def test_noisy_stderr_stops_child_without_retaining_or_printing_secret(setup, capsys):
    setup["child"]("noisy")
    process = setup["make"]()
    with pytest.raises((Rejected, BrokenPipeError)):
        with process:
            process.connection.settimeout(3)
            assert process.connection.recv(1) == b""
    assert process.stderr_error and process.stderr_bytes > attach.STDERR_LIMIT
    assert "private-stderr" not in repr(process.__dict__) + repr(capsys.readouterr())
    assert process.child.poll() is not None


def test_nonzero_exit_cannot_be_a_successful_attachment(setup):
    setup["child"]("fail")
    process = setup["make"]()
    with pytest.raises(Rejected, match="unresolved_no_retry"):
        with process:
            process.connection.settimeout(3)
            assert process.connection.recv(1) == b""
    assert process.child.returncode == 7


def test_caller_failure_stops_process_and_preserves_original_error(setup):
    process = setup["make"]()
    with pytest.raises(ValueError, match="caller stopped"):
        with process:
            raise ValueError("caller stopped")
    assert process.child.poll() is not None and not process.stderr_thread.is_alive()


def test_attachment_cannot_accept_generic_pod_reader(setup):
    setup["runner"] = setup["readers"]()[1]
    with pytest.raises(Rejected, match="original_reader"):
        setup["make"]()


@pytest.mark.parametrize("name", ["kubectl", "aws", "kubeconfig"])
def test_symlinks_and_hardlinks_cannot_replace_reviewed_files(setup, name):
    path = setup["files"][name]
    link = path.with_suffix(".link")
    link.symlink_to(path)
    setup["files"][name] = link
    with pytest.raises(Rejected, match="reviewed_file"):
        setup["make"]()
    setup["files"][name] = path
    link.unlink()
    os.link(path, link)
    with pytest.raises(Rejected, match="file_permissions"):
        setup["make"]()


def test_changed_selection_stops_before_process_launch(setup):
    process = setup["make"]()
    process.reader.selected["context"]["pod_name"] = "other"
    with pytest.raises(Rejected, match="selection_changed"):
        process.__enter__()
    assert process.child is None


def test_process_launch_failure_does_not_retry(setup, monkeypatch):
    process = setup["make"]()
    calls = []

    def unavailable(*args, **kwargs):
        calls.append(args)
        raise OSError("selected process unavailable")

    monkeypatch.setattr(attach.subprocess, "Popen", unavailable)
    with pytest.raises(OSError, match="selected process unavailable"):
        process.__enter__()
    assert len(calls) == 1 and process.child is None
    with pytest.raises(Rejected, match="already_used"):
        process.__enter__()


def test_changed_file_after_clean_child_exit_cannot_be_reported_as_success(setup):
    process = setup["make"]()
    with pytest.raises(Rejected, match="file_changed"):
        with process:
            path = setup["files"]["kubeconfig"]
            path.write_bytes(path.read_bytes() + b" ")
    assert process.child.returncode == 0 and not process.stderr_thread.is_alive()


@pytest.mark.parametrize("seconds", [True, 0, 1801])
def test_lifetime_outside_reviewed_window_refuses(setup, seconds):
    with pytest.raises(Rejected, match="lifetime"):
        setup["make"](seconds=seconds)


def test_stream_cleanup_failure_still_reaps_owned_child(setup, monkeypatch):
    process = setup["make"]()
    process.__enter__()
    original_close = process.stream.close

    def failed_close():
        original_close()
        raise Rejected("injected stream cleanup failure")

    monkeypatch.setattr(process.stream, "close", failed_close)
    try:
        with pytest.raises(Rejected):
            process.close()
        assert process.child.poll() is not None
        assert all(p.closed for p in (process.child.stdin, process.child.stdout, process.child.stderr))
    finally:
        monkeypatch.setattr(process.stream, "close", original_close)
        process.close()


def test_configuration_directory_projection_cannot_replace_regular_profile_files(setup):
    container = setup["objects"]["pod"]["spec"]["containers"][0]
    container["volumeMounts"] = [
        container["volumeMounts"][0],
        {
            "name": "holder-config",
            "mountPath": attach.CONFIG_DIRECTORY,
            "readOnly": True,
        },
    ]
    with pytest.raises(Rejected, match="purpose_mount"):
        setup["reader"]().collect()


@pytest.mark.parametrize("fault", [None, "uid", "config"])
def test_prepared_attachment_keeps_post_spawn_identity_and_file_checks(setup, monkeypatch, fault):
    from platform_core.writer_prepared_stream import PreparedHolderAttachment
    from platform_core.writer_startup import HolderStartupBudget

    s = setup
    import httpx
    from test_writer_probe_credentials import ORIGINAL_CLIENT

    from platform_core.deletion_inventory import object_pin

    old = s["runner"]
    selected = deepcopy(old.selected)
    name = "writer-holder-" + old.binding["action_id"]
    selected["context"]["pod_name"] = name
    s["objects"]["pod"]["metadata"]["name"] = name
    selected["pod"] = object_pin(s["objects"]["pod"], "Pod", name, selected["context"]["namespace"])
    prefix = "/api/v1/namespaces/" + selected["context"]["namespace"]
    routes = {
        prefix: "namespace",
        prefix + "/serviceaccounts/terraform": "service_account",
        prefix + "/pods/" + name: "pod",
    }

    def handle(request):
        assert request.method == "GET" and not request.url.query
        key = routes[request.url.path]
        s["kube_calls"].append(key)
        s["kube_hook"](key)
        return httpx.Response(200, json=deepcopy(s["objects"][key]))

    client = ORIGINAL_CLIENT(base_url="https://eks.invalid", transport=httpx.MockTransport(handle))
    reader = s["runner"] = attach.PodStdioHoldingReader(
        old.binding, selected, client, old.guard, clock=old.clock
    )
    budget = HolderStartupBudget(reader.binding, reader.selected, reader.guard, clock=reader.clock).start()
    reader.client.startup = budget
    monkeypatch.setattr(attach, "KubectlHolderAttachment", PreparedHolderAttachment)
    process = s["make"](startup=budget)
    popen = attach.subprocess.Popen

    def replaced(*args, **kwargs):
        child = popen(*args, **kwargs)
        if fault == "uid":
            s["objects"]["pod"]["metadata"]["uid"] = "00000000-0000-4000-8000-000000000001"
        elif fault == "config":
            s["files"]["kubeconfig"].write_bytes(b"changed-after-spawn")
        return child

    monkeypatch.setattr(attach.subprocess, "Popen", replaced)
    if fault:
        with pytest.raises(Rejected):
            process.__enter__()
        assert process.child.poll() is not None and process.stream is None and budget.state == "failed"
    else:
        with process:
            assert len(s["kube_calls"]) == 12 and process.stream.thread is None
            assert not process.stream.started and budget.state == "active"
            process.stream.start()
            process.connection.settimeout(2)
            process.connection.sendall(b"binary\x00test")
            assert process.connection.recv(11) == b"binary\x00test"
            with pytest.raises(Rejected, match="already_started"):
                process.stream.start()
        assert process.child.poll() is not None and not process.stderr_thread.is_alive()
    client.close()
