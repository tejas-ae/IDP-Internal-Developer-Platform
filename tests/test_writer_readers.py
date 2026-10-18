# ruff: noqa: F811
"""Simulated S3/Git and Kubernetes HTTP faults; no live cloud operations."""

import hashlib
import json
import os
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
from subprocess import run as real_run
from uuid import uuid4

import httpx
import pytest
from test_delete_guard import case  # noqa: F401
from test_runner_fence import setup as runner_case  # noqa: F401

import platform_core.writer_readers as module
from platform_core.delete_guard import deployment_writer_preconditions
from platform_core.deletion_inventory import checksum
from platform_core.git_delivery import REPOSITORY
from platform_core.runner_contract import Rejected
from platform_core.runner_fence import RunnerFence, runner_target
from platform_core.writer_readers import DeploymentWriterReader, RunnerIdentityStateReader


@pytest.fixture
def identity(runner_case, monkeypatch):
    c, api, saved, catalog, state, backend, _, account = runner_case
    state["terraform_version"], state["lineage"] = "1.15.8", str(uuid4())
    raw = json.dumps(state).encode()
    calls, versions = [], [None, "current-version", "current-version", None]
    bodies = [None, raw, raw, None]
    metadata = {}

    def run(args, **kwargs):
        i = len(calls) % 4
        calls.append((args, kwargs))
        if bodies[i] is None:
            return CompletedProcess(
                args, 254, "", "An error occurred (NoSuchKey) when calling the GetObject operation"
            )
        Path(args[-1]).write_bytes(bodies[i])
        payload = {
            "ContentLength": len(bodies[i]),
            "ServerSideEncryption": "AES256",
            "VersionId": versions[i],
            "ETag": '"' + hashlib.md5(bodies[i]).hexdigest() + '"',
        } | metadata
        return CompletedProcess(args, 0, json.dumps(payload), "")

    monkeypatch.setattr(module.subprocess, "run", run)
    reader = RunnerIdentityStateReader(c.binding, backend, c.guard)
    return locals()


def test_current_state_collects_actual_bytes_and_supplies_existing_runner_controller(identity):
    s = identity
    reader, original = s["reader"], s["c"]
    state, observation = reader.collect()
    assert state == s["state"] and observation["state_sha256"] == checksum(state)
    selected = runner_target(
        s["api"].value,
        state,
        s["backend"],
        observation,
        original.binding["service_id"],
        s["account"],
        association_observation=original.association_reader(),
    )
    c = RunnerFence(
        original.binding,
        selected,
        s["api"],
        original.guard,
        lambda v: s["saved"].append(deepcopy(v)),
        state_reader=reader.observation,
        association_reader=original.association_reader,
    )
    assert c.install() is True and len(s["api"].writes) == 1
    assert len(s["calls"]) >= 8
    assert not any(hasattr(reader, k) for k in ("create", "put", "delete", "release"))


def test_state_transport_uses_only_current_exact_keys_and_private_files(identity, monkeypatch):
    s = identity
    monkeypatch.setenv("AWS_ENDPOINT_URL_S3", "https://foreign.invalid")
    monkeypatch.setenv("TF_CLI_ARGS", "-lock=false")
    s["reader"].collect()
    keys = []
    for args, kwargs in s["calls"]:
        keys.append(args[args.index("--key") + 1])
        assert args[0] == "aws" and args[args.index("s3api") + 1] == "get-object"
        assert args[args.index("--endpoint-url") + 1] == "https://s3.us-east-1.amazonaws.com"
        assert args[args.index("--expected-bucket-owner") + 1] == s["account"]
        assert "--version-id" not in args and "--range" not in args
        assert not Path(args[-1]).exists()
        assert kwargs["env"]["AWS_MAX_ATTEMPTS"] == "1"
        assert "AWS_ENDPOINT_URL_S3" not in kwargs["env"] and "TF_CLI_ARGS" not in kwargs["env"]
    key = s["backend"]["key"]
    assert keys == [key + ".tflock", key, key, key + ".tflock"]


