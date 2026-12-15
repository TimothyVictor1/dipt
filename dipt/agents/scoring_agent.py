"""Scoring agent: rates each paper's industrial relevance from 1 to 10.

The agent selects papers that have been summarised, presents the structured
summary to a local reasoning model acting as a virtual CTO, and asks for a
single industrial-relevance score together with a short written rationale. The
score is persisted and the paper advances to the ``scored`` state.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from typing import Final

from dipt.agents.llm_client import OllamaClient
from dipt import provenance
from dipt.database.repository import PaperRepository
from dipt.exceptions import LLMError, RepositoryError
from dipt.models.schemas import PaperScore, PaperStatus

logger = logging.getLogger(__name__)

_REQUEST_DELAY_SECONDS: Final[float] = 2.0
_MIN_SCORE: Final[float] = 1.0
_MAX_SCORE: Final[float] = 10.0
# num_predict is a ceiling, not a target: a model that answers in 150 tokens
# and stops costs nothing extra under a high cap. The ceiling stays generous so
# that a reasoning model, which spends most of its budget in a <think> block
# before answering, still has room to reach the answer. Cutting this to 800
# made deepseek-r1 run out mid-reasoning and return no score at all.
_MAX_OUTPUT_TOKENS: Final[int] = 2500
# Deterministic by design. An earlier comment here claimed that sampling
# "restores discrimination across papers", which confuses variance with
# discrimination: temperature makes the same paper score differently on
# different runs, it does not make two different papers score differently from
# each other. A relevance score that cannot be reproduced cannot be audited, so
# scoring runs at temperature 0 with a fixed seed. If scores cluster, the fix
# belongs in the rubric or in what the model is shown, not in the sampler.
_TEMPERATURE: Final[float] = 0.0
_SEED: Final[int] = 20260101

_THINK_RE: Final[re.Pattern[str]] = re.compile(
    r"<think>.*?</think>", re.DOTALL | re.IGNORECASE
)
_SCORE_RE: Final[re.Pattern[str]] = re.compile(
    r"<score>\s*([0-9]+(?:\.[0-9]+)?)\s*</score>", re.DOTALL | re.IGNORECASE
)
_RATIONALE_RE: Final[re.Pattern[str]] = re.compile(
    r"<rationale>(.*?)</rationale>", re.DOTALL | re.IGNORECASE
)

#: The analytic rubric: five questions, each answered 0, 1 or 2. The score is
#: their sum, computed here, not chosen by the model. Asked for one holistic
#: number from 1 to 10, the model put 52% of 191 papers at exactly 6 (spread
#: 0.73), so the ranking could not separate them. Concrete questions with
#: anchored answers spread naturally, and every score can be explained by
#: its breakdown. See docs/SCORING.md.
CRITERIA: Final[tuple[tuple[str, str], ...]] = (
    ("problem", "Problem"),
    ("evidence", "Evidence"),
    ("actionability", "Actionability"),
    ("breadth", "Breadth"),
    ("adoption_cost", "Adoption cost"),
)

_PROMPT_TEMPLATE = """You are the Chief Technology Officer of a large software company.

Your job is to judge whether a Software Engineering research paper is worth
your engineering teams' time: could its findings change how real teams build,
test or maintain software in the next two to three years?

PAPER TITLE:
{title}

STRUCTURED SUMMARY:
{summary}

Answer each of the five questions below with 0, 1 or 2, using the
descriptions exactly. Judge each question on its own; a paper can be strong on
one and weak on another.

1. PROBLEM: is this a problem software teams actually have?
   0 = mainly of academic or benchmark interest
   1 = a real problem, but in a specific or uncommon setting
   2 = a common, costly problem for industrial teams

2. EVIDENCE: how realistic is the evaluation?
   0 = no evaluation, toy examples, or a vision or position paper
   1 = benchmarks, open-source projects, simulations or student subjects
   2 = industrial data, practitioners, or systems in production

