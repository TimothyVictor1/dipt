"""Detailed summary: a one-page reading of a paper, beside the short one.

Why a second summary
--------------------

The four-part summary (problem, method, findings, implications, two to three
sentences each) is built for scanning a list: it says in a few lines whether a
paper is worth opening. Once a reader has decided it is, those few lines are
too thin to stand in for the paper. The detailed summary is for that moment:
about a page, under fixed headings, with the paper's own numbers, covering the
paper only. It carries no score, no rating and no opinion.

How it reads the paper
----------------------

The whole body of the paper is read, never an excerpt; the reference list is
skipped. A paper whose body fits in one call is written from the text itself.
A longer one is read section by section, each section leaving detailed notes,
and the page is written from those notes. On a very large paper the notes
themselves can be too long for one call, so they are condensed in rounds
first (see :mod:`dipt.agents.note_reducer`), in document order, so nothing is
silently cut.

A paper with no extracted text gets no detailed summary. Writing a page from
an abstract would mean padding or inventing, which is worse than nothing.

This stage only inserts into its own table and never changes a paper's
status, like the TRL stage: it runs on any summarised paper that lacks one.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from dipt import provenance
from dipt.agents.llm_client import OllamaClient
from dipt.agents.note_reducer import reduce_notes
from dipt.database.repository import PaperRepository
from dipt.exceptions import LLMError, RepositoryError
from dipt.text_sections import Section, split_sections

logger = logging.getLogger(__name__)

#: A body up to this long is written from the text directly, in one call.
#: Roughly 10,000 tokens, which leaves room for the page in a 16k context.
_SINGLE_MAX_CHARS: Final[int] = 40000
#: Longest section read in one notes call.
_SECTION_TARGET_CHARS: Final[int] = 20000
#: The notes the final call may take, after condensing if needed.
_NOTES_BUDGET_CHARS: Final[int] = 36000
_NUM_CTX: Final[int] = 16384
_NOTES_MAX_OUTPUT_TOKENS: Final[int] = 700
#: About a page is 600 to 900 words, roughly 1,200 tokens. The cap is headroom
#: and a guard against a model that never stops.
_WRITE_MAX_OUTPUT_TOKENS: Final[int] = 2200
#: A "detailed" summary shorter than this is refused: it is the short summary
#: again, not the page a reader asked for.
_MIN_WORDS: Final[int] = 300
_REQUEST_DELAY_SECONDS: Final[float] = 1.0
_TEMPERATURE: Final[float] = 0.0
_SEED: Final[int] = 20260101
_NOTHING_MARKER: Final[str] = "NOTHING"

#: The page's headings, in order: (JSON key, heading shown to readers).
PARTS: Final[tuple[tuple[str, str], ...]] = (
    ("overview", "Overview"),
    ("background", "Background and problem"),
    ("approach", "Approach"),
    ("study_design", "Study design and data"),
    ("results", "Results"),
    ("limitations", "Limitations"),
    ("takeaways", "Practical takeaways"),
)

_NOTES_PROMPT: Final[str] = """You are reading one section of a Software \
Engineering research paper, to write a detailed one-page summary of the whole
paper later.

Paper title: {title}
Section: {label}

SECTION TEXT:
{content}

Take detailed notes on this section as 5 to 10 bullet points. Keep the
specifics: research questions, the approach and how it works, datasets,
subjects and their numbers, baselines, measures, every result with its
number, and any limitation the authors state.

Record only what this section states. Do not infer or speculate. If the
section carries nothing of substance, such as a reference list or an
acknowledgement, reply with exactly: NOTHING."""

_WRITE_PROMPT: Final[str] = """You are an expert Software Engineering \
research analyst writing for researchers and practitioners who want to
understand one paper in depth without reading all of it.

Paper title: {title}

{content}

Write a detailed summary of this paper of about one page, 600 to 900 words in
total, in plain English. It must describe the paper only: no score, no rating,
and no opinion of your own.

Return ONLY a JSON object with exactly these string keys, in this order:
- "overview": what the paper is about and what it contributes, in 3 to 4
  sentences
- "background": the problem, why it matters, and the gap the paper addresses
- "approach": what the authors propose or do, and how it works
- "study_design": how they evaluated or studied it: research questions,
  data, subjects, baselines and measures
- "results": the main results, with the paper's own numbers where it gives
  them
- "limitations": the limitations and threats to validity the authors state;
  if they state none, say that the paper does not discuss them
- "takeaways": what a practitioner or researcher can take from the paper

