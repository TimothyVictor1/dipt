"""Technology Readiness Level assessment, alongside industrial relevance.

Why a second score
------------------

The industrial relevance score was devised for this project. It is
reproducible, because it is seeded at temperature zero, but it has never been
validated against expert judgement, so there is no external standard to appeal
to when someone asks why a paper scored 7.

Technology Readiness Level is the opposite. It is a published nine-point scale,
originally NASA's and now written into European research funding rules, so the
definition can be cited rather than argued. Running both over the same summary
gives two independent readings of the same paper, which is worth more than one
reading nobody can check. Where they disagree, for instance high industrial
relevance at TRL 2, that disagreement is itself informative: the work matters
to practitioners but is nowhere near deployable.

Design
------

TRL is assessed in its own call, from the same summary the relevance score was
derived from, and written to its own table. The two judgements never share a
code path or a row. A malformed TRL answer therefore cannot corrupt a
relevance score that is already stored, which is the whole reason this is not
simply two more fields on the scoring prompt.

The rubric lives in ``config/agent_prompts/trl.txt`` when overridden, so the
level definitions can be corrected without a code change.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Final

from dipt import provenance
from dipt.agents.llm_client import OllamaClient
from dipt.database.repository import PaperRepository
from dipt.exceptions import LLMError, RepositoryError
from dipt.models.schemas import TRLAssessment

logger = logging.getLogger(__name__)

_MAX_OUTPUT_TOKENS: Final[int] = 400
_NUM_CTX: Final[int] = 8192
_REQUEST_DELAY_SECONDS: Final[float] = 2.0

#: A readiness judgement must be reproducible to be worth comparing against
#: the relevance score, so it is seeded at temperature zero like the rest.
_TEMPERATURE: Final[float] = 0.0
_SEED: Final[int] = 20260101

#: Bumped whenever the rubric text below changes, so a stored assessment can
#: be traced to the definition it was made under. Assessments made under
#: different rubric versions are not comparable.
RUBRIC_VERSION: Final[str] = "eu-h2020-v1"

_PROMPT_TEMPLATE = """You are assessing the Technology Readiness Level (TRL) \
of a Software Engineering research paper.

TRL is the standard nine-point scale used in European research funding:

1. Basic principles observed. Theory, or a position paper, with no artefact.
2. Technology concept formulated. A design or approach proposed but not built.
3. Experimental proof of concept. A small implementation tried on toy or
   illustrative examples.
4. Technology validated in a laboratory. A working prototype evaluated on
   benchmarks, curated datasets or student subjects.
5. Technology validated in a relevant environment. Evaluated on real projects
   or real industrial data, but not in production use.
6. Technology demonstrated in a relevant environment. Deployed and
   demonstrated with real users on a real system, as a trial.
7. System prototype demonstrated in an operational environment. Running in a
   real operational setting, still as a prototype.
8. System complete and qualified. A finished product, tested and certified.
9. Actual system proven in an operational environment. In production use at
   scale over time.

How to judge a research paper:

Most research papers sit between 1 and 5. A laboratory experiment, a
benchmark evaluation or a controlled study with students is TRL 4, not 7. Do
not award 6 or above unless the paper reports real users using the artefact in
a real setting. Do not award 8 or 9 to a research paper unless it is an
industrial experience report about a system already in production.

An empirical study of existing systems, which builds no artefact, is assessed
on the maturity of what it studies: a study of production codebases is 5, a
study of student submissions is 4.

PAPER: {title}

SUMMARY:
{summary}

