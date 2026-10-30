# ruff: noqa: F401, F811
"""Real local TLS, files and original journals; external services are simulated."""

import hashlib
import json
from copy import deepcopy
from datetime import timedelta
from pathlib import Path
from subprocess import CompletedProcess
from types import SimpleNamespace

import pytest
from test_state_reservation import state_case
from test_writer_runtime import (
    acquisition_case,
    auth_case,
    barriers_case,
    base_issuer_case,
    case,
    certificates,
    context_case,
    issuer_case,
    policy_case,
    publication_case,
    remote_case,
)
from test_writer_runtime import setup as runtime_case
from test_writer_sources import attachment_case, bootstrap_case
from test_writer_sources import wired as source_case

from platform_core import runner_state_probe as probe
from platform_core.deletion_inventory import checksum
from platform_core.runner_contract import Rejected
from platform_core.runner_state_probe import (
    OperatorRunnerStateProbe,
    RunnerStateCli,
    RunnerStateControl,
    state_scope,
    summarize_state,
)
from platform_core.web_identity import AwsFailure
from platform_core.writer_exchange import _Budget


@pytest.fixture
def setup(runtime_case):
    s = runtime_case
    fixture = state_case(s["driver"].binding, s["acquisition"]["s"]["catalog"])
    # The reader is an independent simulated operator control, not the held session.
    api = fixture[3]
    scope = state_scope(
        s["driver"].binding["service_id"], "111122223333", s["driver"].runner.selected["backend"]["bucket"]
    )
    obj = api.state
    meta = {
        "VersionId": obj["version_id"],
        "ETag": obj["etag"],
        "ContentLength": len(obj["body"]),
        "ContentRange": f"bytes 0-{len(obj['body']) - 1}/{len(obj['body'])}",
        "ServerSideEncryption": "AES256",
    }
    pin = summarize_state(obj["body"], meta, scope, s["driver"].binding["service_id"])
    state = {
        "calls": [],
        "controls": [],
        "pin": pin,
        "scope": scope,
        "error": None,
        "after": lambda: None,
        "control_after": lambda: None,
    }

    def control(selected, budget):
        assert selected == scope
        state["controls"].append(deepcopy(selected))
        state["control_after"]()
        now = s["issuer"].clock().isoformat()
        return {"scope": selected, "object": deepcopy(state["pin"]), "started_at": now, "observed_at": now}

    def read(selected, session, budget):
        assert selected == scope and session in s["holders"]["runner"].held.values()
        rows = json.loads(s["journal"].path.read_text())["runner_state"].values()
        assert sum(row["state"] == "dispatched" for row in rows) == 1
        state["calls"].append(session)
        if state["error"]:
            raise AwsFailure(state["error"])
        state["after"]()
        return deepcopy(state["pin"])

    state.update(control=control, read=read, object=obj, metadata=meta)
    s["state"] = state
    return s


def last_state_row(s):
    rows = list(json.loads(s["journal"].path.read_text())["runner_state"].values())
    return next((r for r in rows if r["state"] != "observed"), rows[-1])


def start(s, operator, record):
    record["client"].runner_state_api = s["state"]["read"]
    operator.open()
    operator.acquire("old")
    return OperatorRunnerStateProbe(operator, RunnerStateControl(s["journal"], s["state"]["control"]))


def fences(s):
    s["driver"].publisher.install("identity")
    s["driver"].publisher.install("repository")
    s["driver"].runner.install()


def test_allowed_then_old_and_later_denials_keep_real_sessions_and_original_records(setup):
    s = setup
    with s["connection"]("runner") as (operator, record):
        check = start(s, operator, record)
        assert check.baseline()["outcome"] == "allowed"
        old = s["holders"]["runner"].held["old"]
        fences(s)
        s["issuer"].agent_changes["AccessKeyId"] = "fixture-agent-new"
        operator.acquire("later")
        s["state"]["error"] = "AccessDenied"
        assert check.deny("old")["outcome"] == "denied"
        assert check.deny("later")["outcome"] == "denied"
        assert s["state"]["calls"][0] is s["state"]["calls"][1] is old
        assert s["state"]["calls"][2] is not old
        operator.finish()
    assert not record["errors"] and not s["driver"].held
    rows = s["journal"].read()["runner_state"]
    assert len(rows) == 3 and all(v["state"] == "observed" for v in rows.values())
    saved = s["journal"].path.read_text()
    for secret in ["SecretAccessKey", "SessionToken", "aws_ecr_repository", "fixture-agent-new"]:
        assert secret not in saved
    assert len(s["state"]["controls"]) == 6


