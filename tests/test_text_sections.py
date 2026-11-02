"""Unit tests for :mod:`dipt.text_sections`."""

from __future__ import annotations

import itertools

import pytest

from dipt.text_sections import Section, coverage_of, split_sections


def _paper(*, body: str = "", references: str = "") -> str:
    """Assemble a paper-shaped document."""
    parts = ["A Study of Something\n\nAbstract\n\nWe study something.\n"]
    if body:
        parts.append(body)
    if references:
        parts.append(f"\nReferences\n\n{references}")
    return "\n".join(parts)


# ── the invariant that makes coverage honest ─────────────────────────────
def test_sections_tile_the_body_with_no_gaps_or_overlaps() -> None:
    """Sections must tile exactly, or reported coverage would be a fiction."""
    text = _paper(
        body="\n".join(
            f"{n}. Methodology\n\n" + ("paragraph text. " * 400)
            for n in range(1, 6)
        )
    )

    sections = split_sections(text)

    assert sections
    for earlier, later in itertools.pairwise(sections):
        assert earlier.end == later.start
    assert sections[0].start == 0


def test_every_section_is_the_text_it_claims_to_be() -> None:
    text = _paper(body="1. Results\n\n" + ("finding. " * 2000))

    for section in split_sections(text):
        assert section.text == text[section.start : section.end]
        assert section.length == len(section.text)


# ── cutting the reference list ───────────────────────────────────────────
def test_reference_list_is_excluded() -> None:
    """The bibliography is a large share of the text and summarises to nothing."""
    body = "1. Introduction\n\n" + ("real content. " * 1000)
    references = "[1] Someone. A paper. 2020.\n" * 400
    text = _paper(body=body, references=references)

    sections = split_sections(text)
    combined = "".join(section.text for section in sections)

    assert "real content." in combined
    assert "[1] Someone." not in combined


def test_an_early_mention_of_references_is_not_treated_as_the_heading() -> None:
    """The word in running text near the top must not truncate the paper."""
    text = (
        "Title\n\nReferences\n\n"
        + "1. Introduction\n\n"
        + ("substantive body text. " * 2000)
    )

    combined = "".join(section.text for section in split_sections(text))

    assert "substantive body text." in combined


# ── sizing ───────────────────────────────────────────────────────────────
def test_oversized_sections_are_divided() -> None:
    text = _paper(body="1. Methodology\n\n" + ("x " * 30000))

    sections = split_sections(text, target_chars=10000)

    assert len(sections) > 1
    assert all(section.length <= 12000 for section in sections)


def test_no_section_is_too_short_to_be_worth_a_model_call() -> None:
    """A 137-character model call costs as much as a useful one.

    Short sections are folded into a neighbour rather than dispatched.
    """
    body = (
        "1. Introduction\n\ntiny\n"
        "2. Background\n\ntiny too\n"
        "3. Results\n\n" + ("substantial content. " * 2000)
    )

    sections = split_sections(_paper(body=body), min_chars=1500)

    assert all(section.length >= 1500 for section in sections)


def test_a_short_leading_section_is_folded_forwards() -> None:
    """A short span that comes first cannot merge backwards, so it merges on."""
    body = "1. Introduction\n\nshort\n\n2. Results\n\n" + ("content. " * 3000)

    sections = split_sections(_paper(body=body), min_chars=2000)

    assert sections[0].length >= 2000
    assert sections[0].start == 0


def test_a_whole_paper_shorter_than_the_minimum_is_still_returned() -> None:
    """A short paper must not vanish just for being short."""
    sections = split_sections("Title\n\nAbstract\n\nA very short note.")

    assert len(sections) == 1
    assert sections[0].start == 0


# ── fallbacks ────────────────────────────────────────────────────────────
def test_text_with_no_recognised_headings_is_still_covered() -> None:
    """Heading detection failing must not cost any text."""
    text = "lowercase prose with no headings at all. " * 2000

    sections = split_sections(text, target_chars=10000)

    assert sections
    assert sections[0].start == 0
    assert sections[-1].end == len(text)
    assert coverage_of(sections, text) == pytest.approx(1.0)


def test_figure_captions_are_not_mistaken_for_headings() -> None:
    """Only lines starting with a real section word count as headings."""
    text = _paper(
        body="Figure 3 Shows The Overall Pipeline\n\n" + ("body. " * 2000)
    )

    labels = [section.label for section in split_sections(text)]

    assert not any("Figure 3" in label for label in labels)


@pytest.mark.parametrize("empty", ["", "   ", "\n\n\t"])
def test_empty_input_yields_no_sections(empty: str) -> None:
    assert split_sections(empty) == []


# ── argument validation ──────────────────────────────────────────────────
def test_non_positive_target_is_rejected() -> None:
    with pytest.raises(ValueError, match="target_chars must be positive"):
        split_sections("some text", target_chars=0)


def test_target_below_minimum_is_rejected() -> None:
    with pytest.raises(ValueError, match="must not be smaller"):
        split_sections("some text", target_chars=100, min_chars=500)


# ── coverage helper ──────────────────────────────────────────────────────
def test_coverage_of_reports_the_covered_share() -> None:
    text = "a" * 1000
    sections = [Section(0, "part 1", 0, 400, text[:400])]

    assert coverage_of(sections, text) == pytest.approx(0.4)


def test_coverage_of_handles_empty_text() -> None:
    assert coverage_of([], "") == 0.0
