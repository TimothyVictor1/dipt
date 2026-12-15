"""Unit tests for :mod:`dipt.agents.selection_agent`."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from dipt.agents.selection_agent import SelectionAgent, SelectionSummary
from dipt.exceptions import LLMError, RepositoryError
from dipt.models.schemas import (
    PaperStatus,
    RelevanceClass,
    SEExtent,
    SelectionStage,
)


def _agent(
    client: MagicMock | None = None,
    repo: MagicMock | None = None,
    threshold: RelevanceClass = RelevanceClass.SE_ADJACENT,
) -> SelectionAgent:
    """Build an agent over mocked collaborators."""
    return SelectionAgent(
        client=client or MagicMock(),
        repository=repo or MagicMock(),
        model="test-model",
        threshold=threshold,
    )


def _response(**overrides) -> str:
    """Render a well-formed model response, with optional field overrides."""
    payload = {
        "relevance_class": "core_se",
        "se_extent": "main_focus",
        "se_topics": ["testing", "ci"],
        "reason": "It studies build failures.",
        "confidence": 0.9,
    }
    payload.update(overrides)
    return json.dumps(payload)


# ── grade ordering and the threshold ─────────────────────────────────────
def test_relevance_classes_are_ordered_from_closest_to_furthest() -> None:
    assert RelevanceClass.CORE_SE.rank < RelevanceClass.SE_ADJACENT.rank
    assert RelevanceClass.SE_ADJACENT.rank < RelevanceClass.GENERAL_CS.rank
    assert RelevanceClass.GENERAL_CS.rank < RelevanceClass.NOT_SE.rank


@pytest.mark.parametrize(
    ("grade", "threshold", "expected"),
    [
        (RelevanceClass.CORE_SE, RelevanceClass.SE_ADJACENT, True),
        (RelevanceClass.SE_ADJACENT, RelevanceClass.SE_ADJACENT, True),
        (RelevanceClass.GENERAL_CS, RelevanceClass.SE_ADJACENT, False),
        (RelevanceClass.NOT_SE, RelevanceClass.SE_ADJACENT, False),
        (RelevanceClass.SE_ADJACENT, RelevanceClass.CORE_SE, False),
        (RelevanceClass.GENERAL_CS, RelevanceClass.GENERAL_CS, True),
    ],
)
def test_meets_threshold(
    grade: RelevanceClass, threshold: RelevanceClass, expected: bool
) -> None:
    assert grade.meets(threshold) is expected


@pytest.mark.parametrize(
    ("grade", "extent", "expected"),
    [
        (RelevanceClass.CORE_SE, SEExtent.MAIN_FOCUS, True),
        # A core grade is kept whatever share the model reports.
        (RelevanceClass.CORE_SE, SEExtent.MINOR, True),
        (RelevanceClass.SE_ADJACENT, SEExtent.MAIN_FOCUS, True),
        (RelevanceClass.SE_ADJACENT, SEExtent.SUBSTANTIAL, True),
        # The case the review complained about: "adjacent", but SE is minor.
        (RelevanceClass.SE_ADJACENT, SEExtent.MINOR, False),
        (RelevanceClass.SE_ADJACENT, SEExtent.NONE, False),
        (RelevanceClass.GENERAL_CS, SEExtent.SUBSTANTIAL, False),
    ],
)
def test_keeps_needs_a_substantial_share_below_core_se(
    grade: RelevanceClass, extent: SEExtent, expected: bool
) -> None:
    from dipt.agents.selection_agent import keeps
    from dipt.models.schemas import SelectionDecision

    decision = SelectionDecision(relevance_class=grade, se_extent=extent)
    assert keeps(decision, RelevanceClass.SE_ADJACENT) is expected


def test_keeps_can_be_relaxed_to_the_old_grade_only_rule() -> None:
    from dipt.agents.selection_agent import keeps
    from dipt.models.schemas import SelectionDecision

    decision = SelectionDecision(
        relevance_class=RelevanceClass.SE_ADJACENT, se_extent=SEExtent.NONE
    )
    assert keeps(decision, RelevanceClass.SE_ADJACENT, SEExtent.NONE) is True


def test_run_excludes_an_adjacent_paper_with_a_minor_share() -> None:
    client = MagicMock()
    client.chat.return_value = _response(relevance_class="se_adjacent", se_extent="minor")
    repo = MagicMock()
    repo.fetch_papers_by_status.return_value = [_paper(1)]

    summary = _agent(client=client, repo=repo).run()

    assert summary.excluded == 1
    repo.update_status.assert_called_once_with(1, PaperStatus.EXCLUDED)


# ── parsing ──────────────────────────────────────────────────────────────
def test_parse_response_reads_a_well_formed_answer() -> None:
    decision = SelectionAgent._parse_response(_response())

    assert decision is not None
    assert decision.relevance_class is RelevanceClass.CORE_SE
    assert decision.se_extent is SEExtent.MAIN_FOCUS
    assert decision.se_topics == ["testing", "ci"]
    assert decision.confidence == pytest.approx(0.9)


def test_parse_response_rejects_an_unknown_grade() -> None:
    """An unrecognised grade must not be coerced into a neighbouring one.

    Guessing here would quietly corrupt the measurement the agent exists to
    produce, so an unusable answer is reported as such.
    """
    assert SelectionAgent._parse_response(_response(relevance_class="maybe")) is None


def test_parse_response_falls_back_on_an_unknown_extent() -> None:
    """Extent is secondary, so a bad value degrades rather than discarding."""
    decision = SelectionAgent._parse_response(_response(se_extent="lots"))

    assert decision is not None
    assert decision.se_extent is SEExtent.NONE


@pytest.mark.parametrize("bad", ["", "   ", "not json", "[1, 2, 3]", "null"])
def test_parse_response_rejects_unusable_payloads(bad: str) -> None:
    assert SelectionAgent._parse_response(bad) is None


def test_parse_response_clamps_confidence_into_range() -> None:
    assert SelectionAgent._parse_response(_response(confidence=5)).confidence == 1.0
    assert SelectionAgent._parse_response(_response(confidence=-2)).confidence == 0.0
    assert SelectionAgent._parse_response(_response(confidence="x")).confidence == 0.0


def test_parse_response_caps_the_topic_list() -> None:
    decision = SelectionAgent._parse_response(
        _response(se_topics=[f"topic-{i}" for i in range(50)])
    )

    assert decision is not None
    assert len(decision.se_topics) == 8


def test_parse_response_drops_blank_topics() -> None:
    decision = SelectionAgent._parse_response(
        _response(se_topics=["testing", "", "   ", "ci"])
    )

    assert decision is not None
    assert decision.se_topics == ["testing", "ci"]


# ── classify ─────────────────────────────────────────────────────────────
def test_classify_returns_none_when_the_model_fails() -> None:
    """A model failure must not be reported as a judgement."""
    client = MagicMock()
    client.chat.side_effect = LLMError("ollama down")

    assert _agent(client=client).classify({"id": 1, "title": "A paper"}) is None


def test_classify_uses_the_abstract_when_there_is_no_full_text() -> None:
    client = MagicMock()
    client.chat.return_value = _response()

    _agent(client=client).classify(
        {"id": 1, "title": "A paper", "abstract": "An abstract about testing."}
    )

    prompt = client.chat.call_args[0][1]
    assert "An abstract about testing." in prompt


def test_classify_is_seeded_and_deterministic() -> None:
    """The measurement is only meaningful if the judgement is reproducible."""
    client = MagicMock()
    client.chat.return_value = _response()

    _agent(client=client).classify({"id": 1, "title": "A paper"})

    kwargs = client.chat.call_args.kwargs
    assert kwargs["temperature"] == 0.0
    assert kwargs["seed"] == 20260101
    assert kwargs["json_mode"] is True


# ── run ──────────────────────────────────────────────────────────────────
def _paper(paper_id: int) -> dict:
    return {"id": paper_id, "title": f"Paper {paper_id}", "abstract": "abs"}


def test_run_moves_kept_papers_to_selected() -> None:
    """A kept paper must leave the queue, or every run would grade it again."""
    client = MagicMock()
    client.chat.return_value = _response(relevance_class="core_se")
    repo = MagicMock()
    repo.fetch_papers_by_status.return_value = [_paper(1)]

    summary = _agent(client=client, repo=repo).run()

    assert summary.kept == 1
    assert summary.excluded == 0
    repo.update_status.assert_called_once_with(1, PaperStatus.SELECTED)


def test_run_grades_papers_without_a_pdf_from_their_abstract() -> None:
    """no_pdf papers were always carried forward on the abstract, so they are
    graded too rather than silently skipped."""
    repo = MagicMock()
    repo.fetch_papers_by_status.return_value = []

    _agent(repo=repo).run()

    statuses = repo.fetch_papers_by_status.call_args[0][0]
    assert PaperStatus.PARSED in statuses
    assert PaperStatus.NO_PDF in statuses


def test_run_excludes_papers_below_the_threshold() -> None:
    client = MagicMock()
    client.chat.return_value = _response(relevance_class="general_cs")
    repo = MagicMock()
    repo.fetch_papers_by_status.return_value = [_paper(1)]

    summary = _agent(client=client, repo=repo).run()

    assert summary.excluded == 1
    repo.update_status.assert_called_once_with(1, PaperStatus.EXCLUDED)


def test_run_can_measure_without_changing_any_status() -> None:
    """A measurement pass records judgements but moves nothing.

    This is what produces the 'before' number without altering the corpus it
    is measuring.
    """
    client = MagicMock()
    client.chat.return_value = _response(relevance_class="not_se")
    repo = MagicMock()
    repo.fetch_papers_by_status.return_value = [_paper(1)]

    summary = _agent(client=client, repo=repo).run(apply_exclusions=False)

    assert summary.excluded == 1
    repo.update_status.assert_not_called()
    repo.save_selection_decision.assert_called_once()


def test_run_leaves_a_paper_untouched_when_the_model_fails() -> None:
    """Unlike the fetch-time gate, this agent must not fail closed."""
    client = MagicMock()
    client.chat.side_effect = LLMError("ollama down")
    repo = MagicMock()
    repo.fetch_papers_by_status.return_value = [_paper(1)]

    summary = _agent(client=client, repo=repo).run()

    assert summary.failed == 1
    assert summary.kept == 0
    assert summary.excluded == 0
    repo.update_status.assert_not_called()
    repo.save_selection_decision.assert_not_called()


def test_run_survives_a_failed_decision_write() -> None:
    client = MagicMock()
    client.chat.return_value = _response()
    repo = MagicMock()
    repo.fetch_papers_by_status.return_value = [_paper(1)]
    repo.save_selection_decision.side_effect = RepositoryError("no write")

    summary = _agent(client=client, repo=repo).run()

    assert summary.considered == 1


def test_run_records_the_stage_and_run_label() -> None:
    client = MagicMock()
    client.chat.return_value = _response()
    repo = MagicMock()
    repo.fetch_papers_by_status.return_value = [_paper(1)]

    _agent(client=client, repo=repo).run(run_label="baseline")

    kwargs = repo.save_selection_decision.call_args.kwargs
    assert kwargs["run_label"] == "baseline"
    assert kwargs["stage"] is SelectionStage.FULL_TEXT
    assert kwargs["model"] == "test-model"


def test_run_returns_an_empty_summary_when_there_is_nothing_to_do() -> None:
    repo = MagicMock()
    repo.fetch_papers_by_status.return_value = []

    summary = _agent(repo=repo).run()

    assert summary == SelectionSummary()
