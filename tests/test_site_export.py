"""Unit tests for :mod:`dipt.site_export`."""

from __future__ import annotations

import json
from datetime import UTC
from unittest.mock import MagicMock

from dipt import site_export
from dipt.models.schemas import PaperSummary


def test_slugify_basic() -> None:
    assert site_export._slugify("AI for Software Engineering (AI4SE)") == (
        "ai-for-software-engineering-ai4se"
    )


def test_slugify_empty_falls_back() -> None:
    assert site_export._slugify("   ") == "uncategorised"


def test_split_summary_round_trips_to_text() -> None:
    original = PaperSummary(
        research_problem="The gap.",
        methodology="The method.",
        key_findings="The findings.",
        industrial_implications="The point.",
    )
    parsed = site_export._split_summary(original.to_text())
    assert parsed["research_problem"] == "The gap."
    assert parsed["methodology"] == "The method."
    assert parsed["key_findings"] == "The findings."
    assert parsed["industrial_implications"] == "The point."


def test_split_summary_handles_empty() -> None:
    assert site_export._split_summary("") == {
        "research_problem": "",
        "methodology": "",
        "key_findings": "",
        "industrial_implications": "",
    }


def _row(**overrides) -> dict:
    row = {
        "id": 1,
        "title": "A Paper",
        "abstract": "Abs.",
        "authors": ["Jane Roe"],
        "doi": "10.1/a",
        "source": "arxiv",
        "published_date": "2026-06-01",
        "relevance_score": 8.0,
        "score_rationale": "Useful.",
        "summary": PaperSummary(
            research_problem="rp",
            methodology="me",
            key_findings="kf",
            industrial_implications="ii",
        ).to_text(),
        "categories": ["Software Testing", "AI4SE"],
        "status": "approved",
        "open_flags": 0,
        "source_id": "https://arxiv.org/abs/1",
        "pdf_url": "https://arxiv.org/pdf/1",
        "trl": 4,
        "trl_evidence": "Evaluated on benchmarks.",
        "rubric_version": "eu-h2020-v1",
        "relevance_class": "core_se",
        "se_extent": "main_focus",
        "se_topics": ["testing"],
        "selection_reason": "Studies testing practice.",
        "summary_strategy": "sectioned",
        "summary_coverage": 0.8412,
    }
    row.update(overrides)
    return row


def test_paper_payload_shapes_record() -> None:
    payload = site_export._paper_payload(_row())
    assert payload["category_slugs"] == ["software-testing", "ai4se"]
    assert payload["summary"]["key_findings"] == "kf"
    assert payload["score"] == 8.0
    assert payload["share_post"] == ""  # none drafted for this row


def test_paper_payload_includes_share_post_when_present(monkeypatch) -> None:
    monkeypatch.setattr(
        site_export.share_store, "get",
        lambda pid: "I found this one interesting." if pid == 1 else None,
    )
    assert site_export._paper_payload(_row(id=1))["share_post"] == (
        "I found this one interesting."
    )
    assert site_export._paper_payload(_row(id=2))["share_post"] == ""


def test_build_categories_counts_and_sorts() -> None:
    papers = [
        site_export._paper_payload(_row(id=1, categories=["A", "B"])),
        site_export._paper_payload(_row(id=2, categories=["A"])),
    ]
    cats = site_export._build_categories(papers)
    assert cats[0]["name"] == "A" and cats[0]["count"] == 2
    assert cats[1]["name"] == "B" and cats[1]["count"] == 1


def test_render_rss_is_wellformed_xml() -> None:
    from xml.dom import minidom

    settings = MagicMock()
    settings.site_base_url = "https://example.test/"
    settings.site_title = "DIPT Test"
    papers = [site_export._paper_payload(_row(title="Title & <fun>"))]
    from datetime import datetime

    xml = site_export._render_rss(papers, settings, datetime(2026, 9, 7, tzinfo=UTC))
    # Parses without error and escapes the title.
    minidom.parseString(xml)
    assert "Title &amp; &lt;fun&gt;" in xml
    assert "<link>https://example.test/papers/1</link>" in xml


