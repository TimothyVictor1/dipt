"""Unit tests for :mod:`scripts.apply_selection_rule`. No database."""

from __future__ import annotations

from dipt.models.schemas import RelevanceClass, SEExtent
from scripts.apply_selection_rule import papers_to_exclude


def _row(paper_id: int, grade: str, extent: str | None, stage: str = "full_text") -> dict:
    return {
        "id": paper_id,
        "title": f"Paper {paper_id}",
        "status": "approved",
        "stage": stage,
        "relevance_class": grade,
        "se_extent": extent,
        "reason": "",
    }


def test_only_adjacent_papers_with_a_minor_share_are_excluded() -> None:
    rows = [
        _row(1, "core_se", "main_focus"),
        _row(2, "se_adjacent", "substantial"),
        _row(3, "se_adjacent", "minor"),
        _row(4, "se_adjacent", None),
    ]
    out = papers_to_exclude(rows, RelevanceClass.SE_ADJACENT, SEExtent.SUBSTANTIAL)
    assert [r["id"] for r in out] == [3, 4]


def test_a_persons_decision_is_never_overruled() -> None:
    """Added or restored by a person: the grade is theirs, the share unrecorded."""
    rows = [_row(5, "se_adjacent", "none", stage="human")]
    assert papers_to_exclude(rows, RelevanceClass.SE_ADJACENT, SEExtent.SUBSTANTIAL) == []
