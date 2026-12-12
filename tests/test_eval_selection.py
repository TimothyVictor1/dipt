"""Tests for the gold-label handling in scripts.eval_selection."""

from __future__ import annotations

import csv
from unittest.mock import MagicMock

import pytest

from dipt.models.schemas import PaperStatus, RelevanceClass
from scripts.eval_selection import (
    _load_gold_papers,
    gold_paper_ids,
    read_gold,
    write_gold_template,
)


def _write(path, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["paper_id", "title", "gold_class", "notes"])
        writer.writeheader()
        writer.writerows(rows)


def _row(pid, label=""):
    return {"paper_id": pid, "title": f"t{pid}", "gold_class": label, "notes": ""}


def test_template_round_trips_with_no_labels(tmp_path):
    path = tmp_path / "gold.csv"
    write_gold_template([{"id": 3, "title": "a"}, {"id": 1, "title": "b"}], path)

    assert gold_paper_ids(path) == [3, 1]
    assert read_gold(path) == {}


def test_template_refuses_to_overwrite_labels(tmp_path):
    path = tmp_path / "gold.csv"
    _write(path, [_row(1, "core_se"), _row(2)])

    with pytest.raises(FileExistsError):
        write_gold_template([{"id": 9, "title": "x"}], path)
    assert read_gold(path) == {1: RelevanceClass.CORE_SE}


def test_template_may_replace_an_unlabelled_file(tmp_path):
    path = tmp_path / "gold.csv"
    _write(path, [_row(1), _row(2)])

    write_gold_template([{"id": 9, "title": "x"}], path)

    assert gold_paper_ids(path) == [9]


def test_gold_papers_are_found_whatever_their_status(tmp_path):
    path = tmp_path / "gold.csv"
    _write(path, [_row(5, "not_se"), _row(2), _row(77)])
    repo = MagicMock()
    repo.fetch_papers_by_status.return_value = [
        {"id": 2, "status": "approved"},
        {"id": 4, "status": "parsed"},
        {"id": 5, "status": "excluded"},
    ]

    papers = _load_gold_papers(repo, path)

    assert [paper["id"] for paper in papers] == [2, 5]
    asked = set(repo.fetch_papers_by_status.call_args.args[0])
    assert asked == set(PaperStatus)


def test_missing_gold_file_yields_nothing(tmp_path):
    repo = MagicMock()

    assert _load_gold_papers(repo, tmp_path / "absent.csv") == []
    repo.fetch_papers_by_status.assert_not_called()
