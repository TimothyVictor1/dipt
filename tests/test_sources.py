"""Unit tests for :mod:`dipt.sources.openalex`."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from dipt.exceptions import SourceParseError
from dipt.models.schemas import PaperSource
from dipt.sources.openalex import (
    OpenAlexSource,
    _best_pdf_url,
    _reconstruct_abstract,
    _should_skip,
)


def test_reconstruct_abstract_orders_words() -> None:
    """Words should be ordered by their recorded positions."""
    inverted = {"Hello": [0], "world": [1], "again": [2]}
    assert _reconstruct_abstract(inverted) == "Hello world again"


def test_reconstruct_abstract_handles_none() -> None:
    """A missing inverted index should yield an empty string."""
    assert _reconstruct_abstract(None) == ""


def test_should_skip_metadata_titles() -> None:
    """Known metadata titles should be skipped."""
    assert _should_skip("Issue Information") is True
    assert _should_skip("Editorial") is True


def test_should_skip_short_titles() -> None:
    """Very short titles should be skipped."""
    assert _should_skip("Bug") is True


def test_should_not_skip_real_title() -> None:
    """A genuine paper title should not be skipped."""
    assert _should_skip("An Empirical Study of Refactoring Practices") is False


def test_best_pdf_url_prefers_primary_location() -> None:
    """The version of record wins when it carries a PDF link."""
    raw = {
        "primary_location": {"pdf_url": "https://example.com/vor.pdf"},
        "best_oa_location": {"pdf_url": "https://example.com/oa.pdf"},
        "open_access": {"oa_url": "https://example.com/landing"},
    }
    assert _best_pdf_url(raw) == "https://example.com/vor.pdf"


def test_best_pdf_url_falls_back_to_best_oa_location() -> None:
    """A paywalled version of record should fall through to the OA copy.

    This is the case that left 127 journal papers stuck at ``no_pdf``.
    """
    raw = {
        "primary_location": {"pdf_url": None},
        "best_oa_location": {"pdf_url": "https://example.com/oa.pdf"},
        "open_access": {"oa_url": "https://example.com/landing"},
    }
    assert _best_pdf_url(raw) == "https://example.com/oa.pdf"


def test_best_pdf_url_prefers_a_direct_link_over_a_doi_resolver() -> None:
    """A repository copy beats a DOI redirect even when the DOI ranks higher.

    A doi.org link to a commercial publisher answers HTTP 202 with a bot
    interstitial and no document, so it never parses. The same paper's arXiv
    copy does. Scanning ``locations`` for it roughly doubles the number of
    recoverable papers.
    """
    raw = {
        "primary_location": {"pdf_url": None},
        "best_oa_location": {"pdf_url": "https://doi.org/10.1109/tse.2026.1"},
        "locations": [
            {"pdf_url": "https://doi.org/10.1109/tse.2026.1"},
            {"pdf_url": "https://arxiv.org/pdf/2410.06107"},
        ],
    }
    assert _best_pdf_url(raw) == "https://arxiv.org/pdf/2410.06107"


def test_best_pdf_url_keeps_a_doi_resolver_as_last_resort() -> None:
    """With nothing more direct available, the DOI link is still returned."""
    raw = {
        "best_oa_location": {"pdf_url": "https://doi.org/10.1109/tse.2026.2"},
        "locations": [{"pdf_url": "https://doi.org/10.1109/tse.2026.2"}],
    }
    assert _best_pdf_url(raw) == "https://doi.org/10.1109/tse.2026.2"


def test_best_pdf_url_scans_locations_when_both_summaries_are_empty() -> None:
    """``locations`` alone is enough to recover a link."""
    raw = {
        "primary_location": {},
        "best_oa_location": {},
        "locations": [{"pdf_url": "https://link.springer.com/content/x.pdf"}],
    }
    assert _best_pdf_url(raw) == "https://link.springer.com/content/x.pdf"


def test_best_pdf_url_tolerates_null_entries_in_locations() -> None:
    """A null element in the locations array must not raise."""
    raw = {
        "locations": [None, {"pdf_url": None}, {"pdf_url": "https://e.com/a.pdf"}],
    }
    assert _best_pdf_url(raw) == "https://e.com/a.pdf"


def test_best_pdf_url_falls_back_to_open_access_url() -> None:
    """With neither location carrying a PDF, the OA url is the last resort."""
    raw = {
        "primary_location": {},
        "best_oa_location": {"pdf_url": ""},
        "open_access": {"oa_url": "https://example.com/landing"},
    }
    assert _best_pdf_url(raw) == "https://example.com/landing"


def test_best_pdf_url_returns_empty_when_nothing_available() -> None:
    """No link anywhere should yield an empty string, not None."""
    assert _best_pdf_url({}) == ""
    assert (
        _best_pdf_url(
            {
                "primary_location": None,
                "best_oa_location": None,
                "open_access": None,
            }
        )
        == ""
    )


def test_best_pdf_url_ignores_whitespace_only_links() -> None:
    """A blank link must not shadow a usable one further down the chain."""
    raw = {
        "primary_location": {"pdf_url": "   "},
        "best_oa_location": {"pdf_url": "https://example.com/oa.pdf"},
    }
    assert _best_pdf_url(raw) == "https://example.com/oa.pdf"


def _make_source() -> OpenAlexSource:
    """Construct a source with test-friendly parameters."""
    return OpenAlexSource(
        contact_email="test@example.com",
        timeout_seconds=5.0,
        days_back=7,
    )


def test_parse_record_produces_valid_record() -> None:
    """A well-formed OpenAlex work should parse into a PaperRecord."""
    source = _make_source()
    raw = {
        "id": "https://openalex.org/W123",
        "title": "An Empirical Study of Code Review",
        "abstract_inverted_index": {"Code": [0], "review": [1]},
        "authorships": [{"author": {"display_name": "Ada Lovelace"}}],
        "doi": "https://doi.org/10.1000/xyz",
        "publication_date": "2026-05-01",
        "primary_location": {"pdf_url": "https://example.com/p.pdf"},
    }

    record = source._parse_record(raw)

    assert record is not None
    assert record.source == PaperSource.OPENALEX
    assert record.doi == "10.1000/xyz"
    assert record.authors == ["Ada Lovelace"]
    assert record.pdf_url == "https://example.com/p.pdf"


def test_parse_record_uses_open_access_copy_when_paywalled() -> None:
    """A work whose version of record has no PDF should still yield a link."""
    source = _make_source()
    raw = {
        "id": "https://openalex.org/W456",
        "title": "An Empirical Study of Technical Debt",
        "abstract_inverted_index": {"Technical": [0], "debt": [1]},
        "authorships": [{"author": {"display_name": "Grace Hopper"}}],
        "doi": "https://doi.org/10.1000/abc",
        "publication_date": "2026-06-01",
        "primary_location": {"pdf_url": None},
        "best_oa_location": {"pdf_url": "https://example.com/oa.pdf"},
    }

    record = source._parse_record(raw)

    assert record is not None
    assert record.pdf_url == "https://example.com/oa.pdf"


def test_parse_record_skips_metadata_title() -> None:
    """Records with metadata titles should be skipped."""
    source = _make_source()
    raw = {"id": "W1", "title": "Issue Information"}
    assert source._parse_record(raw) is None


def test_parse_record_skips_missing_abstract() -> None:
    """Records without an abstract should be skipped."""
    source = _make_source()
    raw = {"id": "W1", "title": "A Real Software Engineering Paper Title"}
    assert source._parse_record(raw) is None


@patch("dipt.sources.openalex.requests.get")
def test_fetch_journal_handles_request_exception(mock_get: MagicMock) -> None:
    """A network error on one journal should be swallowed (empty result)."""
    mock_get.side_effect = requests.RequestException("network down")
    source = _make_source()

    results = list(source._fetch_journal("Test Journal", "0000-0000"))
    assert results == []


@patch("dipt.sources.openalex.requests.get")
def test_fetch_journal_handles_non_200(mock_get: MagicMock) -> None:
    """A non-200 response should be swallowed (empty result)."""
    response = MagicMock()
    response.status_code = 503
    mock_get.return_value = response
    source = _make_source()

    results = list(source._fetch_journal("Test Journal", "0000-0000"))
    assert results == []


# ── XML hardening ────────────────────────────────────────────────────────
def test_parse_xml_safely_refuses_entity_declarations() -> None:
    """A DOCTYPE must be refused: xml.etree expands entities.

    Regression test for a "billion laughs" expansion attack — a hostile or
    tampered OAI-PMH response could otherwise exhaust memory during a fetch.
    """
    from dipt.sources.arxiv import _parse_xml_safely

    bomb = (
        b'<?xml version="1.0"?><!DOCTYPE lolz ['
        b'<!ENTITY lol "lol">'
        b'<!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">'
        b']><lolz>&lol2;</lolz>'
    )
    with pytest.raises(SourceParseError, match="DOCTYPE"):
        _parse_xml_safely(bomb, "arxiv")


def test_parse_xml_safely_accepts_a_normal_response() -> None:
    """A legitimate OAI-PMH document still parses."""
    from dipt.sources.arxiv import _parse_xml_safely

    root = _parse_xml_safely(b"<OAI-PMH><x>hi</x></OAI-PMH>", "arxiv")
    assert root.find("x").text == "hi"


def test_parse_xml_safely_wraps_malformed_xml() -> None:
    """Malformed XML surfaces as a SourceParseError, not a raw ParseError."""
    from dipt.sources.arxiv import _parse_xml_safely

    with pytest.raises(SourceParseError):
        _parse_xml_safely(b"<not xml", "arxiv")
