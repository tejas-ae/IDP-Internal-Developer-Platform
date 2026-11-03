# ruff: noqa: F401, F811
"""Real operator assembly with cumulative provider latency; no external services."""

from datetime import timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from test_writer_bootstrap import (
    acquisition_case,
    attachment_case,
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
from test_writer_bootstrap import setup as bootstrap_case
from test_writer_pod import running
from test_writer_pod import setup as pod_case

from platform_core.runner_contract import Rejected
from platform_core.writer_bootstrap import OriginalWriterOperator
from platform_core.writer_startup import HolderStartupBudget


@pytest.fixture(scope="session")
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.mark.parametrize("already_running", [0, 20])
@pytest.mark.parametrize("snapshot_seconds", [0, 10, 15, 20, 30])
def test_real_assembly_charges_repeated_reads_and_preserves_partial_state(
    pod_case, monkeypatch, already_running, snapshot_seconds
):
    s = pod_case
    source = s["sources"]()
    running(s)
    holder = source.runner_holder
    tick = [100.0]
    budget = HolderStartupBudget(
        s["catalog"].binding,
        holder.selected,
        s["catalog"].guard,
        clock=s["a"]["issuer"].clock,
        monotonic=lambda: tick[0],
    )
    holder.client.startup = budget
    budget.start(started_at=s["a"]["issuer"].now - timedelta(seconds=already_running))
    api = source.publisher_api
    original_snapshot = api.snapshot
    calls = []

    def timed_snapshot():
        # Model elapsed I/O using the conservative monotonic clock. Native
        # observation bodies and their wall-clock timestamps stay untouched.
        tick[0] += snapshot_seconds
        calls.append(snapshot_seconds)
        return original_snapshot()

    monkeypatch.setattr(api, "snapshot", timed_snapshot)

    def make(**kwargs):
        return OriginalWriterOperator(s["selection"], s["catalog"], source, **kwargs)

    operator = make(create=True, startup=budget)
    if already_running + 3 * snapshot_seconds < 60:
        with operator:
            assert budget.remaining() == 60 - already_running - 3 * snapshot_seconds
            assert operator.acquisitions._load()["slots"] == {}
            assert operator.remote.read()["requests"] == {}
            assert budget.state == "active"
        assert len(calls) == 3
    else:
        with pytest.raises(Rejected, match="holder_startup_deadline"):
            with operator:
                pytest.fail("An expired assembly must not become usable")
        assert operator.closed and budget.state == "failed"
        before = {p.name: p.read_bytes() for p in s["directory"].iterdir()}
        assert {
            "operator.lock",
            "publisher-fence.json",
            "runner-fence.json",
            "acquisitions.lock",
        } <= set(before)
        assert set(before) <= {
            "operator.lock",
            "publisher-fence.json",
            "runner-fence.json",
            "acquisitions.lock",
            "acquisitions.json",
            "remote-acquisitions.json",
            "holder-observations.json",
        }
        assert "publisher-probes.json" not in before
        # A failed constructor is not a complete reopenable coordinator, and
        # its original files cannot be erased to manufacture another attempt.
        for create in (False, True):
            with pytest.raises(Rejected):
                with make(create=create):
                    pytest.fail("Partial history must remain refused")
            assert {p.name: p.read_bytes() for p in s["directory"].iterdir()} == before
