"""Tests for scripts.resummarise: phases, failures, resumption, snapshot."""

from __future__ import annotations

import csv

import pytest

from dipt.models.schemas import PaperStatus
from scripts.resummarise import _parse_ids, resummarise, write_snapshot


class FakeRepo:
    """Holds paper statuses, scores and open QA flags in memory."""

    def __init__(self, statuses: dict[int, str], flagged: set[int] | None = None) -> None:
        self.status = dict(statuses)
        self.flagged = flagged or set()
        self.scores = {pid: {"relevance_score": 5.0, "score_rationale": f"r{pid}"} for pid in statuses}
        self.history: list[tuple[int, str]] = []

    def _row(self, pid: int) -> dict:
        return {"id": pid, "title": f"t{pid}", "status": self.status[pid]}

    def fetch_papers_by_status(self, statuses, limit=None):
        wanted = {s.value for s in statuses}
        return [self._row(pid) for pid in sorted(self.status) if self.status[pid] in wanted]

    def fetch_papers_for_qa(self, limit=None):
        return [
            self._row(pid)
            for pid in sorted(self.status)
            if self.status[pid] == "scored" and pid not in self.flagged
        ]

    def update_status(self, paper_id, status):
        self.status[paper_id] = status.value
        self.history.append((paper_id, status.value))

    def get_score(self, paper_id):
        return self.scores.get(paper_id)


def _passing_qa(repo: FakeRepo):
    def check(paper):
        repo.update_status(paper["id"], PaperStatus.APPROVED)
        return "passed"

    return check


def test_every_phase_runs_and_papers_return_to_approved():
    repo = FakeRepo({1: "approved", 2: "approved"})
    calls: list[str] = []

    report = resummarise(
        repo,
        {1, 2},
        summarise=lambda p: calls.append(f"sum{p['id']}") or "ok",
        score=lambda p: calls.append(f"score{p['id']}") or "ok",
        check=_passing_qa(repo),
        assess_trl=lambda p: calls.append(f"trl{p['id']}") or "ok",
    )

    assert report.summarised == [1, 2]
    assert report.scored == [1, 2]
    assert report.qa == {"passed": 2}
    assert report.trl_assessed == [1, 2]
    assert repo.status == {1: "approved", 2: "approved"}
    # Phase by phase, so each model loads once rather than once per paper.
    assert calls == ["sum1", "sum2", "score1", "score2", "trl1", "trl2"]


def test_failed_summary_leaves_paper_untouched():
    repo = FakeRepo({1: "approved", 2: "approved"})

    report = resummarise(
        repo,
        {1, 2},
        summarise=lambda p: None if p["id"] == 1 else "ok",
        score=lambda p: "ok",
        check=_passing_qa(repo),
        assess_trl=lambda p: "ok",
    )

    assert report.summary_failed == [1]
    assert report.summarised == [2]
    assert (1, "summarised") not in repo.history
    assert repo.status[1] == "approved"


def test_failed_score_leaves_paper_for_the_score_stage():
    repo = FakeRepo({1: "approved"})

    report = resummarise(
        repo,
        {1},
        summarise=lambda p: "ok",
        score=lambda p: None,
        check=_passing_qa(repo),
        assess_trl=lambda p: "ok",
    )

    assert report.score_failed == [1]
    assert repo.status[1] == "summarised"
    assert report.qa == {}


def test_flagged_paper_stays_scored():
    repo = FakeRepo({1: "approved"})

    def flag(paper):
        repo.flagged.add(paper["id"])
        return "flagged"

    report = resummarise(
        repo, {1}, summarise=lambda p: "ok", score=lambda p: "ok", check=flag,
        assess_trl=lambda p: "ok",
    )

    assert report.qa == {"flagged": 1}
    assert repo.status[1] == "scored"
    assert report.trl_assessed == [1]


def test_resume_picks_up_each_paper_where_it_stopped():
    # 1 finished, 2 was summarised but not scored, 3 not started.
    repo = FakeRepo({1: "approved", 2: "summarised", 3: "approved", 9: "approved"})
    summarised: list[int] = []
    scored: list[int] = []

    resummarise(
        repo,
        {2, 3},
        summarise=lambda p: summarised.append(p["id"]) or "ok",
        score=lambda p: scored.append(p["id"]) or "ok",
        check=_passing_qa(repo),
        assess_trl=lambda p: "ok",
    )

    assert summarised == [3]
    assert scored == [2, 3]
    # Papers outside the target set are never touched.
    assert all(pid != 9 for pid, _ in repo.history)


def test_snapshot_records_previous_scores(tmp_path):
    repo = FakeRepo({4: "approved", 7: "approved"})
    path = tmp_path / "runs" / "snap.csv"

    write_snapshot(repo, repo.fetch_papers_by_status([PaperStatus.APPROVED]), path)

    rows = list(csv.DictReader(path.open(encoding="utf-8")))
    assert [row["paper_id"] for row in rows] == ["4", "7"]
    assert rows[0]["relevance_score"] == "5.0"
    assert rows[1]["score_rationale"] == "r7"


def test_parse_ids():
    assert _parse_ids("3, 1,2,") == {1, 2, 3}
    with pytest.raises(Exception, match="comma-separated"):
        _parse_ids("1,x")
