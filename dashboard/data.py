"""Shared data-access helpers for the Streamlit dashboard.

Streamlit re-executes the whole script on every interaction, so the connection
pool and repository are created once and cached with ``st.cache_resource``.
Every database call the dashboard makes goes through :class:`PaperRepository`,
keeping SQL out of the UI code.
"""

from __future__ import annotations

import logging

import streamlit as st

from dipt import model_pull, model_store
from dipt.agents.categorisation_agent import _PROMPT_TEMPLATE as _CATEGORISE_PROMPT
from dipt.agents.qa_agent import _PROMPT_TEMPLATE as _QA_PROMPT
from dipt.agents.quality_gate import _PROMPT_TEMPLATE as _QUALITY_GATE_PROMPT
from dipt.agents.scoring_agent import _PROMPT_TEMPLATE as _SCORING_PROMPT
from dipt.agents.selection_agent import _PROMPT_TEMPLATE as _SELECTION_PROMPT
from dipt.agents.share_agent import _PROMPT_TEMPLATE as _PROMOTE_PROMPT
from dipt.agents.summarisation_agent import _PROMPT_TEMPLATE as _SUMMARISE_PROMPT
from dipt.agents.trl_agent import _PROMPT_TEMPLATE as _TRL_PROMPT
from dipt.agents.detail_agent import _WRITE_PROMPT as _DETAIL_PROMPT
from dipt.config import Settings, get_settings
from dipt.database.connection import ConnectionPool
from dipt.database.repository import PaperRepository

logger = logging.getLogger(__name__)

# Pipeline stages in lifecycle order, for stable ordering of status charts.
STATUS_ORDER: tuple[str, ...] = (
    "fetched",
    "parsed",
    "no_pdf",
    "no_text",
    "selected",
    "excluded",
    "categorised",
    "summarised",
    "scored",
    "approved",
    "rejected",
    "duplicate",
)

# Agent key -> (human label, module-default prompt, required format fields).
AGENT_PROMPTS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "quality_gate": ("Quality gate", _QUALITY_GATE_PROMPT, ("content",)),
    "selection": ("SE selection", _SELECTION_PROMPT, ("content",)),
    "categorisation": (
        "Categorisation",
        _CATEGORISE_PROMPT,
        ("category_list", "content", "max_categories", "min_confidence"),
    ),
    "summarisation": ("Summarisation", _SUMMARISE_PROMPT, ("content",)),
    "scoring": ("Scoring", _SCORING_PROMPT, ("title", "summary")),
    "qa": ("QA review", _QA_PROMPT, ("title", "summary", "score", "rationale")),
    "trl": ("Readiness (TRL)", _TRL_PROMPT, ("title", "summary")),
    "detail": ("Detailed summary", _DETAIL_PROMPT, ("title", "content")),
    "promote": (
        "Share post",
        _PROMOTE_PROMPT,
        (
            "title",
            "research_problem",
            "key_findings",
            "industrial_implications",
            "score",
            "categories",
        ),
    ),
}


@st.cache_resource(show_spinner=False)
def _pool(dsn: str) -> ConnectionPool:  # noqa: ARG001 - dsn is the cache key
    """Return a process-wide connection pool keyed by DSN.

    Args:
        dsn: The libpq DSN; used only as the cache key.

    Returns:
        A shared :class:`ConnectionPool`.
    """
    return ConnectionPool(get_settings())


def get_settings_cached() -> Settings:
    """Return the validated settings object."""
    return get_settings()


def get_repository() -> PaperRepository:
    """Return a repository bound to the shared connection pool."""
    settings = get_settings()
    return PaperRepository(_pool(settings.database_dsn))


# Model stages, in pipeline order, with a human label for each.
MODEL_STAGES: tuple[tuple[str, str], ...] = (
    ("quality_gate", "Quality gate"),
    ("selection", "SE selection"),
    ("categorisation", "Categorisation"),
    ("summarisation", "Summarisation (combine)"),
    ("summarisation_section", "Summarisation (per section)"),
    ("scoring", "Scoring"),
    ("qa", "QA review"),
    ("trl", "Readiness (TRL)"),
    ("detail", "Detailed summary"),
    ("feedback", "Feedback sorting"),
    ("promote", "Share post"),
)


def env_default_model(stage: str) -> str:
    """Return the ``.env`` default model for a stage (before any override)."""
    return getattr(get_settings(), model_store.STAGE_SETTING[stage])


def effective_model(stage: str) -> str:
    """Return the model a stage would actually use right now."""
    return model_store.get(stage) or env_default_model(stage)


def installed_ollama_models() -> list[str]:
    """Return the model tags currently pulled in Ollama, or ``[]`` on failure."""
    return model_pull.list_installed(get_settings().ollama_base_url)


def model_is_installed(tag: str) -> bool:
    """Return whether ``tag`` is downloaded (bare names imply ``:latest``)."""
    return model_pull.is_installed(get_settings().ollama_base_url, tag)


def download_model(tag: str, on_progress=None) -> None:
    """Download (or update) a model. Raises :class:`ModelPullError` on failure."""
    model_pull.pull(get_settings().ollama_base_url, tag, on_progress)


def missing_format_fields(template: str, required: tuple[str, ...]) -> list[str]:
    """Return any required ``{field}`` placeholders absent from a template.

    Args:
        template: The candidate prompt template.
        required: Placeholder names the agent will supply to ``str.format``.

    Returns:
        The subset of ``required`` not present as ``{name}`` in the template.
    """
    return [name for name in required if "{" + name + "}" not in template]
