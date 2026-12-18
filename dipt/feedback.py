"""Reader feedback: validation, and import from the public website.

Feedback arrives two ways. Operators type it into the dashboard, and readers
leave it on the public website, where Netlify Forms stores it because the
research machine is deliberately not reachable from the internet. Both paths
end in ``dipt_app.paper_feedback`` and both go through :func:`clean_feedback`
first, so there is exactly one definition of what acceptable feedback is.

Everything in a feedback record is written by a stranger. It is validated and
stripped here, and any model that later reads it is told to treat it as data.
Nothing in this module ever calls a model.

Importing from Netlify needs two settings in ``.env``: ``NETLIFY_API_TOKEN``,
a personal access token, and ``NETLIFY_SITE_ID``. Without them the import is
skipped, not failed, so a machine that has not been connected to Netlify yet
runs its cycle normally.
"""

from __future__ import annotations

import html
import logging
import re
import unicodedata
from dataclasses import dataclass
from typing import Final

import requests

from dipt.exceptions import DIPTError

logger = logging.getLogger(__name__)

#: Ratings a reader can choose. Must match the website form and the CHECK
#: constraint on paper_feedback.rating.
RATINGS: Final[frozenset[str]] = frozenset(
    {"relevant", "not_relevant", "summary_wrong", "score_wrong", "other"}
)

MAX_COMMENT_CHARS: Final[int] = 2000
MAX_NAME_CHARS: Final[int] = 100

#: The form name used on the website. Netlify keys submissions by it.
NETLIFY_FORM_NAME: Final[str] = "paper-feedback"

_NETLIFY_API: Final[str] = "https://api.netlify.com/api/v1"
_PAGE_SIZE: Final[int] = 100
#: Safety bound on pagination, far above any realistic backlog.
_MAX_PAGES: Final[int] = 50

_TAG_RE: Final[re.Pattern[str]] = re.compile(r"<[^>]{0,500}>")
#: Spaces, tabs and no-break spaces, written as escapes so they are visible.
_SPACE_RE: Final[re.Pattern[str]] = re.compile(r"[ \t\u00a0]+")
_BLANK_LINES_RE: Final[re.Pattern[str]] = re.compile(r"\n{3,}")


class FeedbackRejected(DIPTError):
    """Raised when a feedback record cannot be accepted."""


@dataclass(frozen=True)
class CleanFeedback:
    """Feedback that has passed validation and is safe to store.

    Attributes:
        paper_id: The paper it is about.
        rating: One of :data:`RATINGS`.
        comment: Plain text, stripped of markup and control characters.
        submitter_name: Optional, plain text.
    """

    paper_id: int
    rating: str
    comment: str
    submitter_name: str | None


def _plain_text(value: object, limit: int) -> str:
    """Reduce untrusted input to bounded plain text.

    Unescapes entities before stripping tags, so ``&lt;script&gt;`` cannot
    survive as a tag, then removes control characters other than newlines,
    collapses runs of whitespace, and truncates.

    Args:
        value: The raw value.
        limit: Maximum characters to keep.

    Returns:
        The cleaned text.
    """
    text = html.unescape(str(value or ""))
    text = _TAG_RE.sub(" ", text)
    text = "".join(
        ch
        for ch in text
        if ch in "\n\t" or unicodedata.category(ch)[0] != "C"
    )
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _SPACE_RE.sub(" ", text)
    text = _BLANK_LINES_RE.sub("\n\n", text)
    return text.strip()[:limit].strip()


def clean_feedback(
    paper_id: object,
    rating: object,
    comment: object,
    submitter_name: object = None,
) -> CleanFeedback:
    """Validate and clean one feedback record.

    Args:
        paper_id: Paper id, as submitted.
        rating: Rating, as submitted.
        comment: Free text, as submitted.
        submitter_name: Optional name, as submitted.

    Returns:
        The cleaned record.

    Raises:
        FeedbackRejected: If the paper id is not a positive integer or the
            rating is not recognised. A rating with no comment is accepted:
            "this should not be in the list" needs no further words.
    """
    try:
        pid = int(str(paper_id).strip())
    except (TypeError, ValueError) as exc:
        raise FeedbackRejected(f"paper id {paper_id!r} is not a number") from exc
    if pid <= 0:
        raise FeedbackRejected(f"paper id {pid} is not valid")

    cleaned_rating = str(rating or "").strip().lower()
    if cleaned_rating not in RATINGS:
        raise FeedbackRejected(f"rating {rating!r} is not recognised")

    cleaned_comment = _plain_text(comment, MAX_COMMENT_CHARS)
    name = _plain_text(submitter_name, MAX_NAME_CHARS) or None

    return CleanFeedback(
        paper_id=pid,
        rating=cleaned_rating,
        comment=cleaned_comment,
        submitter_name=name,
    )


