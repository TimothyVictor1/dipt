"""Thin, resilient wrapper around the Ollama Python client.

Centralises LLM access so retry logic, timeouts, error translation, and
on-demand model downloads live in one place rather than being duplicated
across every agent.
"""

from __future__ import annotations

import logging
import time
from typing import Final

import httpx
import ollama

from dipt import model_pull
from dipt.exceptions import LLMRequestError, ModelPullError

logger = logging.getLogger(__name__)

_MAX_RETRIES: Final[int] = 3
_BASE_BACKOFF_SECONDS: Final[float] = 2.0
# Per-request ceiling. Without one the underlying HTTP client waits forever, so
# a wedged model load leaves the pipeline hanging with no log line and a
# dashboard run stuck on "running". Generous enough for a cold 70B load, which
# can take minutes, while still bounding a genuine hang.
_REQUEST_TIMEOUT_SECONDS: Final[float] = 900.0
# Ceiling for loading a model into memory, kept apart from generation. Ollama
# 0.40 reads the whole weights file rather than memory-mapping it, and a cold
# read of llama3.1:70b's 40 GB was measured at over 15 minutes on this machine,
# which used to exhaust the generation timeout before a single token. A load
# that is still progressing must not be mistaken for a hung model.
_LOAD_TIMEOUT_SECONDS: Final[float] = 2700.0
# How long Ollama keeps a model resident after its last use. Long enough that
# a stage working through many papers never reloads between them. Ollama still
# evicts the least recently used model whenever another needs the memory, so
# this never blocks a different model from loading.
_KEEP_ALIVE: Final[str] = "30m"
_MISSING_MODEL_HINTS: Final[tuple[str, ...]] = (
    "not found",
    "try pulling it",
    "no such model",
    "pull the model",
)


