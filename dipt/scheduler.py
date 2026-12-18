"""Automated pipeline runner for scheduled (cron / Task Scheduler) execution.

This wraps :class:`dipt.pipeline.Pipeline` with run bookkeeping:

* Before the run, the last successful run's start time is read from
  ``fetch_log`` and turned into a look-back window, so each run only asks the
  sources for papers newer than the last success (with a one-day safety
  overlap). The very first run falls back to ``FETCH_DAYS_BACK``.
* A ``fetch_log`` row records the run's start, and is updated with the finish
  time, the number of new papers saved, and ``success`` / ``failed``.

If the ``fetch_log`` table is not installed the runner still executes the full
pipeline; it just cannot narrow the fetch window or record history, and says so.

Entry point:

    python -m dipt.scheduler [N]

where the optional ``N`` caps how many papers each per-paper stage processes
(useful for a first smoke run; omit it in production).
"""

from __future__ import annotations

import logging
import math
import sys
from collections.abc import Callable
from datetime import UTC, datetime

from dipt.config import get_settings
from dipt.exceptions import DIPTError, RepositoryError
from dipt.logging_config import configure_logging
from dipt.pipeline import Pipeline, StageResult
from dipt import site_publish
from dipt.site_export import export_site_data

logger = logging.getLogger(__name__)

# Re-ask each source for a day beyond the gap since the last run, so a paper
# indexed slightly late is never missed at the window boundary.
_OVERLAP_DAYS: int = 1
_MAX_WINDOW_DAYS: int = 365


def _window_since_last_run(last_started: datetime | None, default_days: int) -> int:
    """Return the look-back window in days for this run.

    Args:
        last_started: Start time of the last successful run, or ``None``.
        default_days: Fallback window when there is no prior run.

    Returns:
        A day count in the range ``[1, 365]``.
    """
    if last_started is None:
        return default_days

    if last_started.tzinfo is None:
        # fetch_log.started_at is a timestamp without time zone, which
        # PostgreSQL stores in the session's zone, this machine's local time.
        # Subtracting it from an aware "now" raised TypeError and failed
        # every cycle after the first successful fetch.
        last_started = last_started.astimezone()
    now = datetime.now(UTC)
    gap_days = math.ceil((now - last_started).total_seconds() / 86400)
    return max(1, min(_MAX_WINDOW_DAYS, gap_days + _OVERLAP_DAYS))


#: After a failed deploy, wait at least this long before trying again. A
#: failed deploy costs Netlify credits nothing, but when the credits are used
#: up every attempt fails until the allowance resets.
_PUBLISH_RETRY_HOURS: float = 6.0


def _hours_since(moment: datetime | None) -> float | None:
    """Hours from ``moment`` to now, or ``None`` if there is no moment.

    ``stage_runs.started_at`` has no time zone; PostgreSQL stores it in the
    session's zone, this machine's local time, as with ``fetch_log``.
    """
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.astimezone()
    return (datetime.now(UTC) - moment).total_seconds() / 3600


def publish_due(last_ok: datetime | None, last_failed: datetime | None, interval_hours: float) -> bool:
    """Decide whether a scheduled cycle should deploy the website.

    Every deploy costs Netlify credits, and the free plan allows about 20 a
    month. Publishing after every cycle used them all within four days, after
    which every deploy was refused until the allowance reset.

    Args:
        last_ok: Start of the last successful publish, or ``None``.
        last_failed: Start of the last failed publish, or ``None``.
        interval_hours: Least hours between deploys; ``0`` means every cycle.

    Returns:
        ``True`` if the last good deploy is at least ``interval_hours`` old
        and no deploy failed in the last few hours.
    """
    if interval_hours <= 0:
        return True
    since_ok = _hours_since(last_ok)
    if since_ok is not None and since_ok < interval_hours:
        return False
    since_failed = _hours_since(last_failed)
    return since_failed is None or since_failed >= min(_PUBLISH_RETRY_HOURS, interval_hours)