@dataclass
class ImportSummary:
    """Counts from one import run.

    Attributes:
        fetched: Submissions read from Netlify.
        imported: New records stored.
        duplicates: Submissions already imported on an earlier run.
        rejected: Submissions that failed validation or named an unknown paper.
        skipped: ``True`` when Netlify is not configured on this machine.
    """

    fetched: int = 0
    imported: int = 0
    duplicates: int = 0
    rejected: int = 0
    skipped: bool = False


def fetch_netlify_submissions(
    token: str,
    site_id: str,
    timeout: float,
) -> list[dict]:
    """Read every submission to the paper feedback form.

    Args:
        token: Netlify personal access token.
        site_id: The Netlify site id.
        timeout: Per-request timeout in seconds.

    Returns:
        Raw submission objects from the Netlify API.

    Raises:
        DIPTError: If the API cannot be reached or refuses the request.
    """
    headers = {"Authorization": f"Bearer {token}"}
    url = f"{_NETLIFY_API}/sites/{site_id}/submissions"
    submissions: list[dict] = []

    for page in range(1, _MAX_PAGES + 1):
        try:
            response = requests.get(
                url,
                headers=headers,
                params={"page": page, "per_page": _PAGE_SIZE},
                timeout=timeout,
            )
        except requests.RequestException as exc:
            raise DIPTError(f"Could not reach Netlify: {exc}") from exc

        if response.status_code in (401, 403):
            raise DIPTError(
                "Netlify refused the token. Check NETLIFY_API_TOKEN in .env."
            )
        if response.status_code != 200:
            raise DIPTError(f"Netlify returned HTTP {response.status_code}")

        try:
            batch = response.json()
        except ValueError as exc:
            raise DIPTError("Netlify returned a response that is not JSON") from exc

        if not isinstance(batch, list) or not batch:
            break
        submissions.extend(
            item
            for item in batch
            if isinstance(item, dict) and item.get("form_name") == NETLIFY_FORM_NAME
        )
        if len(batch) < _PAGE_SIZE:
            break

    return submissions


def import_from_netlify(repo, settings) -> ImportSummary:
    """Pull new website feedback into the database.

    Submissions are never deleted from Netlify by this import; removing them
    there is a decision for the site owner.

    Args:
        repo: The repository.
        settings: Application settings carrying the Netlify credentials.

    Returns:
        An :class:`ImportSummary`.

    Raises:
        DIPTError: If Netlify is configured but cannot be read.
    """
    summary = ImportSummary()
    token = (settings.netlify_api_token or "").strip()
    site_id = (settings.netlify_site_id or "").strip()
    if not token or not site_id:
        logger.info(
            "Netlify is not configured on this machine; skipping the "
            "website feedback import."
        )
        summary.skipped = True
        return summary

    submissions = fetch_netlify_submissions(
        token, site_id, settings.http_timeout_seconds
    )
    summary.fetched = len(submissions)
    known = repo.known_paper_ids()

    for submission in submissions:
        external_id = str(submission.get("id") or "").strip()[:64]
        data = submission.get("data") or {}
        # The honeypot field is invisible to people. Anything in it means a bot.
        if not external_id or (data.get("bot-field") or "").strip():
            summary.rejected += 1
            continue
        try:
            record = clean_feedback(
                data.get("paper_id"),
                data.get("rating"),
                data.get("comment"),
                data.get("name"),
            )
        except FeedbackRejected as exc:
            logger.info("Rejected website feedback %s: %s", external_id, exc)
            summary.rejected += 1
            continue
        if record.paper_id not in known:
            logger.info(
                "Rejected website feedback %s: unknown paper %d",
                external_id,
                record.paper_id,
            )
            summary.rejected += 1
            continue

        stored = repo.save_feedback(record, source="public", external_id=external_id)
        if stored is None:
            summary.duplicates += 1
        else:
            summary.imported += 1

    logger.info(
        "Website feedback: fetched=%d imported=%d duplicates=%d rejected=%d",
        summary.fetched,
        summary.imported,
        summary.duplicates,
        summary.rejected,
    )
    return summary


# ── Feedback filed as GitHub issues (site on GitHub Pages) ───────────────────