class OllamaClient:
    """Resilient client for local Ollama chat inference.

    Args:
        host: Base URL of the Ollama server.
        max_retries: Maximum inference attempts before giving up.
        base_backoff_seconds: Base delay for exponential backoff.
        auto_pull: When ``True`` (default), a chat that fails because the model
            is not downloaded triggers a one-time ``ollama pull`` of that model,
            then the call is retried.
    """

    def __init__(
        self,
        host: str,
        max_retries: int = _MAX_RETRIES,
        base_backoff_seconds: float = _BASE_BACKOFF_SECONDS,
        auto_pull: bool = True,
        timeout_seconds: float = _REQUEST_TIMEOUT_SECONDS,
    ) -> None:
        if max_retries < 1:
            raise ValueError("max_retries must be >= 1")
        self._host = host
        self._client = ollama.Client(host=host, timeout=timeout_seconds)
        self._loader = ollama.Client(host=host, timeout=_LOAD_TIMEOUT_SECONDS)
        self._max_retries = max_retries
        self._base_backoff = base_backoff_seconds
        self._auto_pull = auto_pull
        self._pulled: set[str] = set()
        # The model this client last loaded and believes is resident alone.
        self._resident: str | None = None

    def ensure_loaded(self, model: str) -> bool:
        """Make ``model`` the only model loaded, under the long load timeout.

        Two things happen, in order.

        Every other resident model is unloaded first. Measured on this
        machine with Ollama 0.40 on the ROCm backend: llama3.1:70b loads in
        38 seconds when nothing else is loaded, but when qwen3.6 was already
        resident its load stalled, holding 40 GB with no disk reads and almost
        no CPU, until the request timed out, twice in a row. That held even
        though Ollama reported both models fitting in GPU memory. Keeping one
        model resident at a time is the rule this project already followed in
        principle; this is where it is enforced.

        Then the model is loaded with an empty prompt, which makes Ollama load
        it and return without generating, under a 45 minute timeout of its own,
        so the request that follows gets its full timeout for the work itself.

        Never raises. A failure here is logged and the real request proceeds,
        where the retry and auto-download logic decides the outcome.

        Args:
            model: The model tag.

        Returns:
            ``True`` if the model is loaded and ready.
        """
        if self._resident == model:
            return True
        started = time.monotonic()
        try:
            self._unload_others(model)
            self._loader.generate(model=model, prompt="", keep_alive=_KEEP_ALIVE)
        except (ollama.ResponseError, httpx.HTTPError, ConnectionError) as exc:
            logger.warning("Could not pre-load model '%s': %s", model, exc)
            self._resident = None
            return False
        elapsed = time.monotonic() - started
        if elapsed > 30:
            logger.info("Model '%s' loaded in %.0f s", model, elapsed)
        self._resident = model
        return True

    def _unload_others(self, model: str) -> None:
        """Unload every resident model except ``model``.

        Args:
            model: The model about to be used.
        """
        listing = self._loader.ps()
        models = listing.get("models", []) if isinstance(listing, dict) else getattr(listing, "models", [])
        for entry in models or []:
            name = (
                entry.get("model") or entry.get("name")
                if isinstance(entry, dict)
                else getattr(entry, "model", None) or getattr(entry, "name", None)
            )
            if name and name != model:
                logger.info("Unloading '%s' before loading '%s'", name, model)
                self._loader.generate(model=name, prompt="", keep_alive=0)

    def chat(
        self,
        model: str,
        prompt: str,
        temperature: float = 0.1,
        max_tokens: int | None = None,
        json_mode: bool = False,
        think: bool | None = False,
        num_ctx: int | None = None,
        seed: int | None = None,
    ) -> str:
        """Run a single-turn chat completion with retries.

        Args:
            model: Ollama model tag (e.g. ``"llama3.1:70b"``). If it is not
                downloaded and ``auto_pull`` is on, it is fetched first.
            prompt: The user prompt.
            temperature: Sampling temperature; low values give stable output.
            max_tokens: Optional hard cap on generated tokens (``num_predict``).
                Left unset, generation runs until the model emits a stop token,
                which a verbose model may never do; callers with a bounded
                expected answer should pass a cap.
            json_mode: When ``True``, ask Ollama to constrain the output to
                valid JSON (``format="json"``). The prompt must still describe
                the JSON shape expected.
            num_ctx: Context window for this call. Ollama's server-wide
                default is small, and a prompt that overruns it is silently
                truncated from the front - which drops the end of the paper,
                exactly the part a summary needs. Agents that send long
                excerpts set this explicitly rather than trusting the default.
            think: Controls hybrid-reasoning models (Qwen3.x, gpt-oss, ...).
                Those models default to reasoning, and Ollama then returns the
                whole answer in a separate ``thinking`` field leaving
                ``message.content`` **empty** — which every agent here reads as
                a failure. Defaults to ``False`` so a reasoning model answers
                directly. Pass ``True`` to opt a stage into visible reasoning,
                or ``None`` to accept the model's own default.
            seed: Sampling seed. With ``temperature=0`` this makes a call
                reproducible, so a stored judgement can be regenerated and
                checked rather than merely trusted.

        Returns:
            The assistant message content, stripped of surrounding whitespace.

        Raises:
            LLMRequestError: If all retry attempts fail.
        """
        last_error: Exception | None = None
        options: dict[str, float | int] = {"temperature": temperature}
        if max_tokens is not None:
            options["num_predict"] = max_tokens
        if num_ctx is not None:
            options["num_ctx"] = num_ctx
        if seed is not None:
            options["seed"] = seed
        fmt = "json" if json_mode else ""
        extra: dict[str, bool] = {} if think is None else {"think": think}

        for attempt in range(1, self._max_retries + 1):
            self.ensure_loaded(model)
            try:
                response = self._client.chat(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    options=options,
                    format=fmt,
                    keep_alive=_KEEP_ALIVE,
                    **extra,
                )
                message = response["message"]
                content = (message.get("content") or "").strip()
                if not content:
                    # Never fail silently: a reasoning model that ignored
                    # `think=False` puts everything in `thinking`, and an empty
                    # string would surface as an unexplained parse failure.
                    reasoning = (message.get("thinking") or "").strip()
                    if reasoning:
                        logger.warning(
                            "Model '%s' returned only reasoning and no answer "
                            "(%d chars of thinking). It likely ignored "
                            "think=False; use a non-reasoning model for this "
                            "stage or raise max_tokens.",
                            model,
                            len(reasoning),
                        )
                return content
            # httpx.HTTPError covers every transport failure the Ollama client
            # can raise: read timeouts while a 20 to 40 GB model is still
            # loading, refused connections while the service restarts, and
            # dropped responses. None of them derive from ResponseError or the
            # builtin ConnectionError, so before this they escaped the retry
            # loop and every agent's `except LLMError`, and a single cold load
            # could abort a whole scheduled cycle.
            except (
                ollama.ResponseError,
                httpx.HTTPError,
                KeyError,
                ConnectionError,
            ) as exc:
                last_error = exc
                if isinstance(exc, httpx.TimeoutException):
                    # The model may have been evicted and be reloading, so the
                    # next attempt loads it again under the long timeout
                    # instead of spending its generation budget on the load.
                    self._resident = None
                if self._try_pull_missing(model, exc):
                    # Downloaded the model just now - retry immediately without
                    # counting this as a failed attempt.
                    continue
                logger.warning(
                    "LLM attempt %d/%d failed for model '%s': %s",
                    attempt,
                    self._max_retries,
                    model,
                    exc,
                )
                if attempt < self._max_retries:
                    backoff = self._base_backoff * (2 ** (attempt - 1))
                    time.sleep(backoff)

        logger.error("LLM exhausted all retries for model '%s'", model)
        raise LLMRequestError(
            f"LLM inference failed after {self._max_retries} attempts for "
            f"model '{model}'"
        ) from last_error

    def _try_pull_missing(self, model: str, exc: Exception) -> bool:
        """Pull ``model`` if ``exc`` means it is not downloaded yet.

        Args:
            model: The model tag the failed call used.
            exc: The exception the Ollama client raised.

        Returns:
            ``True`` if a pull was performed (so the caller should retry),
            ``False`` otherwise.
        """
        if not self._auto_pull or model in self._pulled:
            return False
        message = str(exc).lower()
        if not any(hint in message for hint in _MISSING_MODEL_HINTS):
            return False

        self._pulled.add(model)
        logger.info(
            "Model '%s' is not downloaded; fetching it now (first use)", model
        )
        try:
            model_pull.pull(self._host, model)
        except ModelPullError:
            logger.exception("Automatic download of model '%s' failed", model)
            return False
        return True
