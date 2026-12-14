"""Unit tests for adding a paper by hand. No network, model or database."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from dipt import manual_ingest
from dipt.manual_ingest import ManualIngestError, Reference, add_paper, parse_reference
from dipt.models.schemas import (
    PaperRecord,
    PaperSource,
    PaperStatus,
    RelevanceClass,
    SelectionStage,
)


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("https://arxiv.org/abs/2401.12345", Reference("arxiv", "2401.12345")),
        ("https://arxiv.org/pdf/2401.12345v3", Reference("arxiv", "2401.12345")),
        ("arXiv:2312.01234", Reference("arxiv", "2312.01234")),
        ("2401.12345", Reference("arxiv", "2401.12345")),
        ("cs/0601001", Reference("arxiv", "cs/0601001")),
        ("10.1145/3597503.3639187", Reference("doi", "10.1145/3597503.3639187")),
        ("https://doi.org/10.1109/TSE.2024.1234567", Reference("doi", "10.1109/tse.2024.1234567")),
        ("https://doi.org/10.48550/arXiv.2401.12345", Reference("arxiv", "2401.12345")),
    ],
)
def test_links_and_identifiers_are_recognised(typed: str, expected: Reference) -> None:
    assert parse_reference(typed) == expected


@pytest.mark.parametrize("typed", ["", "   ", "a great paper about testing", "https://example.com/x"])
def test_anything_else_is_not_recognised(typed: str) -> None:
    assert parse_reference(typed) is None


def test_an_upload_needs_a_title_and_a_pdf() -> None:
    with pytest.raises(ManualIngestError, match="title"):
        manual_ingest.upload_record("  ", b"%PDF-1.7")
    with pytest.raises(ManualIngestError, match="not a PDF"):
        manual_ingest.upload_record("A report", b"<html>")


def test_the_same_upload_twice_has_the_same_identifier() -> None:
    first = manual_ingest.upload_record("A report", b"%PDF-1.7 same bytes", "A. One, B. Two")
    second = manual_ingest.upload_record("A report", b"%PDF-1.7 same bytes")
    assert first.source_id == second.source_id
    assert first.source is PaperSource.MANUAL
    assert first.authors == ["A. One", "B. Two"]


def _record() -> PaperRecord:
    return PaperRecord(
        title="A Long Study of Flaky Tests in Industry",
        source=PaperSource.ARXIV,
        source_id="https://arxiv.org/abs/2401.12345",
        pdf_url="https://arxiv.org/pdf/2401.12345",
    )


def test_a_new_paper_is_parsed_selected_and_recorded_as_a_human_decision() -> None:
    repo = MagicMock()
    repo.insert_paper.return_value = True
    repo.find_paper.return_value = {
        "id": 42, "status": "fetched", "pdf_url": "https://arxiv.org/pdf/2401.12345",
        "full_text_path": None,
    }
    parser = MagicMock()
    parser.parse_one.return_value = "parsed"

    result = add_paper(repo, MagicMock(), _record(), RelevanceClass.CORE_SE, parser=parser)

    parser.parse_one.assert_called_once_with(42, "https://arxiv.org/pdf/2401.12345")
    decision = repo.save_selection_decision.call_args.kwargs
    assert decision["stage"] is SelectionStage.HUMAN
    assert decision["human_override"] is True
    assert decision["decision"].relevance_class is RelevanceClass.CORE_SE
    repo.update_status.assert_called_once_with(42, PaperStatus.SELECTED)
    assert result.created and result.has_text and result.status == "selected"


def test_an_uploaded_pdf_is_parsed_from_the_upload() -> None:
    repo = MagicMock()
    repo.insert_paper.return_value = True
    repo.find_paper.return_value = {"id": 5, "status": "fetched", "pdf_url": "", "full_text_path": None}
    parser = MagicMock()
    parser.parse_upload.return_value = "parsed"

    add_paper(repo, MagicMock(), _record(), pdf_bytes=b"%PDF-1.7", parser=parser)

    parser.parse_upload.assert_called_once_with(5, b"%PDF-1.7")
    parser.parse_one.assert_not_called()


def test_a_paper_already_summarised_keeps_its_status_but_goes_first() -> None:
    repo = MagicMock()
    repo.insert_paper.return_value = False
    repo.find_paper.return_value = {
        "id": 9, "status": "approved", "pdf_url": "", "full_text_path": "t/9.txt",
    }
    parser = MagicMock()

    result = add_paper(repo, MagicMock(), _record(), parser=parser)

    parser.parse_one.assert_not_called()
    repo.update_status.assert_not_called()
    repo.save_selection_decision.assert_called_once()
    assert not result.created
    assert "Already stored as paper 9" in result.message


def test_a_paper_with_no_readable_pdf_is_still_added_and_says_so() -> None:
    repo = MagicMock()
    repo.insert_paper.return_value = True
    repo.find_paper.return_value = {"id": 11, "status": "fetched", "pdf_url": "", "full_text_path": None}
    parser = MagicMock()
    parser.parse_one.return_value = "no_pdf"

    result = add_paper(repo, MagicMock(), _record(), parser=parser)

    assert not result.has_text
    assert "abstract" in result.message
    repo.update_status.assert_called_once_with(11, PaperStatus.SELECTED)