@pytest.mark.parametrize("index", [0, 3])
def test_identity_lock_before_or_after_read_refuses(identity, index):
    identity["bodies"][index] = b'{"ID":"another-writer"}'
    identity["versions"][index] = "lock-version"
    with pytest.raises(Rejected, match="identity_locked"):
        identity["reader"].collect()


@pytest.mark.parametrize(
    "change",
    [
        "version",
        "bytes",
        "missing",
        "duplicate_json",
        "nonfinite",
        "foreign_resources",
        "lineage",
        "serial",
        "terraform",
    ],
)
def test_incomplete_changed_or_malformed_identity_state_never_becomes_receipt(identity, change):
    s = identity
    if change == "version":
        s["versions"][2] = "replacement-version"
    elif change == "bytes":
        s["bodies"][2] += b" "
    elif change == "missing":
        s["bodies"][1] = None
    elif change == "duplicate_json":
        s["bodies"][1] = s["bodies"][2] = b'{"serial":1,"serial":2}'
    elif change == "nonfinite":
        s["bodies"][1] = s["bodies"][2] = b'{"serial":NaN}'
    else:
        state = deepcopy(s["state"])
        if change == "foreign_resources":
            state["resources"][0]["name"] = "foreign"
        elif change == "lineage":
            state["lineage"] = "not-a-lineage"
        elif change == "serial":
            state["serial"] = -1
        else:
            state["terraform_version"] = "other"
        s["bodies"][1] = s["bodies"][2] = json.dumps(state).encode()
    with pytest.raises(Rejected):
        s["reader"].collect()


@pytest.mark.parametrize(
    "metadata",
    [
        {"VersionId": None},
        {"VersionId": "null"},
        {"ServerSideEncryption": "aws:kms"},
        {"DeleteMarker": True},
        {"ContentLength": True},
        {"ContentLength": 1},
        {"ETag": "invalid"},
    ],
)
def test_state_response_without_current_complete_version_metadata_refuses(identity, metadata):
    identity["metadata"].update(metadata)
    with pytest.raises(Rejected):
        identity["reader"].collect()


def test_changed_backend_and_synthetic_action_refuse_before_transport(identity):
    s = identity
    s["reader"].backend["bucket"] = "idp-state-" + "b" * 20
    with pytest.raises(Rejected, match="scope_changed"):
        s["reader"].collect()
    assert not s["calls"]
    binding = deepcopy(s["c"].binding)
    binding["evidence_mode"] = "synthetic"
    with pytest.raises(Rejected, match="live_action_required"):
        RunnerIdentityStateReader(binding, s["backend"], s["c"].guard)
    assert not s["calls"]


@pytest.mark.parametrize("mode,step", [("synthetic", "writers_fenced"), ("aws", "git_retired")])
def test_both_readers_refuse_wrong_action_before_catalog_or_transport(identity, deployment, mode, step):
    binding = deepcopy(identity["c"].binding)
    binding["evidence_mode"], binding["step"] = mode, step

    def forbidden(_):
        pytest.fail("the wrong action must refuse before any catalog read")

    with pytest.raises(Rejected, match="live_action_required"):
        RunnerIdentityStateReader(binding, identity["backend"], forbidden)
    with pytest.raises(Rejected, match="live_action_required"):
        DeploymentWriterReader(binding, deployment["selected"], deployment["client"], forbidden)
    assert not identity["calls"] and not deployment["calls"] and not deployment["git_calls"]


@pytest.mark.parametrize("kind", ["identity", "deployment"])
def test_scope_changed_during_collection_refuses(identity, deployment, monkeypatch, kind):
    s = identity if kind == "identity" else deployment
    original = identity["run"] if kind == "identity" else deployment["run"]

    def run(*args, **kwargs):
        result = original(*args, **kwargs)
        if kind == "identity":
            s["reader"].backend["workspace_key_prefix"] += "-changed"
        else:
            s["reader"].selected["application"]["definition_sha256"] = "c" * 64
        return result

    monkeypatch.setattr(module.subprocess, "run", run)
    with pytest.raises(Rejected, match="scope_changed|application_changed"):
        s["reader"].collect()


