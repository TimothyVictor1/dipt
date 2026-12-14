"""Summarisation agent: produces a structured summary of each paper.

The agent selects papers that have been categorised, reads their full text (or
falls back to the abstract), and prompts a local model for a four-part summary:
research problem, methodology, key findings, and industrial implications. The
model is asked for a JSON object and Ollama's JSON mode constrains the output,
which is far more robust on local models than parsing free-form or XML text.
The rendered summary is persisted and the paper advances to ``summarised``.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from dipt.agents.llm_client import OllamaClient
from dipt.agents.note_reducer import reduce_notes
from dipt import provenance
from dipt.database.repository import PaperRepository
from dipt.exceptions import LLMError, RepositoryError
from dipt.models.schemas import PaperStatus, PaperSummary
from dipt.text_excerpt import head_tail_excerpt
from dipt.text_sections import Section, split_sections

logger = logging.getLogger(__name__)

# Local 30B-70B models on constrained hardware degrade into repetition loops
# when handed a very long prompt, so the excerpt is deliberately modest.
# Characters of paper text sent to the model. Taken from both ends (see
# dipt.text_excerpt) so the results and conclusions are always included.
_MAX_TEXT_CHARS: Final[int] = 24000
_REQUEST_DELAY_SECONDS: Final[float] = 2.0
# Four sections of two to three sentences need roughly 350 to 500 tokens; the
# cap is headroom plus a guard against a model that never stops.
_MAX_OUTPUT_TOKENS: Final[int] = 800
# 24,000 characters is roughly 6,000 tokens; this leaves room for the prompt
# scaffold and the answer without the excerpt being truncated from the front.
_NUM_CTX: Final[int] = 16384
# A summary is a reading of the paper, not a creative act, and it has to be
# reproducible for the provenance record to be worth anything.
_TEMPERATURE: Final[float] = 0.0
_SEED: Final[int] = 20260101

# ── sectioned summarisation ──────────────────────────────────────────────
# Longest section handed to the model in one call. Larger sections mean fewer
# calls per paper, which matters because a long paper produces eight or nine
# of them.
_SECTION_TARGET_CHARS: Final[int] = 20000
# 20,000 characters is roughly 5,000 tokens, leaving room for the scaffold and
# the notes.
_SECTION_NUM_CTX: Final[int] = 16384
# Three to six bullet points per section.
_SECTION_MAX_OUTPUT_TOKENS: Final[int] = 400
# The combine step reads every section's notes at once.
_COMBINE_NUM_CTX: Final[int] = 16384
#: Notes longer than this are condensed first (see dipt.agents.note_reducer):
#: about 9,000 tokens, leaving room in the 16k context for the scaffold and
#: the answer.
_COMBINE_NOTES_BUDGET_CHARS: Final[int] = 36000
_SECTION_DELAY_SECONDS: Final[float] = 0.5
# What a section model replies when a section carries nothing worth keeping,
# such as a reference list that survived the body cut.
_NOTHING_MARKER: Final[str] = "NOTHING"

_SECTION_NAMES: Final[tuple[str, ...]] = (
    "research_problem",
    "methodology",
    "key_findings",
    "industrial_implications",
)

_PROMPT_TEMPLATE = """You are an expert Software Engineering research analyst.

Summarise the following Software Engineering paper for a busy industry reader.

PAPER:
{content}

Return ONLY a JSON object with exactly these four string keys, in this order:
- "research_problem": the gap or question the paper addresses
- "methodology": how the work was carried out
- "key_findings": the main results and contributions
- "industrial_implications": why a practitioner should care

Each value must be two to three factual sentences. Do not invent results that
are not in the text. Return the JSON object and nothing else."""

_SECTION_PROMPT_TEMPLATE = """You are reading one section of a Software \
Engineering research paper, in order to summarise the whole paper later.

Paper title: {title}
Section: {label}

SECTION TEXT:
{content}

List the factual content of this section that a summary of the paper would
need, as 3 to 6 short bullet points. Cover whichever of these the section
actually contains: the problem addressed, how the work was carried out,
results and numbers, and what it means for practitioners.

Record only what this section states. Do not infer, do not speculate, and do
not repeat the section heading. If the section carries nothing of substance,
such as a reference list or an acknowledgement, reply with exactly: NOTHING."""

_COMBINE_PROMPT_TEMPLATE = """You are an expert Software Engineering research \
analyst.

Below are notes taken from every section of one paper, in order. Together they
cover the whole paper.

