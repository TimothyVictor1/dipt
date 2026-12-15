"""Unit tests for :mod:`scripts.eval_relevance`. No database."""

from __future__ import annotations

import pytest

from scripts.eval_relevance import krippendorff_interval, read_gold, sample_papers, spearman


def test_alpha_matches_a_hand_calculation() -> None:
    """Units (1, 2) and (3, 3): Do = 0.5, De = 22/12, alpha = 1 - 0.5/1.8333."""
    assert krippendorff_interval([[1, 2], [3, 3]]) == pytest.approx(1 - 0.5 / (22 / 12))


def test_perfect_agreement_is_one() -> None:
    assert krippendorff_interval([[2, 2], [5, 5], [9, 9]]) == pytest.approx(1.0)


def test_disagreement_as_large_as_chance_is_near_zero_or_below() -> None:
    assert krippendorff_interval([[1, 9], [9, 1], [1, 9], [9, 1]]) < 0


def test_no_variation_cannot_be_measured() -> None:
    assert krippendorff_interval([[5, 5], [5, 5]]) is None


def test_spearman_handles_ties_and_order() -> None:
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert spearman([1, 1, 2], [1, 1, 2]) == pytest.approx(1.0)


def test_the_sample_covers_every_score_band() -> None:
    rows = [{"id": i, "title": "t", "relevance_score": 6.0} for i in range(30)]
    rows += [{"id": 100 + i, "title": "t", "relevance_score": s} for i, s in enumerate([3, 8, 9])]
    picked = sample_papers(rows, size=6)
    scores = {int(r["relevance_score"]) for r in picked}
    assert {3, 8, 9} <= scores
    assert [r["id"] for r in picked] == sorted(r["id"] for r in picked)


def test_read_gold_skips_blank_and_out_of_range(tmp_path) -> None:
    path = tmp_path / "g.csv"
    path.write_text(
        "paper_id,title,page,rater_1,rater_2,notes\n"
        "1,a,u,7,\"6,5\",\n2,b,u,,,\n3,c,u,11,4,\n",
        encoding="utf-8",
    )
    assert read_gold(path) == {1: [7.0, 6.5], 3: [4.0]}
