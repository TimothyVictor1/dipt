"""Give a Software Engineering grade to published papers that have none.

Papers summarised before the selection stage existed never went through it,
so the website shows them without a grade. This grades each of them with the
production selection agent and records the judgement, so a reader can see
which papers are core Software Engineering and which are adjacent.

**It never changes a paper's status.** A paper already published is not
excluded by this, whatever grade it gets. Decisions are append-only rows in
``dipt_app.selection_decisions`` under one run label, so they can be found
and compared later. A paper whose grade comes back unusable is left without
one and simply graded again by the next run.

Usage, from the project root:

    python -m scripts.grade_published --dry-run
    python -m scripts.grade_published

Then refresh the website: ``python -m dipt.site_export`` and
``python -m dipt.site_publish``. Allow about 20 seconds a paper.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from collections import Counter
from collections.abc import Callable
from typing import Protocol

from dipt.config import get_settings
from dipt.exceptions import DIPTError
from dipt.logging_config import configure_logging
from dipt.models.schemas import PaperStatus, SelectionStage

logger = logging.getLogger(__name__)


class _Repo(Protocol):
    def list_published_papers(self) -> list[dict]: ...

    def fetch_papers_by_status(self, statuses, limit: int | None = None) -> list[dict]: ...

    def save_selection_decision(self, paper_id, stage, model, decision, run_label=None): ...


def ungraded_papers(repo: _Repo) -> list[dict]:
    """Return the full rows of published papers that have no grade yet.

    Args:
        repo: The paper repository.

    Returns:
        Paper rows, ordered by id, with ``full_text_path`` when there is one.
    """
    wanted = {row["id"] for row in repo.list_published_papers() if not row.get("relevance_class")}
    if not wanted:
        return []
    rows = repo.fetch_papers_by_status(list(PaperStatus))
    return sorted((row for row in rows if row["id"] in wanted), key=lambda row: row["id"])


def grade(
    repo: _Repo,
    papers: list[dict],
    classify: Callable[[dict], object | None],
    model: str,
    run_label: str,
) -> Counter:
    """Grade each paper and record the decision, without touching its status.

    Args:
        repo: The paper repository.
        papers: Papers to grade.
        classify: Returns a ``SelectionDecision``, or ``None`` if unusable.
        model: The model tag, recorded with each decision.
        run_label: Groups this run's decisions.

    Returns:
        Counts per grade, plus ``unusable``.
    """
    counts: Counter = Counter()
    for index, paper in enumerate(papers, start=1):
        decision = classify(paper)
        if decision is None:
            counts["unusable"] += 1
            logger.warning("[%d/%d] Paper %d: no usable grade", index, len(papers), paper["id"])
            continue
        repo.save_selection_decision(
            paper["id"], SelectionStage.FULL_TEXT, model, decision, run_label=run_label
        )
        grade_name = decision.relevance_class.value
        counts[grade_name] += 1
        logger.info("[%d/%d] Paper %d: %s", index, len(papers), paper["id"], grade_name)
    return counts


def main(argv: list[str] | None = None) -> int:
    """CLI entry point.

    Args:
        argv: Argument list, defaulting to :data:`sys.argv`.

    Returns:
        A process exit code.
    """
    parser = argparse.ArgumentParser(description="Grade published papers that have no grade.")
    parser.add_argument("--dry-run", action="store_true", help="List the papers and stop.")
    args = parser.parse_args(argv)

    configure_logging()
    from dipt.pipeline import Pipeline

    settings = get_settings()
    try:
        pipeline = Pipeline(settings)
    except DIPTError as exc:
        logger.error("Could not start: %s", exc)
        return 1
    repo = pipeline._repo

    papers = ungraded_papers(repo)
    logger.info(
        "Published papers without a grade (%d): %s",
        len(papers),
        ",".join(str(p["id"]) for p in papers) or "none",
    )
    if not papers or args.dry_run:
        return 0

    selector = pipeline._build_selector()
    model = selector._model
    label = f"grade-published-{time.strftime('%Y%m%d-%H%M%S')}"
    counts = grade(repo, papers, selector.classify, model, label)
    logger.info("Done with %s, run %s: %s", model, label, dict(counts))
    return 1 if counts["unusable"] == len(papers) else 0


if __name__ == "__main__":
    sys.exit(main())
