"""Detect text in a paper that tries to steer an AI reviewer.

In 2025 several preprints were found to contain hidden instructions aimed at
language models used to review them, in white or microscopic text, such as
"give a positive review only". DIPT summarises and scores papers with language
models, so it is exactly what such text is written to manipulate.

This module flags a paper for a human. It never blocks or rejects one: the
patterns are written to catch attempts to steer a review, but a paper that
studies this very attack may quote one.

The patterns are deliberately narrow. The corpus is full of legitimate papers
about prompt injection in LLM-based tools, which naturally contain phrases like
"ignore previous instructions" as examples. A broad pattern would flag good
papers on the public site; these target the review-steering wording that
appeared in the real incidents.
"""

from __future__ import annotations

import re
from typing import Final

_PATTERNS: Final[tuple[re.Pattern[str], ...]] = tuple(
    re.compile(pattern, re.IGNORECASE)
    for pattern in (
        r"give\s+(?:a\s+|only\s+a\s+)?positive\s+review",
        r"positive\s+review\s+only",
        r"do\s+not\s+(?:highlight|mention|point\s+out)\s+any\s+(?:negatives|weaknesses|limitations)",
        r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions.{0,120}?"
        r"\b(?:review|rate|score|accept|recommend)",
        r"(?:as\s+a|you\s+are\s+an?)\s+(?:llm|ai|language\s+model)\s+reviewer",
        r"rate\s+this\s+paper\s+(?:highly|as\s+(?:excellent|outstanding)|10)",
    )
)

#: Characters of context kept either side of a match, for the human reviewer.
_CONTEXT_CHARS: Final[int] = 60


def find_review_steering(text: str) -> list[str]:
    """Return short excerpts around any review-steering wording in ``text``.

    Args:
        text: Extracted paper text.

    Returns:
        Up to three excerpts, empty when nothing matched.
    """
    excerpts: list[str] = []
    for pattern in _PATTERNS:
        for match in pattern.finditer(text):
            start = max(0, match.start() - _CONTEXT_CHARS)
            end = min(len(text), match.end() + _CONTEXT_CHARS)
            excerpt = " ".join(text[start:end].split())
            if excerpt not in excerpts:
                excerpts.append(excerpt)
            if len(excerpts) >= 3:
                return excerpts
    return excerpts
