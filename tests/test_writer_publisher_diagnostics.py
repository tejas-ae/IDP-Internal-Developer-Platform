"""Failure reports carry fixed codes without private capability material."""

import importlib
import json
from pathlib import Path

import pytest

from platform_core.runner_contract import Rejected


@pytest.fixture
def publisher(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("writer_publisher")


@pytest.mark.parametrize(
    "error, reason",
    [
        (Rejected("profile_grant_shape"), "profile_grant_shape"),
        (ValueError("private-fetch-url?signature=do-not-print"), "unclassified"),
        (Rejected("profile_grant_shape private-value"), "unclassified"),
    ],
)
def test_grant_failure_emits_only_a_fixed_reason(publisher, monkeypatch, capsys, error, reason):
    private = "private-fetch-url?signature=do-not-print"
    monkeypatch.setenv("IDP_HOLDER_FETCH_GRANT", private)

    def reject(raw):
        assert raw == private.encode()
        raise error

    monkeypatch.setattr(publisher, "FetchGrant", reject)
    assert publisher.main([]) == 1
    output = capsys.readouterr()
    assert not output.out and private not in output.err
    assert json.loads(output.err) == {"publisher_stopped": True, "stage": "grant", "reason": reason}


def test_wrapped_job_failure_keeps_the_safe_inner_reason(publisher, monkeypatch, capsys):
    monkeypatch.setenv("IDP_HOLDER_FETCH_GRANT", "private grant")
    monkeypatch.setattr(publisher, "FetchGrant", lambda raw: object())
    monkeypatch.setattr(publisher, "HostedExecution", lambda *args: object())

    class Fetcher:
        def __init__(self, *args):
            pass

        def fetch(self, build_holder):
            try:
                raise Rejected("writer_context_later_step_started")
            except Rejected:
                raise Rejected("profile_fetch_unresolved_no_retry") from None

    monkeypatch.setattr(publisher, "PublisherProfileFetcher", Fetcher)
    assert publisher.main([]) == 1
    output = capsys.readouterr()
    assert not output.out
    assert json.loads(output.err) == {
        "publisher_stopped": True,
        "stage": "profile_fetch",
        "reason": "writer_context_later_step_started",
    }
    assert "private grant" not in output.err and "Traceback" not in output.err