#: Stages of a scheduled cycle after fetch, in lifecycle order, each with the
#: model stage it calls (``None`` for stages that call no model).
_CYCLE: tuple[tuple[str, str | None], ...] = (
    ("parse", None),
    ("select", "selection"),
    ("categorise", "categorisation"),
    ("summarise", "summarisation"),
    ("score", "scoring"),
    ("qa", "qa"),
    ("trl", "trl"),
    ("detail", "detail"),
    ("feedback", "feedback"),
)


def _run_tracked(
    repo,
    stage: str,
    model: str | None,
    action: Callable[[], object],
) -> tuple[bool, object]:
    """Run one stage, record it in ``stage_runs``, and contain any failure.

    This is what keeps a cycle alive. Every stage reads its own status queue,
    so a stage that fails leaves its papers exactly where they were and takes
    nothing from the stages after it: a categorisation failure does not stop
    scoring papers that were summarised yesterday. Aborting the whole cycle on
    the first failure, as the scheduler used to, threw that work away and also
    skipped the website export.

    Args:
        repo: The repository, for bookkeeping.
        stage: Stage name.
        model: Model tag the stage uses, if any.
        action: Zero-argument callable that runs the stage.

    Returns:
        A pair of (succeeded, the action's return value or ``None``).
    """
    run_id = repo.start_stage_run(stage, model)
    try:
        result = action()
    except DIPTError as exc:
        logger.exception("Stage %s failed; continuing with the next stage", stage)
        repo.finish_stage_run(
            run_id, "failed", error_class=type(exc).__name__, error_detail=str(exc)
        )
        return False, None
    # Deliberately broad: an unexpected bug in one stage is recorded and
    # reported, and the exit code stays non-zero, but it must not stop the
    # stages after it or the export.
    except Exception as exc:
        logger.exception(
            "Stage %s crashed unexpectedly; continuing with the next stage", stage
        )
        repo.finish_stage_run(
            run_id, "failed", error_class=type(exc).__name__, error_detail=str(exc)
        )
        return False, None

    if isinstance(result, StageResult):
        attempted, succeeded = result.attempted, result.succeeded
    elif isinstance(result, site_publish.PublishResult):
        # Counted in files uploaded. A skip (Netlify not configured on this
        # machine) stays "empty"; a real deploy must not look like one.
        attempted = succeeded = 0 if result.skipped else max(result.files, 1)
    elif isinstance(result, int):
        attempted = succeeded = result
    else:
        attempted = succeeded = 0
    repo.finish_stage_run(
        run_id,
        "ok" if attempted else "empty",
        attempted=attempted,
        succeeded=succeeded,
    )
    return True, result


