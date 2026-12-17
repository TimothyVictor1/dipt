"""Build the public website and upload it to Netlify.

The site's data changes on the research machine every cycle. Rather than
pushing commits to GitHub for Netlify to rebuild, which would need GitHub write
credentials on the machine and fill the project history with automatic
commits, the machine builds the static site itself and uploads it through
Netlify's deploy API.

Each production deploy costs Netlify credits, and the free plan allows about
20 a month, so scheduled cycles publish at most every
``PUBLISH_MIN_INTERVAL_HOURS`` (48 by default; see ``dipt.scheduler``). Running
this module by hand always publishes.

It needs Node.js 22 on the machine and two settings in ``.env``:
``NETLIFY_API_TOKEN`` and ``NETLIFY_SITE_ID``. Without them publishing is
skipped, not failed.

Usage, from the project root:

    python -m dipt.site_publish                    # build and deploy
    python -m dipt.site_publish --no-build         # deploy the existing build
    python -m dipt.site_publish --create-site NAME # one-off: create the site

Security headers for an uploaded deploy come from ``website/public/_headers``;
``netlify.toml`` only applies to deploys Netlify builds from Git.
"""

from __future__ import annotations

import argparse
import io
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


def _npm() -> str:
    """Return the npm executable, or raise if Node.js is not installed."""
    found = shutil.which("npm") or shutil.which("npm.cmd")
    if found:
        return found
    for candidate in _NPM_FALLBACKS:
        if candidate.exists():
            return str(candidate)
    raise PublishError("npm was not found. Install Node.js 22 to publish the site.")


def build_site() -> None:
    """Install the locked dependencies if needed, then build the static site.

    Raises:
        PublishError: If either step fails.
    """
    npm = _npm()
    # The build runs `node` itself, so Node's folder must be on PATH even when
    # it was found through a fallback location rather than through PATH.
    env = dict(os.environ)
    env["PATH"] = str(Path(npm).parent) + os.pathsep + env.get("PATH", "")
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


def publish(settings: Settings, build: bool = True) -> PublishResult:
    """Build the site and deploy it, or skip if Netlify is not configured.

    Args:
        settings: Application settings with the Netlify credentials.
        build: Whether to rebuild before uploading.

    Returns:
        A :class:`PublishResult`.

    Raises:
        PublishError: If configured but the build or the deploy fails.
    """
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
    parser = argparse.ArgumentParser(description="Build the website and deploy it to Netlify.")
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
