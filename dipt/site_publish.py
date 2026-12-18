"""Build the public website and publish it to GitHub Pages or Netlify.

The site's data changes on the research machine every cycle, so the machine
builds the static site itself and publishes the result. The project
repository never receives automatic commits.

GitHub Pages (``GITHUB_PAGES_REPO`` set): the built site is pushed to its own
public repository as one commit that replaces the branch, so that repository
holds the current site only. GitHub does not charge per update, so every
scheduled cycle publishes.

Netlify (otherwise): the site is uploaded through Netlify's deploy API with
``NETLIFY_API_TOKEN`` and ``NETLIFY_SITE_ID``. Each deploy costs credits and
the free plan allows about 20 a month, so scheduled cycles publish at most
every ``PUBLISH_MIN_INTERVAL_HOURS`` (see ``dipt.scheduler``). With neither
configured, publishing is skipped, not failed. Running this module by hand
always publishes. Building needs Node.js 22.

Usage, from the project root:

    python -m dipt.site_publish                    # build and deploy
    python -m dipt.site_publish --no-build         # deploy the existing build
    python -m dipt.site_publish --create-site NAME # one-off: create the site

Security headers for an uploaded deploy come from ``website/public/_headers``;
``netlify.toml`` only applies to deploys Netlify builds from Git.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import re
import logging
import os
import shutil
import subprocess
import sys
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import requests

from dipt.config import Settings, get_settings
from dipt.exceptions import DIPTError
from dipt.logging_config import configure_logging

logger = logging.getLogger(__name__)

_SITE_DIR: Final[Path] = Path(__file__).resolve().parents[1] / "website"
_OUT_DIR: Final[Path] = _SITE_DIR / "out"
_API: Final[str] = "https://api.netlify.com/api/v1"
_BUILD_TIMEOUT_SECONDS: Final[int] = 15 * 60
_DEPLOY_WAIT_SECONDS: Final[int] = 10 * 60
_POLL_SECONDS: Final[int] = 5
#: Where Node.js is looked for when it is not on PATH: a per-user install
#: unpacked into %LOCALAPPDATA%\Programs\nodejs (no administrator rights
#: needed), then the system-wide installer's location. Windows ships npm as a
#: .cmd shim beside node.exe.
_NPM_FALLBACKS: Final[tuple[Path, ...]] = (
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "nodejs" / "npm.cmd",
    Path(r"C:\Program Files\nodejs\npm.cmd"),
)


class PublishError(DIPTError):
    """Raised when the site cannot be built or deployed."""


@dataclass(frozen=True)
class PublishResult:
    """What a publish did.

    Attributes:
        skipped: ``True`` when Netlify is not configured on this machine.
        deploy_id: Netlify's id for the deploy.
        url: The live address.
        files: Number of files uploaded.
    """

    skipped: bool = False
    deploy_id: str = ""
    url: str = ""
    files: int = 0


#: Build-time variables the website reads; see website/lib/site.js.
_BUILD_VARIABLES: Final[tuple[str, ...]] = ("NEXT_PUBLIC_BASE_PATH", "NEXT_PUBLIC_FEEDBACK_REPO")

#: Website source that changes what the built code looks like. Paper data is
#: deliberately not part of it.
_CODE_PATHS: Final[tuple[str, ...]] = (
    "pages", "components", "lib", "styles", "public", "next.config.js", "package-lock.json",
)


def _code_fingerprint(env: dict[str, str]) -> str:
    """A build id that changes only when the site's code or settings change.

    Next.js otherwise picks a new random build id on every build, and every
    page names it, so each cycle's upload would change every file. With a
    stable id only the pages whose papers changed differ between uploads.

    Args:
        env: The build environment, for the variables the site reads.

    Returns:
        A short hex digest.
    """
    digest = hashlib.sha256()
    for name in _BUILD_VARIABLES:
        digest.update(f"{name}={env.get(name, '')}\n".encode())
    for entry in _CODE_PATHS:
        root = _SITE_DIR / entry
        files = sorted(p for p in root.rglob("*") if p.is_file()) if root.is_dir() else [root]
        for path in files:
            if not path.exists() or path.name == "rss.xml":
                continue
            digest.update(path.relative_to(_SITE_DIR).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:16]


def _npm() -> str:
    """Return the npm executable, or raise if Node.js is not installed."""
    found = shutil.which("npm") or shutil.which("npm.cmd")
    if found:
        return found
    for candidate in _NPM_FALLBACKS:
        if candidate.exists():
            return str(candidate)
    raise PublishError("npm was not found. Install Node.js 22 to publish the site.")


def build_site(extra_env: dict[str, str] | None = None) -> None:
    """Install the locked dependencies if needed, then build the static site.

    Args:
        extra_env: Variables for the build, such as the GitHub Pages
            sub-folder. They are always set, empty when not given, so a
            variable left over in this process cannot leak into the build.

    Raises:
        PublishError: If either step fails.
    """
    npm = _npm()
    # The build runs `node` itself, so Node's folder must be on PATH even when
    # it was found through a fallback location rather than through PATH.
    env = dict(os.environ)
    env["PATH"] = str(Path(npm).parent) + os.pathsep + env.get("PATH", "")
    env.update(dict.fromkeys(_BUILD_VARIABLES, ""))
    env.update(extra_env or {})
    env["DIPT_BUILD_ID"] = _code_fingerprint(env)
    steps = []
    if not (_SITE_DIR / "node_modules").exists():
        steps.append([npm, "ci", "--no-audit", "--no-fund"])
    steps.append([npm, "run", "build"])
    for command in steps:
        logger.info("Website: %s", " ".join(command[1:]))
        result = subprocess.run(  # noqa: S603 - fixed command, no shell, no user input
            command,
            cwd=_SITE_DIR,
            env=env,
            capture_output=True,
            # npm and Next.js print UTF-8 (box-drawing characters in the route
            # table). Windows' default code page cannot decode them, which
            # loses the output and would hide the reason for a failed build.
            encoding="utf-8",
            errors="replace",
            timeout=_BUILD_TIMEOUT_SECONDS,
            check=False,
        )
        if result.returncode != 0:
            tail = (result.stderr or result.stdout)[-2000:]
            raise PublishError(f"'{' '.join(command[1:])}' failed:\n{tail}")
    if not (_OUT_DIR / "index.html").exists():
        raise PublishError("The build finished but website/out/index.html is missing")


def zip_site(out_dir: Path = _OUT_DIR) -> tuple[bytes, int]:
    """Zip the built site in memory.

    Args:
        out_dir: The build output folder.

    Returns:
        The zip bytes and the number of files in it.

    Raises:
        PublishError: If there is nothing to upload.
    """
    files = [path for path in out_dir.rglob("*") if path.is_file()]
    if not files:
        raise PublishError(f"Nothing to upload in {out_dir}")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(out_dir).as_posix())
    return buffer.getvalue(), len(files)


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _netlify_reason(response: requests.Response) -> str:
    """Netlify's own explanation of a refusal, if it gave one."""
    try:
        body = response.json()
    except ValueError:
        return ""
    if isinstance(body, dict):
        return str(body.get("error") or body.get("message") or "")[:300]
    return ""


