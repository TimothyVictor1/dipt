"""Unit tests for :mod:`scripts.check_detailed_summaries`."""

from __future__ import annotations

from scripts.check_detailed_summaries import numbers_not_in_text


def test_numbers_present_in_the_paper_pass() -> None:
    assert numbers_not_in_text("Precision was 0.63 on 12 repositories.", "precision 0.63 ... 12 repos") == []


def test_an_invented_number_is_reported() -> None:
    assert numbers_not_in_text("It improved recall by 41%.", "recall improved substantially") == ["41%"]


def test_a_thousands_separator_split_by_pdf_extraction_still_matches() -> None:
    assert numbers_not_in_text("a dataset of 50,354 workflows", "dataset of 50, 354 LLM-integrated") == []


def test_a_percentage_matches_the_ratio_the_paper_gives() -> None:
    assert numbers_not_in_text("with 92.86% confidence", "very high confidence (0.9286)") == []


def test_a_leading_zero_and_a_decimal_comma_match() -> None:
    assert numbers_not_in_text("an alpha of 0.81", "alpha = .81") == []
    assert numbers_not_in_text("an alpha of 0.81", "alpha = 0,81") == []
