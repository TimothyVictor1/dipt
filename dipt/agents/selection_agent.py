"""Graded Software Engineering relevance classifier.

The quality gate in :mod:`dipt.agents.quality_gate` answers yes or no on a
title and abstract at fetch time. That is the right shape for a cheap guard,
but it cannot express the distinction the review asked for: whether a paper is
Software Engineering proper, or ordinary computer science that happens to
involve software. Roughly half the papers admitted by the gate were judged not
really Software Engineering by a human reader.

This agent runs later, after the PDF has been read, and answers with a grade
rather than a verdict. It is deliberately additive: the gate stays exactly
where it is, because a cheap check before persistence is still worth having,
and this one sees the full text the gate never had.

Two properties matter for trust in the result.

First, it does not fail closed. The gate must, because ``fetch`` is
irreversible and a wrongly admitted paper pollutes the corpus. Here the paper
is already stored, so a model failure leaves it untouched and reversible
rather than excluding it on no evidence.

Second, nothing is deleted. An excluded paper keeps its row, its text and its
reason, and every judgement ever made about it is appended to
``selection_decisions``. That is what makes the before and after measurement a
query rather than a claim.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from dipt import provenance
from dipt.agents.llm_client import OllamaClient
from dipt.database.repository import PaperRepository
from dipt.exceptions import LLMError, RepositoryError
from dipt.models.schemas import (
    PaperStatus,
    RelevanceClass,
    SEExtent,
    SelectionDecision,
    SelectionStage,
)
from dipt.text_excerpt import head_tail_excerpt

logger = logging.getLogger(__name__)

#: Characters of paper text sent to the model. A relevance judgement needs the
#: framing and the conclusions far more than the middle, so the head and tail
#: excerpt is the right shape here even though it is the wrong shape for
#: summarisation.
_MAX_TEXT_CHARS: Final[int] = 12000
_NUM_CTX: Final[int] = 8192
_MAX_OUTPUT_TOKENS: Final[int] = 500
_REQUEST_DELAY_SECONDS: Final[float] = 2.0

#: A selection judgement must be reproducible for the measurement to mean
#: anything, so it is seeded at temperature zero like scoring and summarisation.
_TEMPERATURE: Final[float] = 0.0
_SEED: Final[int] = 20260101

#: Topics beyond this count are dropped. The field is for grouping and search,
#: not an exhaustive index.
_MAX_TOPICS: Final[int] = 8

_PROMPT_TEMPLATE = """You are a strict Software Engineering research classifier \
working for a Software Engineering research group.

Grade the paper below on how close it sits to Software Engineering.

GRADES, from closest to furthest:

"core_se": The paper's main contribution is about how software is built,
tested, maintained or evolved. Examples: testing and debugging, program
analysis, requirements engineering, software architecture, DevOps and CI/CD,
code quality, technical debt, refactoring, mining software repositories,
developer productivity and teams, empirical studies of development practice,
AI or LLM techniques whose purpose is to help build software.

"se_adjacent": Software Engineering is a substantial part of the paper, but
the main contribution belongs to a neighbouring field. Example: a machine
learning paper evaluated on a code task, where the contribution is the model
rather than the engineering practice.

"general_cs": Computer science that involves software but studies something
else. Examples: a new neural architecture, a database query optimiser, a
networking protocol, a security attack with no development-practice angle.

"not_se": Not computer science at all, or software used only as a tool to
study another domain such as medicine, finance, agriculture or education.

Judge the paper's own contribution, not the topics it cites or compares
against. A paper that merely evaluates on code is not core_se.

PAPER:
{content}

