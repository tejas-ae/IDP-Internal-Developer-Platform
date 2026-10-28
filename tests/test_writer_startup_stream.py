# ruff: noqa: F401, F811
"""Actual binary pipes; original action observations and elapsed time simulated."""

import os

import pytest
from test_writer_startup import advance, case, setup
from test_writer_stdio import pipes

from platform_core import writer_stdio as stdio
from platform_core.runner_contract import Rejected


def empty(descriptor):
    os.set_blocking(descriptor, False)
    with pytest.raises(BlockingIOError):
        os.read(descriptor, 1024)


def test_local_marker_does_not_finish_window_before_authentication(setup):
    budget = setup["make"]().start()
    advance(setup, 59)
    with pipes() as (source, send_source, read_output, output):
        with stdio.StdioSocket(source, output, side="operator", startup=budget) as stream:
            assert os.read(read_output, len(stdio.MAGIC)) == stdio.MAGIC
            assert budget.state == "active" and budget.remaining() == 1
            # Only the authenticated runtime can supply this later transition.
            budget.complete()
            advance(setup, 1000)
            assert budget.limit(900) == 900
            os.write(send_source, b"after-startup")
            stream.connection.settimeout(2)
            assert stream.connection.recv(13) == b"after-startup"
    assert not stream.error


@pytest.mark.parametrize("state", ["prepared", "expired", "completed"])
def test_marker_cannot_start_an_inactive_or_reused_window(setup, state):
    budget = setup["make"]()
    if state != "prepared":
        budget.start()
        if state == "expired":
            advance(setup, 60)
        else:
            budget.complete()
    with pipes() as (source, _, read_output, output):
        stream = stdio.StdioSocket(source, output, side="operator", startup=budget)
        with pytest.raises(Rejected):
            stream.__enter__()
        assert budget.state == "failed" and stream.used
        empty(read_output)
        os.fstat(source)
        os.fstat(output)
        with pytest.raises(Rejected, match="already_used"):
            stream.__enter__()


def test_expiry_while_waiting_for_a_writable_pipe_sends_no_marker(setup, monkeypatch):
    budget = setup["make"]().start()
    advance(setup, 59)
    original = stdio.select.select
    waits = []

    def delayed(readable, writable, errors, timeout):
        waits.append(timeout)
        result = original(readable, writable, errors, timeout)
        advance(setup, 2)
        return result

    monkeypatch.setattr(stdio.select, "select", delayed)
    with pipes() as (source, _, read_output, output):
        stream = stdio.StdioSocket(source, output, side="operator", startup=budget)
        with pytest.raises(Rejected, match="startup_deadline"):
            stream.__enter__()
        assert waits == [1] and budget.state == "failed"
        assert os.get_blocking(source) and os.get_blocking(output)
        empty(read_output)


def test_partial_marker_cannot_receive_a_fresh_window(setup, monkeypatch):
    budget = setup["make"]().start()
    original = stdio.os.write
    writes = []

    def partial(descriptor, raw):
        sent = original(descriptor, raw[:4])
        writes.append(sent)
        advance(setup, 60)
        return sent

    monkeypatch.setattr(stdio.os, "write", partial)
    with pipes() as (source, _, read_output, output):
        stream = stdio.StdioSocket(source, output, side="operator", startup=budget)
        with pytest.raises(Rejected, match="startup_deadline"):
            stream.__enter__()
        assert writes == [4] and os.read(read_output, 4) == stdio.MAGIC[:4]
        assert stream.connection is None and budget.state == "failed"
        empty(read_output)


def test_replacing_the_budget_refuses_and_consumes_the_original_attempt(setup):
    original = setup["make"]().start()
    with pipes() as (source, _, read_output, output):
        stream = stdio.StdioSocket(source, output, side="operator", startup=original)
        stream.startup = None
        with pytest.raises(Rejected, match="startup_changed"):
            stream.__enter__()
        assert original.state == "failed"
        empty(read_output)


def test_holder_side_cannot_complete_the_operator_window(setup):
    budget = setup["make"]().start()
    with pipes() as (source, _, _, output):
        with pytest.raises(Rejected, match="operator_startup"):
            stdio.StdioSocket(source, output, side="holder", startup=budget)
    assert budget.state == "active"