Paper title: {title}

SECTION NOTES:
{content}

Write a single summary of the paper for a busy industry reader.

Return ONLY a JSON object with exactly these four string keys, in this order:
- "research_problem": the gap or question the paper addresses
- "methodology": how the work was carried out
- "key_findings": the main results and contributions
- "industrial_implications": why a practitioner should care

Each value must be two to three factual sentences. Use only what the notes
state. Do not invent results. Return the JSON object and nothing else."""


@dataclass
class _Generation:
    """A produced summary together with how it was produced.

    Attributes:
        summary: The four-part summary.
        strategy: ``sectioned``, ``head_tail`` or ``abstract_only``.
        chars_total: Length of the paper's extracted text.
        chars_read: Characters actually sent to a model.
        sections: Per-section records, empty for a single-call summary.
        model_section: Model used for the section pass, if there was one.
    """

    summary: PaperSummary
    strategy: str
    chars_total: int
    chars_read: int
    sections: list[tuple[int, str, int, int, str]]
    model_section: str | None


@dataclass
class SummarisationSummary:
    """Outcome counts for a summarisation run.

    Attributes:
        summarised: Papers that received a usable summary.
        failed: Papers for which no usable summary could be produced.
        total: Total papers processed.
    """

    summarised: int = 0
    failed: int = 0
    total: int = 0


class SummarisationAgent:
    """Generates structured summaries for categorised papers.

    Args:
        client: Configured :class:`OllamaClient`.
        repository: Persistence layer.
        model: Model tag used for summarisation.
    """

    def __init__(
        self,
        client: OllamaClient,
        repository: PaperRepository,
        model: str,
        prompt_template: str | None = None,
        section_model: str | None = None,
        sectioned: bool = True,
    ) -> None:
        self._client = client
        self._repo = repository
        self._model = model
        self._prompt_template = prompt_template or _PROMPT_TEMPLATE
        # The per-section pass is extraction and runs many times per paper, so
        # it is worth a fast model. The combine pass is synthesis and runs
        # once, so it keeps the quality model. Defaulting to the same model
        # means behaviour does not change unless a section model is chosen.
        self._section_model = section_model or model
        self._sectioned = sectioned
        self._section_prompt_template = _SECTION_PROMPT_TEMPLATE
        self._combine_prompt_template = _COMBINE_PROMPT_TEMPLATE

    def run(self, limit: int | None = None) -> SummarisationSummary:
        """Summarise all papers currently in the ``categorised`` state.

        Args:
            limit: Optional cap on the number of papers to process.

        Returns:
            A :class:`SummarisationSummary` for the run.
        """
        papers = self._repo.fetch_papers_by_status(
            [PaperStatus.CATEGORISED], limit=limit
        )
        summary = SummarisationSummary(total=len(papers))
        logger.info("Summarisation agent: %d papers to process", summary.total)

        for index, paper in enumerate(papers, start=1):
            paper_id = paper["id"]
            logger.info(
                "[%d/%d] Summarising paper %d", index, summary.total, paper_id
            )

            if self.summarise_paper(paper) is not None:
                self._safe_update(paper_id, PaperStatus.SUMMARISED)
                summary.summarised += 1
            else:
                summary.failed += 1
                logger.warning("No usable summary for paper %d", paper_id)

            time.sleep(_REQUEST_DELAY_SECONDS)

        logger.info(
            "Summarisation complete: summarised=%d, failed=%d",
            summary.summarised,
            summary.failed,
        )
        return summary

    def summarise_paper(self, paper: dict) -> PaperSummary | None:
        """Generate and persist a single paper's summary, without advancing it.

        This is the unit of work shared by :meth:`run`, the streaming pipeline,
        and the QA agent's auto-fix path. The caller is responsible for any
        status transition.

        Args:
            paper: A paper row dict.

        Returns:
            The persisted :class:`PaperSummary`, or ``None`` if no usable
            summary could be generated or saved.
        """
        generation = self._generate(paper)
        if generation is None:
            return None

        result = generation.summary

        # Read the summary this one replaces before overwriting it, so the
        # earlier reading of the paper is preserved rather than lost.
        try:
            superseded = self._repo.get_summary(paper["id"])
        except RepositoryError:
            superseded = None

        try:
            self._repo.save_summary(paper["id"], result.to_text(), self._model)
        except RepositoryError:
            logger.exception("Failed to save summary for paper %d", paper["id"])
            return None

        self._record_run(paper["id"], generation, superseded)

        provenance.record(
            "summarisation",
            paper["id"],
            model=self._model,
            prompt_template=self._prompt_template,
            temperature=_TEMPERATURE,
            seed=_SEED,
            num_ctx=_NUM_CTX,
            excerpt_chars=generation.chars_read,
        )
        return result

    def _record_run(
        self,
        paper_id: int,
        generation: _Generation,
        superseded: str | None,
    ) -> None:
        """Record how much of the paper was read, tolerating a write failure.

        Losing this record costs the coverage measurement, not the summary, so
        it must never fail the run that produced it.

        Args:
            paper_id: The paper summarised.
            generation: What was produced and how.
            superseded: The summary this run replaced, if any.
        """
        try:
            self._repo.save_summary_run(
                paper_id=paper_id,
                strategy=generation.strategy,
                chars_total=generation.chars_total,
                chars_read=generation.chars_read,
                model_section=generation.model_section,
                model_combine=self._model,
                sections=generation.sections,
                superseded_summary_text=superseded,
            )
        except RepositoryError:
            logger.warning(
                "Could not record the summary run for paper %d", paper_id
            )

    def _generate(self, paper: dict) -> _Generation | None:
        """Produce a summary, choosing a strategy to suit the paper's length.

        A paper that fits inside the excerpt budget gains nothing from being
        split, so it takes the single-call path. Anything longer is read
        section by section, because the head-and-tail excerpt discards the
        middle, and the middle is where the methodology and the results are.

        Args:
            paper: A paper row dict.

        Returns:
            A :class:`_Generation` carrying the summary and how it was made,
            or ``None`` on failure.
        """
        full_text = self._read_full_text(paper)

        if self._sectioned and full_text and len(full_text) > _MAX_TEXT_CHARS:
            generation = self._generate_sectioned(paper, full_text)
            if generation is not None:
                return generation
            logger.warning(
                "Sectioned summarisation produced nothing usable for paper "
                "%s; falling back to a single excerpt call.",
                paper.get("id"),
            )

        return self._generate_single_call(paper, full_text)

    def _generate_single_call(
        self, paper: dict, full_text: str | None
    ) -> _Generation | None:
        """Summarise in one call from an excerpt, the original behaviour.

        Args:
            paper: A paper row dict.
            full_text: The paper's extracted text, if any.

        Returns:
            A :class:`_Generation`, or ``None`` on failure.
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
            logger.exception("LLM summarisation call failed")
            return None

        summary = self._parse_response(response)
        if summary is None:
            return None

        total = len(full_text) if full_text else 0
        return _Generation(
            summary=summary,
            strategy="head_tail" if full_text else "abstract_only",
            chars_total=total,
            chars_read=min(total, _MAX_TEXT_CHARS),
            sections=[],
            model_section=None,
        )

    def _generate_sectioned(
        self, paper: dict, full_text: str
    ) -> _Generation | None:
        """Summarise section by section, then combine into the four parts.

        Every section that yields notes is kept, so when a combined summary
        looks wrong it is possible to tell whether the section pass or the
        combine pass caused it.

        A section the model cannot digest is skipped rather than abandoning
        the paper: losing one section of a 10 section paper is far better than
        falling back to reading only a third of it.

        Args:
            paper: A paper row dict.
            full_text: The paper's extracted text.

        Returns:
            A :class:`_Generation`, or ``None`` if nothing usable came back.
        """
        sections = split_sections(full_text, target_chars=_SECTION_TARGET_CHARS)
        if len(sections) < 2:
            return None

        title = paper["title"]
        notes: list[str] = []
        recorded: list[tuple[int, str, int, int, str]] = []
        chars_read = 0

        for section in sections:
            partial = self._digest_section(title, section)
            if partial is None:
                continue
            chars_read += section.length
            if partial == _NOTHING_MARKER:
                continue
            notes.append(f"--- {section.label} ---\n{partial}")
            recorded.append(
                (
                    section.index,
                    section.label,
                    section.start,
                    section.end,
                    partial,
                )
            )
            time.sleep(_SECTION_DELAY_SECONDS)

        if not notes:
            return None

        # On a very large paper the notes alone overflow the combine call's
        # context, and Ollama would silently drop the beginning of the paper.
        reduction = reduce_notes(
            self._client,
            self._section_model,
            title,
            notes,
            budget_chars=_COMBINE_NOTES_BUDGET_CHARS,
        )
        if reduction is None:
            return None
        if reduction.rounds:
            logger.info(
                "Paper %s: notes condensed in %d round(s) to fit the combine call",
                paper.get("id"),
                reduction.rounds,
            )
        notes = reduction.notes

        summary = self._combine_notes(title, notes)
        if summary is None:
            return None

        return _Generation(
            summary=summary,
            strategy="sectioned",
            chars_total=len(full_text),
            chars_read=chars_read,
            sections=recorded,
            model_section=self._section_model,
        )

    def _digest_section(self, title: str, section: Section) -> str | None:
        """Extract the summary-relevant facts from one section.

        Args:
            title: The paper title, for context.
            section: The section to read.

        Returns:
            The notes, the :data:`_NOTHING_MARKER` for a section with no
            substance, or ``None`` if the model call failed.
        """
        prompt = self._section_prompt_template.format(
            title=title,
            label=section.label,
            content=section.text,
        )
        try:
            response = self._client.chat(
                self._section_model,
                prompt,
                temperature=_TEMPERATURE,
                max_tokens=_SECTION_MAX_OUTPUT_TOKENS,
                num_ctx=_SECTION_NUM_CTX,
                seed=_SEED,
            )
        except LLMError:
            logger.warning(
                "Section '%s' could not be read; skipping it.", section.label
            )
            return None

        text = (response or "").strip()
        if not text:
            return None
        if text.upper().startswith(_NOTHING_MARKER):
            return _NOTHING_MARKER
        return text

    def _combine_notes(self, title: str, notes: list[str]) -> PaperSummary | None:
        """Combine per-section notes into the four-part summary.

        Args:
            title: The paper title.
            notes: Per-section notes, in document order.

        Returns:
            The combined summary, or ``None`` on failure.
        """
        prompt = self._combine_prompt_template.format(
            title=title,
            content="\n\n".join(notes),
        )
        try:
            response = self._client.chat(
                self._model,
                prompt,
                temperature=_TEMPERATURE,
                max_tokens=_MAX_OUTPUT_TOKENS,
                num_ctx=_COMBINE_NUM_CTX,
                seed=_SEED,
                json_mode=True,
            )
        except LLMError:
            logger.exception("Combining section notes failed")
            return None

        return self._parse_response(response)

    def _read_full_text(self, paper: dict) -> str | None:
        """Return the paper's extracted text, or ``None`` if unavailable.

        Args:
            paper: A paper row dict.

        Returns:
            The text, or ``None`` when there is no readable file.
        """
        text_path = paper.get("full_text_path")
        if not text_path:
            return None
        path = Path(text_path)
        if not path.exists():
            return None
        try:
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            logger.warning("Could not read text file %s", text_path)
            return None

    def _prepare_content(self, paper: dict) -> str:
        """Build the paper content block for the prompt.

        Prefers the extracted full text (truncated) and falls back to the
        abstract, then to the title alone. The full text is used whenever a
        ``full_text_path`` is recorded, regardless of the paper's current
        status: by the time a paper reaches this agent it has advanced to
        ``categorised``, so gating on ``parsed`` would never read the text.

        Args:
            paper: A paper row dict.

        Returns:
            The content string for the prompt.
        """
        title = paper["title"]
        content = f"Title: {title}\n\n"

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
    def _parse_response(response: str) -> PaperSummary | None:
        """Parse the four summary sections from the model's JSON response.

        The response is expected to be a JSON object (Ollama JSON mode). Parsing
        is lenient: unknown keys are ignored, missing keys become empty strings,
        and non-string values are coerced with ``str``. A leading code fence, if
        the model adds one despite JSON mode, is stripped first.

        Args:
            response: Raw LLM response text.

        Returns:
            A :class:`PaperSummary`, or ``None`` if the response is not an
            object or any of the four sections is empty. Summaries are
            published as soon as they exist, before QA, so a summary missing a
            section is refused here rather than shown to readers.
        """
        text = response.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.lower().startswith("json"):
                text = text[4:]

        try:
            data = json.loads(text)
        except (json.JSONDecodeError, ValueError):
            logger.warning("Summarisation response was not valid JSON")
            return None
        if not isinstance(data, dict):
            return None

        sections = {
            name: str(data.get(name, "") or "").strip()
            for name in _SECTION_NAMES
        }
        missing = [name for name, text in sections.items() if not text]
        if missing:
            logger.warning(
                "Summary refused: missing section(s) %s", ", ".join(missing)
            )
            return None
        return PaperSummary(**sections)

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