3. ACTIONABILITY: could a team act on it soon?
   0 = an idea or early result; nothing a team can use yet
   1 = a prototype or guidance that needs substantial work to adopt
   2 = a usable released tool, or a clear practice a team can follow now

4. BREADTH: how many teams would benefit?
   0 = a very specialised niche
   1 = a particular kind of team, language, domain or tool
   2 = most software teams

5. ADOPTION COST: how cheap is it to adopt?
   0 = high: new infrastructure, rare expertise or large compute
   1 = moderate effort or cost
   2 = low: fits into existing workflows

Then write a rationale of three to five sentences for a technical executive:
who benefits, what they would do differently, and what holds the paper back.

Respond ONLY with XML in this exact format, nothing else:

<assessment>
  <problem>0, 1 or 2</problem>
  <evidence>0, 1 or 2</evidence>
  <actionability>0, 1 or 2</actionability>
  <breadth>0, 1 or 2</breadth>
  <adoption_cost>0, 1 or 2</adoption_cost>
  <rationale>...</rationale>
</assessment>"""


def _parse_criteria(text: str) -> dict[str, int] | None:
    """Read the five rubric answers, or ``None`` unless all five are usable.

    A missing answer, or one outside 0 to 2, makes the whole breakdown
    unusable rather than being guessed: a guessed criterion would silently
    shift the score.

    Args:
        text: The response with any reasoning block removed.

    Returns:
        ``{criterion: 0, 1 or 2}``, or ``None``.
    """
    found: dict[str, int] = {}
    for key, _ in CRITERIA:
        match = re.search(rf"<{key}>\s*([0-9]+)\s*</{key}>", text, re.IGNORECASE)
        if not match:
            return None
        value = int(match.group(1))
        if not 0 <= value <= 2:
            return None
        found[key] = value
    return found


@dataclass
class ScoringSummary:
    """Outcome counts for a scoring run.

    Attributes:
        scored: Papers that received a usable score.
        failed: Papers for which no usable score could be produced.
        total: Total papers processed.
    """

    scored: int = 0
    failed: int = 0
    total: int = 0


class ScoringAgent:
    """Assigns an industrial-relevance score to summarised papers.

    Args:
        client: Configured :class:`OllamaClient`.
        repository: Persistence layer.
        model: Model tag used for scoring (a reasoning model).
    """

    def __init__(
        self,
        client: OllamaClient,
        repository: PaperRepository,
        model: str,
        prompt_template: str | None = None,
    ) -> None:
        self._client = client
        self._repo = repository
        self._model = model
        self._prompt_template = prompt_template or _PROMPT_TEMPLATE

    def run(self, limit: int | None = None) -> ScoringSummary:
        """Score all papers currently in the ``summarised`` state.

        Args:
            limit: Optional cap on the number of papers to process.

        Returns:
            A :class:`ScoringSummary` for the run.
        """
        papers = self._repo.fetch_papers_by_status(
            [PaperStatus.SUMMARISED], limit=limit
        )
        summary = ScoringSummary(total=len(papers))
        logger.info("Scoring agent: %d papers to process", summary.total)

        for index, paper in enumerate(papers, start=1):
            paper_id = paper["id"]
            logger.info(
                "[%d/%d] Scoring paper %d", index, summary.total, paper_id
            )

            result = self.score_paper(paper)
            if result is not None:
                self._safe_update(paper_id, PaperStatus.SCORED)
                summary.scored += 1
                logger.info(
                    "  -> score %.1f for paper %d", result.score, paper_id
                )
            else:
                summary.failed += 1
                logger.warning("No usable score for paper %d", paper_id)

            time.sleep(_REQUEST_DELAY_SECONDS)

        logger.info(
            "Scoring complete: scored=%d, failed=%d",
            summary.scored,
            summary.failed,
        )
        return summary

    def score_paper(self, paper: dict) -> PaperScore | None:
        """Generate and persist a single paper's score, without advancing it.

        This is the unit of work shared by :meth:`run`, the streaming pipeline,
        and the QA agent's auto-fix path. The caller is responsible for any
        status transition.

        Args:
            paper: A paper row dict.

        Returns:
            The persisted :class:`PaperScore`, or ``None`` if no usable score
            could be generated or saved.
        """
        result = self._generate(paper)
        if result is None:
            return None

        try:
            self._repo.save_score(
                paper["id"], result.score, result.rationale, self._model
            )
        except RepositoryError:
            logger.exception("Failed to save score for paper %d", paper["id"])
            return None
        provenance.record(
            "scoring",
            paper["id"],
            model=self._model,
            prompt_template=self._prompt_template,
            temperature=_TEMPERATURE,
            seed=_SEED,
        )
        return result

    def _generate(self, paper: dict) -> PaperScore | None:
        """Call the LLM and parse its response into a score.

        Args:
            paper: A paper row dict.

        Returns:
            A populated :class:`PaperScore`, or ``None`` on failure or an
            unparseable response.
        """
        summary_text = self._repo_summary(paper["id"])
        if not summary_text:
            logger.warning(
                "Paper %d has no stored summary; cannot score", paper["id"]
            )
            return None

        prompt = self._prompt_template.format(
            title=paper["title"], summary=summary_text
        )

        try:
            response = self._client.chat(
                self._model,
                prompt,
                temperature=_TEMPERATURE,
                max_tokens=_MAX_OUTPUT_TOKENS,
                seed=_SEED,
            )
        except LLMError:
            logger.exception("LLM scoring call failed")
            return None

        return self._parse_response(response)

    def _repo_summary(self, paper_id: int) -> str | None:
        """Load the stored summary text for a paper, tolerating failure.

        Args:
            paper_id: Paper primary key.

        Returns:
            The summary text, or ``None`` if missing or unreadable.
        """
        try:
            return self._repo.get_summary(paper_id)
        except RepositoryError:
            logger.exception("Failed to load summary for paper %d", paper_id)
            return None

    @staticmethod
    def _parse_response(response: str) -> PaperScore | None:
        """Parse a score and rationale from the model response.

        Any ``<think>`` reasoning block emitted by a reasoning model is removed
        before parsing so it cannot be mistaken for the answer.

        Args:
            response: Raw LLM response text.

        Returns:
            A validated :class:`PaperScore`, or ``None`` if no score in range
            [1, 10] can be extracted.
        """
        cleaned = _THINK_RE.sub("", response)

        rationale_match = _RATIONALE_RE.search(cleaned)
        rationale = (
            rationale_match.group(1).strip() if rationale_match else ""
        )

        criteria = _parse_criteria(cleaned)
        if criteria is not None:
            total = sum(criteria.values())
            breakdown = ", ".join(
                f"{label} {criteria[key]}/2" for key, label in CRITERIA
            )
            text = f"{rationale}\n\nBreakdown: {breakdown}." if rationale else f"Breakdown: {breakdown}."
            return PaperScore(score=max(_MIN_SCORE, float(total)), rationale=text)

        # A prompt edited in the dashboard may still ask for a single score.
        score_match = _SCORE_RE.search(cleaned)
        if not score_match:
            return None
        try:
            raw_score = float(score_match.group(1))
        except ValueError:
            return None

        clamped = max(_MIN_SCORE, min(_MAX_SCORE, raw_score))
        return PaperScore(score=clamped, rationale=rationale)

    def _safe_update(self, paper_id: int, status: PaperStatus) -> None:
        """Update paper status, logging any repository failure.

        Args:
            paper_id: Paper primary key.
            status: New status.
        """
        try:
            self._repo.update_status(paper_id, status)
        except RepositoryError:
            logger.exception("Failed to update status for paper %d", paper_id)
