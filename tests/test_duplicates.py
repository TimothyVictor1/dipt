"""Tests for duplicate detection."""

from __future__ import annotations

from dipt.database.repository import normalise_title
from scripts.mark_duplicates import plan


def test_normalise_title_ignores_case_punctuation_and_spacing() -> None:
    a = normalise_title("The Death Spiral of Open-Source Projects: A Post-Mortem!")
    b = normalise_title("  the death spiral of open source projects   a post mortem ")
    assert a == b == "the death spiral of open source projects a post mortem"


def test_normalise_title_handles_none_and_empty() -> None:
    assert normalise_title(None) == ""
    assert normalise_title("  ---  ") == ""


_TITLE = "Automatic Techniques for Issue Report Classification"


def test_plan_keeps_the_copy_that_has_progressed_furthest() -> None:
    rows = [(214, _TITLE, "parsed"), (978, _TITLE.upper(), "categorised")]
    assert plan(rows) == [(214, 978)]


def test_plan_keeps_the_oldest_copy_on_a_tie() -> None:
    rows = [(1428, _TITLE, "parsed"), (1244, _TITLE, "parsed")]
    assert plan(rows) == [(1428, 1244)]


def test_plan_ignores_short_generic_titles() -> None:
    rows = [(1, "Editorial", "parsed"), (2, "editorial", "parsed")]
    assert plan(rows) == []


def test_plan_ignores_papers_already_marked() -> None:
    rows = [(1, _TITLE, "duplicate"), (2, _TITLE, "parsed")]
    assert plan(rows) == []


def test_plan_handles_three_copies() -> None:
    rows = [(1, _TITLE, "fetched"), (2, _TITLE, "approved"), (3, _TITLE, "no_pdf")]
    assert plan(rows) == [(1, 2), (3, 2)]
