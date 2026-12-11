"""Long-running daemon that runs the full pipeline on a fixed interval.

Started and stopped from the dashboard's **Schedule** view (see
:mod:`dashboard.schedule`). Each cycle is one ``dipt.scheduler`` run - the
whole fetch -> ... -> qa chain plus a site export - launched through
:func:`dashboard.runner.start_scheduled_cycle` so it is tracked and logged like
a manual run.

The loop:

1. Exit if the stop sentinel file is present.
2. Start one cycle; wait for it, killing it early if a stop is requested.
3. If papers are still waiting and backlog draining is on, rest for the
   configured minutes and run a process-only cycle (no fetch), so a large
   batch is worked through over hours instead of one capped cycle a day. A
   full cycle with a fetch still runs once the interval has passed.
4. Otherwise sleep for the configured interval, re-reading it periodically so
   a change made in the dashboard takes effect without a restart, and breaking
   out early on a stop request.

A process-only cycle that leaves the backlog no smaller means something is
failing every time, such as Ollama being down. The daemon then stops draining
and waits for the full interval, rather than retrying every few minutes.

All output goes to stdout, which the dashboard captures to ``runs/_daemon.log``.
"""

from __future__ import annotations

import os
import sys
import time
from datetime import UTC, datetime

from dashboard import runner, schedule
from dipt.config import get_settings
from dipt.database.connection import ConnectionPool
from dipt.database.repository import PaperRepository
from dipt.exceptions import DIPTError

_POLL_SECONDS = 15
_BUSY_RETRY_SECONDS = 300


def _log(message: str) -> None:
    print(
        f"{datetime.now(UTC):%Y-%m-%d %H:%M:%S} | {message}",
        flush=True,
    )


def _interruptible_sleep(total_seconds: float) -> bool:
    """Sleep up to ``total_seconds``, returning early on a stop request.

    Returns:
        ``True`` if a stop was requested during the sleep, ``False`` if the
        full duration elapsed.
    """
    waited = 0.0
    while waited < total_seconds:
        if schedule.stop_requested():
            return True
        time.sleep(min(_POLL_SECONDS, total_seconds - waited))
        waited += _POLL_SECONDS
    return schedule.stop_requested()


def _await_cycle(run_id: str) -> None:
    """Block until the given cycle finishes, or stop is requested."""
    while True:
        current = next(
            (r for r in runner.list_runs(limit=20) if r.run_id == run_id), None
        )
        if current is None or current.status != "running":
            outcome = current.status if current else "unknown"
            _log(f"cycle {run_id} ended: {outcome}")
            return
        if schedule.stop_requested():
            _log(f"stop requested; terminating cycle {run_id}")
            runner.stop_run(run_id)
            return
        time.sleep(_POLL_SECONDS)


def _backlog() -> int | None:
    """Return how many papers are waiting, or ``None`` if it cannot be read."""
    pool = None
    try:
        pool = ConnectionPool(get_settings())
        return PaperRepository(pool).backlog_count()
    except DIPTError as exc:
        _log(f"could not read the backlog: {exc}")
        return None
    finally:
        if pool is not None:
            pool.close()


def main() -> int:
    """Run the schedule loop until a stop is requested."""
    _log(
        f"scheduler daemon started (pid {os.getpid()}); "
        f"interval {schedule.interval_hours()} h"
    )
    last_fetch = 0.0
    previous_backlog: int | None = None
    try:
        while not schedule.stop_requested():
            due = time.monotonic() - last_fetch >= schedule.interval_hours() * 3600
            fetch = due or last_fetch == 0.0
            try:
                cycle = runner.start_scheduled_cycle(
                    schedule.cycle_limit(), fetch=fetch
                )
            except runner.RunnerBusy as exc:
                _log(f"a run is in progress ({exc}); retrying in 5 min")
                if _interruptible_sleep(_BUSY_RETRY_SECONDS):
                    break
                continue
            except Exception as exc:
                _log(f"could not start cycle: {exc!r}; retrying in 5 min")
                if _interruptible_sleep(_BUSY_RETRY_SECONDS):
                    break
                continue

            _log(f"cycle {cycle.run_id} started ({'full' if fetch else 'processing only'})")
            if fetch:
                last_fetch = time.monotonic()
            _await_cycle(cycle.run_id)

            if schedule.stop_requested():
                break

            backlog = _backlog()
            rest = schedule.rest_minutes()
            stalled = (
                not fetch
                and backlog is not None
                and previous_backlog is not None
                and backlog >= previous_backlog
            )
            previous_backlog = backlog
            if rest and backlog and not stalled:
                remaining = schedule.interval_hours() * 3600 - (time.monotonic() - last_fetch)
                wait = min(rest * 60, max(remaining, 0))
                _log(f"{backlog} paper(s) waiting; resting {wait / 60:.0f} min")
                if _interruptible_sleep(wait):
                    break
                continue

            if stalled:
                _log(
                    f"backlog did not shrink ({backlog} waiting); something is "
                    "failing, so waiting for the full interval instead"
                )
            remaining = schedule.interval_hours() * 3600 - (time.monotonic() - last_fetch)
            wait = max(remaining, _POLL_SECONDS)
            _log(f"sleeping {wait / 3600:.1f} h until the next fetch")
            if _interruptible_sleep(wait):
                break
    finally:
        _log("scheduler daemon stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
