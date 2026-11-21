"""An existing fetch window is charged, never extended by local preparation."""

from datetime import UTC, datetime, timedelta

import pytest

from platform_core.runner_contract import Rejected
from platform_core.writer_bootstrap_deadline import PROFILE_FETCH_SECONDS, PublisherBootstrapDeadline


def deadline(age=0):
    now = [datetime(2026, 11, 21, 18, 0, tzinfo=UTC)]
    tick = [10.0]
    budget = PublisherBootstrapDeadline(
        "a" * 64, (now[0] - timedelta(seconds=age)).isoformat(), lambda: now[0], monotonic=lambda: tick[0]
    )
    return budget, now, tick


def test_existing_step_age_is_charged_before_local_setup():
    budget, now, tick = deadline(110)
    assert PROFILE_FETCH_SECONDS == 120 and budget.remaining("a" * 64) == 10
    now[0] += timedelta(seconds=4)
    tick[0] += 4
    assert budget.remaining("a" * 64) == 6


def test_monotonic_clock_expires_even_if_wall_clock_stalls():
    budget, now, tick = deadline(119)
    tick[0] += 1
    with pytest.raises(Rejected, match="preparation_expired"):
        budget.remaining("a" * 64)


def test_wall_clock_expiry_cannot_be_hidden_by_stalled_monotonic_clock():
    budget, now, tick = deadline(119)
    now[0] += timedelta(seconds=1)
    with pytest.raises(Rejected, match="preparation_expired"):
        budget.remaining("a" * 64)


@pytest.mark.parametrize("fault", ["scope", "deadline", "clock", "start", "reversed_wall", "reversed_tick"])
def test_substitution_and_clock_reversal_refuse(fault):
    budget, now, tick = deadline(5)
    if fault == "deadline":
        budget.deadline += 100
    elif fault == "clock":
        budget.clock = lambda: now[0]
    elif fault == "start":
        budget.started_at = now[0].isoformat()
    elif fault == "reversed_wall":
        now[0] -= timedelta(seconds=1)
    elif fault == "reversed_tick":
        tick[0] -= 1
    with pytest.raises(Rejected):
        budget.remaining("b" * 64 if fault == "scope" else "a" * 64)


def test_already_expired_step_cannot_construct_another_preparation_window():
    with pytest.raises(Rejected, match="preparation_expired"):
        deadline(120)


def test_small_provider_clock_skew_never_grants_more_than_original_window():
    budget, now, tick = deadline(-3)
    assert budget.remaining("a" * 64) == 120
    tick[0] += 120
    with pytest.raises(Rejected, match="preparation_expired"):
        budget.remaining("a" * 64)