@pytest.mark.parametrize(
    "code", ["NoSuchKey", "NoSuchBucket", "InvalidRange", "ExpiredToken", "SlowDown", "unclassified"]
)
def test_non_permission_errors_remain_uncertain_without_resend(setup, code):
    s = setup
    with s["connection"]("runner") as (operator, record):
        check = start(s, operator, record)
        check.baseline()
        fences(s)
        s["state"]["error"] = code
        with pytest.raises(Rejected):
            check.deny("old")
    rows = s["journal"].read()["runner_state"]
    row = next(r for r in rows.values() if r["envelope"]["mode"] == "denial")
    assert row["state"] == "returned" and row["result"]["outcome"] == "uncertain"
    assert len(s["state"]["calls"]) == 2


def test_unexpected_allowed_read_retains_only_bounded_object_pin(setup):
    s = setup
    with s["connection"]("runner") as (operator, record):
        check = start(s, operator, record)
        check.baseline()
        fences(s)
        with pytest.raises(Rejected):
            check.deny("old")
    row = last_state_row(s)
    assert row["state"] == "returned" and row["result"]["outcome"] == "allowed"
    assert row["result"]["object"] == s["state"]["pin"]


def test_baseline_is_required_before_denial(setup):
    s = setup
    with s["connection"]("runner") as (operator, record):
        check = start(s, operator, record)
        fences(s)
        with pytest.raises(Rejected):
            check.deny("old")
    assert not s["state"]["calls"] and not s["journal"].read().get("runner_state")


def test_baseline_after_fence_never_reaches_runner_api(setup):
    s = setup
    with s["connection"]("runner") as (operator, record):
        check = start(s, operator, record)
        fences(s)
        with pytest.raises(Rejected):
            check.baseline()
    assert not s["state"]["calls"]


def test_changed_current_object_blocks_even_explicit_access_denied(setup):
    s = setup
    with s["connection"]("runner") as (operator, record):
        check = start(s, operator, record)
        check.baseline()
        fences(s)
        s["state"]["pin"]["version_id"] = "replaced"
        s["state"]["error"] = "AccessDenied"
        with pytest.raises(Rejected):
            check.deny("old")
    assert len(s["state"]["calls"]) == 1


def test_result_survives_later_identity_failure(setup, monkeypatch):
    s = setup
    with s["connection"]("runner") as (operator, record):
        check = start(s, operator, record)
        session = s["holders"]["runner"].held["old"]
        s["state"]["after"] = lambda: monkeypatch.setattr(
            session, "verify", lambda: (_ for _ in ()).throw(Rejected("lost identity"))
        )
        with pytest.raises(Rejected):
            check.baseline()
    row = last_state_row(s)
    assert row["state"] == "returned" and row["result"]["outcome"] == "allowed"


@pytest.mark.parametrize("point", ["dispatch", "completion"])
def test_lost_ack_does_not_allow_read_replay(setup, monkeypatch, point):
    s = setup
    send = probe._send

    def fail(channel, raw, limit, budget):
        v = json.loads(raw)
        if (point == "dispatch" and "dispatch_sha256" in v) or (
            point == "completion" and "receipt_sha256" in v
        ):
            raise Rejected("lost ack")
        return send(channel, raw, limit, budget)

    with s["connection"]("runner") as (operator, record):
        check = start(s, operator, record)
        monkeypatch.setattr(probe, "_send", fail)
        with pytest.raises(Rejected):
            check.baseline()
    row = last_state_row(s)
    assert row["state"] == ("dispatched" if point == "dispatch" else "observed")
    assert len(s["state"]["calls"]) == (0 if point == "dispatch" else 1)


def test_reopening_component_cannot_repeat_baseline(setup):
    s = setup
    with s["connection"]("runner") as (operator, record):
        check = start(s, operator, record)
        check.baseline()
        again = OperatorRunnerStateProbe(operator, check.control)
        with pytest.raises(Rejected):
            again.baseline()
    assert len(s["state"]["calls"]) == 1