Each value except "overview" is one substantial paragraph of 4 to 8
sentences. Use only what the text states. Do not invent results."""


@dataclass
class DetailedSummary:
    """A produced detailed summary.

    Attributes:
        parts: ``(heading, text)`` pairs in reading order.
        strategy: ``single`` or ``sectioned``.
        chars_total: Length of the paper's body (reference list excluded).
        chars_read: Characters of the body actually read.
        rounds: Condensing rounds needed for a very large paper.
        model_notes: Model that took the section notes, if any.
    """

    parts: list[tuple[str, str]]
    strategy: str
    chars_total: int
    chars_read: int
    rounds: int = 0
    model_notes: str | None = None

    @property
    def body(self) -> str:
        """Return the summary as plain text with its headings."""
        return "\n\n".join(f"{heading}\n{text}" for heading, text in self.parts)

    @property
    def word_count(self) -> int:
        """Return the number of words in the summary, headings excluded."""
        return sum(len(text.split()) for _, text in self.parts)


@dataclass
class DetailSummary:
    """Outcome counts for a detailed-summary run.

    Attributes:
        written: Papers that received a detailed summary.
        failed: Papers for which nothing usable was produced.
        total: Papers considered.
        skipped: Papers without readable text.
    """

    written: int = 0
    failed: int = 0
    total: int = 0
    skipped: int = 0
    failed_ids: list[int] = field(default_factory=list)


class DetailAgent:
    """Writes the one-page detailed summary of a paper from its full text.

    Args:
        client: Configured :class:`OllamaClient`.
        repository: Persistence layer.
        model: Model that writes the page.
        notes_model: Model that reads sections and condenses notes; the fast
            extraction model.
        prompt_template: Optional override for the writing prompt. Must keep
            ``{title}`` and ``{content}``.
    """

    def __init__(
        self,
        client: OllamaClient,
        repository: PaperRepository,
        model: str,
        notes_model: str | None = None,
        prompt_template: str | None = None,
    ) -> None:
        self._client = client
        self._repo = repository
        self._model = model
        self._notes_model = notes_model or model
        self._prompt_template = prompt_template or _WRITE_PROMPT

    def run(self, limit: int | None = None) -> DetailSummary:
        """Write a detailed summary for summarised papers that lack one.

        Args:
            limit: Maximum number of papers to process.

        Returns:
            A :class:`DetailSummary` for the run.
        """
        try:
            papers = self._repo.fetch_papers_without_detailed_summary(limit=limit)
        except RepositoryError:
            logger.exception("Could not list papers needing a detailed summary")
            return DetailSummary()

        outcome = DetailSummary(total=len(papers))
        logger.info("Detail agent: %d papers to process", outcome.total)
        for index, paper in enumerate(papers, start=1):
            logger.info("[%d/%d] Detailed summary for paper %d", index, outcome.total, paper["id"])
            text = _read_text(paper)
            if not text:
                outcome.skipped += 1
                logger.info("Paper %d has no readable text; skipped", paper["id"])
                continue
            if self.write_paper(paper, text) is None:
                outcome.failed += 1
                outcome.failed_ids.append(paper["id"])
            else:
                outcome.written += 1
            if index < outcome.total:
                time.sleep(_REQUEST_DELAY_SECONDS)

        logger.info(
            "Detail complete: written=%d, failed=%d, skipped=%d",
            outcome.written,
            outcome.failed,
            outcome.skipped,
        )
        return outcome

    def write_paper(self, paper: dict, text: str | None = None) -> DetailedSummary | None:
        """Produce and store one paper's detailed summary.

        Args:
            paper: A paper row with ``id``, ``title`` and ``full_text_path``.
            text: The paper's text, if already read.

        Returns:
            The stored summary, or ``None`` if nothing usable was produced.
        """
        text = text if text is not None else _read_text(paper)
        if not text:
            return None
        summary = self.summarise(paper["title"], text)
        if summary is None:
            logger.warning("No usable detailed summary for paper %d", paper["id"])
            return None
        try:
            self._repo.save_detailed_summary(
                paper_id=paper["id"],
                parts=summary.parts,
                body=summary.body,
                word_count=summary.word_count,
                strategy=summary.strategy,
                chars_total=summary.chars_total,
                chars_read=summary.chars_read,
                rounds=summary.rounds,
                model_notes=summary.model_notes,
                model_write=self._model,
            )
        except RepositoryError:
            logger.exception("Failed to save the detailed summary for paper %d", paper["id"])
            return None
        provenance.record(
            "detail",
            paper["id"],
            model=self._model,
            prompt_template=self._prompt_template,
            temperature=_TEMPERATURE,
            seed=_SEED,
            num_ctx=_NUM_CTX,
            excerpt_chars=summary.chars_read,
        )
        logger.info(
            "Paper %d: detailed summary of %d words (%s, %d of %d chars, %d rounds)",
            paper["id"],
            summary.word_count,
            summary.strategy,
            summary.chars_read,
            summary.chars_total,
            summary.rounds,
        )
        return summary

    def summarise(self, title: str, text: str) -> DetailedSummary | None:
        """Produce a detailed summary from a paper's full text.

        Args:
            title: The paper title.
            text: The extracted full text.

        Returns:
            The summary, or ``None`` if nothing usable was produced.
        """
        sections = split_sections(text, target_chars=_SECTION_TARGET_CHARS)
        if not sections:
            return None
        body_chars = sum(s.length for s in sections)

        if body_chars <= _SINGLE_MAX_CHARS:
            body = "".join(s.text for s in sections)
            parts = self._write(title, f"PAPER TEXT:\n{body}")
            if parts is None:
                return None
            return DetailedSummary(parts, "single", body_chars, body_chars)

        notes: list[str] = []
        chars_read = 0
        for section in sections:
            note = self._take_notes(title, section)
            if note is None:
                continue
            chars_read += section.length
            if note != _NOTHING_MARKER:
                notes.append(f"--- {section.label} ---\n{note}")
        if not notes:
            return None

        reduction = reduce_notes(
            self._client,
            self._notes_model,
            title,
            notes,
            budget_chars=_NOTES_BUDGET_CHARS,
            on_round=lambda r, g, c: logger.info(
                "Condensing round %d: %d groups -> %d chars", r, g, c
            ),
        )
        if reduction is None:
            return None

        content = "NOTES FROM EVERY SECTION, IN ORDER:\n" + "\n\n".join(reduction.notes)
        parts = self._write(title, content)
        if parts is None:
            return None
        return DetailedSummary(
            parts,
            "sectioned",
            body_chars,
            chars_read,
            rounds=reduction.rounds,
            model_notes=self._notes_model,
        )

    def _take_notes(self, title: str, section: Section) -> str | None:
        """Take detailed notes on one section.

        Args:
            title: The paper title.
            section: The section to read.

        Returns:
            The notes, :data:`_NOTHING_MARKER`, or ``None`` if the call failed.
        """
        prompt = _NOTES_PROMPT.format(title=title, label=section.label, content=section.text)
        try:
            response = self._client.chat(
                self._notes_model,
                prompt,
                temperature=_TEMPERATURE,
                max_tokens=_NOTES_MAX_OUTPUT_TOKENS,
                num_ctx=_NUM_CTX,
                seed=_SEED,
            )
        except LLMError:
            logger.warning("Section '%s' could not be read; skipping it", section.label)
            return None
        note = (response or "").strip()
        if not note:
            return None
        if note.upper().startswith(_NOTHING_MARKER):
            return _NOTHING_MARKER
        return note

    def _write(self, title: str, content: str) -> list[tuple[str, str]] | None:
        """Write the page from the text or the notes.

        Args:
            title: The paper title.
            content: The labelled text or notes block.

        Returns:
            ``(heading, text)`` pairs, or ``None`` if the answer is unusable.
        """
        prompt = self._prompt_template.format(title=title, content=content)
        try:
            response = self._client.chat(
                self._model,
                prompt,
                temperature=_TEMPERATURE,
                max_tokens=_WRITE_MAX_OUTPUT_TOKENS,
                num_ctx=_NUM_CTX,
                seed=_SEED,
                json_mode=True,
            )
        except LLMError:
            logger.exception("Writing the detailed summary failed")
            return None
        return parse_parts(response)


def parse_parts(response: str) -> list[tuple[str, str]] | None:
    """Parse the model's JSON into headed parts, refusing an unusable answer.

    Every heading must be present and non-empty, and the whole must reach
    :data:`_MIN_WORDS`. A short answer is refused rather than published as a
    "detailed" summary that is no more detailed than the short one.

    Args:
        response: Raw model output.

    Returns:
        ``(heading, text)`` pairs in reading order, or ``None``.
    """
    text = (response or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    try:
        data = json.loads(text)
    except ValueError:
        logger.warning("Detailed summary was not valid JSON")
        return None
    if not isinstance(data, dict):
        return None

    parts: list[tuple[str, str]] = []
    for key, heading in PARTS:
        value = data.get(key)
        if isinstance(value, list):
            value = " ".join(str(v) for v in value)
        value = str(value or "").strip()
        if not value:
            logger.warning("Detailed summary refused: '%s' is missing", key)
            return None
        parts.append((heading, value))

    words = sum(len(v.split()) for _, v in parts)
    if words < _MIN_WORDS:
        logger.warning("Detailed summary refused: only %d words", words)
        return None
    return parts


def _read_text(paper: dict) -> str | None:
    """Return a paper's extracted text, or ``None`` when there is none.

    Args:
        paper: A paper row dict.

    Returns:
        The text, or ``None``.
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
