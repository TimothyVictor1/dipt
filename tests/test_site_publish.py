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
        netlify_api_token=token, netlify_site_id=site, http_timeout_seconds=5.0,
        github_pages_repo="", github_pages_branch="main", github_pages_token="",
    )


# ── GitHub Pages ─────────────────────────────────────────────────────────
def test_a_project_repository_is_built_for_its_sub_folder() -> None:
    env = site_publish.pages_build_env("TimothyVictor1/dipt-site")
    assert env == {
        "NEXT_PUBLIC_BASE_PATH": "/dipt-site",
        "NEXT_PUBLIC_FEEDBACK_REPO": "TimothyVictor1/dipt-site",
    }
    assert site_publish.pages_url("TimothyVictor1/dipt-site") == "https://timothyvictor1.github.io/dipt-site/"


def test_a_user_site_repository_is_served_at_the_root() -> None:
    assert site_publish.pages_build_env("serl/serl.github.io")["NEXT_PUBLIC_BASE_PATH"] == ""
    assert site_publish.pages_url("serl/serl.github.io") == "https://serl.github.io/"


def test_the_token_never_reaches_the_command_line() -> None:
    env = site_publish._git_env("fake-test-token")
    assert "fake-test-token" not in env["GIT_CONFIG_VALUE_0"]
    assert env["GIT_TERMINAL_PROMPT"] == "0"
    assert "GIT_CONFIG_COUNT" not in site_publish._git_env("")


def test_a_git_failure_message_hides_the_token(tmp_path) -> None:
    failed = site_publish.subprocess.CompletedProcess([], 1, "", "denied for fake-test-token")
    with (
        patch("dipt.site_publish.subprocess.run", return_value=failed),
        pytest.raises(PublishError) as info,
    ):
        site_publish._git(["push"], tmp_path, {}, secret="fake-test-token")
    assert "fake-test-token" not in str(info.value)


def test_a_malformed_repository_is_refused(tmp_path) -> None:
    with pytest.raises(PublishError, match="not a valid"):
        site_publish.push_to_github_pages("not a repo", "main", out_dir=tmp_path)


def _git_log(bare, *args: str) -> str:
    return site_publish._git(["--git-dir", str(bare), *args], bare, site_publish._git_env(""))


def test_each_publish_replaces_the_branch_with_one_commit(tmp_path) -> None:
    """The Pages repository holds the current site only, never its history."""
    bare = tmp_path / "remote.git"
    bare.mkdir()
    site_publish._git(["init", "-q", "--bare"], bare, site_publish._git_env(""))
    out = tmp_path / "out"
    (out / "papers" / "1").mkdir(parents=True)
    (out / "index.html").write_text("v1", encoding="utf-8")
    (out / "papers" / "1" / "index.html").write_text("paper", encoding="utf-8")
    work = tmp_path / "work"

    site_publish.push_to_github_pages("o/site", "main", out_dir=out, work_dir=work, remote=str(bare))
    (out / "papers" / "1" / "index.html").unlink()
    (out / "index.html").write_text("v2", encoding="utf-8")
    commit, files = site_publish.push_to_github_pages(
        "o/site", "main", out_dir=out, work_dir=work, remote=str(bare)
    )

    assert _git_log(bare, "rev-parse", "main") == commit
    assert _git_log(bare, "rev-list", "--count", "main") == "1"
    tree = _git_log(bare, "ls-tree", "-r", "--name-only", "main").split()
    assert sorted(tree) == [".nojekyll", "index.html"]
    assert _git_log(bare, "show", "main:index.html") == "v2"
    assert files == 2


def test_publish_goes_to_github_pages_when_it_is_configured() -> None:
    settings = _settings()
    settings.github_pages_repo = "o/site"
    with (
        patch.object(site_publish, "build_site") as build,
        patch.object(site_publish, "push_to_github_pages", return_value=("abc123", 7)) as push,
        patch.object(site_publish, "deploy") as netlify,
    ):
        result = site_publish.publish(settings)
    build.assert_called_once_with(site_publish.pages_build_env("o/site"))
    push.assert_called_once_with("o/site", "main", "")
    netlify.assert_not_called()
    assert result.files == 7 and result.url == "https://o.github.io/site/"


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
