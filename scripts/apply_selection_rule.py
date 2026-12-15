"""Apply the current selection rule to papers selected under an older one.

Until December 2026 a paper graded ``se_adjacent`` was kept whatever share of
it the model said was Software Engineering. The rule now also needs that share
to be at least ``SELECTION_ADJACENT_MIN_EXTENT`` (default ``substantial``); see
:func:`dipt.agents.selection_agent.keeps`. New papers get the new rule
automatically. This script applies it to papers already past selection.

It uses the decisions already recorded, so it needs no model time. It only
changes status, to ``excluded``: nothing is deleted, summaries and scores stay
in their tables, and the paper appears on the website's Selection page with
its reason. Papers whose latest decision is a person's (added or restored from
the dashboard) are never touched.

Every move is written to ``runs/selection-rule-<time>.csv`` first, with the
paper's previous status, and ``--revert`` puts them all back exactly.

Usage::

    python -m scripts.apply_selection_rule --dry-run
    python -m scripts.apply_selection_rule
    python -m scripts.apply_selection_rule --revert runs/selection-rule-<time>.csv
"""

from __future__ import annotations

import argparse
import csv
import logging
import sys
import time
from pathlib import Path

from dipt.agents.selection_agent import keeps
from dipt.config import get_settings
from dipt.database.connection import ConnectionPool
from dipt.database.repository import PaperRepository
from dipt.exceptions import DIPTError
from dipt.logging_config import configure_logging
from dipt.models.schemas import (
    PaperStatus,
    RelevanceClass,
    SEExtent,
    SelectionDecision,
    SelectionStage,
)

logger = logging.getLogger(__name__)

#: Statuses a paper reaches only after selection kept it.
AFTER_SELECTION: tuple[PaperStatus, ...] = (
    PaperStatus.SELECTED,
    PaperStatus.CATEGORISED,
    PaperStatus.SUMMARISED,
    PaperStatus.SCORED,
    PaperStatus.APPROVED,
)
_RUNS = Path(__file__).resolve().parents[1] / "runs"


def papers_to_exclude(
    rows: list[dict], threshold: RelevanceClass, min_extent: SEExtent
) -> list[dict]:
    """Return the rows the current rule would not have kept.

    Args:
        rows: From :meth:`PaperRepository.latest_selection_by_status`.
        threshold: The grade threshold in force.
        min_extent: The share needed below ``core_se``.

    Returns:
        The rows to exclude, never one whose latest decision is a person's.
    """
    out = []
    for row in rows:
        if row["stage"] == SelectionStage.HUMAN.value:
            continue
        decision = SelectionDecision(
            relevance_class=RelevanceClass(row["relevance_class"]),
            se_extent=SEExtent(row["se_extent"] or "none"),
        )
        if not keeps(decision, threshold, min_extent):
            out.append(row)
    return out


def _revert(repo: PaperRepository, path: Path) -> int:
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        repo.update_status(int(row["id"]), PaperStatus(row["previous_status"]))
    logger.info("Reverted %d papers from %s", len(rows), path)
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point.

    Args:
        argv: Arguments, defaulting to ``sys.argv``.

    Returns:
        A process exit code.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="List, change nothing.")
    parser.add_argument("--revert", type=Path, help="Restore the statuses in this CSV.")
    args = parser.parse_args(argv)

    configure_logging("INFO")
    settings = get_settings()
    try:
        pool = ConnectionPool(settings)
    except DIPTError as exc:
        logger.error("Could not start: %s", exc)
        return 1
    repo = PaperRepository(pool)
    try:
        if args.revert:
            return _revert(repo, args.revert)

        threshold = RelevanceClass(settings.selection_threshold)
        min_extent = SEExtent(settings.selection_adjacent_min_extent)
        rows = repo.latest_selection_by_status(list(AFTER_SELECTION))
        targets = papers_to_exclude(rows, threshold, min_extent)
        by_status: dict[str, int] = {}
        for row in targets:
            by_status[row["status"]] = by_status.get(row["status"], 0) + 1
        logger.info(
            "Rule: grade %s or closer; below core_se, SE share at least %s",
            threshold.value,
            min_extent.value,
        )
        logger.info(
            "%d of %d selected papers would be excluded: %s",
            len(targets),
            len(rows),
            by_status,
        )
        for row in targets:
            logger.info(
                "  %d [%s] %s / %s: %s",
                row["id"],
                row["status"],
                row["relevance_class"],
                row["se_extent"],
                row["title"][:90],
            )
        if args.dry_run or not targets:
            return 0

        _RUNS.mkdir(exist_ok=True)
        record = _RUNS / f"selection-rule-{time.strftime('%Y%m%d-%H%M%S')}.csv"
        with record.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=["id", "previous_status", "relevance_class", "se_extent", "title"],
            )
            writer.writeheader()
            for row in targets:
                writer.writerow(
                    {
                        "id": row["id"],
                        "previous_status": row["status"],
                        "relevance_class": row["relevance_class"],
                        "se_extent": row["se_extent"],
                        "title": row["title"],
                    }
                )
        for row in targets:
            repo.update_status(row["id"], PaperStatus.EXCLUDED)
        logger.info("Excluded %d papers. To undo: --revert %s", len(targets), record)
        return 0
    finally:
        pool.close()


if __name__ == "__main__":
    sys.exit(main())
