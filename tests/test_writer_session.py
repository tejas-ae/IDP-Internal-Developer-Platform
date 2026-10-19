"""Local identity/clock/transport faults; no credentials are issued or used on AWS."""

import json
import subprocess
from copy import deepcopy
from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from platform_core import writer_session as module
from platform_core.runner_contract import Rejected
from platform_core.web_identity import AwsFailure
from platform_core.writer_session import WriterSession

SID = "ec2772e6-a404-4aef-a5fd-64a0250c1032"
ACCOUNT = "111122223333"
NOW = datetime(2026, 10, 18, tzinfo=UTC)


def fixture(kind="publisher", reader=None, clock=None):
    name = ("idp-publish-" if kind == "publisher" else "idp-run-") + SID.replace("-", "")
    role = {"name": name, "arn": f"arn:aws:iam::{ACCOUNT}:role/{name}", "id": "AROA" + "A" * 17}
    credentials = {
        "AccessKeyId": "fixture-access",
        "SecretAccessKey": "fixture-secret",
        "SessionToken": "fixture-token",
        "Expiration": (NOW + timedelta(minutes=15)).isoformat(),
    }
    actor = {
        "Account": ACCOUNT,
        "Arn": f"arn:aws:sts::{ACCOUNT}:assumed-role/{name}/fixture-session",
        "UserId": role["id"] + ":fixture-session",
    }
    session = WriterSession(
        SID,
        ACCOUNT,
        kind,
        role,
        credentials,
        clock=clock or (lambda: NOW),
        reader=reader or (lambda env: deepcopy(actor)),
    )
    return session, role, credentials, actor


@pytest.mark.parametrize("kind", ["publisher", "runner"])
def test_exact_role_session_metadata_has_no_raw_identity_or_credentials(kind):
    session, role, credentials, actor = fixture(kind)
    value = session.verify()
    assert value["kind"] == kind and value["remaining_seconds"] == 900
    assert value["permission_denial_verified"] is False
    encoded = json.dumps(value) + repr(session)
    assert all(v not in encoded for k, v in credentials.items() if k != "Expiration")
    assert role["id"] not in encoded and actor["Arn"] not in encoded


@pytest.mark.parametrize(
    "field,value",
    [
        ("Account", "444455556666"),
        ("Arn", "arn:aws:iam::111122223333:user/operator"),
        ("UserId", "AROA" + "B" * 17 + ":fixture-session"),
        ("UserId", "AROA" + "A" * 17 + ":other-session"),
        ("UserId", "AROA" + "A" * 17 + ":fixture-session:extra"),
        ("UserId", "AROA" + "A" * 17 + ":x"),
        ("UserId", None),
    ],
)
def test_replaced_role_or_wrong_identity_refuses_even_if_role_name_matches(field, value):
    _, _, _, actor = fixture()
    actor[field] = value
    session, *_ = fixture(reader=lambda env: actor)
    with pytest.raises(Rejected, match="identity_mismatch"):
        session.verify()


def test_source_dictionaries_and_environment_copies_cannot_refresh_the_session():
    session, role, credentials, _ = fixture()
    original = session.verify()["session_sha256"]
    credentials["AccessKeyId"] = "replacement-access"
    role["id"] = "AROA" + "B" * 17
    env = session.environment()
    env["AWS_ACCESS_KEY_ID"] = "foreign-access"
    assert session.environment()["AWS_ACCESS_KEY_ID"] == "fixture-access"
    assert session.verify()["session_sha256"] == original


def test_different_key_for_same_arn_user_and_expiry_is_a_different_session():
    a, role, credentials, actor = fixture()
    credentials["AccessKeyId"] = "fresh-access"
    b = WriterSession(
        SID, ACCOUNT, "publisher", role, credentials, clock=lambda: NOW, reader=lambda env: actor
    )
    assert a.verify()["session_sha256"] != b.verify()["session_sha256"]