def _check(response: requests.Response, action: str) -> dict:
    reason = _netlify_reason(response) if response.status_code >= 400 else ""
    if response.status_code in (401, 403) and "credit" in reason.lower():
        # A 403 is also what Netlify sends when the account has used its
        # monthly credits. Blaming the token sent people to the wrong fix.
        raise PublishError(
            f"Netlify refused to {action}: {reason}. The account's monthly "
            "credits are used up; deploys resume when the allowance resets, "
            "or when credits are added in Netlify. See PUBLISH_MIN_INTERVAL_HOURS."
        )
    if response.status_code in (401, 403):
        raise PublishError(
            f"Netlify refused the token while trying to {action}"
            + (f" ({reason})" if reason else "")
            + ". Check NETLIFY_API_TOKEN in .env."
        )
    if response.status_code >= 400:
        raise PublishError(
            f"Netlify returned HTTP {response.status_code} while trying to {action}"
            + (f": {reason}" if reason else "")
        )
    try:
        return response.json()
    except ValueError as exc:
        raise PublishError(f"Netlify sent an unreadable reply while trying to {action}") from exc


def deploy(token: str, site_id: str, payload: bytes, timeout: float) -> dict:
    """Upload a zipped site and wait until Netlify reports it live.

    Args:
        token: Netlify personal access token.
        site_id: The Netlify site id.
        payload: The zipped site.
        timeout: Per-request timeout in seconds.

    Returns:
        The final deploy object from Netlify.

    Raises:
        PublishError: If the upload fails or the deploy errors or never
            finishes.
    """
    try:
        response = requests.post(
            f"{_API}/sites/{site_id}/deploys",
            headers={**_headers(token), "Content-Type": "application/zip"},
            data=payload,
            timeout=max(timeout, 120),
        )
    except requests.RequestException as exc:
        raise PublishError(f"Could not reach Netlify: {exc}") from exc
    deployment = _check(response, "upload the site")
    deploy_id = deployment.get("id", "")

    waited = 0
    while deployment.get("state") not in ("ready", "error"):
        if waited >= _DEPLOY_WAIT_SECONDS:
            raise PublishError(f"Deploy {deploy_id} did not finish in time")
        time.sleep(_POLL_SECONDS)
        waited += _POLL_SECONDS
        try:
            response = requests.get(
                f"{_API}/deploys/{deploy_id}", headers=_headers(token), timeout=timeout
            )
        except requests.RequestException as exc:
            raise PublishError(f"Could not reach Netlify: {exc}") from exc
        deployment = _check(response, "check the deploy")

    if deployment.get("state") == "error":
        raise PublishError(
            f"Netlify could not process deploy {deploy_id}: "
            f"{deployment.get('error_message') or 'no reason given'}"
        )
    return deployment