def test_export_site_data_writes_every_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(site_export, "_SITE_DIR", tmp_path)
    repo = MagicMock()
    repo.list_published_papers.return_value = [
        _row(id=1),
        _row(id=2, categories=["AI4SE"], status="summarised", relevance_score=None),
    ]
    repo.list_excluded_papers.return_value = [
        {
            "id": 9, "title": "A GPU kernel paper", "abstract": "", "authors": [],
            "source": "arxiv", "published_date": None, "source_id": "",
            "relevance_class": "general_cs", "se_extent": "minor",
            "se_topics": [], "reason": "Hardware.", "confidence": 0.8,
            "model": "m", "decided_at": "2026-12-01T00:00:00",
        }
    ]
    settings = MagicMock()
    settings.site_base_url = "https://example.test"
    settings.site_title = "DIPT"

    count = site_export.export_site_data(repo, settings)

    assert count == 2
    data = tmp_path / "data"
    papers_json = json.loads((data / "papers.json").read_text("utf-8"))
    assert papers_json["count"] == 2
    states = {p["id"]: p["review_state"] for p in papers_json["papers"]}
    assert states == {1: "approved", 2: "in_review"}
    excluded = json.loads((data / "excluded.json").read_text("utf-8"))
    assert excluded["papers"][0]["reason"] == "Hardware."
    stats = json.loads((data / "stats.json").read_text("utf-8"))
    assert stats["excluded"] == 1
    assert stats["two_scores"]["indicative_only"] is True
    cats_json = json.loads((data / "categories.json").read_text("utf-8"))
    assert any(c["slug"] == "ai4se" for c in cats_json)
    rss = (tmp_path / "public" / "rss.xml").read_text("utf-8")
    assert rss.startswith("<?xml")
    assert "/papers/1<" in rss and "/papers/2<" not in rss, "RSS is approved only"
    assert not list(data.glob("*.tmp")), "atomic writes leave no temp files"


def test_paper_payload_carries_both_scores_and_selection() -> None:
    payload = site_export._paper_payload(_row())
    assert payload["score"] == 8.0
    assert payload["trl"] == 4
    assert payload["relevance_class"] == "core_se"
    assert payload["summary_coverage"] == 0.841


def test_review_state() -> None:
    assert site_export._review_state(_row(status="approved")) == "approved"
    assert site_export._review_state(_row(status="scored", open_flags=2)) == "flagged"
    assert site_export._review_state(_row(status="summarised")) == "in_review"


def test_original_url_prefers_doi_then_source_page() -> None:
    assert site_export._original_url(_row()) == "https://doi.org/10.1/a"
    assert site_export._original_url(_row(doi=None)) == "https://arxiv.org/abs/1"
    assert site_export._original_url(
        _row(doi=None, source_id="W1", pdf_url="")
    ) == ""


def test_spearman_perfect_and_inverse() -> None:
    assert site_export.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == 1.0
    assert site_export.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == -1.0


def test_spearman_handles_ties_and_degenerate_input() -> None:
    rho = site_export.spearman([1, 2, 2, 3], [1, 2, 3, 4])
    assert rho is not None and 0.9 < rho < 1.0
    assert site_export.spearman([1, 2], [1, 2]) is None, "too few pairs"
    assert site_export.spearman([5, 5, 5], [1, 2, 3]) is None, "constant input"


def test_stats_lists_the_widest_disagreements() -> None:
    papers = [
        site_export._paper_payload(_row(id=1, relevance_score=9.0, trl=1)),
        site_export._paper_payload(_row(id=2, relevance_score=5.0, trl=5)),
    ]
    from datetime import datetime

    stats = site_export._build_stats(papers, [], datetime(2026, 12, 1, tzinfo=UTC))
    ids = [d["id"] for d in stats["two_scores"]["disagreements"]]
    assert ids == [1], "high relevance at TRL 1 is the disagreement worth a look"
