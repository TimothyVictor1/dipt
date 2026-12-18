"""Centralised, validated configuration for the DIPT system.

Configuration is loaded from environment variables (typically via a ``.env``
file) and validated with Pydantic. Importing :data:`settings` anywhere in the
codebase yields a single, validated configuration object.

Raises:
    ConfigurationError: If required settings are missing or fail validation.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from dipt.exceptions import ConfigurationError


def _quote_dsn_value(value: str) -> str:
    """Quote and escape one value for a libpq keyword/value DSN.

    libpq splits a DSN on unquoted whitespace and treats ``\\`` and ``'`` as
    escape characters inside a quoted value, so any value that might contain
    them has to be wrapped and escaped.

    Args:
        value: The raw setting value.

    Returns:
        The value wrapped in single quotes with ``\\`` and ``'`` escaped.
    """
    escaped = value.replace("\\", "\\\\").replace("'", "\\'")
    return f"'{escaped}'"


class Settings(BaseSettings):
    """Validated application settings.

    Attributes:
        db_host: PostgreSQL host.
        db_port: PostgreSQL port.
        db_name: PostgreSQL database name.
        db_user: PostgreSQL user.
        db_password: PostgreSQL password.
        db_pool_min: Minimum connections held by the pool.
        db_pool_max: Maximum connections held by the pool.
        ollama_base_url: Base URL of the local Ollama server.
        model_quality_gate: Model used for the SE-relevance gate.
        model_selection: Model used for the graded full-text Software
            Engineering selection classifier.
        model_categorisation: Model used for categorisation.
        model_summarisation: Model used for summarisation, and for
            combining section notes on a long paper.
        model_summarisation_section: Model used for the per-section pass
            when a long paper is summarised section by section.
        model_scoring: Model used for industrial-relevance scoring.
        model_qa: Model used for the QA consistency check.
        model_trl: Model used for the Technology Readiness Level assessment.
        model_detail: Model that writes the one-page detailed summary. Its
            section notes are taken by ``model_summarisation_section``.
        model_feedback: Model used to sort reader feedback.
        netlify_api_token: Netlify personal access token, used only to read
            website feedback. Empty disables the import.
        netlify_site_id: The Netlify site whose feedback is imported.
        publish_min_interval_hours: Least time between two website deploys
            from scheduled cycles; ``0`` publishes every cycle.
        github_pages_repo: ``owner/repo`` to publish the site to with GitHub
            Pages instead of Netlify; empty keeps Netlify.
        github_pages_branch: The branch GitHub Pages serves.
        github_pages_token: Optional token for pushing to that repository.
        model_promote: Model used to draft the shareable social post.
        contact_email: Email used in API polite-pool headers.
        core_api_key: Optional API key for the CORE source.
        site_base_url: Public base URL of the static site (for RSS links).
        site_title: Title shown on the public site and in the RSS feed.
        pdf_dir: Directory where downloaded PDFs are stored.
        text_dir: Directory where extracted text files are stored.
        fetch_days_back: How many days back each source should look.
        http_timeout_seconds: Default per-request network timeout.
        log_level: Root logging level.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        # The ``model_*`` settings name Ollama models, not Pydantic internals.
        protected_namespaces=(),
    )

    # Database
    db_host: str = Field(default="localhost")
    db_port: int = Field(default=5432, ge=1, le=65535)
    db_name: str = Field(default="dipt")
    db_user: str = Field(default="dipt_user")
    db_password: str = Field(...)
    db_pool_min: int = Field(default=1, ge=1)
    db_pool_max: int = Field(default=5, ge=1)

    # Ollama / models
    ollama_base_url: str = Field(default="http://localhost:11434")
    model_quality_gate: str = Field(default="qwen3.6:35b-a3b")
    # The graded full-text selection classifier. Kept separate from the gate
    # so the two can be moved to different model families: a checker that
    # shares a family with the thing it checks shares its blind spots.
    # A different vendor from the quality gate it double-checks; see
    # docs/SELECTION.md for the comparison behind the choice.
    model_selection: str = Field(default="mistral-small:latest")
    # The least close grade a paper may have and still be kept. se_adjacent
    # keeps Software Engineering proper and work close to it; core_se keeps
    # only the former, which on the measured sample excludes about half of
    # what the gate admits. See docs/SELECTION.md.
    selection_threshold: Literal["core_se", "se_adjacent", "general_cs", "not_se"] = Field(
        default="se_adjacent"
    )
    # A paper graded below core_se is kept only if Software Engineering is at
    # least this share of it. "minor" kept knowledge tracing in education and
    # hardware generation as "SE-adjacent"; see docs/SELECTION.md.
    selection_adjacent_min_extent: Literal["none", "minor", "substantial", "main_focus"] = Field(
        default="substantial"
    )
    model_categorisation: str = Field(default="qwen3.6:35b-a3b")
    model_summarisation: str = Field(default="llama3.1:70b")
    # The per-section pass of a long paper runs eight or nine times per paper
    # and is extraction rather than synthesis, so it defaults to the fast
    # sparse model. The combine pass keeps model_summarisation.
    model_summarisation_section: str = Field(default="qwen3.6:35b-a3b")
    model_scoring: str = Field(default="deepseek-r1:70b")
    model_qa: str = Field(default="gemma3:27b")
    # Technology Readiness Level. Not the scoring model: TRL is a second,
    # independent reading of the same summary, and two readings from one
    # model family would share its blind spots.
    model_trl: str = Field(default="gemma3:27b")
    # The one-page detailed summary. Measured against llama3.1:70b on the
    # same paper: longer, more specific and five times faster; see
    # docs/SUMMARIES.md.
    model_detail: str = Field(default="qwen3.6:35b-a3b")
    # Sorting reader feedback is a short classification over untrusted text,
    # so the fast sparse model is plenty.
    model_feedback: str = Field(default="qwen3.6:35b-a3b")
    model_promote: str = Field(default="qwen3.6:35b-a3b")

    # Sources
    contact_email: str = Field(default="tira25@student.bth.se")
    core_api_key: str = Field(default="")

    # Public site
    site_base_url: str = Field(default="https://dipt.pages.dev")
    site_title: str = Field(default="DIPT - SE Research Monitor")

    # Website feedback import. Both empty means the import is skipped.
    netlify_api_token: str = Field(default="", repr=False)
    netlify_site_id: str = Field(default="")
    # Scheduled cycles publish the website at most this often. Netlify's free
    # plan allows 300 credits a month and a production deploy costs 15, so
    # about 20 deploys; publishing after every cycle used them up in four
    # days. 48 hours is about 15 deploys a month. 0 publishes every cycle.
    # A publish run by hand is never held back.
    publish_min_interval_hours: float = Field(default=48.0, ge=0)
    # GitHub Pages. When set ("owner/repo"), the site is pushed to that public
    # repository instead of Netlify, and readers' feedback arrives as issues
    # in it. GitHub does not charge per update, so the interval above does not
    # apply. The token is optional: empty uses this machine's own git login.
    github_pages_repo: str = Field(default="")
    github_pages_branch: str = Field(default="main")
    github_pages_token: str = Field(default="", repr=False)

    # Dashboard login. A salted scrypt hash, never the password itself. Set it
    # with `python -m scripts.set_dashboard_password`. Empty means the
    # dashboard refuses to open.
    dashboard_password_hash: str = Field(default="", repr=False)

    # Storage
    pdf_dir: Path = Field(default=Path("pdfs"))
    text_dir: Path = Field(default=Path("pdfs/text"))

    # Behaviour
    fetch_days_back: int = Field(default=7, ge=1, le=365)
    http_timeout_seconds: float = Field(default=30.0, gt=0)
    log_level: str = Field(default="INFO")

    @field_validator("db_pool_max")
    @classmethod
    def _validate_pool_bounds(cls, pool_max: int, info) -> int:
        """Ensure the maximum pool size is not smaller than the minimum."""
        pool_min = info.data.get("db_pool_min", 1)
        if pool_max < pool_min:
            raise ValueError(
                f"db_pool_max ({pool_max}) must be >= db_pool_min ({pool_min})"
            )
        return pool_max

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, level: str) -> str:
        """Validate that the log level is a recognised name."""
        valid = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = level.upper()
        if upper not in valid:
            raise ValueError(f"log_level must be one of {sorted(valid)}")
        return upper

    @property
    def database_dsn(self) -> str:
        """Return a libpq-style DSN string for psycopg2.

        Every value is quoted and escaped per the libpq keyword/value rules.
        Without this, a password containing a space makes libpq reject the
        whole DSN, and one containing a backslash is silently mis-read as a
        different password — both of which surface as baffling auth failures.

        Returns:
            A DSN safe to hand to :func:`psycopg2.connect`.
        """
        parts = {
            "host": self.db_host,
            "port": str(self.db_port),
            "dbname": self.db_name,
            "user": self.db_user,
            "password": self.db_password,
        }
        return " ".join(f"{key}={_quote_dsn_value(value)}" for key, value in parts.items())

    def ensure_directories(self) -> None:
        """Create the PDF and text output directories if they do not exist."""
        self.pdf_dir.mkdir(parents=True, exist_ok=True)
        self.text_dir.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Load and cache the validated application settings.

    Returns:
        The singleton :class:`Settings` instance.

    Raises:
        ConfigurationError: If settings fail to load or validate.
    """
    try:
        return Settings()  # type: ignore[call-arg]
    except ValidationError as exc:
        raise ConfigurationError(
            f"Invalid or missing configuration: {exc}"
        ) from exc
