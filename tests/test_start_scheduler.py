"""Tests for :mod:`scripts.start_scheduler`."""

from __future__ import annotations

from unittest.mock import patch

from scripts import start_scheduler


def _config(enabled: bool) -> dict:
    return {"enabled": enabled, "interval_hours": 24, "cycle_limit": 15, "rest_minutes": 20}


def test_does_nothing_when_the_schedule_is_off() -> None:
    with (
        patch.object(start_scheduler.schedule, "get_config", return_value=_config(False)),
        patch.object(start_scheduler.schedule, "enable") as enable,
        patch.object(start_scheduler, "_log"),
    ):
        assert start_scheduler.main() == 0
    enable.assert_not_called()


def test_does_not_start_a_second_daemon() -> None:
    with (
        patch.object(start_scheduler.schedule, "get_config", return_value=_config(True)),
        patch.object(start_scheduler.schedule, "daemon_running", return_value=True),
        patch.object(start_scheduler.schedule, "enable") as enable,
        patch.object(start_scheduler, "_log"),
    ):
        assert start_scheduler.main() == 0
    enable.assert_not_called()


def test_resumes_the_saved_schedule_once_services_answer() -> None:
    with (
        patch.object(start_scheduler.schedule, "get_config", return_value=_config(True)),
        patch.object(start_scheduler.schedule, "daemon_running", return_value=False),
        patch.object(start_scheduler, "_services_ready", side_effect=[False, True]),
        patch.object(start_scheduler.time, "sleep"),
        patch.object(start_scheduler.schedule, "enable") as enable,
        patch.object(start_scheduler, "_log"),
    ):
        assert start_scheduler.main() == 0
    enable.assert_called_once_with(24, 15)


def test_gives_up_if_the_services_never_come_up() -> None:
    with (
        patch.object(start_scheduler.schedule, "get_config", return_value=_config(True)),
        patch.object(start_scheduler.schedule, "daemon_running", return_value=False),
        patch.object(start_scheduler, "_services_ready", return_value=False),
        patch.object(start_scheduler.time, "sleep"),
        patch.object(start_scheduler.schedule, "enable") as enable,
        patch.object(start_scheduler, "_log"),
    ):
        assert start_scheduler.main() == 1
    enable.assert_not_called()
