"""Unit tests for :mod:`dipt.agents.llm_client`."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import httpx
import ollama
import pytest

from dipt.agents.llm_client import OllamaClient
from dipt.exceptions import LLMRequestError, ModelPullError


def _client(inner: MagicMock) -> OllamaClient:
    """Build an OllamaClient whose underlying ollama.Client is ``inner``."""
    with patch("dipt.agents.llm_client.ollama.Client", return_value=inner):
        return OllamaClient(host="http://x", base_backoff_seconds=0)


def test_chat_returns_stripped_content() -> None:
    inner = MagicMock()
    inner.chat.return_value = {"message": {"content": "  hello  "}}
    assert _client(inner).chat("m", "prompt") == "hello"


def test_chat_passes_max_tokens_and_json_mode() -> None:
    inner = MagicMock()
    inner.chat.return_value = {"message": {"content": "{}"}}
    _client(inner).chat("m", "p", max_tokens=321, json_mode=True)

    kwargs = inner.chat.call_args.kwargs
    assert kwargs["options"]["num_predict"] == 321
    assert kwargs["format"] == "json"


def test_chat_omits_num_predict_when_unset() -> None:
    inner = MagicMock()
    inner.chat.return_value = {"message": {"content": "x"}}
    _client(inner).chat("m", "p")

    kwargs = inner.chat.call_args.kwargs
    assert "num_predict" not in kwargs["options"]
    assert kwargs["format"] == ""


def test_chat_retries_then_succeeds() -> None:
    inner = MagicMock()
    inner.chat.side_effect = [
        ollama.ResponseError("busy"),
        {"message": {"content": "ok"}},
    ]
    assert _client(inner).chat("m", "p") == "ok"
    assert inner.chat.call_count == 2


def test_chat_raises_after_exhausting_retries() -> None:
    inner = MagicMock()
    inner.chat.side_effect = ollama.ResponseError("still busy")
    with pytest.raises(LLMRequestError):
        _client(inner).chat("m", "p")
    assert inner.chat.call_count == 3


def test_chat_retries_a_read_timeout_during_a_cold_model_load() -> None:
    """Regression: a cold 22 GB load timed out and crashed a whole cycle.

    httpx.ReadTimeout is neither ollama.ResponseError nor the builtin
    ConnectionError, so it used to escape the retry loop entirely. By the
    second attempt the model has finished loading.
    """
    inner = MagicMock()
    inner.chat.side_effect = [
        httpx.ReadTimeout("model still loading"),
        {"message": {"content": "ok"}},
    ]
    assert _client(inner).chat("m", "p") == "ok"
    assert inner.chat.call_count == 2


def test_chat_wraps_persistent_transport_errors_as_llm_errors() -> None:
    """Agents catch LLMError; a raw httpx error must never reach them."""
    inner = MagicMock()
    inner.chat.side_effect = httpx.ConnectError("ollama is restarting")
    with pytest.raises(LLMRequestError):
        _client(inner).chat("m", "p")
    assert inner.chat.call_count == 3


def test_constructor_rejects_bad_retry_count() -> None:
    with pytest.raises(ValueError):
        OllamaClient(host="http://x", max_retries=0)


# ── auto-pull of a missing model ─────────────────────────────────────────
def test_chat_pulls_missing_model_then_retries() -> None:
    inner = MagicMock()
    inner.chat.side_effect = [
        ollama.ResponseError('model "new:1b" not found, try pulling it first'),
        {"message": {"content": "ok"}},
    ]
    with patch("dipt.agents.llm_client.model_pull.pull") as pull:
        assert _client(inner).chat("new:1b", "p") == "ok"
    pull.assert_called_once()
    assert pull.call_args[0][1] == "new:1b"
    assert inner.chat.call_count == 2


def test_chat_pulls_a_model_at_most_once() -> None:
    inner = MagicMock()
    inner.chat.side_effect = ollama.ResponseError("model not found")
    with patch("dipt.agents.llm_client.model_pull.pull") as pull:
        with pytest.raises(LLMRequestError):
            _client(inner).chat("gone:9b", "p")
    pull.assert_called_once()


def test_chat_does_not_pull_for_a_non_missing_error() -> None:
    inner = MagicMock()
    inner.chat.side_effect = ollama.ResponseError("out of memory")
    with patch("dipt.agents.llm_client.model_pull.pull") as pull:
        with pytest.raises(LLMRequestError):
            _client(inner).chat("m", "p")
    pull.assert_not_called()


def test_chat_gives_up_if_the_pull_fails() -> None:
    inner = MagicMock()
    inner.chat.side_effect = ollama.ResponseError("model not found, try pulling it")
    with patch(
        "dipt.agents.llm_client.model_pull.pull",
        side_effect=ModelPullError("no such model"),
    ):
        with pytest.raises(LLMRequestError):
            _client(inner).chat("typo:1b", "p")


def test_auto_pull_can_be_disabled() -> None:
    inner = MagicMock()
    inner.chat.side_effect = ollama.ResponseError("model not found")
    with patch("dipt.agents.llm_client.ollama.Client", return_value=inner):
        client = OllamaClient(
            host="http://x", base_backoff_seconds=0, auto_pull=False
        )
    with patch("dipt.agents.llm_client.model_pull.pull") as pull:
        with pytest.raises(LLMRequestError):
            client.chat("m", "p")
    pull.assert_not_called()


# ── loading is separated from generation ─────────────────────────────────
def test_a_model_is_loaded_once_before_its_first_request() -> None:
    inner = MagicMock()
    inner.chat.return_value = {"message": {"content": "ok"}}
    client = _client(inner)

    client.chat("m", "p")
    client.chat("m", "p")

    assert inner.generate.call_count == 1
    assert inner.generate.call_args.kwargs["prompt"] == ""
    assert inner.chat.call_args.kwargs["keep_alive"] == "30m"


def test_a_timeout_reloads_the_model_before_the_retry() -> None:
    """A timed-out request may mean the model was evicted and is reloading."""
    inner = MagicMock()
    inner.chat.side_effect = [
        httpx.ReadTimeout("still loading"),
        {"message": {"content": "ok"}},
    ]

    assert _client(inner).chat("m", "p") == "ok"
    assert inner.generate.call_count == 2


def test_a_failed_pre_load_does_not_block_the_request() -> None:
    """Pre-loading is an optimisation; the real request decides the outcome."""
    inner = MagicMock()
    inner.generate.side_effect = ollama.ResponseError("cannot load yet")
    inner.chat.return_value = {"message": {"content": "ok"}}

    assert _client(inner).chat("m", "p") == "ok"


# ── one resident model at a time ─────────────────────────────────────────
def test_switching_models_unloads_the_previous_one_first() -> None:
    """Measured: a 70B load stalled whenever another model was resident."""
    inner = MagicMock()
    inner.chat.return_value = {"message": {"content": "ok"}}
    inner.ps.return_value = {"models": [{"model": "small"}]}
    client = _client(inner)

    client.chat("small", "p")
    inner.generate.reset_mock()
    client.chat("large", "p")

    calls = [(c.kwargs["model"], c.kwargs["keep_alive"]) for c in inner.generate.call_args_list]
    assert calls == [("small", 0), ("large", "30m")], "unload first, then load"


def test_reusing_the_resident_model_does_not_reload_it() -> None:
    inner = MagicMock()
    inner.chat.return_value = {"message": {"content": "ok"}}
    inner.ps.return_value = {"models": []}
    client = _client(inner)

    for _ in range(3):
        client.chat("m", "p")

    assert inner.generate.call_count == 1


def test_unload_reads_the_object_shaped_listing_from_newer_clients() -> None:
    """ollama-python returns a ProcessResponse object, not a dict."""
    from types import SimpleNamespace

    inner = MagicMock()
    inner.chat.return_value = {"message": {"content": "ok"}}
    inner.ps.return_value = SimpleNamespace(models=[SimpleNamespace(model="other")])

    _client(inner).chat("mine", "p")

    unloaded = [c.kwargs["model"] for c in inner.generate.call_args_list if c.kwargs["keep_alive"] == 0]
    assert unloaded == ["other"]