def run_pipeline(limit: int | None = None, fetch: bool = True) -> int:
    """Run one full cycle, with fetch-window narrowing and per-stage records.

    Every stage runs even if an earlier one failed, the site data is always
    exported at the end, and the exit code is still honest: ``1`` if any stage
    failed, so neither the dashboard nor Task Scheduler reports a partly
    broken cycle as a success.

    A process-only cycle (``fetch=False``) skips the fetch and leaves
    ``fetch_log`` alone. The schedule daemon uses it to keep working through a
    backlog between fetches without asking the sources again every time.

    Args:
        limit: Optional per-stage paper cap.
        fetch: Whether to fetch new papers first.

    Returns:
        Process exit code: ``0`` if every stage succeeded, ``1`` otherwise.
    """
    try:
        settings = get_settings()
    except DIPTError:
        logging.basicConfig(level=logging.ERROR)
        logger.exception("Failed to load configuration")
        return 1

    configure_logging(settings.log_level)
    try:
        pipeline = Pipeline(settings)
    except DIPTError:
        logger.exception("Could not start the pipeline; is PostgreSQL running?")
        return 1

    repo = pipeline.repository
    tracked = pipeline.has_fetch_log
    failures: list[str] = []

    started_at = datetime.now(UTC)
    run_id: int | None = None
    days_back = settings.fetch_days_back

    try:
        if tracked and fetch:
            try:
                last = repo.get_last_successful_fetch()
                days_back = _window_since_last_run(last, settings.fetch_days_back)
                run_id = repo.start_fetch_run(started_at)
            except RepositoryError:
                logger.exception("Could not read run history; using the default window")
            logger.info(
                "Scheduled run %s starting; fetch window = %d day(s)",
                run_id,
                days_back,
            )
        elif not tracked:
            logger.warning(
                "fetch_log table absent: running with the default %d-day "
                "window and no run history. Apply "
                "migrations/002_dipt_app_schema.sql to enable incremental fetch.",
                days_back,
            )

        fetch_ok, saved = True, 0
        if fetch:
            fetch_ok, saved = _run_tracked(
                repo, "fetch", None, lambda: pipeline.fetch(days_back=days_back)
            )
            if not fetch_ok:
                failures.append("fetch")
        else:
            logger.info("Process-only cycle: skipping fetch")

        for stage, model_stage in _CYCLE:
            model = pipeline.model_for(model_stage) if model_stage else None
            ok, _ = _run_tracked(
                repo,
                stage,
                model,
                lambda stage=stage: getattr(pipeline, stage)(limit),
            )
            if not ok:
                failures.append(stage)

        export_ok, _ = _run_tracked(
            repo, "export", None, lambda: _export_site(repo, settings)
        )
        if not export_ok:
            failures.append("export")
        elif not settings.github_pages_repo and not publish_due(
            # Netlify only: GitHub Pages does not charge per update.
            repo.last_stage_run_at("publish", "ok"),
            repo.last_stage_run_at("publish", "failed"),
            settings.publish_min_interval_hours,
        ):
            # Not recorded in stage_runs: Stage health keeps showing the last
            # real deploy, which is what tells an operator how fresh the site is.
            logger.info(
                "Not publishing the website this cycle: the last deploy was less "
                "than %g hours ago, or the last attempt failed less than %g hours ago",
                settings.publish_min_interval_hours,
                min(_PUBLISH_RETRY_HOURS, settings.publish_min_interval_hours),
            )
        else:
            # Skipped, not failed, until Netlify is configured on this machine.
            publish_ok, _ = _run_tracked(
                repo, "publish", None, lambda: site_publish.publish(settings)
            )
            if not publish_ok:
                failures.append("publish")

        # The fetch window only depends on whether the fetch itself worked, so
        # fetch_log tracks that; the other stages are recorded in stage_runs.
        _finish(
            repo,
            run_id,
            papers_saved=saved if isinstance(saved, int) else 0,
            status="success" if fetch_ok else "failed",
        )
    finally:
        pipeline.close()

    if failures:
        logger.error(
            "Scheduled run finished with failed stage(s): %s. Every other "
            "stage ran; see stage_runs for details.",
            ", ".join(failures),
        )
        return 1

    logger.info(
        "Scheduled run complete: %d new paper(s) fetched",
        saved if isinstance(saved, int) else 0,
    )
    return 0


def _export_site(repo, settings) -> object:
    """Refresh the static-site data files.

    A failure propagates to :func:`_run_tracked`, which records it and lets the
    cycle finish. The site keeps its previous data until the next good export.

    Args:
        repo: The repository.
        settings: Application settings.

    Returns:
        Whatever :func:`export_site_data` reports.
    """
    return export_site_data(repo, settings)


def _finish(repo, run_id: int | None, papers_saved: int, status: str) -> None:
    """Best-effort update of the ``fetch_log`` row for this run.

    Args:
        repo: The repository.
        run_id: The row id from ``start_fetch_run``, or ``None`` if untracked.
        papers_saved: New papers saved by the fetch stage.
        status: ``"success"`` or ``"failed"``.
    """
    if run_id is None:
        return
    try:
        repo.finish_fetch_run(
            run_id, datetime.now(UTC), papers_saved, status
        )
    except RepositoryError:
        logger.exception("Could not record run %s outcome", run_id)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point.

    Args:
        argv: Optional argument vector (defaults to ``sys.argv[1:]``).

    Returns:
        Process exit code.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    fetch = "--no-fetch" not in args
    args = [a for a in args if a != "--no-fetch"]
    limit: int | None = None
    if args:
        try:
            limit = int(args[0])
        except ValueError:
            # A bad CLI argument is a usage mistake, not an exception
            # worth a traceback.
            logger.error(
                "Usage: python -m dipt.scheduler [N] [--no-fetch]"
            )
            return 2
    return run_pipeline(limit, fetch=fetch)


if __name__ == "__main__":
    sys.exit(main())