Return ONLY a JSON object with exactly these keys:
{{"trl": an integer from 1 to 9,
  "evidence": a short quotation or close paraphrase from the summary that
    justifies the level,
  "confidence": a number between 0.0 and 1.0}}"""


@dataclass
class TRLSummary:
    """Outcome counts for a TRL run.

    Attributes:
        assessed: Papers that received a usable level.
        failed: Papers for which no usable level could be produced.
        total: Papers considered.
    """

    assessed: int = 0
    failed: int = 0
    total: int = 0


class TRLAgent:
    """Assigns a Technology Readiness Level to a paper from its summary.

    Args:
        client: Configured :class:`OllamaClient`.
        repository: Persistence layer.
        model: Model tag to assess with.
        prompt_template: Optional override for the rubric prompt.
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

    def assess(self, title: str, summary: str) -> TRLAssessment | None:
        """Assess one paper's readiness level.

        Args:
            title: The paper title.
            summary: The stored summary text.

        Returns:
            The assessment, or ``None`` if the model failed or answered with
            something unusable.
        """
        if not summary.strip():
            return None

        prompt = self._prompt_template.format(title=title, summary=summary)

        try:
            response = self._client.chat(
                self._model,
                prompt,
                temperature=_TEMPERATURE,
                max_tokens=_MAX_OUTPUT_TOKENS,
                num_ctx=_NUM_CTX,
                seed=_SEED,
                json_mode=True,
            )
        except LLMError:
            logger.exception("TRL call failed for '%s'", title[:60])
            return None

        return self._parse_response(response)

    def assess_paper(self, paper: dict) -> TRLAssessment | None:
        """Assess a paper and store the result.

        Args:
            paper: A paper row dict with ``id`` and ``title``.

        Returns:
            The stored assessment, or ``None`` if nothing usable was produced.
        """
        paper_id = paper["id"]

        try:
            summary = self._repo.get_summary(paper_id)
        except RepositoryError:
            logger.exception("Could not read the summary for paper %d", paper_id)
            return None

        if not summary:
            logger.warning("Paper %d has no summary to assess", paper_id)
            return None

        assessment = self.assess(paper["title"], summary)
        if assessment is None:
            return None

        try:
            self._repo.save_trl_assessment(
                paper_id=paper_id,
                assessment=assessment,
                model=self._model,
                rubric_version=RUBRIC_VERSION,
            )
        except RepositoryError:
            logger.exception("Failed to save the TRL for paper %d", paper_id)
            return None

        provenance.record(
            "trl",
            paper_id,
            model=self._model,
            prompt_template=self._prompt_template,
            temperature=_TEMPERATURE,
            seed=_SEED,
            num_ctx=_NUM_CTX,
        )
        return assessment

    def run(self, limit: int | None = None) -> TRLSummary:
        """Assess every summarised paper that has no TRL yet.

        The relevance score is left completely alone. This stage only ever
        inserts into its own table, so re-running it cannot damage scoring.

        Args:
            limit: Maximum number of papers to assess.

        Returns:
            A :class:`TRLSummary` for the run.
        """
        try:
            papers = self._repo.fetch_papers_without_trl(limit=limit)
        except RepositoryError:
            logger.exception("Could not list papers needing a TRL")
            return TRLSummary()

        summary = TRLSummary(total=len(papers))
        if not papers:
            logger.info("TRL agent: nothing to assess.")
            return summary

        logger.info("TRL agent: %d papers to assess", summary.total)

        for index, paper in enumerate(papers, start=1):
            if index > 1:
                time.sleep(_REQUEST_DELAY_SECONDS)

            assessment = self.assess_paper(paper)
            if assessment is None:
                summary.failed += 1
                logger.warning("No usable TRL for paper %d", paper["id"])
                continue

            summary.assessed += 1
            logger.info(
                "[%d/%d] paper %d: TRL %d (confidence %.2f)",
                index,
                summary.total,
                paper["id"],
                assessment.trl,
                assessment.confidence,
            )

        logger.info(
            "TRL complete: assessed=%d, failed=%d",
            summary.assessed,
            summary.failed,
        )
        return summary

    @staticmethod
    def _parse_response(response: str) -> TRLAssessment | None:
        """Parse a model response into an assessment.

        A level outside 1 to 9 is refused rather than clamped. Clamping would
        turn a model that misunderstood the scale into a plausible-looking 9,
        which is exactly the kind of quiet wrongness a second score is
        supposed to protect against.

        Args:
            response: Raw model output.

        Returns:
            The assessment, or ``None`` if the response cannot be trusted.
        """
        text = (response or "").strip()
        if not text:
            return None

        try:
            payload = json.loads(text)
        except ValueError:
            logger.warning("TRL response was not valid JSON")
            return None

        if not isinstance(payload, dict):
            return None

        raw_level = payload.get("trl")
        try:
            level = int(raw_level)
        except (TypeError, ValueError):
            logger.warning("TRL response carried no usable level: %r", raw_level)
            return None

        if not 1 <= level <= 9:
            logger.warning("TRL %d is outside the 1 to 9 scale; refusing", level)
            return None

        try:
            confidence = float(payload.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0

        return TRLAssessment(
            trl=level,
            evidence=str(payload.get("evidence", "")).strip(),
            confidence=min(max(confidence, 0.0), 1.0),
        )