def test_provider_chain_and_endpoint_overrides_are_removed(monkeypatch):
    for key in [
        "AWS_PROFILE",
        "AWS_ENDPOINT_URL",
        "AWS_ENDPOINT_URL_STS",
        "AWS_WEB_IDENTITY_TOKEN_FILE",
        "AWS_ROLE_ARN",
        "AWS_CONTAINER_CREDENTIALS_FULL_URI",
        "AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE",
        "AWS_CA_BUNDLE",
        "AWS_SHARED_CREDENTIALS_FILE",
        "AWS_ACCESS_KEY_ID",
        "AWS_DEFAULT_REGION",
    ]:
        monkeypatch.setenv(key, "fixture-foreign")
    session, *_ = fixture()
    env = session.environment()
    assert "fixture-foreign" not in env.values()
    assert (
        env["AWS_ACCESS_KEY_ID"] == "fixture-access"
        and env["AWS_CONFIG_FILE"] == env["AWS_SHARED_CREDENTIALS_FILE"] == module.os.devnull
    )
    assert env["AWS_EC2_METADATA_DISABLED"] == "true" and env["AWS_MAX_ATTEMPTS"] == "1"


@pytest.mark.parametrize(
    "expiry",
    [
        "invalid",
        "2026-10-18T00:10:00",
        (NOW - timedelta(seconds=1)).isoformat(),
        (NOW + timedelta(seconds=30)).isoformat(),
    ],
)
def test_bad_or_short_lived_credentials_refuse_before_identity_call(expiry):
    _, role, credentials, _ = fixture()
    credentials["Expiration"] = expiry
    with pytest.raises(Rejected):
        WriterSession(
            SID,
            ACCOUNT,
            "publisher",
            role,
            credentials,
            clock=lambda: NOW,
            reader=lambda env: pytest.fail("no request permitted"),
        )


@pytest.mark.parametrize("missing", ["AccessKeyId", "SecretAccessKey", "SessionToken", "Expiration"])
def test_incomplete_temporary_credentials_refuse(missing):
    _, role, credentials, _ = fixture()
    del credentials[missing]
    with pytest.raises(Rejected, match="temporary_credentials_required"):
        WriterSession(SID, ACCOUNT, "publisher", role, credentials, clock=lambda: NOW)


@pytest.mark.parametrize("elapsed", [-1, 31, 875])
def test_clock_reversal_slow_read_or_expiry_during_read_refuses(elapsed):
    current = [NOW]
    _, _, _, actor = fixture()

    def read(env):
        current[0] += timedelta(seconds=elapsed)
        return actor

    session, *_ = fixture(reader=read, clock=lambda: current[0])
    with pytest.raises(Rejected):
        session.verify()


def test_clock_and_expiry_keep_timezone_offsets():
    _, role, credentials, actor = fixture()
    credentials["Expiration"] = (
        (NOW + timedelta(minutes=15)).astimezone(timezone(timedelta(hours=5, minutes=30))).isoformat()
    )
    session = WriterSession(
        SID, ACCOUNT, "publisher", role, credentials, clock=lambda: NOW, reader=lambda env: actor
    )
    assert session.verify()["remaining_seconds"] == 900


def test_transport_is_one_fixed_regional_identity_read_without_secret_arguments(monkeypatch):
    _, role, credentials, actor = fixture()
    calls = []

    def run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout=json.dumps(actor), stderr="")

    monkeypatch.setattr(module.subprocess, "run", run)
    session = WriterSession(SID, ACCOUNT, "publisher", role, credentials, clock=lambda: NOW)
    session.verify()
    args, options = calls[0]
    assert len(calls) == 1 and args[:3] == ["aws", "sts", "get-caller-identity"]
    assert args[args.index("--endpoint-url") + 1] == module.ENDPOINT
    assert "fixture-secret" not in args and "fixture-token" not in args
    assert options["capture_output"] and options["timeout"] == 30


@pytest.mark.parametrize("code", ["ExpiredToken", "AccessDenied", "InvalidClientTokenId"])
def test_identity_service_failure_exposes_only_code_and_is_not_denial_proof(monkeypatch, code):
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda *a, **kw: SimpleNamespace(
            returncode=1,
            stdout="fixture-private-body",
            stderr=f"An error occurred ({code}): fixture-secret fixture-token",
        ),
    )
    _, role, credentials, _ = fixture()
    session = WriterSession(SID, ACCOUNT, "publisher", role, credentials, clock=lambda: NOW)
    with pytest.raises(AwsFailure) as error:
        session.verify()
    assert (
        error.value.code == code
        and "fixture-secret" not in str(error.value)
        and "fixture-token" not in str(error.value)
    )


