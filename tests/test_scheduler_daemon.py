"""Tests for the drain logic in :mod:`scripts.scheduler_daemon`."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from scripts import scheduler_daemon as daemon


def _run_loop(backlogs: list[int], cycles: int, rest: int = 20) -> tuple[list[bool], list[float]]:
    """Drive the daemon loop for ``cycles`` cycles and record what it did.

    Returns:
        ``(fetch flag per cycle, seconds slept after each cycle)``.
    """
    fetches: list[bool] = []
    sleeps: list[float] = []

    def start(_limit, fetch=True):
        fetches.append(fetch)
        return SimpleNamespace(run_id=f"r{len(fetches)}")

    def sleep(seconds):
        sleeps.append(seconds)
        return len(fetches) >= cycles  # request stop after the last cycle

    with (
        patch.object(daemon.schedule, "stop_requested", return_value=False),
        patch.object(daemon.schedule, "interval_hours", return_value=24),
        patch.object(daemon.schedule, "cycle_limit", return_value=15),
        patch.object(daemon.schedule, "rest_minutes", return_value=rest),
        patch.object(daemon.runner, "start_scheduled_cycle", side_effect=start),
        patch.object(daemon, "_await_cycle"),
        patch.object(daemon, "_backlog", side_effect=backlogs),
        patch.object(daemon, "_interruptible_sleep", side_effect=sleep),
        patch.object(daemon, "_log"),
    ):
        daemon.main()
    return fetches, sleeps


def test_a_backlog_is_drained_with_rests_and_no_extra_fetches() -> None:
    fetches, sleeps = _run_loop(backlogs=[300, 250, 200], cycles=3)
    assert fetches == [True, False, False], "fetch once, then process only"
    assert sleeps[:2] == [20 * 60, 20 * 60]


def test_an_empty_backlog_waits_for_the_next_fetch() -> None:
    fetches, sleeps = _run_loop(backlogs=[0], cycles=1)
    assert fetches == [True]
    assert sleeps[0] > 23 * 3600


def test_a_backlog_that_does_not_shrink_stops_the_draining() -> None:
    """If every cycle fails, retrying every 20 minutes helps nobody."""
    fetches, sleeps = _run_loop(backlogs=[300, 300], cycles=2)
    assert fetches == [True, False]
    assert sleeps[0] == 20 * 60
    assert sleeps[1] > 23 * 3600, "stalled: wait for the full interval"


def test_draining_can_be_switched_off() -> None:
    fetches, sleeps = _run_loop(backlogs=[300], cycles=1, rest=0)
    assert fetches == [True]
    assert sleeps[0] > 23 * 3600