_GITHUB_API: Final[str] = "https://api.github.com"
#: The lines the website writes into a new issue; see website/components/FeedbackForm.js.
_PAPER_LINE: Final[re.Pattern[str]] = re.compile(r"^[ \t]*Paper:[ \t]*(\d{1,10})[ \t]*$", re.MULTILINE)
_ABOUT_LINE: Final[re.Pattern[str]] = re.compile(r"^[ \t]*About:[ \t]*([A-Za-z_]{1,40})[ \t]*$", re.MULTILINE)
_COMMENT_LINE: Final[re.Pattern[str]] = re.compile(r"^[ \t]*Comment:[ \t]*$", re.MULTILINE)


def parse_issue(issue: dict) -> tuple[str, str, str] | None:
    """Read the paper, rating and comment out of a feedback issue.

    Args:
        issue: An issue object from the GitHub API. Its text was written by a
            stranger and is returned as data, to be cleaned by
            :func:`clean_feedback`.

    Returns:
        ``(paper_id, rating, comment)``, or ``None`` if the issue is not
        feedback from the website (it has no ``Paper:`` line).
    """
    body = str(issue.get("body") or "")
    paper = _PAPER_LINE.search(body)
    if not paper:
        return None
    about = _ABOUT_LINE.search(body)
    marker = _COMMENT_LINE.search(body)
    comment = body[marker.end():] if marker else ""
    return paper.group(1), (about.group(1) if about else "other"), comment


def fetch_github_issues(repo: str, token: str, timeout: float) -> list[dict]:
    """Read every issue in the site's repository, open or closed.

    Args:
        repo: ``owner/repo``.
        token: Optional token; a public repository can be read without one.
        timeout: Per-request timeout in seconds.

    Returns:
        Issue objects, without pull requests.

    Raises:
        DIPTError: If GitHub cannot be reached or refuses the request.
    """
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "dipt-feedback-import"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    issues: list[dict] = []
    for page in range(1, _MAX_PAGES + 1):
        try:
            response = requests.get(
                f"{_GITHUB_API}/repos/{repo}/issues",
                headers=headers,
                params={"state": "all", "per_page": _PAGE_SIZE, "page": page},
                timeout=timeout,
            )
        except requests.RequestException as exc:
            raise DIPTError(f"Could not reach GitHub: {exc}") from exc
        if response.status_code != 200:
            raise DIPTError(f"GitHub returned HTTP {response.status_code} for {repo}'s issues")
        try:
            batch = response.json()
        except ValueError as exc:
            raise DIPTError("GitHub returned a response that is not JSON") from exc
        if not isinstance(batch, list) or not batch:
            break
        issues.extend(i for i in batch if isinstance(i, dict) and "pull_request" not in i)
        if len(batch) < _PAGE_SIZE:
            break
    return issues


def import_from_github(repo, settings) -> ImportSummary:
    """Pull feedback filed as issues in the GitHub Pages repository.

    Issues are never closed, edited or commented on by this import; GitHub is
    only read.

    Args:
        repo: The repository (database).
        settings: Application settings naming ``GITHUB_PAGES_REPO``.

    Returns:
        An :class:`ImportSummary`; ``skipped`` when GitHub Pages is not used.

    Raises:
        DIPTError: If GitHub is configured but cannot be read.
    """
    summary = ImportSummary()
    site_repo = (settings.github_pages_repo or "").strip()
    if not site_repo:
        summary.skipped = True
        return summary

    issues = fetch_github_issues(
        site_repo, (settings.github_pages_token or "").strip(), settings.http_timeout_seconds
    )
    known = repo.known_paper_ids()
    for issue in issues:
        parsed = parse_issue(issue)
        if parsed is None:
            continue
        summary.fetched += 1
        external_id = f"gh-{issue.get('number')}"
        login = (issue.get("user") or {}).get("login")
        try:
            record = clean_feedback(*parsed, login)
        except FeedbackRejected as exc:
            logger.info("Rejected GitHub feedback %s: %s", external_id, exc)
            summary.rejected += 1
            continue
        if record.paper_id not in known:
            logger.info("Rejected GitHub feedback %s: unknown paper %d", external_id, record.paper_id)
            summary.rejected += 1
            continue
        stored = repo.save_feedback(record, source="public", external_id=external_id)
        if stored is None:
            summary.duplicates += 1
        else:
            summary.imported += 1

    logger.info(
        "GitHub feedback: fetched=%d imported=%d duplicates=%d rejected=%d",
        summary.fetched,
        summary.imported,
        summary.duplicates,
        summary.rejected,
    )
    return summary
