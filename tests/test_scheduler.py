"""Unit tests for :mod:`dipt.scheduler`."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

from dipt import scheduler
from dipt.exceptions import SourceRequestError


# ── window calculation ────────────────────────────────────────────────────
def test_window_defaults_when_no_prior_run() -> None:
    assert scheduler._window_since_last_run(None, default_days=7) == 7


def test_window_is_gap_plus_overlap() -> None:
    last = datetime.now(UTC) - timedelta(days=3, hours=2)
    # ceil(just over 3d2h) = 4, plus one overlap day.
    assert scheduler._window_since_last_run(last, default_days=7) == 5


def test_window_rounds_partial_day_up() -> None:
    last = datetime.now(UTC) - timedelta(hours=20)
    # ceil(just over 20h) = 1, plus one overlap day.
    assert scheduler._window_since_last_run(last, default_days=7) == 2


def test_window_never_below_one() -> None:
    last = datetime.now(UTC) - timedelta(minutes=5)
    assert scheduler._window_since_last_run(last, default_days=7) == 2


def test_window_clamped_to_max() -> None:
    last = datetime.now(UTC) - timedelta(days=5000)
    assert scheduler._window_since_last_run(last, default_days=7) == 365


def test_window_accepts_a_naive_local_time_from_the_database() -> None:
    """fetch_log stores local time without a zone; this once failed every cycle."""
    last = (datetime.now(UTC) - timedelta(hours=20)).astimezone().replace(tzinfo=None)
    assert scheduler._window_since_last_run(last, default_days=7) == 2


# ── publish throttle ─────────────────────────────────────────────────────
def _ago(hours: float) -> datetime:
    """A naive local time, as stage_runs.started_at comes back."""
    return (datetime.now(UTC) - timedelta(hours=hours)).astimezone().replace(tzinfo=None)


def test_publish_is_due_when_it_never_ran() -> None:
    assert scheduler.publish_due(None, None, 48) is True


def test_publish_waits_for_the_interval_after_a_good_deploy() -> None:
    """Regression: a deploy after every cycle used up Netlify's credits in four days."""
    assert scheduler.publish_due(_ago(5), None, 48) is False
    assert scheduler.publish_due(_ago(49), None, 48) is True


def test_publish_retries_a_failed_deploy_only_after_a_few_hours() -> None:
    assert scheduler.publish_due(_ago(100), _ago(1), 48) is False
    assert scheduler.publish_due(_ago(100), _ago(7), 48) is True


def test_an_interval_of_zero_publishes_every_cycle() -> None:
    assert scheduler.publish_due(_ago(0.1), _ago(0.1), 0) is True


def test_a_cycle_inside_the_interval_does_not_publish() -> None:
    pipeline = MagicMock()
    pipeline.has_fetch_log = False
    pipeline.repository.last_stage_run_at.side_effect = (
        lambda stage, outcome: _ago(2) if outcome == "ok" else None
    )
    patches = (
        patch.object(
            scheduler,
            "get_settings",
            return_value=MagicMock(publish_min_interval_hours=48.0, github_pages_repo=""),
        ),
        patch.object(scheduler, "configure_logging"),
        patch.object(scheduler, "Pipeline", return_value=pipeline),
        patch.object(scheduler, "export_site_data"),
        patch.object(scheduler.site_publish, "publish"),
    )
    for p in patches:
        p.start()
    try:
        rc = scheduler.run_pipeline(fetch=False)
        publish = scheduler.site_publish.publish
        assert publish.call_count == 0
    finally:
        for p in patches:
            p.stop()
    assert rc == 0
    stages = [c.args[0] for c in pipeline.repository.start_stage_run.call_args_list]
    assert "export" in stages and "publish" not in stages


# ── run_pipeline orchestration ───────────────────────────────────────────
def _patched(pipeline: MagicMock):
    """Patch the scheduler's collaborators around a fake pipeline."""
    return (
        patch.object(
            scheduler, "get_settings", return_value=MagicMock(publish_min_interval_hours=0.0)
        ),
        patch.object(scheduler, "configure_logging"),
        patch.object(scheduler, "Pipeline", return_value=pipeline),
        patch.object(scheduler, "export_site_data"),
        patch.object(scheduler.site_publish, "publish"),
    )


def test_run_pipeline_records_success_and_narrows_window() -> None:
    pipeline = MagicMock()
    pipeline.has_fetch_log = True
    pipeline.fetch.return_value = 4
    repo = pipeline.repository
    # 20 h ago -> ceil(<1 day) = 1, plus one overlap day = 2. Using a partial
    # day keeps the assertion stable against the clock advancing mid-test.
    repo.get_last_successful_fetch.return_value = datetime.now(
        UTC
    ) - timedelta(hours=20)
    repo.start_fetch_run.return_value = 77

    patches = _patched(pipeline)
    for p in patches:
        p.start()
    try:
        rc = scheduler.run_pipeline(limit=3)
    finally:
        for p in patches:
            p.stop()

    assert rc == 0
    # Window derived from the 1-day gap (+1 overlap) is passed to fetch.
    assert pipeline.fetch.call_args.kwargs["days_back"] == 2
    pipeline.parse.assert_called_once_with(3)
    pipeline.qa.assert_called_once_with(3)
    finish = repo.finish_fetch_run.call_args[0]
    assert finish[0] == 77 and finish[2] == 4 and finish[3] == "success"
    pipeline.close.assert_called_once()