Return ONLY a JSON object with exactly these keys:
{{"relevance_class": one of "core_se", "se_adjacent", "general_cs", "not_se",
  "se_extent": one of "none", "minor", "substantial", "main_focus",
  "se_topics": a list of at most 5 short Software Engineering topic names,
  "reason": one or two sentences justifying the grade,
  "confidence": a number between 0.0 and 1.0}}"""


#: How much of a paper is Software Engineering, least first.
_EXTENT_ORDER: Final[tuple[SEExtent, ...]] = (
    SEExtent.NONE,
    SEExtent.MINOR,
    SEExtent.SUBSTANTIAL,
    SEExtent.MAIN_FOCUS,
)


def keeps(
    decision: SelectionDecision,
    threshold: RelevanceClass,
    adjacent_min_extent: SEExtent = SEExtent.SUBSTANTIAL,
) -> bool:
    """Return whether a model's selection decision keeps the paper.

    A paper is kept when its grade meets the threshold and, unless it is core
    Software Engineering, Software Engineering is at least
    ``adjacent_min_extent`` of it. The grade alone kept everything: in
    production 96 of 245 papers were graded ``se_adjacent`` while the same
    model said Software Engineering was only a minor part of them, such as
    knowledge tracing in education or hardware generation. That is the
    "not really Software Engineering" the review complained about.

    Args:
        decision: The model's decision.
        threshold: The least close grade still acceptable.
        adjacent_min_extent: The least Software Engineering share a paper
            below ``core_se`` must have.

    Returns:
        ``True`` to keep the paper.
    """
    if not decision.relevance_class.meets(threshold):
        return False
    if decision.relevance_class is RelevanceClass.CORE_SE:
        return True
    return _EXTENT_ORDER.index(decision.se_extent) >= _EXTENT_ORDER.index(
        adjacent_min_extent
    )


@dataclass
class SelectionSummary:
    """Counts from one selection run.

    Attributes:
        considered: Papers the agent looked at.
        kept: Papers whose grade met the threshold.
        excluded: Papers whose grade did not.
        failed: Papers the model could not judge, left untouched.
    """

    considered: int = 0
    kept: int = 0
    excluded: int = 0
    failed: int = 0

    def record(self, outcome: str) -> None:
        """Increment the counter named by ``outcome``.

        Args:
            outcome: One of ``kept``, ``excluded`` or ``failed``.
        """
        self.considered += 1
        setattr(self, outcome, getattr(self, outcome) + 1)


class SelectionAgent:
    """Grades papers on Software Engineering relevance from their full text.

    Args:
        client: Configured :class:`OllamaClient`.
        repository: Repository used to read papers and store decisions.
        model: Model tag to classify with.
        threshold: The least close grade still considered acceptable.
        prompt_template: Optional override for the classification prompt.
        adjacent_min_extent: The least Software Engineering share a paper
            graded below ``core_se`` needs to be kept; see :func:`keeps`.
    """

    def __init__(
        self,
        client: OllamaClient,
        repository: PaperRepository,
        model: str,
        threshold: RelevanceClass = RelevanceClass.SE_ADJACENT,
        prompt_template: str | None = None,
        adjacent_min_extent: SEExtent = SEExtent.SUBSTANTIAL,
    ) -> None:
        self._client = client
        self._repo = repository
        self._model = model
        self._threshold = threshold
        self._adjacent_min_extent = adjacent_min_extent
        self._prompt_template = prompt_template or _PROMPT_TEMPLATE

    def classify(self, paper: dict) -> SelectionDecision | None:
        """Grade one paper.

        Args:
            paper: A paper row dict with at least ``title``; ``abstract`` and
                ``full_text_path`` are used when present.

        Returns:
            The parsed decision, or ``None`` if the model failed or answered
            with something unusable.
        """
        content = self._prepare_content(paper)
        prompt = self._prompt_template.format(content=content)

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
            logger.exception(
                "Selection call failed for paper %s", paper.get("id")
            )
            return None

        return self._parse_response(response)

    def run(
        self,
        limit: int | None = None,
        run_label: str | None = None,
        apply_exclusions: bool = True,
        stage: SelectionStage = SelectionStage.FULL_TEXT,
    ) -> SelectionSummary:
        """Grade parsed papers and record every judgement.

        Args:
            limit: Maximum number of papers to grade.
            run_label: Groups these decisions so a before and after comparison
                can select them. Defaults to a timestamp.
            apply_exclusions: When true, a paper that misses the threshold
                moves to ``excluded``. When false nothing changes status,
                which is what a measurement pass wants.
            stage: Which step this run represents.

        Returns:
            A :class:`SelectionSummary` of the run.
        """
        label = run_label or f"run-{time.strftime('%Y%m%d-%H%M%S')}"
        # NO_PDF papers are graded too, from their abstract, because the
        # categoriser has always carried them forward on the abstract alone.
        papers = self._repo.fetch_papers_by_status(
            [PaperStatus.PARSED, PaperStatus.NO_PDF], limit=limit
        )
        summary = SelectionSummary()

        if not papers:
            logger.info("Selection agent: nothing to grade.")
            return summary

        logger.info(
            "Selection agent: grading %d papers with %s (run %s)",
            len(papers),
            self._model,
            label,
        )

        for index, paper in enumerate(papers, start=1):
            if index > 1:
                time.sleep(_REQUEST_DELAY_SECONDS)

            decision = self.classify(paper)
            if decision is None:
                summary.record("failed")
                logger.warning(
                    "[%d/%d] paper %s: no usable grade, left untouched",
                    index,
                    len(papers),
                    paper["id"],
                )
                continue

            self._persist(paper["id"], decision, stage, label)

            keep = keeps(decision, self._threshold, self._adjacent_min_extent)
            if keep:
                summary.record("kept")
                if apply_exclusions:
                    self._set_status(paper["id"], PaperStatus.SELECTED)
            else:
                summary.record("excluded")
                if apply_exclusions:
                    self._exclude(paper["id"])

            logger.info(
                "[%d/%d] paper %s: %s (%s), %s",
                index,
                len(papers),
                paper["id"],
                decision.relevance_class.value,
                decision.se_extent.value,
                "kept" if keep else "excluded",
            )

        logger.info(
            "Selection complete: considered=%d kept=%d excluded=%d failed=%d",
            summary.considered,
            summary.kept,
            summary.excluded,
            summary.failed,
        )
        return summary

    def _persist(
        self,
        paper_id: int,
        decision: SelectionDecision,
        stage: SelectionStage,
        run_label: str,
    ) -> None:
        """Store a decision and its provenance, tolerating a write failure.

        Args:
            paper_id: The paper judged.
            decision: The judgement.
            stage: Which step produced it.
            run_label: Grouping label for the run.
        """
        try:
            self._repo.save_selection_decision(
                paper_id=paper_id,
                stage=stage,
                model=self._model,
                decision=decision,
                run_label=run_label,
            )
        except RepositoryError:
            logger.exception(
                "Failed to save the selection decision for paper %d", paper_id
            )
            return

        provenance.record(
            "selection",
            paper_id,
            model=self._model,
            prompt_template=self._prompt_template,
            temperature=_TEMPERATURE,
            seed=_SEED,
            num_ctx=_NUM_CTX,
            excerpt_chars=_MAX_TEXT_CHARS,
        )

    def _exclude(self, paper_id: int) -> None:
        """Move a paper to ``excluded``, keeping its row and its text.

        Args:
            paper_id: The paper to exclude.
        """
        self._set_status(paper_id, PaperStatus.EXCLUDED)

    def _set_status(self, paper_id: int, status: PaperStatus) -> None:
        """Move a paper on, tolerating a write failure.

        A failed write leaves the paper where it was, so the next run simply
        grades it again. Nothing is lost.

        Args:
            paper_id: The paper to move.
            status: Where to move it.
        """
        try:
            self._repo.update_status(paper_id, status)
        except RepositoryError:
            logger.exception(
                "Failed to move paper %d to %s", paper_id, status.value
            )

    def _prepare_content(self, paper: dict) -> str:
        """Build the paper content block for the prompt.

        Prefers the extracted full text and falls back to the abstract, then
        the title alone, so a paper with no PDF can still be graded.

        Args:
            paper: A paper row dict.

        Returns:
            The content string for the prompt.
        """
        content = f"Title: {paper['title']}\n\n"

        text_path = paper.get("full_text_path")
        if text_path:
            path = Path(text_path)
            if path.exists():
                try:
                    full_text = path.read_text(encoding="utf-8")
                    excerpt = head_tail_excerpt(full_text, _MAX_TEXT_CHARS)
                    return content + f"Full text (excerpt):\n{excerpt}"
                except OSError:
                    logger.warning("Could not read text file %s", text_path)

        abstract = paper.get("abstract") or ""
        if abstract:
            return content + f"Abstract:\n{abstract}"
        return content

    @staticmethod
    def _parse_response(response: str) -> SelectionDecision | None:
        """Parse a model response into a decision.

        Ollama's JSON mode constrains the shape but not the vocabulary, so an
        unrecognised grade is treated as an unusable answer rather than
        coerced into a neighbouring one. Guessing here would quietly corrupt
        the measurement this agent exists to produce.

        Args:
            response: Raw model output.

        Returns:
            A decision, or ``None`` if the response cannot be trusted.
        """
        text = (response or "").strip()
        if not text:
            return None

        try:
            payload = json.loads(text)
        except ValueError:
            logger.warning("Selection response was not valid JSON")
            return None

        if not isinstance(payload, dict):
            return None

        raw_class = str(payload.get("relevance_class", "")).strip().lower()
        try:
            relevance_class = RelevanceClass(raw_class)
        except ValueError:
            logger.warning("Unrecognised relevance_class %r", raw_class)
            return None

        raw_extent = str(payload.get("se_extent", "")).strip().lower()
        try:
            se_extent = SEExtent(raw_extent)
        except ValueError:
            se_extent = SEExtent.NONE

        raw_topics = payload.get("se_topics") or []
        topics = [
            str(topic).strip()
            for topic in raw_topics
            if isinstance(raw_topics, list) and str(topic).strip()
        ][:_MAX_TOPICS]

        try:
            confidence = float(payload.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0
        confidence = min(max(confidence, 0.0), 1.0)

        return SelectionDecision(
            relevance_class=relevance_class,
            se_extent=se_extent,
            se_topics=topics,
            reason=str(payload.get("reason", "")).strip(),
            confidence=confidence,
        )
