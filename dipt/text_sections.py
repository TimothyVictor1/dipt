"""Split an extracted paper into sections for summarisation.

Why this exists
---------------

The summariser used to send :func:`dipt.text_excerpt.head_tail_excerpt` output
to the model: the opening and the closing of the paper, with the middle thrown
away. Measured across the corpus, 96% of papers exceed that budget, the median
paper was summarised from 32% of its text, and 71% of all extracted text was
never read. What falls in the discarded middle is the methodology, the results
and the evaluation, which is precisely what two of the four summary sections
are supposed to describe.

Splitting the paper and summarising each part in turn reads all of it. This
module does the splitting.

Two things here matter more than the heading regex.

Cutting the reference list. On a typical paper the bibliography is a fifth to a
third of the extracted characters and contains nothing worth summarising.
Dropping it is the single largest gain in useful coverage per unit of model
time.

Never losing text to a failed heading match. If no headings are recognised, or
they fall in unhelpful places, the text is still split into contiguous chunks
that cover it end to end. Sections always tile the body exactly: no gaps and
no overlaps, so ``chars_read`` can be compared against ``chars_total`` honestly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

#: Headings that mark the end of the body. Everything from the first of these
#: that appears late enough in the document is dropped.
_END_HEADINGS: Final[tuple[str, ...]] = (
    "references",
    "bibliography",
    "works cited",
)

#: A reference list appearing before this fraction of the document is almost
#: certainly a cross-reference in running text rather than the real heading.
_END_HEADING_MIN_POSITION: Final[float] = 0.4

#: Matches a line that looks like a section heading: an optional number in
#: arabic or roman form, then a short run of title-like words.
_HEADING_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"^[ \t]*"
    r"(?:(?:\d{1,2}|[IVXivx]{1,5})[.)]?[ \t]+)?"
    r"([A-Z][A-Za-z][^\n]{2,70})"
    r"[ \t]*$",
    re.MULTILINE,
)

#: Words that begin a genuine section heading in a research paper. Requiring
#: one of these keeps figure captions and stray capitalised lines out.
_HEADING_WORDS: Final[frozenset[str]] = frozenset(
    {
        "abstract",
        "introduction",
        "background",
        "related",
        "motivation",
        "preliminaries",
        "approach",
        "method",
        "methods",
        "methodology",
        "design",
        "implementation",
        "study",
        "experiment",
        "experiments",
        "experimental",
        "evaluation",
        "setup",
        "results",
        "findings",
        "analysis",
        "discussion",
        "threats",
        "limitations",
        "conclusion",
        "conclusions",
        "future",
        "acknowledgements",
        "acknowledgments",
        "appendix",
        "data",
        "research",
        "overview",
        "problem",
        "contributions",
    }
)


@dataclass(frozen=True)
class Section:
    """One contiguous span of a paper.

    Attributes:
        index: Position in the document, starting at zero.
        label: A human-readable name, taken from the detected heading or
            synthesised as ``"part N"`` when there was none.
        start: Character offset into the original text, inclusive.
        end: Character offset into the original text, exclusive.
        text: The span itself.
    """

    index: int
    label: str
    start: int
    end: int
    text: str

    @property
    def length(self) -> int:
        """Return the number of characters in the span."""
        return self.end - self.start


def _body_end(text: str) -> int:
    """Return the offset where the paper's body ends.

    Args:
        text: The full extracted text.

    Returns:
        The offset of the reference list, or the length of the text when no
        reference list is found late enough to be credible.
    """
    lowered = text.lower()
    threshold = int(len(text) * _END_HEADING_MIN_POSITION)
    best = len(text)

    for heading in _END_HEADINGS:
        # A heading sits alone on its line, so anchor on the newline before it
        # rather than matching the word anywhere in running text.
        for match in re.finditer(
            rf"^[ \t]*(?:\d{{1,2}}[.)]?[ \t]*)?{heading}[ \t]*$",
            lowered,
            re.MULTILINE,
        ):
            if match.start() >= threshold:
                best = min(best, match.start())
                break
    return best


def _is_heading(line: str) -> bool:
    """Return whether a candidate line reads like a section heading.

    Args:
        line: The captured heading text.

    Returns:
        ``True`` if the line begins with a recognised section word.
    """
    words = re.findall(r"[a-z]+", line.lower())
    return bool(words) and words[0] in _HEADING_WORDS


def _heading_offsets(text: str) -> list[tuple[int, str]]:
    """Return the offset and label of every recognised heading.

    Args:
        text: The body text to scan.

    Returns:
        A list of (offset, label), in document order.
    """
    found: list[tuple[int, str]] = []
    for match in _HEADING_PATTERN.finditer(text):
        label = match.group(1).strip()
        if _is_heading(label):
            found.append((match.start(), label))
    return found


def _split_oversized(
    start: int,
    end: int,
    text: str,
    label: str,
    max_chars: int,
    min_chars: int,
) -> list[tuple[int, int, str]]:
    """Break a span that is too long into pieces that fit.

    Splits on a paragraph break where one is available near the target, so a
    piece rarely begins mid-sentence.

    A division can leave a short remainder, and a model call to summarise 137
    characters costs as much scheduling as one for 12,000 while contributing
    nothing. Such a remainder is folded back into the preceding piece, which
    is allowed to exceed ``max_chars`` slightly rather than produce waste.

    Args:
        start: Span start offset.
        end: Span end offset.
        text: The full text.
        label: Label for the span.
        max_chars: Longest acceptable piece.
        min_chars: Shortest piece worth its own model call.

    Returns:
        A list of (start, end, label) tuples covering the span exactly.
    """
    pieces: list[tuple[int, int, str]] = []
    cursor = start
    part = 1
    while cursor < end:
        stop = min(cursor + max_chars, end)
        if stop < end:
            window_start = cursor + int(max_chars * 0.6)
            boundary = text.rfind("\n\n", window_start, stop)
            if boundary > cursor:
                stop = boundary
        pieces.append((cursor, stop, f"{label} (part {part})"))
        cursor = stop
        part += 1

    if len(pieces) > 1 and (pieces[-1][1] - pieces[-1][0]) < min_chars:
        _, tail_end, _ = pieces.pop()
        previous_start, _, previous_label = pieces[-1]
        pieces[-1] = (previous_start, tail_end, previous_label)

    if len(pieces) == 1:
        single_start, single_end, _ = pieces[0]
        pieces[0] = (single_start, single_end, label)

    return pieces


def split_sections(
    text: str,
    target_chars: int = 20000,
    min_chars: int = 1500,
) -> list[Section]:
    """Split a paper into sections that together cover its whole body.

    Args:
        text: The full extracted paper text.
        target_chars: Longest section to produce. Sections longer than this
            are divided.
        min_chars: Shortest section worth summarising alone. Shorter sections
            are merged forward into the next one.

    Returns:
        Sections in document order, tiling the body with no gaps or overlaps.
        An empty list when there is no usable text.

    Raises:
        ValueError: If ``target_chars`` is not positive or is below
            ``min_chars``.
    """
    if target_chars <= 0:
        raise ValueError("target_chars must be positive")
    if target_chars < min_chars:
        raise ValueError("target_chars must not be smaller than min_chars")

    if not text or not text.strip():
        return []

    end = _body_end(text)
    body_end = max(end, 1)

    headings = _heading_offsets(text[:body_end])
    boundaries = [offset for offset, _ in headings]
    labels = dict(headings)

    # Always start at zero: the material before the first heading is the title
    # and abstract, which matter.
    if not boundaries or boundaries[0] != 0:
        boundaries.insert(0, 0)
        labels.setdefault(0, "opening")

    spans: list[tuple[int, int, str]] = []
    for position, offset in enumerate(boundaries):
        stop = boundaries[position + 1] if position + 1 < len(boundaries) else body_end
        if stop <= offset:
            continue
        spans.append((offset, stop, labels.get(offset, "section")))

    # Merge a span that is too short to be worth its own model call into the
    # one after it, so the model is not asked to summarise a stray heading.
    merged: list[tuple[int, int, str]] = []
    for start, stop, label in spans:
        if merged and (stop - start) < min_chars:
            previous_start, _, previous_label = merged[-1]
            merged[-1] = (previous_start, stop, previous_label)
        else:
            merged.append((start, stop, label))

    # A single span shorter than the minimum is still the whole paper, so it
    # is kept rather than dropped.
    if not merged and spans:
        merged = [(spans[0][0], body_end, spans[0][2])]

    # The pass above can only merge a short span backwards, so a short span
    # that happens to come first survives it. Fold that one forwards, keeping
    # the following span's label since it carries the real heading.
    while len(merged) > 1 and (merged[0][1] - merged[0][0]) < min_chars:
        head_start, _, _ = merged.pop(0)
        _, next_end, next_label = merged[0]
        merged[0] = (head_start, next_end, next_label)

    sized: list[tuple[int, int, str]] = []
    for start, stop, label in merged:
        if (stop - start) > target_chars:
            sized.extend(
                _split_oversized(
                    start, stop, text, label, target_chars, min_chars
                )
            )
        else:
            sized.append((start, stop, label))

    return [
        Section(
            index=index,
            label=label,
            start=start,
            end=stop,
            text=text[start:stop],
        )
        for index, (start, stop, label) in enumerate(sized)
    ]


def coverage_of(sections: list[Section], text: str) -> float:
    """Return the share of ``text`` the sections cover, 0.0 to 1.0.

    Args:
        sections: The sections produced for the text.
        text: The original full text.

    Returns:
        The covered fraction, or 0.0 for empty input.
    """
    if not text:
        return 0.0
    return min(sum(section.length for section in sections) / len(text), 1.0)