def test_action_change_after_reads_refuses_receipt(identity):
    s = identity
    original = module.subprocess.run

    def run(*args, **kwargs):
        result = original(*args, **kwargs)
        if len(s["calls"]) == 4:
            s["catalog"]["service"]["desired_state"] = "present"
        return result

    module.subprocess.run = run
    with pytest.raises(Rejected, match="current_intent"):
        s["reader"].collect()


@pytest.mark.parametrize("failure", ["denied", "timeout", "bad_json"])
def test_state_failure_never_retries_or_exposes_raw_response(identity, monkeypatch, failure):
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        if failure == "timeout":
            raise TimeoutExpired("state-read", 30)
        return CompletedProcess(
            args, 1 if failure == "denied" else 0, "private-response", "AccessDenied private-response"
        )

    monkeypatch.setattr(module.subprocess, "run", run)
    with pytest.raises((Rejected, TimeoutExpired)) as error:
        identity["reader"].collect()
    assert "private-response" not in str(error.value) and len(calls) == 1


@pytest.fixture
def deployment(case, monkeypatch):
    binding, catalog, selected, physical, _ = deepcopy(case)
    binding["evidence_mode"] = catalog["execution"]["plan"]["evidence_mode"] = "aws"
    catalog["binding"] = deepcopy(binding)
    calls, git_calls, responses = [], [], []

    def guard(_):
        return deepcopy(catalog)

    def respond(request):
        calls.append(request)
        return responses.pop(0) if responses else httpx.Response(200, json=deepcopy(physical["application"]))

    def run(args, **kwargs):
        git_calls.append((args, kwargs))
        return CompletedProcess(args, 0, selected["head"] + "\trefs/heads/" + selected["branch"] + "\n", "")

    monkeypatch.setattr(module.subprocess, "run", run)
    with httpx.Client(
        base_url="https://kubernetes.invalid", transport=httpx.MockTransport(respond)
    ) as client:
        reader = DeploymentWriterReader(binding, selected, client, guard)
        yield locals()


def test_deployment_objects_feed_existing_delayed_writer_checks(deployment, monkeypatch):
    s = deployment
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    physical = s["reader"].collect()
    assert all(
        deployment_writer_preconditions(s["binding"], s["catalog"], s["selected"], physical)[
            "checks"
        ].values()
    )
    assert len(s["calls"]) == 1 and len(s["git_calls"]) == 2
    assert s["calls"][0].method == "GET" and not s["calls"][0].url.query
    for args, kwargs in s["git_calls"]:
        assert args[-5:] == [
            "ls-remote",
            "--exit-code",
            "--refs",
            REPOSITORY,
            "refs/heads/" + s["selected"]["branch"],
        ]
        assert kwargs["env"]["GIT_CONFIG_GLOBAL"] == "/dev/null" and "GIT_CONFIG_COUNT" not in kwargs["env"]
        assert not Path(kwargs["cwd"]).exists()


@pytest.mark.parametrize("change", ["head", "duplicate_ref", "wrong_ref", "unavailable", "timeout"])
def test_deployment_branch_change_during_application_read_refuses(deployment, monkeypatch, change):
    s = deployment
    original = module.subprocess.run

    def run(args, **kwargs):
        result = original(args, **kwargs)
        if len(s["git_calls"]) != 2:
            return result
        if change == "timeout":
            raise TimeoutExpired("branch-read", 30)
        if change == "unavailable":
            return CompletedProcess(args, 128, "", "private-error")
        text = result.stdout
        if change == "head":
            text = "c" * 40 + text[40:]
        elif change == "duplicate_ref":
            text += text
        else:
            text = text.replace("refs/heads/", "refs/tags/")
        return CompletedProcess(args, 0, text, "")

    monkeypatch.setattr(module.subprocess, "run", run)
    with pytest.raises((Rejected, TimeoutExpired)):
        s["reader"].collect()
    assert len(s["git_calls"]) == 2


