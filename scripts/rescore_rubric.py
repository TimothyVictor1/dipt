"""Re-score published papers with the current scoring rubric, keeping the old scores.

Used when the rubric changes, so every paper on the website is on the same
scale (see docs/SCORING.md). For each approved or scored paper it:

1. writes the current score and rationale to ``runs/rescore-<time>.csv``
   first, because the ``scores`` table keeps only the latest;
2. scores the paper again from its stored summary;
3. on success, moves it back to ``scored`` so QA checks the new score against
   its rationale on the next ``qa`` run. A paper whose new score fails keeps
   its old score and status.

Summaries are not touched. Allow about 2.5 minutes per paper.

Usage::

    python -m scripts.rescore_rubric --dry-run
    python -m scripts.rescore_rubric              # then: python -m dipt.pipeline qa
    python -m scripts.rescore_rubric --ids 940,1121
"""

from __future__ import annotations

import argparse
import csv
import logging
import sys
import time
from pathlib import Path

from dipt.config import get_settings
from dipt.exceptions import DIPTError
from dipt.logging_config import configure_logging
from dipt.models.schemas import PaperStatus
from dipt.pipeline import Pipeline

logger = logging.getLogger(__name__)
_RUNS = Path(__file__).resolve().parents[1] / "runs"


def main(argv: list[str] | None = None) -> int:
    """CLI entry point.

    Args:
        argv: Arguments, defaulting to ``sys.argv``.

    Returns:
        ``0`` when every paper was re-scored, ``1`` otherwise.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--ids", help="Comma-separated paper ids.")
    args = parser.parse_args(argv)

    configure_logging("INFO")
    try:
        pipeline = Pipeline(get_settings())
    except DIPTError as exc:
        logger.error("Could not start: %s", exc)
        return 1
    repo = pipeline.repository
    try:
        papers = repo.fetch_papers_by_status([PaperStatus.APPROVED, PaperStatus.SCORED])
        if args.ids:
            wanted = {int(i) for i in args.ids.split(",")}
            papers = [p for p in papers if p["id"] in wanted]
        old = {row["id"]: row for row in repo.approved_relevance_scores()}
        logger.info("%d papers to re-score", len(papers))
        if args.dry_run or not papers:
            return 0

        _RUNS.mkdir(exist_ok=True)
        record = _RUNS / f"rescore-{time.strftime('%Y%m%d-%H%M%S')}.csv"
        with record.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["id", "status", "old_score", "old_rationale"])
            for paper in papers:
                previous = repo.get_score(paper["id"]) or {}
                writer.writerow(
                    [
                        paper["id"],
                        paper["status"],
                        previous.get("relevance_score", old.get(paper["id"], {}).get("relevance_score")),
                        previous.get("score_rationale", ""),
                    ]
                )
        logger.info("Old scores saved to %s", record)

        scorer = pipeline._build_scorer()
        failed = 0
        for index, paper in enumerate(papers, start=1):
            result = scorer.score_paper(paper)
            if result is None:
                failed += 1
                logger.warning("[%d/%d] paper %d: no usable score; kept the old one",
                               index, len(papers), paper["id"])
                continue
            repo.update_status(paper["id"], PaperStatus.SCORED)
            logger.info("[%d/%d] paper %d: %.1f", index, len(papers), paper["id"], result.score)
        logger.info("Re-scored %d of %d; run the qa stage next", len(papers) - failed, len(papers))
        return 1 if failed else 0
    finally:
        pipeline.close()


if __name__ == "__main__":
    sys.exit(main())
