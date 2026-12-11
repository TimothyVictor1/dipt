"""Resume the saved schedule after the machine starts.

The schedule daemon is a child process, so a reboot ends it, and before this
script existed nothing started it again: the saved schedule said "on" while
nothing ran. That is how the system went two months without fetching.

Windows Task Scheduler runs this at sign-in (see
``scripts/windows/install_autostart.ps1``). It waits for Ollama and PostgreSQL
to answer, then, if the schedule is switched on and the daemon is not already
running, starts it through :func:`dashboard.schedule.enable`, the same path the
dashboard uses, so the dashboard shows it as running. If the schedule is off it
does nothing.

Usage:

    python -m scripts.start_scheduler
"""

from __future__ import annotations

import sys
import time
from datetime import UTC, datetime
from typing import Final

import requests

from dashboard import schedule
from dipt.config import get_settings
from dipt.database.connection import ConnectionPool
from dipt.exceptions import DIPTError

#: How long to wait for Ollama and PostgreSQL after sign-in before giving up.
_WAIT_SECONDS: Final[int] = 10 * 60
_POLL_SECONDS: Final[int] = 15


def _log(message: str) -> None:
    print(f"{datetime.now(UTC):%Y-%m-%d %H:%M:%S} | {message}", flush=True)


def _services_ready() -> bool:
    """Return whether Ollama and the database both answer."""
    settings = get_settings()
    try:
        response = requests.get(f"{settings.ollama_base_url}/api/version", timeout=5)
        if response.status_code != 200:
            return False
    except requests.RequestException:
        return False
    try:
        ConnectionPool(settings).close()
    except DIPTError:
        return False
    return True


def main() -> int:
    """Start the daemon if the schedule is on.

    Returns:
        ``0`` if the daemon is running or the schedule is off, ``1`` if the
        services never came up.
    """
    config = schedule.get_config()
    if not config["enabled"]:
        _log("schedule is off; nothing to start")
        return 0
    if schedule.daemon_running():
        _log("schedule daemon already running")
        return 0

    waited = 0
    while not _services_ready():
        if waited >= _WAIT_SECONDS:
            _log("Ollama or PostgreSQL did not come up in time; not starting")
            return 1
        time.sleep(_POLL_SECONDS)
        waited += _POLL_SECONDS

    schedule.enable(config["interval_hours"], config["cycle_limit"])
    _log(
        f"schedule daemon started: every {config['interval_hours']} h, "
        f"cap {config['cycle_limit'] or 'none'}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
