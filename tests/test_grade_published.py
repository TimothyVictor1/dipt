"""Unit tests for :mod:`scripts.grade_published`. No database or model."""

from __future__ import annotations

from types import SimpleNamespace

from dipt.models.schemas import SelectionStage
from scripts import grade_published


class _FakeRepo:
    def __init__(self) -> None:
        self.published = [
            {"id": 3, "relevance_class": None},
            {"id": 1, "relevance_class": "core_se"},
            {"id": 2, "relevance_class": None},
        ]
        self.rows = [
            {"id": 1, "status": "approved"},
            {"id": 2, "status": "approved", "full_text_path": "t/2.txt"},
            {"id": 3, "status": "scored"},
            {"id": 9, "status": "parsed"},
        ]
        self.saved: list[tuple] = []
        self.status_changes: list[tuple] = []

    def list_published_papers(self) -> list[dict]:
        return self.published

    def fetch_papers_by_status(self, statuses, limit=None) -> list[dict]:
        return self.rows

    def save_selection_decision(self, paper_id, stage, model, decision, run_label=None):
        self.saved.append((paper_id, stage, model, decision.relevance_class.value, run_label))

    def update_status(self, paper_id, status) -> None:  # pragma: no cover - must not be called
        self.status_changes.append((paper_id, status))


def _decision(grade: str):
    return SimpleNamespace(relevance_class=SimpleNamespace(value=grade))


def test_only_published_papers_without_a_grade_are_taken() -> None:
    papers = grade_published.ungraded_papers(_FakeRepo())
    assert [p["id"] for p in papers] == [2, 3]
    assert papers[0]["full_text_path"] == "t/2.txt"


def test_grading_records_decisions_and_never_changes_status() -> None:
    repo = _FakeRepo()
    papers = grade_published.ungraded_papers(repo)
    answers = {2: _decision("not_se"), 3: None}
    counts = grade_published.grade(repo, papers, lambda p: answers[p["id"]], "m", "run-1")

    assert repo.saved == [(2, SelectionStage.FULL_TEXT, "m", "not_se", "run-1")]
    assert counts["not_se"] == 1
    assert counts["unusable"] == 1
    assert repo.status_changes == []