def _run(pipeline: MagicMock) -> int:
    patches = _patched(pipeline)
    for p in patches:
        p.start()
    try:
        return scheduler.run_pipeline()
    finally:
        for p in patches:
            p.stop()


def test_a_failed_stage_does_not_stop_the_stages_after_it() -> None:
    """Regression: one failing stage used to abort the whole cycle.

    Every stage reads its own status queue, so a categorisation failure must
    not stop scoring papers that were summarised earlier, nor the export.
    """
    pipeline = MagicMock()
    pipeline.has_fetch_log = True
    pipeline.repository.start_fetch_run.return_value = 5
    pipeline.repository.get_last_successful_fetch.return_value = None
    pipeline.fetch.return_value = 3
    pipeline.categorise.side_effect = SourceRequestError("openalex", "boom")

    rc = _run(pipeline)

    assert rc == 1, "a failed stage must still make the cycle exit non-zero"
    pipeline.summarise.assert_called_once()
    pipeline.score.assert_called_once()
    pipeline.qa.assert_called_once()
    pipeline.trl.assert_called_once()
    pipeline.close.assert_called_once()
    outcomes = [
        c.args[1] for c in pipeline.repository.finish_stage_run.call_args_list
    ]
    assert "failed" in outcomes


def test_fetch_log_tracks_the_fetch_not_the_other_stages() -> None:
    """The fetch window depends only on whether the fetch worked."""
    pipeline = MagicMock()
    pipeline.has_fetch_log = True
    pipeline.repository.start_fetch_run.return_value = 5
    pipeline.repository.get_last_successful_fetch.return_value = None
    pipeline.fetch.return_value = 3
    pipeline.score.side_effect = SourceRequestError("x", "boom")

    _run(pipeline)

    finish = pipeline.repository.finish_fetch_run.call_args[0]
    assert finish[2] == 3 and finish[3] == "success"


def test_a_failed_fetch_is_recorded_and_the_backlog_still_runs() -> None:
    pipeline = MagicMock()
    pipeline.has_fetch_log = True
    pipeline.repository.start_fetch_run.return_value = 5
    pipeline.repository.get_last_successful_fetch.return_value = None
    pipeline.fetch.side_effect = SourceRequestError("arxiv", "offline")

    rc = _run(pipeline)

    assert rc == 1
    finish = pipeline.repository.finish_fetch_run.call_args[0]
    assert finish[2] == 0 and finish[3] == "failed"
    pipeline.parse.assert_called_once()
    pipeline.summarise.assert_called_once()


def test_an_unexpected_crash_in_a_stage_is_contained() -> None:
    """A bug that is not a DIPTError is recorded, not allowed to kill the run."""
    pipeline = MagicMock()
    pipeline.has_fetch_log = True
    pipeline.repository.start_fetch_run.return_value = 5
    pipeline.repository.get_last_successful_fetch.return_value = None
    pipeline.fetch.return_value = 0
    pipeline.select.side_effect = ZeroDivisionError("bug")

    rc = _run(pipeline)

    assert rc == 1
    pipeline.categorise.assert_called_once()
    classes = [
        c.kwargs.get("error_class")
        for c in pipeline.repository.finish_stage_run.call_args_list
    ]
    assert "ZeroDivisionError" in classes


def test_run_pipeline_runs_untracked_without_support_tables() -> None:
    pipeline = MagicMock()
    pipeline.has_fetch_log = False
    pipeline.fetch.return_value = 0

    patches = _patched(pipeline)
    for p in patches:
        p.start()
    try:
        rc = scheduler.run_pipeline()
    finally:
        for p in patches:
            p.stop()

    assert rc == 0
    pipeline.repository.start_fetch_run.assert_not_called()
    pipeline.repository.finish_fetch_run.assert_not_called()
    # Falls back to the configured default window (no explicit days_back gap).
    pipeline.fetch.assert_called_once()


def test_the_site_is_not_published_when_the_export_failed() -> None:
    """Uploading after a failed export would publish stale or partial data."""
    pipeline = MagicMock()
    pipeline.has_fetch_log = True
    pipeline.repository.start_fetch_run.return_value = 5
    pipeline.repository.get_last_successful_fetch.return_value = None
    pipeline.fetch.return_value = 0

    patches = list(_patched(pipeline))
    with patches[0], patches[1], patches[2], patches[3] as export, patches[4] as publish:
        export.side_effect = OSError("disk full")
        rc = scheduler.run_pipeline()

    assert rc == 1
    publish.assert_not_called()


# ── publish bookkeeping ──────────────────────────────────────────────────
def test_a_real_publish_is_recorded_as_ok_with_its_file_count() -> None:
    """A deploy recorded as "empty" reads like "Netlify is not configured"."""
    repo = MagicMock()
    repo.start_stage_run.return_value = 5
    result = scheduler.site_publish.PublishResult(deploy_id="d", url="u", files=280)

    ok, _ = scheduler._run_tracked(repo, "publish", None, lambda: result)

    assert ok
    repo.finish_stage_run.assert_called_once_with(5, "ok", attempted=280, succeeded=280)


def test_a_skipped_publish_is_recorded_as_empty() -> None:
    repo = MagicMock()
    repo.start_stage_run.return_value = 6
    skipped = scheduler.site_publish.PublishResult(skipped=True)

    scheduler._run_tracked(repo, "publish", None, lambda: skipped)

    repo.finish_stage_run.assert_called_once_with(6, "empty", attempted=0, succeeded=0)
