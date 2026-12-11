"""Unit tests for :mod:`dipt.batches`."""

from __future__ import annotations

import pytest

from dipt.batches import describe, estimate

_SPEED = {
    "parse": 2.0,
    "select": 5.0,
    "categorise": 10.0,
    "summarise": 100.0,
    "score": 60.0,
    "qa": 20.0,
    "trl": 15.0,
}


def test_estimate_sums_the_remaining_stages_for_each_status() -> None:
    est = estimate({"summarised": 2, "scored": 1}, _SPEED)
    # summarised: score + qa + trl = 95 each; scored: qa + trl = 35.
    assert est.remaining_papers == 3
    assert est.seconds == pytest.approx(2 * 95 + 35)
    assert est.complete


def test_finished_papers_cost_nothing() -> None:
    est = estimate({"approved": 40, "excluded": 9, "rejected": 2}, _SPEED)
    assert est.remaining_papers == 0
    assert est.seconds == 0


def test_unmeasured_stages_are_named_not_guessed() -> None:
    est = estimate({"parsed": 10}, {"select": 5.0})
    assert not est.complete
    assert "summarise" in est.unmeasured_stages
    assert est.seconds == pytest.approx(50.0)


def test_describe_says_when_a_batch_is_done() -> None:
    assert describe(estimate({"approved": 3}, _SPEED)).startswith("Finished")


def test_describe_flags_an_incomplete_estimate() -> None:
    text = describe(estimate({"parsed": 10}, {"select": 5.0}))
    assert "not been timed" in text and "10 papers left" in text
