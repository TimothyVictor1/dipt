"""Summarise papers again with the current summariser, then re-check them.

Use this after a change to summarisation, such as the move to sectioned
summaries, to bring papers that were summarised the old way up to date. A new
summary invalidates everything that was read from the old one, so each paper
is taken back through scoring, QA and TRL:

1. **Summaries.** Each target paper still at ``approved`` is summarised again.
   On success it moves to ``summarised``; on failure it is left exactly as it
   was, old summary, score and status included.
2. **Scores.** Target papers at ``summarised`` are scored and move to
   ``scored``.
3. **QA.** Target papers at ``scored`` with no open flag are checked. A pass
   returns them to ``approved``; a failure flags them for a person, as in a
   normal cycle.
4. **TRL.** Every target paper with a summary is assessed again.

The phases run one after another rather than paper by paper, so each model is
loaded once per phase instead of once per paper. The paper's status is the
only record of progress, so an interrupted run is resumed by running the same
command with the same ids: each phase picks up only the papers in its input
status.

Nothing is lost. The summary being replaced is kept in
``dipt_app.summary_runs``, TRL assessments are append-only, and because the
``scores`` table keeps only the latest score, every target paper's status and
score are written to ``runs/resummarise-<time>.csv`` before anything changes.

Usage, from the project root:

    python -m scripts.resummarise --status approved --dry-run
    python -m scripts.resummarise --status approved
    python -m scripts.resummarise --ids 976,1003

This uses the models for a long time: allow roughly 3 to 4 minutes per paper
for the summary and a further minute or two for the score, QA and TRL. Do not
run it while a scheduled cycle is running.
"""

from __future__ import annotations

import argparse
import csv
import logging
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Final, Protocol

from dipt.config import get_settings
from dipt.exceptions import DIPTError
from dipt.logging_config import configure_logging
from dipt.models.schemas import PaperStatus

logger = logging.getLogger(__name__)

_RUNS_DIR: Final[Path] = Path("runs")

#: Every status a target paper can be in while this script works on it.
_IN_FLIGHT: Final[tuple[PaperStatus, ...]] = (
    PaperStatus.APPROVED,
    PaperStatus.SUMMARISED,
    PaperStatus.SCORED,
)

_SNAPSHOT_FIELDS: Final[tuple[str, ...]] = (
    "paper_id",
    "status",
    "relevance_score",
    "score_rationale",
)


class _Repo(Protocol):
    def fetch_papers_by_status(
        self, statuses: Iterable[PaperStatus], limit: int | None = None
    ) -> list[dict]: ...

    def fetch_papers_for_qa(self, limit: int | None = None) -> list[dict]: ...

    def update_status(self, paper_id: int, status: PaperStatus) -> None: ...

    def get_score(self, paper_id: int) -> dict | None: ...


@dataclass
class Report:
    """What a run did, per phase.

    Attributes:
        summarised: Papers given a new summary.
        summary_failed: Papers whose new summary failed; left unchanged.
        scored: Papers scored from their new summary.
        score_failed: Papers left at ``summarised`` for the score stage.
        qa: QA outcome counts: ``passed``, ``auto_fixed``, ``flagged``.
        trl_assessed: Papers given a new TRL assessment.
        trl_failed: Papers whose TRL assessment failed.
    """

    summarised: list[int] = field(default_factory=list)
    summary_failed: list[int] = field(default_factory=list)
    scored: list[int] = field(default_factory=list)
    score_failed: list[int] = field(default_factory=list)
    qa: dict[str, int] = field(default_factory=dict)
    trl_assessed: list[int] = field(default_factory=list)
    trl_failed: list[int] = field(default_factory=list)


def _targets(repo: _Repo, ids: set[int], statuses: Iterable[PaperStatus]) -> list[dict]:
    """Return the target papers currently in one of ``statuses``, by id."""
    rows = repo.fetch_papers_by_status(list(statuses))
    return sorted((row for row in rows if row["id"] in ids), key=lambda row: row["id"])