_REPO_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")
_PAGES_WORK_DIR: Final[Path] = Path(__file__).resolve().parents[1] / "runs" / "pages-publish"
_GIT_TIMEOUT_SECONDS: Final[int] = 10 * 60
#: Author of the automatic site commits in the GitHub Pages repository. They
#: hold generated files only, never project work.
_PAGES_AUTHOR: Final[tuple[str, str]] = ("DIPT site publisher", "noreply@dipt.invalid")


def pages_build_env(repo: str) -> dict[str, str]:
    """The website build variables for a GitHub Pages repository.

    A repository named ``<owner>.github.io`` is served at the root; any other
    is served from ``/<repo>/``, so the site is built with that sub-folder.

    Args:
        repo: ``owner/repo``.

    Returns:
        The variables :func:`build_site` passes to the build.
    """
    owner, name = repo.split("/", 1)
    base = "" if name.lower() == f"{owner.lower()}.github.io" else f"/{name}"
    return {"NEXT_PUBLIC_BASE_PATH": base, "NEXT_PUBLIC_FEEDBACK_REPO": repo}


def pages_url(repo: str) -> str:
    """The address GitHub Pages serves ``owner/repo`` at."""
    owner, name = repo.split("/", 1)
    host = f"https://{owner.lower()}.github.io"
    return host + ("/" if name.lower() == f"{owner.lower()}.github.io" else f"/{name}/")


def _git_env(token: str) -> dict[str, str]:
    """Environment for git: never prompt, and use the token if there is one.

    The token goes in through environment variables, not the command line, so
    it does not appear in the process list or in an error message.
    """
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="never")
    if token:
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        env.update(
            GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0="http.https://github.com/.extraheader",
            GIT_CONFIG_VALUE_0=f"AUTHORIZATION: basic {basic}",
        )
    return env