@pytest.mark.parametrize(
    "change", ["uid", "spec", "deleting", "api", "missing", "redirect", "denied", "list"]
)
def test_changed_or_unavailable_application_refuses(deployment, change):
    s = deployment
    app = s["physical"]["application"]
    if change == "uid":
        app["metadata"]["uid"] = "replacement"
    elif change == "spec":
        app["spec"]["source"]["targetRevision"] = "c" * 40
    elif change == "deleting":
        app["metadata"]["deletionTimestamp"] = datetime.now(UTC).isoformat()
    elif change == "api":
        app["apiVersion"] = "foreign/v1"
    else:
        s["responses"].append(
            httpx.Response({"missing": 404, "redirect": 302, "denied": 403, "list": 200}[change], json=[])
        )
    with pytest.raises(Rejected):
        s["reader"].collect()
    assert len(s["git_calls"]) == 1


def test_deployment_scope_change_refuses_before_external_read(deployment):
    s = deployment
    s["reader"].selected["head"] = "c" * 40
    with pytest.raises(Rejected, match="scope_changed"):
        s["reader"].collect()
    assert not s["calls"] and not s["git_calls"]


def test_catalog_change_after_deployment_read_refuses(deployment, monkeypatch):
    s = deployment
    original = module.subprocess.run

    def run(*args, **kwargs):
        result = original(*args, **kwargs)
        if len(s["git_calls"]) == 2:
            s["catalog"]["operation"]["workflow_run_id"] = str(uuid4())
        return result

    monkeypatch.setattr(module.subprocess, "run", run)
    with pytest.raises(Rejected, match="reserved_action_mismatch"):
        s["reader"].collect()


@pytest.mark.parametrize("kind", ["identity", "deployment"])
def test_slow_collection_cannot_return_a_fresh_receipt(identity, deployment, monkeypatch, kind):
    reader = identity["reader"] if kind == "identity" else deployment["reader"]
    original = datetime.now(UTC)

    class Clock:
        reads = 0

        @classmethod
        def now(cls, _):
            cls.reads += 1
            return original + timedelta(seconds=31 if cls.reads > 1 else 0)

    monkeypatch.setattr(module, "datetime", Clock)
    # These fixtures share the patched subprocess module; restore the needed transport.
    if kind == "identity":
        identity_run = identity["run"]
        monkeypatch.setattr(module.subprocess, "run", identity_run)
    with pytest.raises(Rejected, match="stale_observation"):
        reader.collect()


@pytest.mark.parametrize("moving", [False, True])
def test_actual_local_git_ref_is_read_and_movement_refuses(case, tmp_path, monkeypatch, moving):
    binding, catalog, selected, physical, _ = deepcopy(case)
    binding["evidence_mode"] = catalog["execution"]["plan"]["evidence_mode"] = "aws"
    catalog["binding"] = deepcopy(binding)
    remote = tmp_path / "remote.git"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("AWS_", "TF_", "GIT_"))} | {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Fixture",
        "GIT_COMMITTER_NAME": "Fixture",
        "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
        "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
    }

    def git(*args, data=None):
        return real_run(
            ["git", *args], input=data, env=env, capture_output=True, text=True, check=True
        ).stdout.strip()

    git("init", "--bare", str(remote))
    tree = git("--git-dir=" + str(remote), "mktree", data="")
    head = git("--git-dir=" + str(remote), "commit-tree", tree, data="First fixture commit\n")
    next_head = git("--git-dir=" + str(remote), "commit-tree", tree, "-p", head, data="Next fixture commit\n")
    ref = "refs/heads/" + selected["branch"]
    git("--git-dir=" + str(remote), "update-ref", ref, head)
    selected["head"] = head
    monkeypatch.setattr(module, "REPOSITORY", str(remote))
    monkeypatch.setattr(module.subprocess, "run", real_run)

    def respond(request):
        if moving:
            git("--git-dir=" + str(remote), "update-ref", ref, next_head, head)
        return httpx.Response(200, json=physical["application"])

    with httpx.Client(
        base_url="https://kubernetes.invalid", transport=httpx.MockTransport(respond)
    ) as client:
        reader = DeploymentWriterReader(binding, selected, client, lambda _: deepcopy(catalog))
        if moving:
            with pytest.raises(Rejected, match="git_head_changed"):
                reader.collect()
        else:
            result = reader.collect()
            assert result["head"] == head
            assert all(deployment_writer_preconditions(binding, catalog, selected, result)["checks"].values())