def write_snapshot(repo: _Repo, papers: list[dict], path: Path) -> None:
    """Record each paper's status and current score before anything changes.

    Args:
        repo: The paper repository.
        papers: The target papers.
        path: Where to write the CSV.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=_SNAPSHOT_FIELDS)
        writer.writeheader()
        for paper in papers:
            score = repo.get_score(paper["id"]) or {}
            writer.writerow(
                {
                    "paper_id": paper["id"],
                    "status": paper["status"],
                    "relevance_score": score.get("relevance_score", ""),
                    "score_rationale": score.get("score_rationale", ""),
                }
            )


def resummarise(
    repo: _Repo,
    ids: set[int],
    *,
    summarise: Callable[[dict], object | None],
    score: Callable[[dict], object | None],
    check: Callable[[dict], str],
    assess_trl: Callable[[dict], object | None],
) -> Report:
    """Run the four phases over the target papers.

    Args:
        repo: The paper repository.
        ids: The target paper ids.
        summarise: Summarises one paper in place; ``None`` on failure.
        score: Scores one paper in place; ``None`` on failure.
        check: QA-checks one paper and returns ``passed``, ``auto_fixed`` or
            ``flagged``; it moves the paper itself.
        assess_trl: Assesses one paper's TRL; ``None`` on failure.

    Returns:
        A :class:`Report`.
    """
    report = Report()

    papers = _targets(repo, ids, [PaperStatus.APPROVED])
    logger.info("Summaries: %d paper(s) to summarise again", len(papers))
    for index, paper in enumerate(papers, start=1):
        logger.info("[%d/%d] Summarising paper %d", index, len(papers), paper["id"])
        if summarise(paper) is None:
            report.summary_failed.append(paper["id"])
            logger.warning("Paper %d keeps its previous summary", paper["id"])
            continue
        repo.update_status(paper["id"], PaperStatus.SUMMARISED)
        report.summarised.append(paper["id"])

    papers = _targets(repo, ids, [PaperStatus.SUMMARISED])
    logger.info("Scores: %d paper(s) to score", len(papers))
    for index, paper in enumerate(papers, start=1):
        logger.info("[%d/%d] Scoring paper %d", index, len(papers), paper["id"])
        if score(paper) is None:
            report.score_failed.append(paper["id"])
            logger.warning("Paper %d stays at summarised for the score stage", paper["id"])
            continue
        repo.update_status(paper["id"], PaperStatus.SCORED)
        report.scored.append(paper["id"])

    papers = sorted(
        (row for row in repo.fetch_papers_for_qa() if row["id"] in ids),
        key=lambda row: row["id"],
    )
    logger.info("QA: %d paper(s) to check", len(papers))
    for index, paper in enumerate(papers, start=1):
        outcome = check(paper)
        report.qa[outcome] = report.qa.get(outcome, 0) + 1
        logger.info("[%d/%d] QA on paper %d: %s", index, len(papers), paper["id"], outcome)

    papers = _targets(repo, ids, _IN_FLIGHT)
    logger.info("TRL: %d paper(s) to assess", len(papers))
    for index, paper in enumerate(papers, start=1):
        if assess_trl(paper) is None:
            report.trl_failed.append(paper["id"])
        else:
            report.trl_assessed.append(paper["id"])
        logger.info("[%d/%d] TRL for paper %d", index, len(papers), paper["id"])

    return report


def _parse_ids(text: str) -> set[int]:
    try:
        ids = {int(part) for part in text.split(",") if part.strip()}
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--ids takes comma-separated paper ids") from exc
    if not ids:
        raise argparse.ArgumentTypeError("--ids is empty")
    return ids


def main(argv: list[str] | None = None) -> int:
    """CLI entry point.

    Args:
        argv: Argument list, defaulting to :data:`sys.argv`.

    Returns:
        A process exit code.
    """
    parser = argparse.ArgumentParser(description="Summarise papers again and re-check them.")
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--ids", type=_parse_ids, help="Comma-separated paper ids.")
    which.add_argument(
        "--status",
        choices=["approved"],
        help="Take every paper currently in this status.",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="List the target papers and stop."
    )
    args = parser.parse_args(argv)

    configure_logging()
    # Imported here so --help works without a database or model server.
    from dipt.pipeline import Pipeline

    try:
        pipeline = Pipeline(get_settings())
    except DIPTError as exc:
        logger.error("Could not start: %s", exc)
        return 1
    repo = pipeline._repo

    if args.status:
        papers = repo.fetch_papers_by_status([PaperStatus(args.status)])
        ids = {paper["id"] for paper in papers}
    else:
        ids = args.ids
        papers = _targets(repo, ids, _IN_FLIGHT)
        missing = ids - {paper["id"] for paper in papers}
        if missing:
            logger.warning(
                "Not approved, summarised or scored, so skipped: %s",
                ", ".join(str(i) for i in sorted(missing)),
            )
    if not papers:
        logger.info("No papers to work on.")
        return 0

    id_list = ",".join(str(i) for i in sorted(ids))
    logger.info("Target papers (%d): %s", len(ids), id_list)
    if args.dry_run:
        return 0

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    snapshot = _RUNS_DIR / f"resummarise-{stamp}.csv"
    write_snapshot(repo, papers, snapshot)
    logger.info("Previous scores saved to %s", snapshot)
    logger.info("To resume after an interruption: python -m scripts.resummarise --ids %s", id_list)

    summariser = pipeline._build_summariser()
    scorer = pipeline._build_scorer()
    qa = pipeline._build_qa(summariser, scorer)
    trl = pipeline._build_trl()

    report = resummarise(
        repo,
        ids,
        summarise=summariser.summarise_paper,
        score=scorer.score_paper,
        check=qa.check_paper,
        assess_trl=trl.assess_paper,
    )

    logger.info(
        "Done. Summaries %d new, %d unchanged. Scores %d, %d left for the score "
        "stage. QA %s. TRL %d assessed, %d failed.",
        len(report.summarised),
        len(report.summary_failed),
        len(report.scored),
        len(report.score_failed),
        report.qa or "nothing to check",
        len(report.trl_assessed),
        len(report.trl_failed),
    )
    if report.summary_failed:
        logger.info(
            "Kept their previous summary: %s",
            ", ".join(str(i) for i in report.summary_failed),
        )
    return 1 if papers and not report.summarised and report.summary_failed else 0


if __name__ == "__main__":
    sys.exit(main())
