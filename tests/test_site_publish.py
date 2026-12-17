"""Tests for :mod:`dipt.site_publish`."""

from __future__ import annotations

import io
import zipfile
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from dipt import site_publish
from dipt.site_publish import PublishError


def _settings(token: str = "fake-test-token", site: str = "site-1") -> SimpleNamespace:  # noqa: S107 - placeholder
    return SimpleNamespace(
        netlify_api_token=token, netlify_site_id=site, http_timeout_seconds=5.0
    )


def _response(status: int, payload: dict) -> MagicMock:
    response = MagicMock()
    response.status_code = status
    response.json.return_value = payload
    return response


def test_publish_is_skipped_when_netlify_is_not_configured() -> None:
    result = site_publish.publish(_settings(token="", site=""), build=False)
    assert result.skipped is True


def test_zip_site_uses_paths_relative_to_the_build(tmp_path) -> None:
    (tmp_path / "papers" / "1").mkdir(parents=True)
    (tmp_path / "index.html").write_text("<html></html>", encoding="utf-8")
    (tmp_path / "papers" / "1" / "index.html").write_text("x", encoding="utf-8")

    payload, count = site_publish.zip_site(tmp_path)

    names = zipfile.ZipFile(io.BytesIO(payload)).namelist()
    assert count == 2
    assert sorted(names) == ["index.html", "papers/1/index.html"]


def test_zip_site_refuses_an_empty_build(tmp_path) -> None:
    with pytest.raises(PublishError):
        site_publish.zip_site(tmp_path)


@patch("dipt.site_publish.time.sleep")
@patch("dipt.site_publish.requests.get")
@patch("dipt.site_publish.requests.post")
def test_deploy_waits_until_the_deploy_is_ready(mock_post, mock_get, _sleep) -> None:
    mock_post.return_value = _response(200, {"id": "d1", "state": "uploaded"})
    mock_get.side_effect = [
        _response(200, {"id": "d1", "state": "processing"}),
        _response(200, {"id": "d1", "state": "ready", "ssl_url": "https://x.netlify.app"}),
    ]

    result = site_publish.deploy("fake-test-token", "site-1", b"zip", 5.0)

    assert result["state"] == "ready"
    assert mock_post.call_args.kwargs["headers"]["Content-Type"] == "application/zip"


@patch("dipt.site_publish.requests.post")
def test_deploy_reports_a_refused_token_clearly(mock_post) -> None:
    mock_post.return_value = _response(401, {})
    with pytest.raises(PublishError, match="NETLIFY_API_TOKEN"):
        site_publish.deploy("fake-test-token", "site-1", b"zip", 5.0)


@patch("dipt.site_publish.requests.post")
def test_deploy_reports_used_up_credits_not_a_bad_token(mock_post) -> None:
    """Regression: Netlify's 403 for used-up credits was reported as a refused token."""
    mock_post.return_value = _response(
        403, {"error": "Account credit usage exceeded - new deploys are blocked until credits are added"}
    )
    with pytest.raises(PublishError, match="credits are used up") as info:
        site_publish.deploy("fake-test-token", "site-1", b"zip", 5.0)
    assert "NETLIFY_API_TOKEN" not in str(info.value)


@patch("dipt.site_publish.time.sleep")
@patch("dipt.site_publish.requests.get")
@patch("dipt.site_publish.requests.post")
def test_deploy_raises_when_netlify_rejects_the_deploy(mock_post, mock_get, _sleep) -> None:
    mock_post.return_value = _response(200, {"id": "d1", "state": "uploaded"})
    mock_get.return_value = _response(200, {"id": "d1", "state": "error", "error_message": "bad"})
    with pytest.raises(PublishError, match="bad"):
        site_publish.deploy("fake-test-token", "site-1", b"zip", 5.0)


@patch("dipt.site_publish.requests.post")
def test_create_site_explains_a_taken_name(mock_post) -> None:
    mock_post.return_value = _response(422, {})
    with pytest.raises(PublishError, match="taken"):
        site_publish.create_site("fake-test-token", "dipt", 5.0)


def test_build_explains_a_missing_node_install() -> None:
    with (
        patch("dipt.site_publish.shutil.which", return_value=None),
        patch.object(site_publish, "_NPM_FALLBACKS", (site_publish.Path("Z:/nope/npm.cmd"),)),
        pytest.raises(PublishError, match=r"Node\.js"),
    ):
        site_publish.build_site()


def test_build_decodes_output_as_utf8(tmp_path) -> None:
    """npm's UTF-8 output must be readable, so a failed build shows its reason.

    Regression test: decoded with the Windows code page, the route table's
    box-drawing characters raised in the reader thread and the output was lost.
    """
    calls = []

    def fake_run(command, **kwargs):
        calls.append(kwargs)
        return site_publish.subprocess.CompletedProcess(command, 1, "", "build broke ┌")

    (tmp_path / "node_modules").mkdir()
    with (
        patch("dipt.site_publish.shutil.which", return_value="npm"),
        patch.object(site_publish, "_SITE_DIR", tmp_path),
        patch("dipt.site_publish.subprocess.run", side_effect=fake_run),
        pytest.raises(PublishError, match="build broke"),
    ):
        site_publish.build_site()
    assert calls[0]["encoding"] == "utf-8"
    assert calls[0]["errors"] == "replace"