def _git(args: list[str], cwd: Path, env: dict[str, str], secret: str = "") -> str:
    """Run one git command and return its output.

    Raises:
        PublishError: If git fails; the message never contains ``secret``.
    """
    git = shutil.which("git")
    if not git:
        raise PublishError("git was not found. Install Git for Windows to publish to GitHub Pages.")
    try:
        result = subprocess.run(  # noqa: S603 - fixed git commands, no shell
            [git, *args],
            cwd=cwd,
            env=env,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=_GIT_TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise PublishError(f"git {args[0]} did not finish in time") from exc
    if result.returncode != 0:
        tail = (result.stderr or result.stdout or "")[-1500:]
        if secret:
            tail = tail.replace(secret, "***")
        raise PublishError(f"git {args[0]} failed: {tail.strip()}")
    return result.stdout.strip()


def push_to_github_pages(
    repo: str,
    branch: str,
    token: str = "",
    out_dir: Path = _OUT_DIR,
    work_dir: Path = _PAGES_WORK_DIR,
    remote: str | None = None,
) -> tuple[str, int]:
    """Push the built site to a GitHub Pages repository as a single commit.

    Each publish replaces the branch with one new commit holding only the
    current site, so the repository never accumulates months of generated
    files. The working copy is kept between publishes, so git sends only the
    files that changed.

    Args:
        repo: ``owner/repo``.
        branch: The branch GitHub Pages serves.
        token: Optional access token; empty uses this machine's git login.
        out_dir: The built site.
        work_dir: Where the working copy is kept.
        remote: The repository address; defaults to ``repo`` on GitHub. Tests
            pass a local repository.

    Returns:
        The new commit id and the number of files published.

    Raises:
        PublishError: If the repository name is malformed, there is nothing to
            publish, or git fails.
    """
    if not _REPO_RE.match(repo) or not re.fullmatch(r"[A-Za-z0-9._/-]+", branch):
        raise PublishError(f"'{repo}' / '{branch}' is not a valid repository and branch")
    if not (out_dir / "index.html").exists():
        raise PublishError(f"Nothing to publish in {out_dir}")

    env = _git_env(token)
    work_dir.mkdir(parents=True, exist_ok=True)
    if not (work_dir / ".git").exists():
        _git(["init", "-q"], work_dir, env)
    remote = remote or f"https://github.com/{repo}.git"
    remotes = _git(["remote"], work_dir, env).split()
    if "origin" in remotes:
        _git(["remote", "set-url", "origin", remote], work_dir, env)
    else:
        _git(["remote", "add", "origin", remote], work_dir, env)

    for child in work_dir.iterdir():
        if child.name == ".git":
            continue
        if child.is_dir():
            shutil.rmtree(child)
        else:
            child.unlink()
    shutil.copytree(out_dir, work_dir, dirs_exist_ok=True)
    # Without this GitHub Pages runs Jekyll, which drops the _next folder.
    (work_dir / ".nojekyll").write_text("", encoding="utf-8")
    files = sum(1 for path in work_dir.rglob("*") if path.is_file() and ".git" not in path.parts)

    name, email = _PAGES_AUTHOR
    _git(["symbolic-ref", "HEAD", "refs/heads/dipt-publish"], work_dir, env)
    _git(["add", "-A"], work_dir, env)
    _git(
        ["-c", f"user.name={name}", "-c", f"user.email={email}",
         "commit", "-q", "-m", f"Publish site {time.strftime('%Y-%m-%d %H:%M')}"],
        work_dir,
        env,
    )
    _git(["branch", "-M", "dipt-publish", branch], work_dir, env)
    _git(["push", "--force", "-q", "origin", f"{branch}:{branch}"], work_dir, env, secret=token)
    commit = _git(["rev-parse", "HEAD"], work_dir, env)
    # Drop earlier publishes from the working copy; the remote keeps only the new one.
    _git(["reflog", "expire", "--expire=now", "--all"], work_dir, env)
    _git(["gc", "--prune=now", "--quiet"], work_dir, env)
    return commit, files


def publish(settings: Settings, build: bool = True) -> PublishResult:
    """Build the site and publish it to GitHub Pages or Netlify.

    GitHub Pages is used when ``GITHUB_PAGES_REPO`` is set. Otherwise the site
    goes to Netlify, or publishing is skipped if Netlify is not configured.

    Args:
        settings: Application settings with the host's details.
        build: Whether to rebuild before uploading.

    Returns:
        A :class:`PublishResult`.

    Raises:
        PublishError: If configured but the build or the upload fails.
    """
    pages_repo = (settings.github_pages_repo or "").strip()
    if pages_repo:
        if not _REPO_RE.match(pages_repo):
            raise PublishError(f"GITHUB_PAGES_REPO '{pages_repo}' is not owner/repo")
        if build:
            build_site(pages_build_env(pages_repo))
        commit, count = push_to_github_pages(
            pages_repo,
            (settings.github_pages_branch or "main").strip(),
            (settings.github_pages_token or "").strip(),
        )
        url = pages_url(pages_repo)
        logger.info("Published %d files to %s (commit %s)", count, url, commit[:8])
        return PublishResult(deploy_id=commit, url=url, files=count)

    token = (settings.netlify_api_token or "").strip()
    site_id = (settings.netlify_site_id or "").strip()
    if not token or not site_id:
        logger.info("Netlify is not configured on this machine; not publishing.")
        return PublishResult(skipped=True)

    if build:
        build_site()
    payload, count = zip_site()
    deployment = deploy(token, site_id, payload, settings.http_timeout_seconds)
    url = deployment.get("ssl_url") or deployment.get("url") or ""
    logger.info("Published %d files to %s", count, url)
    return PublishResult(deploy_id=deployment.get("id", ""), url=url, files=count)


def create_site(token: str, name: str, timeout: float) -> dict:
    """Create an empty Netlify site, for first-time setup.

    Args:
        token: Netlify personal access token.
        name: Requested site name; it becomes ``<name>.netlify.app``.
        timeout: Request timeout in seconds.

    Returns:
        The new site object, including its ``id``.

    Raises:
        PublishError: If Netlify refuses, for example because the name is
            taken.
    """
    try:
        response = requests.post(
            f"{_API}/sites", headers=_headers(token), json={"name": name}, timeout=timeout
        )
    except requests.RequestException as exc:
        raise PublishError(f"Could not reach Netlify: {exc}") from exc
    if response.status_code == 422:
        raise PublishError(f"The site name '{name}' is taken or not allowed; try another.")
    return _check(response, "create the site")


def main(argv: list[str] | None = None) -> int:
    """CLI entry point.

    Args:
        argv: Argument list, defaulting to :data:`sys.argv`.

    Returns:
        A process exit code.
    """
    parser = argparse.ArgumentParser(description="Build the website and publish it to GitHub Pages or Netlify.")
    parser.add_argument("--no-build", action="store_true", help="Upload the existing build.")
    parser.add_argument(
        "--create-site",
        metavar="NAME",
        help="Create a new Netlify site called NAME and print its id, then stop.",
    )
    args = parser.parse_args(argv)

    configure_logging()
    settings = get_settings()

    try:
        if args.create_site:
            token = (settings.netlify_api_token or "").strip()
            if not token:
                logger.error("Set NETLIFY_API_TOKEN in .env first.")
                return 1
            site = create_site(token, args.create_site, settings.http_timeout_seconds)
            print(f"Created {site.get('ssl_url') or site.get('url')}")
            print(f"Add this line to .env:  NETLIFY_SITE_ID={site.get('id')}")
            print(f"And set:                SITE_BASE_URL={site.get('ssl_url') or site.get('url')}")
            return 0

        result = publish(settings, build=not args.no_build)
    except (PublishError, subprocess.TimeoutExpired) as exc:
        logger.error("Publishing failed: %s", exc)
        return 1

    if result.skipped:
        logger.warning("Set NETLIFY_API_TOKEN and NETLIFY_SITE_ID in .env to publish.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
