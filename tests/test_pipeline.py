"""Unit tests for :mod:`dipt.pipeline` wiring and streaming mode."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from dipt import pipeline as pipeline_mod
from dipt.models.schemas import PaperStatus
from dipt.pipeline import Pipeline, _run_stage


@pytest.fixture
def wired_pipeline():
    """A Pipeline with the pool, repository, and LLM client mocked out."""
    with patch.object(pipeline_mod, "ConnectionPool"), patch.object(
        pipeline_mod, "OllamaClient"
    ), patch.object(pipeline_mod, "PaperRepository") as repo_cls:
        repo = repo_cls.return_value
        repo.ensure_support_tables.return_value = False
        p = Pipeline(settings=MagicMock())
        yield p, repo


# ── prompt overrides come from the file store ────────────────────────────
def test_prompt_returns_none_when_no_override_file() -> None:
    with patch.object(pipeline_mod.prompt_store, "get", return_value=None) as g:
        assert Pipeline._prompt("summarisation") is None
    g.assert_called_once_with("summarisation")


def test_prompt_returns_stored_override() -> None:
    with patch.object(
        pipeline_mod.prompt_store, "get", return_value="custom {content}"
    ):
        assert Pipeline._prompt("summarisation") == "custom {content}"


# ── model overrides ─────────────────────────────────────────────────────
def test_model_uses_env_default_when_no_override(wired_pipeline) -> None:
    p, _ = wired_pipeline
    p._settings.model_scoring = "deepseek-r1:70b"
    with patch.object(pipeline_mod.model_store, "get", return_value=None):
        assert p._model("scoring") == "deepseek-r1:70b"


def test_model_override_wins_over_env_default(wired_pipeline) -> None:
    p, _ = wired_pipeline
    p._settings.model_scoring = "deepseek-r1:70b"
    with patch.object(
        pipeline_mod.model_store, "get", return_value="deepseek-r2:70b"
    ):
        assert p._model("scoring") == "deepseek-r2:70b"


# ── CLI dispatch ─────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "stage, method",
    [
        ("fetch", "fetch"),
        ("parse", "parse"),
        ("categorise", "categorise"),
        ("summarise", "summarise"),
        ("score", "score"),
        ("qa", "qa"),
        ("promote", "promote"),
        ("stream", "stream"),
    ],
)
def test_run_stage_dispatches_single_stage(stage, method) -> None:
    p = MagicMock()
    _run_stage(p, stage, limit=5)
    getattr(p, method).assert_called_once()


def test_run_stage_all_runs_full_chain() -> None:
    p = MagicMock()
    _run_stage(p, "all", limit=None)
    p.run_all.assert_called_once_with(None)


def test_run_all_invokes_every_stage_in_order() -> None:
    p = MagicMock(spec=Pipeline)
    Pipeline.run_all(p, limit=7)
    p.fetch.assert_called_once()
    p.parse.assert_called_once_with(7)
    p.categorise.assert_called_once_with(7)
    p.summarise.assert_called_once_with(7)
    p.score.assert_called_once_with(7)
    p.qa.assert_called_once_with(7)
    p.promote.assert_called_once_with(7)


# ── streaming mode ───────────────────────────────────────────────────────
def _paper(pid: int) -> dict:
    return {
        "id": pid,
        "title": f"Paper {pid}",
        "abstract": "a",
        "status": PaperStatus.CATEGORISED.value,
        "full_text_path": None,
        "source": "arxiv",
    }


def test_stream_carries_paper_through_all_three_stages(wired_pipeline) -> None:
    p, repo = wired_pipeline
    repo.fetch_papers_by_status.return_value = [_paper(1)]

    summariser, scorer, qa = MagicMock(), MagicMock(), MagicMock()
    summariser.summarise_paper.return_value = object()
    scorer.score_paper.return_value = object()
    qa.check_paper.return_value = "passed"

    with patch.object(p, "_build_summariser", return_value=summariser), \
         patch.object(p, "_build_scorer", return_value=scorer), \
         patch.object(p, "_build_qa", return_value=qa):
        p.stream(limit=1)

    summariser.summarise_paper.assert_called_once()
    scorer.score_paper.assert_called_once()
    qa.check_paper.assert_called_once()
    statuses = [c.args[1] for c in repo.update_status.call_args_list]
    assert PaperStatus.SUMMARISED in statuses
    assert PaperStatus.SCORED in statuses


def test_stream_stops_at_failed_summary(wired_pipeline) -> None:
    p, repo = wired_pipeline
    repo.fetch_papers_by_status.return_value = [_paper(1)]

    summariser, scorer, qa = MagicMock(), MagicMock(), MagicMock()
    summariser.summarise_paper.return_value = None  # failure

    with patch.object(p, "_build_summariser", return_value=summariser), \
         patch.object(p, "_build_scorer", return_value=scorer), \
         patch.object(p, "_build_qa", return_value=qa):
        p.stream(limit=1)

    scorer.score_paper.assert_not_called()
    qa.check_paper.assert_not_called()
    repo.update_status.assert_not_called()


# ── manual runs are recorded in stage_runs ───────────────────────────────
def test_a_manual_stage_run_is_recorded_with_its_counts() -> None:
    from unittest.mock import MagicMock

    from dipt import pipeline as pipeline_module

    pipeline = MagicMock()
    pipeline.model_for.return_value = "model-x"
    pipeline.select.return_value = pipeline_module.StageResult(4, 3)
    pipeline.repository.start_stage_run.return_value = 11

    pipeline_module._run_recorded(pipeline, "select", 4, None)

    pipeline.repository.start_stage_run.assert_called_once_with("select", "model-x")
    pipeline.repository.finish_stage_run.assert_called_once_with(
        11, "ok", attempted=4, succeeded=3
    )


def test_a_failed_manual_run_is_recorded_and_still_raises() -> None:
    from unittest.mock import MagicMock

    import pytest

    from dipt import pipeline as pipeline_module

    pipeline = MagicMock()
    pipeline.score.side_effect = pipeline_module.StageFailed("score: all failed")
    pipeline.repository.start_stage_run.return_value = 12

    with pytest.raises(pipeline_module.StageFailed):
        pipeline_module._run_recorded(pipeline, "score", 2, None)

    args, kwargs = pipeline.repository.finish_stage_run.call_args
    assert args == (12, "failed")
    assert kwargs["error_class"] == "StageFailed"