@pytest.mark.parametrize(
    "field,value",
    [
        ("key", "operator/identity/services/foreign/terraform.tfstate"),
        ("account", "000000000000"),
        ("range", "bytes=1-2"),
    ],
)
def test_changed_scope_is_refused_before_aws(setup, monkeypatch, field, value):
    s = setup
    send = probe._send

    def alter(channel, raw, limit, budget):
        v = json.loads(raw)
        if v.get("command") == "runner_state_read":
            v["scope"][field] = value
            raw = probe._canonical(v)
        return send(channel, raw, limit, budget)

    with s["connection"]("runner") as (operator, record):
        check = start(s, operator, record)
        monkeypatch.setattr(probe, "_send", alter)
        with pytest.raises(Rejected):
            check.baseline()
    assert not s["state"]["calls"]


@pytest.mark.parametrize(
    "change",
    [
        lambda m: m.update(ContentLength=True),
        lambda m: m.update(VersionId="null"),
        lambda m: m.update(ServerSideEncryption="aws:kms"),
        lambda m: m.update(ContentRange="bytes 0-1/99999999"),
        lambda m: m.update(DeleteMarker=True),
    ],
)
def test_incomplete_or_unversioned_object_cannot_establish_baseline(setup, change):
    s = setup
    meta = deepcopy(s["state"]["metadata"])
    change(meta)
    with pytest.raises(Rejected):
        summarize_state(
            s["state"]["object"]["body"], meta, s["state"]["scope"], s["driver"].binding["service_id"]
        )


def test_cli_uses_frozen_environment_current_key_and_private_ephemeral_body(setup, monkeypatch):
    s = setup
    seen = []
    with s["connection"]("runner") as (operator, record):
        start(s, operator, record)
        session = s["holders"]["runner"].held["old"]

        def run(args, **kw):
            seen.append((args, kw))
            path = Path(args[-1])
            assert path.stat().st_mode & 0o777 == 0o600
            path.write_bytes(s["state"]["object"]["body"])
            return CompletedProcess(args, 0, json.dumps(s["state"]["metadata"]).encode(), b"")

        monkeypatch.setattr(probe.subprocess, "run", run)
        monkeypatch.setenv("HTTPS_PROXY", "https://untrusted.invalid")
        monkeypatch.setenv("AWS_ENDPOINT_URL", "https://untrusted.invalid")
        result = RunnerStateCli()(s["state"]["scope"], session, _Budget(s["issuer"].clock, lambda: 0))
        assert result == s["state"]["pin"]
        operator.finish()
    args, kw = seen[0]
    assert "get-object" in args and "--version-id" not in args and "--range" in args
    assert args[args.index("--key") + 1] == s["state"]["scope"]["key"]
    assert "HTTPS_PROXY" not in kw["env"] and "AWS_ENDPOINT_URL" not in kw["env"]
    assert kw["env"]["AWS_MAX_ATTEMPTS"] == "1" and not Path(args[-1]).exists()


def test_invalid_object_response_fields_never_enter_journal(setup):
    s = setup
    marker = "private-unexpected-response-field"

    def malformed(scope, session, budget):
        return s["state"]["pin"] | {"SecretAccessKey": marker}

    with s["connection"]("runner") as (operator, record):
        start(s, operator, record)
        record["client"].runner_state_probe = None
        record["client"].runner_state_api = malformed
        check = OperatorRunnerStateProbe(operator, RunnerStateControl(s["journal"], s["state"]["control"]))
        with pytest.raises(Rejected):
            check.baseline()
    assert marker not in s["journal"].path.read_text()
    assert last_state_row(s)["result"]["outcome"] == "invalid"


@pytest.fixture
def source(source_case, monkeypatch):
    from platform_core.runner_state_sources import OriginalRunnerStateReader

    s = source_case
    r = s["r"]
    r.select()
    fixture = state_case(r.binding, s["b"]["b"]["catalog"])
    model = json.loads(s["path"].read_text())
    model["state"] = json.loads(fixture[3].state["body"])
    s["path"].write_text(json.dumps(model))
    execute = r._execute

    def current(args, *rest):
        result = execute(args, *rest)
        if "--range" in args:
            size = result["ContentLength"]
            result["ContentRange"] = f"bytes 0-{size - 1}/{size}"
        return result

    monkeypatch.setattr(r, "_execute", current)
    reader = OriginalRunnerStateReader(r)
    return s, reader


