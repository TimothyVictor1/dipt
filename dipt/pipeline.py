"""Master pipeline orchestrator and command-line entry point.

This module wires together configuration, the connection pool, the repository,
the LLM client, the sources, and the agents, then exposes a small CLI:

    python -m dipt.pipeline fetch [N]      # run the fetch agent (optional cap N
                                          #   on new papers saved)
    python -m dipt.pipeline parse [N]      # run the parser (optional limit N)
    python -m dipt.pipeline categorise [N] # run categorisation (optional limit)
    python -m dipt.pipeline summarise [N]  # run summarisation (optional limit)
    python -m dipt.pipeline score [N]      # run scoring (optional limit)
    python -m dipt.pipeline qa [N]         # run the QA agent (optional limit)
    python -m dipt.pipeline promote [N]    # draft the shareable post per paper
    python -m dipt.pipeline all [N]        # run every stage in sequence (batch)
    python -m dipt.pipeline stream [N]     # push each paper through the LLM
                                           # stages one at a time

It is the only place that performs dependency wiring, keeping the agents and
sources free of global state and therefore unit-testable in isolation.

Batch mode (``all``) runs each stage to completion across the whole backlog
before starting the next. Streaming mode (``stream``) takes papers that have
been categorised and carries each one through summarise, score, and QA before
moving to the next paper, so approved papers start appearing much sooner.
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime, timedelta
from dataclasses import dataclass
import logging
import sys

from dipt import model_store, prompt_store
from dipt.agents.categorisation_agent import CategorisationAgent
from dipt.agents.fetch_agent import FetchAgent
from dipt.agents.llm_client import OllamaClient
from dipt.agents.parser_agent import ParserAgent
from dipt.agents.qa_agent import QAAgent
from dipt.agents.quality_gate import QualityGate
from dipt.agents.scoring_agent import ScoringAgent
from dipt.agents.selection_agent import SelectionAgent
from dipt.feedback import import_from_github as github_feedback_import
from dipt.feedback import import_from_netlify as feedback_import
from dipt.agents.feedback_agent import FeedbackAgent, RepositoryFeedbackStore
from dipt.agents.trl_agent import TRLAgent
from dipt.agents.detail_agent import DetailAgent
from dipt.agents.share_agent import SharePostAgent
from dipt.agents.summarisation_agent import SummarisationAgent
from dipt.config import Settings, get_settings
from dipt.database.connection import ConnectionPool
from dipt.database.repository import PaperRepository
from dipt.exceptions import DIPTError, RepositoryError
from dipt.logging_config import configure_logging
from dipt.models.schemas import PaperStatus, RelevanceClass, SEExtent
from dipt.sources.arxiv import ArxivSource
from dipt.sources.base import PaperSourceFetcher
from dipt.sources.openalex import OpenAlexSource

logger = logging.getLogger(__name__)


class StageFailed(DIPTError):
    """Raised when a stage processed papers and every one of them failed.

    A stage that could not do any work must not report success. Without this,
    a run with the model server down exits 0, and the dashboard and scheduler
    both record it as finished.
    """


def _check_total_failure(stage: str, done: int, failed: int) -> None:
    """Raise when a stage had work to do and none of it succeeded.

    Args:
        stage: Stage name, for the message.
        done: Number of papers the stage completed.
        failed: Number of papers that failed.

    Raises:
        StageFailed: If ``failed`` is non-zero and nothing succeeded.
    """
    if failed and not done:
        raise StageFailed(
            f"{stage}: all {failed} paper(s) failed - is Ollama running?"
        )


@dataclass(frozen=True)
class StageResult:
    """What one stage did, in a shape every stage can report.

    Attributes:
        attempted: Papers the stage picked up.
        succeeded: Papers it finished. A paper parked for a legitimate reason,
            such as a QA flag, counts as finished; only a failure does not.
    """

    attempted: int = 0
    succeeded: int = 0


class Pipeline:
    """Owns dependency wiring and exposes per-stage entry points.

    Args:
        settings: Validated application settings.
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._pool = ConnectionPool(settings)
        self._repo = PaperRepository(self._pool)
        self._llm = OllamaClient(host=settings.ollama_base_url)
        self._fetch_log_ready = self._repo.ensure_support_tables()

    @staticmethod
    def _prompt(agent: str) -> str | None:
        """Return the admin-edited prompt for an agent, if one is stored.

        Overrides live in ``config/agent_prompts/<agent>.txt`` (see
        :mod:`dipt.prompt_store`). A missing or unreadable file means "use the
        built-in default".

        Args:
            agent: Agent key, e.g. ``"summarisation"``.

        Returns:
            The stored template, or ``None``.
        """
        return prompt_store.get(agent)

    def model_for(self, stage: str) -> str:
        """Return the model tag a stage will use, for logging and bookkeeping.

        Args:
            stage: One of :data:`dipt.model_store.STAGES`.

        Returns:
            The resolved model tag.
        """
        return self._model(stage)

    def _model(self, stage: str) -> str:
        """Return the model tag a stage should use.

        An admin override from ``config/model_overrides.json`` (see
        :mod:`dipt.model_store`) wins; otherwise the ``.env`` default.

        Args:
            stage: One of :data:`dipt.model_store.STAGES`.

        Returns:
            The model tag to pass to the agent.
        """
        return model_store.get(stage) or getattr(
            self._settings, model_store.STAGE_SETTING[stage]
        )

    def _build_sources(
        self, days_back: int | None = None
    ) -> list[PaperSourceFetcher]:
        """Construct the configured set of paper sources.

        Args:
            days_back: Optional override for how far back each source looks.
                The scheduler passes a window derived from the last successful
                run so a run only fetches genuinely new papers.

        Returns:
            A list of source fetchers.
        """
        window = (
            days_back if days_back is not None else self._settings.fetch_days_back
        )
        return [
            OpenAlexSource(
                contact_email=self._settings.contact_email,
                timeout_seconds=self._settings.http_timeout_seconds,
                days_back=window,
            ),
            ArxivSource(
                contact_email=self._settings.contact_email,
                timeout_seconds=self._settings.http_timeout_seconds,
                days_back=window,
            ),
        ]

    def _build_summariser(self) -> SummarisationAgent:
        """Construct the summarisation agent."""
        return SummarisationAgent(
            self._llm,
            self._repo,
            self._model("summarisation"),
            prompt_template=self._prompt("summarisation"),
            section_model=self._model("summarisation_section"),
        )

    def _build_selector(self) -> SelectionAgent:
        """Construct the graded Software Engineering selection agent."""
        return SelectionAgent(
            self._llm,
            self._repo,
            self._model("selection"),
            prompt_template=self._prompt("selection"),
            threshold=RelevanceClass(self._settings.selection_threshold),
            adjacent_min_extent=SEExtent(self._settings.selection_adjacent_min_extent),
        )

    def _build_trl(self) -> TRLAgent:
        """Construct the Technology Readiness Level agent."""
        return TRLAgent(
            self._llm,
            self._repo,
            self._model("trl"),
            prompt_template=self._prompt("trl"),
        )

    def _build_detail(self) -> DetailAgent:
        """Construct the detailed-summary agent."""
        return DetailAgent(
            self._llm,
            self._repo,
            self._model("detail"),
            notes_model=self._model("summarisation_section"),
            prompt_template=self._prompt("detail"),
        )

    def _build_scorer(self) -> ScoringAgent:
        """Construct the scoring agent."""
        return ScoringAgent(
            self._llm,
            self._repo,
            self._model("scoring"),
            prompt_template=self._prompt("scoring"),
        )

    def _build_qa(
        self, summariser: SummarisationAgent, scorer: ScoringAgent
    ) -> QAAgent:
        """Construct the QA agent, sharing the auto-fix collaborators.

        Args:
            summariser: Agent used to regenerate a summary during auto-fix.
            scorer: Agent used to regenerate a score during auto-fix.

        Returns:
            A wired :class:`QAAgent`.
        """
        return QAAgent(
            self._llm,
            self._repo,
            self._model("qa"),
            summariser=summariser,
            scorer=scorer,
            prompt_template=self._prompt("qa"),
        )

    def fetch(
        self, days_back: int | None = None, limit: int | None = None
    ) -> int:
        """Run the fetch agent across all configured sources.

        Args:
            days_back: Optional override for the look-back window (used by the
                scheduler to fetch only papers newer than the last run).
            limit: Optional cap on the number of new papers saved this run.

        Returns:
            The number of new papers saved.
        """
        gate = QualityGate(
            self._llm,
            self._model("quality_gate"),
            prompt_template=self._prompt("quality_gate"),
        )
        agent = FetchAgent(self._build_sources(days_back), gate, self._repo)
        summary = agent.run(limit=limit)
        logger.info("Fetch summary: %d papers saved", summary.total_saved)
        return summary.total_saved

    def batch(self, size: int | None, days_back: int | None = None) -> int:
        """Ingest a large batch of new papers and tag them for tracking.

        The batch is then worked through by ordinary cycles over the following
        days. Tagging is what makes progress, the time estimate and ranking
        within the batch possible.

        Only one run executes at a time, so every paper id above the highest
        id read before the fetch belongs to this batch.

        Args:
            size: Maximum number of new papers to save. ``None`` means every
                paper in the window.
            days_back: How far back to look. Defaults to ``FETCH_DAYS_BACK``.

        Returns:
            The number of papers tagged into the batch.
        """
        window = days_back or self._settings.fetch_days_back
        today = datetime.now(UTC).date()
        label = f"batch-{datetime.now(UTC):%Y%m%d-%H%M%S}"
        batch_id = self._repo.create_batch(
            label=label,
            target_size=size,
            from_date=today - timedelta(days=window),
            to_date=today,
            notes=f"{window}-day window",
        )
        before = self._repo.max_paper_id()
        self.fetch(days_back=window, limit=size)
        tagged = self._repo.tag_new_papers(batch_id, before)
        logger.info("Batch %s: %d new paper(s) tagged", label, tagged)
        return tagged

    def parse(self, limit: int | None) -> StageResult:
        """Run the parser agent.

        Args:
            limit: Optional cap on papers to process.
        """
        agent = ParserAgent(self._repo, self._settings)
        summary = agent.run(limit=limit)
        logger.info(
            "Parse summary: parsed=%d, no_pdf=%d, no_text=%d",
            summary.parsed,
            summary.no_pdf,
            summary.no_text,
        )
        return StageResult(summary.total, summary.parsed)

    def categorise(self, limit: int | None) -> StageResult:
        """Run the categorisation agent.

        Args:
            limit: Optional cap on papers to process.
        """
        agent = CategorisationAgent(
            self._llm,
            self._repo,
            self._model("categorisation"),
            prompt_template=self._prompt("categorisation"),
        )
        summary = agent.run(limit=limit)
        logger.info(
            "Categorise summary: categorised=%d, failed=%d",
            summary.categorised,
            summary.failed,
        )
        _check_total_failure("categorise", summary.categorised, summary.failed)
        return StageResult(summary.total, summary.categorised)

    def select(self, limit: int | None) -> StageResult:
        """Grade parsed papers for Software Engineering relevance.

        Kept papers move to ``selected`` and continue to categorisation.
        Papers below the threshold move to ``excluded``, keeping their text and
        the recorded reason.

        Args:
            limit: Optional cap on papers to grade.
        """
        summary = self._build_selector().run(limit=limit)
        logger.info(
            "Select summary: kept=%d, excluded=%d, failed=%d",
            summary.kept,
            summary.excluded,
            summary.failed,
        )
        _check_total_failure(
            "select", summary.kept + summary.excluded, summary.failed
        )
        return StageResult(summary.considered, summary.kept + summary.excluded)

    def summarise(self, limit: int | None) -> StageResult:
        """Run the summarisation agent.

        Args:
            limit: Optional cap on papers to process.
        """
        summary = self._build_summariser().run(limit=limit)
        logger.info(
            "Summarise summary: summarised=%d, failed=%d",
            summary.summarised,
            summary.failed,
        )
        _check_total_failure("summarise", summary.summarised, summary.failed)
        return StageResult(summary.total, summary.summarised)

    def score(self, limit: int | None) -> StageResult:
        """Run the scoring agent.

        Args:
            limit: Optional cap on papers to process.
        """
        summary = self._build_scorer().run(limit=limit)
        logger.info(
            "Score summary: scored=%d, failed=%d",
            summary.scored,
            summary.failed,
        )
        _check_total_failure("score", summary.scored, summary.failed)
        return StageResult(summary.total, summary.scored)

    def qa(self, limit: int | None) -> StageResult:
        """Run the QA agent.

        Args:
            limit: Optional cap on papers to process.
        """
        summariser = self._build_summariser()
        scorer = self._build_scorer()
        summary = self._build_qa(summariser, scorer).run(limit=limit)
        logger.info(
            "QA summary: passed=%d, auto_fixed=%d, flagged=%d",
            summary.passed,
            summary.auto_fixed,
            summary.flagged,
        )
        return StageResult(
            summary.total,
            summary.passed + summary.auto_fixed + summary.flagged,
        )

    def trl(self, limit: int | None) -> StageResult:
        """Assess Technology Readiness Level for summarised papers lacking one.

        Runs independently of scoring and writes only to its own table, so a
        failure here never touches a stored relevance score.

        Args:
            limit: Optional cap on papers to assess.
        """
        summary = self._build_trl().run(limit=limit)
        logger.info(
            "TRL summary: assessed=%d, failed=%d",
            summary.assessed,
            summary.failed,
        )
        _check_total_failure("trl", summary.assessed, summary.failed)
        return StageResult(summary.total, summary.assessed)

    def detail(self, limit: int | None) -> StageResult:
        """Write the one-page detailed summary for papers that lack one.

        Like TRL, it only inserts into its own table and never changes a
        paper's status.

        Args:
            limit: Optional cap on papers to summarise.
        """
        summary = self._build_detail().run(limit=limit)
        logger.info(
            "Detail summary: written=%d, failed=%d, skipped=%d",
            summary.written,
            summary.failed,
            summary.skipped,
        )
        _check_total_failure("detail", summary.written, summary.failed)
        return StageResult(summary.total, summary.written)

    def feedback(self, limit: int | None) -> StageResult:
        """Import website feedback, then propose a reading of each new item.

        The import is skipped, not failed, when Netlify is not configured. The
        review agent only ever writes to the feedback tables.

        Args:
            limit: Optional cap on feedback items to review.
        """
        # Netlify still holds feedback from before the move to GitHub Pages,
        # so both are read; each is skipped when it is not configured.
        imported = feedback_import(self._repo, self._settings)
        imported.imported += github_feedback_import(self._repo, self._settings).imported
        agent = FeedbackAgent(
            self._llm,
            RepositoryFeedbackStore(self._repo),
            self._model("feedback"),
        )
        summary = agent.run(limit=limit)
        logger.info(
            "Feedback summary: imported=%d reviewed=%d failed=%d",
            imported.imported,
            summary.reviewed,
            summary.failed,
        )
        _check_total_failure("feedback", summary.reviewed, summary.failed)
        return StageResult(
            imported.imported + summary.total,
            imported.imported + summary.reviewed,
        )

    def promote(self, limit: int | None) -> None:
        """Draft the shareable social post for approved papers that lack one.

        Args:
            limit: Optional cap on papers to draft.
        """
        agent = SharePostAgent(
            self._llm,
            self._repo,
            self._model("promote"),
            prompt_template=self._prompt("promote"),
        )
        summary = agent.run(limit=limit)
        logger.info(
            "Promote summary: generated=%d, failed=%d, skipped=%d",
            summary.generated,
            summary.failed,
            summary.skipped,
        )
        _check_total_failure("promote", summary.generated, summary.failed)

    def stream(self, limit: int | None) -> None:
        """Carry each categorised paper through summarise, score, and QA.

        Unlike :meth:`summarise` / :meth:`score` / :meth:`qa`, which each drain
        the whole backlog before the next stage begins, this walks one paper at
        a time through all three LLM stages. The trade-off is more model
        switching; the benefit is that fully approved papers appear from the
        first paper onward, which is what the dashboard and public site want.

        Fetch, parse, and categorise remain batch stages: they are network
        bound or cheap, and there is nothing to gain from interleaving them.

        Args:
            limit: Optional cap on papers to carry through.
        """
        summariser = self._build_summariser()
        scorer = self._build_scorer()
        qa_agent = self._build_qa(summariser, scorer)

        try:
            papers = self._repo.fetch_papers_by_status(
                [PaperStatus.CATEGORISED], limit=limit
            )
        except RepositoryError:
            logger.exception("Streaming: could not load categorised papers")
            return

        logger.info("Streaming %d paper(s) through summarise -> score -> qa",
                    len(papers))

        approved = 0
        for index, paper in enumerate(papers, start=1):
            paper_id = paper["id"]
            logger.info("[%d/%d] Streaming paper %d", index, len(papers), paper_id)

            if summariser.summarise_paper(paper) is None:
                logger.warning("Paper %d: summarise failed, leaving as-is", paper_id)
                continue
            self._safe_update(paper_id, PaperStatus.SUMMARISED)

            if scorer.score_paper(paper) is None:
                logger.warning("Paper %d: score failed, leaving as summarised",
                               paper_id)
                continue
            self._safe_update(paper_id, PaperStatus.SCORED)

            outcome = qa_agent.check_paper(paper)
            if outcome in ("passed", "auto_fixed"):
                approved += 1
            logger.info("Paper %d: QA %s", paper_id, outcome)

        logger.info(
            "Streaming complete: %d/%d paper(s) approved", approved, len(papers)
        )

    def _safe_update(self, paper_id: int, status: PaperStatus) -> None:
        """Update a paper's status, logging any repository failure.

        Args:
            paper_id: Paper primary key.
            status: New status.
        """
        try:
            self._repo.update_status(paper_id, status)
        except RepositoryError:
            logger.exception("Failed to update status for paper %d", paper_id)

    @property
    def repository(self) -> PaperRepository:
        """The repository this pipeline is wired to (used by the scheduler)."""
        return self._repo

    @property
    def has_fetch_log(self) -> bool:
        """Whether the ``fetch_log`` table is present (used by the scheduler)."""
        return self._fetch_log_ready

    def run_all(self, limit: int | None = None) -> None:
        """Run every stage once, in lifecycle order (batch mode).

        Args:
            limit: Optional cap applied to every stage, including the number of
                new papers ``fetch`` saves.
        """
        self.fetch(limit=limit)
        self.parse(limit)
        self.select(limit)
        self.categorise(limit)
        self.summarise(limit)
        self.score(limit)
        self.qa(limit)
        self.trl(limit)
        self.detail(limit)
        self.promote(limit)

    def close(self) -> None:
        """Release all owned resources."""
        self._pool.close()


