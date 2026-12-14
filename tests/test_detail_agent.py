"""Unit tests for the detailed summary and the note reducer. No model or database."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

from dipt.agents import detail_agent
from dipt.agents.detail_agent import PARTS, DetailAgent, parse_parts
from dipt.agents.note_reducer import group_notes, reduce_notes
from dipt.site_export import _detailed_payload


def _page(words_per_part: int = 60) -> str:
    return json.dumps({key: " ".join(["word"] * words_per_part) for key, _ in PARTS})


# ── parsing ────────────────────────────────────────────────────────────────
def test_parse_parts_keeps_the_headings_in_order() -> None:
    parts = parse_parts(_page())
    assert [heading for heading, _ in parts] == [heading for _, heading in PARTS]


def test_parse_parts_refuses_a_missing_heading() -> None:
    payload = json.loads(_page())
    payload["limitations"] = ""
    assert parse_parts(json.dumps(payload)) is None


def test_parse_parts_refuses_a_page_that_is_not_detailed() -> None:
    """Seven parts of 20 words is the short summary again, not a page."""
    assert parse_parts(_page(words_per_part=20)) is None


def test_parse_parts_refuses_text_that_is_not_json() -> None:
    assert parse_parts("Here is the summary you asked for.") is None


# ── reading the paper ──────────────────────────────────────────────────────
def _paper_text(sections: int, chars_each: int) -> str:
    blocks = []
    for index in range(sections):
        blocks.append(f"{index + 1} Results part {index}\n" + ("x " * (chars_each // 2)))
    return "\n\n".join(blocks)


def test_a_short_paper_is_written_from_its_text_in_one_call() -> None:
    client = MagicMock()
    client.chat.return_value = _page()
    agent = DetailAgent(client, MagicMock(), "writer", notes_model="reader")

    summary = agent.summarise("A title", _paper_text(3, 6000))

    assert summary is not None
    assert summary.strategy == "single"
    assert summary.chars_read == summary.chars_total
    assert client.chat.call_count == 1
    assert client.chat.call_args[0][0] == "writer"
    assert "PAPER TEXT" in client.chat.call_args[0][1]


def test_a_long_paper_is_read_section_by_section_then_written() -> None:
    client = MagicMock()

    def answer(model, prompt, **_kwargs):
        return _page() if model == "writer" else "- a note with a number 42"

    client.chat.side_effect = answer
    agent = DetailAgent(client, MagicMock(), "writer", notes_model="reader")

    summary = agent.summarise("A title", _paper_text(6, 15000))

    assert summary is not None
    assert summary.strategy == "sectioned"
    assert summary.chars_read == summary.chars_total
    models = [call[0][0] for call in client.chat.call_args_list]
    assert models[-1] == "writer"
    assert set(models[:-1]) == {"reader"}


def test_a_paper_without_text_gets_no_detailed_summary() -> None:
    repo = MagicMock()
    repo.fetch_papers_without_detailed_summary.return_value = [
        {"id": 7, "title": "t", "full_text_path": "does/not/exist.txt"}
    ]
    client = MagicMock()
    outcome = DetailAgent(client, repo, "writer").run()

    assert outcome.skipped == 1
    client.chat.assert_not_called()
    repo.save_detailed_summary.assert_not_called()


def test_write_paper_stores_the_summary(tmp_path) -> None:
    text_file = tmp_path / "p.txt"
    text_file.write_text(_paper_text(2, 5000), encoding="utf-8")
    repo = MagicMock()
    client = MagicMock()
    client.chat.return_value = _page()

    result = DetailAgent(client, repo, "writer").write_paper(
        {"id": 3, "title": "t", "full_text_path": str(text_file)}
    )

    assert result is not None
    kwargs = repo.save_detailed_summary.call_args.kwargs
    assert kwargs["paper_id"] == 3
    assert kwargs["model_write"] == "writer"
    assert kwargs["word_count"] == 7 * 60
    assert kwargs["body"].startswith("Overview\n")


# ── very large papers ──────────────────────────────────────────────────────
def test_group_notes_keeps_order_and_every_note() -> None:
    notes = ["a" * 40, "b" * 40, "c" * 40, "d" * 200]
    groups = group_notes(notes, group_chars=100)
    assert [n for group in groups for n in group] == notes
    assert groups == [["a" * 40, "b" * 40], ["c" * 40], ["d" * 200]]


def test_notes_that_fit_are_left_alone() -> None:
    client = MagicMock()
    reduction = reduce_notes(client, "m", "t", ["short"], budget_chars=100)
    assert reduction is not None
    assert reduction.rounds == 0
    client.chat.assert_not_called()


def test_notes_too_long_for_one_call_are_condensed_in_rounds() -> None:
    """A thesis-sized set of notes must shrink to fit, never be cut."""
    client = MagicMock()
    client.chat.return_value = "- condensed"
    notes = ["n" * 1000 for _ in range(40)]

    reduction = reduce_notes(client, "m", "t", notes, budget_chars=5000, group_chars=4000)

    assert reduction is not None
    assert reduction.rounds >= 1
    assert sum(len(n) for n in reduction.notes) <= 5000
    first_prompt = client.chat.call_args_list[0][0][1]
    assert "n" * 1000 in first_prompt


def test_condensing_gives_up_when_the_notes_do_not_shrink() -> None:
    client = MagicMock()
    client.chat.return_value = "x" * 5000
    assert reduce_notes(client, "m", "t", ["n" * 3000] * 4, budget_chars=1000) is None


def test_reduction_failure_is_reported_not_swallowed() -> None:
    from dipt.exceptions import LLMRequestError

    client = MagicMock()
    client.chat.side_effect = LLMRequestError("down")
    assert reduce_notes(client, "m", "t", ["n" * 3000] * 4, budget_chars=1000) is None


# ── website export ─────────────────────────────────────────────────────────
def test_only_published_papers_detailed_summaries_are_exported() -> None:
    detailed = {
        1: {
            "parts": [{"heading": "Overview", "text": "x"}],
            "word_count": 650,
            "chars_total": 1000,
            "chars_read": 800,
        },
        2: {"parts": [], "word_count": 1, "chars_total": 0, "chars_read": 0},
    }
    payload = _detailed_payload(detailed, published={1})
    assert list(payload) == ["1"]
    assert payload["1"]["coverage"] == 0.8
    assert payload["1"]["parts"][0]["heading"] == "Overview"


def test_the_detail_stage_runs_in_every_scheduled_cycle() -> None:
    from dipt import provenance, scheduler

    assert ("detail", "detail") in scheduler._CYCLE
    # A stage missing here loses its provenance record without failing.
    assert "detail" in provenance.STAGES
    assert detail_agent._WRITE_PROMPT.count("{title}") == 1
    assert detail_agent._WRITE_PROMPT.count("{content}") == 1