def test_operator_source_reads_only_current_service_object_with_original_frozen_identity(source):
    s, reader = source
    budget = _Budget(s["b"]["catalog"].clock, lambda: 0)
    value = reader(deepcopy(reader.scope), budget)
    assert value["scope"]["key"] == f"services/{s['r'].binding['service_id']}/terraform.tfstate"
    assert value["object"]["version_id"] == "current-version"
    model = json.loads(s["path"].read_text())
    call = model["requests"][-1]
    assert call["identity_matches"] and not model["writes"]
    assert call["argv"][call["argv"].index("--key") + 1] == reader.scope["key"]
    assert "--range" in call["argv"] and "--version-id" not in call["argv"]
    assert "--expected-bucket-owner" in call["argv"]


@pytest.mark.parametrize("fault", ["scope", "selection"])
def test_operator_source_drift_refuses_before_process(source, fault):
    s, reader = source
    before = len(json.loads(s["path"].read_text())["requests"])
    scope = deepcopy(reader.scope)
    if fault == "scope":
        scope["key"] += "foreign"
    else:
        s["r"].selected["runner"]["role"]["id"] = "foreign"
    with pytest.raises(Rejected):
        reader(scope, _Budget(s["b"]["catalog"].clock, lambda: 0))
    assert len(json.loads(s["path"].read_text())["requests"]) == before


def test_object_disappearance_after_denied_read_does_not_complete_probe(setup):
    s = setup
    with s["connection"]("runner") as (operator, record):
        check = start(s, operator, record)
        check.baseline()
        fences(s)
        s["state"]["error"] = "AccessDenied"
        controls = len(s["state"]["controls"])

        def disappear():
            if len(s["state"]["controls"]) >= controls + 2:
                raise AwsFailure("NoSuchKey")

        s["state"]["control_after"] = disappear
        with pytest.raises(Rejected):
            check.deny("old")
    row = last_state_row(s)
    assert row["state"] == "returned" and row["result"]["outcome"] == "denied"


def test_returned_different_object_never_satisfies_allowed_baseline(setup):
    s = setup
    with s["connection"]("runner") as (operator, record):
        check = start(s, operator, record)
        record["client"].runner_state_api = lambda scope, session, budget: (
            s["state"]["pin"] | {"version_id": "different-current-version"}
        )
        with pytest.raises(Rejected):
            check.baseline()
    row = last_state_row(s)
    assert row["state"] == "returned" and row["result"]["object"]["version_id"] == "different-current-version"


def test_pending_state_read_blocks_new_identity_observation_after_reopen(setup):
    s = setup
    with s["connection"]("runner") as (operator, record):
        check = start(s, operator, record)
        s["state"]["error"] = "NoSuchKey"
        with pytest.raises(Rejected):
            check.baseline()
    with pytest.raises(Rejected):
        s["journal"].prepare("runner", "old")


def test_explicit_denial_cannot_substitute_for_prior_allowed_read(setup):
    s = setup
    with s["connection"]("runner") as (operator, record):
        check = start(s, operator, record)
        s["state"]["error"] = "AccessDenied"
        with pytest.raises(Rejected):
            check.baseline()
    row = last_state_row(s)
    assert row["state"] == "returned" and row["result"]["outcome"] == "denied"


def test_control_scope_changed_by_callback_is_refused_before_holder_read(setup):
    s = setup
    with s["connection"]("runner") as (operator, record):
        operator.open()
        operator.acquire("old")
        control = None

        def changed(scope, budget):
            control.scope["bucket"] = "idp-state-bbbbbbbbbbbb"
            now = s["issuer"].clock().isoformat()
            return {
                "scope": deepcopy(control.scope),
                "object": s["state"]["pin"],
                "started_at": now,
                "observed_at": now,
            }

        def invoked(scope, session, budget):
            s["state"]["calls"].append(scope)
            return s["state"]["pin"]

        record["client"].runner_state_api = invoked
        control = RunnerStateControl(s["journal"], changed)
        with pytest.raises(Rejected):
            OperatorRunnerStateProbe(operator, control).baseline()
    assert not s["state"]["calls"]