@pytest.mark.parametrize("body", ["not JSON", "[]", "null", "x" * 1000001])
def test_malformed_identity_response_is_refused_without_echoing_body(monkeypatch, body):
    monkeypatch.setattr(
        module.subprocess, "run", lambda *a, **kw: SimpleNamespace(returncode=0, stdout=body, stderr="")
    )
    _, role, credentials, _ = fixture()
    session = WriterSession(SID, ACCOUNT, "publisher", role, credentials, clock=lambda: NOW)
    with pytest.raises(Rejected):
        session.verify()


def test_timeout_is_uncertain_and_never_retried(monkeypatch):
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        raise subprocess.TimeoutExpired(args, 30, output="fixture-secret")

    monkeypatch.setattr(module.subprocess, "run", run)
    _, role, credentials, _ = fixture()
    session = WriterSession(SID, ACCOUNT, "publisher", role, credentials, clock=lambda: NOW)
    with pytest.raises(Rejected, match="identity_timeout") as error:
        session.verify()
    assert len(calls) == 1 and "fixture-secret" not in str(error.value)


@pytest.mark.parametrize("change", ["service", "account", "kind", "name", "arn", "id", "role"])
def test_foreign_or_malformed_selection_refuses_before_any_identity_read(change):
    _, role, credentials, _ = fixture()
    sid, account, kind = SID, ACCOUNT, "publisher"
    if change == "service":
        sid = "not-a-service"
    elif change == "account":
        account = "not-an-account"
    elif change == "kind":
        kind = "operator"
    elif change == "name":
        role["name"] = "idp-run-" + SID.replace("-", "")
    elif change == "arn":
        role["arn"] = role["arn"].replace(ACCOUNT, "444455556666")
    elif change == "id":
        role["id"] = "AROA-short"
    else:
        role = None
    with pytest.raises(Rejected):
        WriterSession(
            sid,
            account,
            kind,
            role,
            credentials,
            clock=lambda: NOW,
            reader=lambda env: pytest.fail("no request permitted"),
        )


def test_longer_issuer_expiry_is_preserved_without_guessing_role_session_duration():
    _, role, credentials, actor = fixture("runner")
    credentials["Expiration"] = (NOW + timedelta(hours=6)).isoformat()
    session = WriterSession(
        SID, ACCOUNT, "runner", role, credentials, clock=lambda: NOW, reader=lambda env: actor
    )
    assert session.verify()["remaining_seconds"] == 21600


def test_naive_operator_clock_refuses_before_identity_request():
    _, role, credentials, _ = fixture()
    with pytest.raises(Rejected, match="clock_invalid"):
        WriterSession(
            SID,
            ACCOUNT,
            "publisher",
            role,
            credentials,
            clock=lambda: NOW.replace(tzinfo=None),
            reader=lambda env: pytest.fail("no request permitted"),
        )


@pytest.mark.parametrize("name", ["x", "bad/name", "a" * 65])
def test_invalid_planned_session_name_refuses_before_identity_read(name):
    _, role, credentials, _ = fixture()
    with pytest.raises(Rejected, match="expected_name"):
        WriterSession(SID, ACCOUNT, "publisher", role, credentials, clock=lambda: NOW, session_name=name)


def test_coherent_identity_for_an_unplanned_session_name_is_refused():
    _, role, credentials, actor = fixture()
    session = WriterSession(
        SID,
        ACCOUNT,
        "publisher",
        role,
        credentials,
        clock=lambda: NOW,
        reader=lambda env: actor,
        session_name="planned-different-session",
    )
    with pytest.raises(Rejected, match="identity_mismatch"):
        session.verify()


def test_expiry_format_or_metadata_change_cannot_make_credentials_fresh():
    a, role, credentials, actor = fixture()
    original = a.verify()["session_sha256"]
    for expiry in [credentials["Expiration"].replace("+00:00", "Z"), (NOW + timedelta(hours=1)).isoformat()]:
        credentials["Expiration"] = expiry
        b = WriterSession(
            SID, ACCOUNT, "publisher", role, credentials, clock=lambda: NOW, reader=lambda env: actor
        )
        assert b.verify()["session_sha256"] == original
        assert b.verify()["session_binding_version"] == 2