def _build_arg_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser.

    Returns:
        A configured :class:`argparse.ArgumentParser`.
    """
    parser = argparse.ArgumentParser(description="DIPT pipeline runner")
    parser.add_argument(
        "stage",
        choices=[
            "batch",
            "fetch",
            "parse",
            "select",
            "categorise",
            "summarise",
            "score",
            "qa",
            "trl",
            "detail",
            "feedback",
            "promote",
            "all",
            "stream",
        ],
        help="Pipeline stage to run",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=None,
        help="Look-back window in days, for 'fetch' and 'batch'",
    )
    parser.add_argument(
        "limit",
        nargs="?",
        type=int,
        default=None,
        help=(
            "Optional cap: papers processed by per-paper stages, or new "
            "papers saved by 'fetch'"
        ),
    )
    return parser


#: The model stage each CLI stage calls, for the stage_runs record.
_STAGE_MODEL: dict[str, str] = {
    "batch": "quality_gate",
    "fetch": "quality_gate",
    "select": "selection",
    "categorise": "categorisation",
    "summarise": "summarisation",
    "score": "scoring",
    "qa": "qa",
    "trl": "trl",
    "detail": "detail",
    "feedback": "feedback",
    "promote": "promote",
}


def _run_recorded(
    pipeline: Pipeline, stage: str, limit: int | None, days: int | None
) -> None:
    """Run a CLI stage and record it in ``stage_runs`` like a scheduled one.

    Manual runs from the dashboard or the command line used to leave no trace
    in ``stage_runs``, so the Stage health view missed them and measured speed
    learned only from scheduled cycles. ``all`` and ``stream`` span several
    stages and are recorded as one row under their own name.

    Args:
        pipeline: The wired pipeline.
        stage: The stage name from the CLI.
        limit: Optional per-stage paper cap.
        days: Optional look-back window.

    Raises:
        DIPTError: Re-raised after recording, so the exit code stays honest.
    """
    repo = pipeline.repository
    model_stage = _STAGE_MODEL.get(stage)
    model = pipeline.model_for(model_stage) if model_stage else None
    run_id = repo.start_stage_run(stage, model)
    try:
        result = _run_stage(pipeline, stage, limit, days)
    except Exception as exc:
        repo.finish_stage_run(
            run_id,
            "failed",
            error_class=type(exc).__name__,
            error_detail=str(exc),
        )
        raise
    if isinstance(result, StageResult):
        attempted, succeeded = result.attempted, result.succeeded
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


def _run_stage(
    pipeline: Pipeline, stage: str, limit: int | None, days: int | None = None
) -> object:
    """Dispatch a single CLI stage to the pipeline.

    Args:
        pipeline: The wired pipeline.
        stage: The stage name from the CLI.
        limit: Optional per-stage paper cap.
        days: Optional look-back window for 'fetch' and 'batch'.

    Returns:
        Whatever the stage reports: a :class:`StageResult`, a paper count, or
        ``None`` for the multi-stage modes.
    """
    if stage == "batch":
        return pipeline.batch(limit, days_back=days)
    if stage == "stream":
        pipeline.stream(limit)
        return None
    if stage == "all":
        pipeline.run_all(limit)
        return None

    return {
        "fetch": lambda: pipeline.fetch(days_back=days, limit=limit),
        "parse": lambda: pipeline.parse(limit),
        "select": lambda: pipeline.select(limit),
        "categorise": lambda: pipeline.categorise(limit),
        "summarise": lambda: pipeline.summarise(limit),
        "score": lambda: pipeline.score(limit),
        "qa": lambda: pipeline.qa(limit),
        "trl": lambda: pipeline.trl(limit),
        "detail": lambda: pipeline.detail(limit),
        "feedback": lambda: pipeline.feedback(limit),
        "promote": lambda: pipeline.promote(limit),
    }[stage]()


def main(argv: list[str] | None = None) -> int:
    """CLI entry point.

    Args:
        argv: Optional argument vector (defaults to ``sys.argv``).

    Returns:
        Process exit code (0 success, 1 failure).
    """
    args = _build_arg_parser().parse_args(argv)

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
        # Most often the database being unreachable. Report it, don't traceback.
        logger.exception("Failed to start the pipeline")
        return 1

    try:
        _run_recorded(pipeline, args.stage, args.limit, args.days)
    except DIPTError:
        logger.exception("Pipeline stage '%s' failed", args.stage)
        return 1
    finally:
        pipeline.close()

    return 0


if __name__ == "__main__":
    sys.exit(main())
