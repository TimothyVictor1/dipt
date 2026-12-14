"""Condense a very large paper's section notes until they fit one model call.

Why this exists
---------------

A long paper is read section by section, and each section leaves a few
bullet points of notes. The notes are then combined in a single call. For an
ordinary paper of 8 to 12 sections that is comfortable. For a very large one,
such as a thesis, a survey of a hundred pages or a technical report, the
notes alone can run past the model's context window. Ollama does not refuse
an over-long prompt: it silently drops the beginning, so the summary would
quietly lose the paper's opening sections, which are usually the problem
statement and the method.

This module prevents that. While the notes are longer than the budget, it
groups consecutive notes and condenses each group into shorter notes, in
document order, keeping every number and named result it can. Each round
shrinks the notes several times over, so even a paper of a million characters
needs only two or three rounds. Nothing is ever dropped to make room.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

from dipt.agents.llm_client import OllamaClient
from dipt.exceptions import LLMError

logger = logging.getLogger(__name__)

#: Never run more rounds than this. Each round shrinks the notes several
#: times over, so needing more means the model is not condensing at all.
_MAX_ROUNDS: Final[int] = 5
_TEMPERATURE: Final[float] = 0.0
_SEED: Final[int] = 20260101
_NUM_CTX: Final[int] = 16384
_MAX_OUTPUT_TOKENS: Final[int] = 900

_REDUCE_PROMPT: Final[str] = """You are condensing notes taken from \
consecutive sections of one long Software Engineering research paper.

Paper title: {title}

NOTES, IN DOCUMENT ORDER:
{content}

Rewrite these notes as at most 12 bullet points that keep everything a
summary of the paper would need: the problem, how the work was done, the
data, every number and named result, and the stated limitations. Keep the
document order. Use only what the notes state. Reply with the bullet points
only."""


@dataclass
class Reduction:
    """The outcome of condensing notes.

    Attributes:
        notes: The notes, now within the budget, in document order.
        rounds: How many condensing rounds were needed; 0 when the notes
            already fitted.
    """

    notes: list[str]
    rounds: int


def group_notes(notes: list[str], group_chars: int) -> list[list[str]]:
    """Group consecutive notes so each group stays within ``group_chars``.

    A single note longer than the limit forms a group of its own rather than
    being cut.

    Args:
        notes: Notes in document order.
        group_chars: Largest combined length of one group.

    Returns:
        The groups, in document order, covering every note exactly once.
    """
    groups: list[list[str]] = []
    current: list[str] = []
    size = 0
    for note in notes:
        if current and size + len(note) > group_chars:
            groups.append(current)
            current, size = [], 0
        current.append(note)
        size += len(note)
    if current:
        groups.append(current)
    return groups


def reduce_notes(
    client: OllamaClient,
    model: str,
    title: str,
    notes: list[str],
    budget_chars: int,
    group_chars: int | None = None,
    on_round: Callable[[int, int, int], None] | None = None,
) -> Reduction | None:
    """Condense notes until their combined length fits ``budget_chars``.

    Args:
        client: The model client.
        model: Model used to condense; the fast extraction model is enough.
        title: The paper title, for context.
        notes: Section notes in document order.
        budget_chars: The combined length the final call can take.
        group_chars: Largest group condensed in one call. Defaults to the
            budget.
        on_round: Optional callback ``(round, groups, chars)`` for logging.

    Returns:
        A :class:`Reduction`, or ``None`` if a condensing call failed or the
        notes stopped shrinking.
    """
    group_limit = group_chars or budget_chars
    current = list(notes)
    rounds = 0
    while sum(len(n) for n in current) > budget_chars:
        if rounds >= _MAX_ROUNDS:
            logger.warning("Notes still too long after %d rounds", rounds)
            return None
        before = sum(len(n) for n in current)
        groups = group_notes(current, group_limit)
        condensed: list[str] = []
        for index, group in enumerate(groups, start=1):
            prompt = _REDUCE_PROMPT.format(title=title, content="\n\n".join(group))
            try:
                response = client.chat(
                    model,
                    prompt,
                    temperature=_TEMPERATURE,
                    max_tokens=_MAX_OUTPUT_TOKENS,
                    num_ctx=_NUM_CTX,
                    seed=_SEED,
                )
            except LLMError:
                logger.warning("Condensing notes group %d failed", index)
                return None
            text = (response or "").strip()
            if not text:
                return None
            condensed.append(f"--- notes part {index} of {len(groups)} ---\n{text}")
        rounds += 1
        after = sum(len(n) for n in condensed)
        if on_round is not None:
            on_round(rounds, len(groups), after)
        if after >= before:
            logger.warning("Condensing did not shrink the notes (%d -> %d)", before, after)
            return None
        current = condensed
    return Reduction(notes=current, rounds=rounds)
