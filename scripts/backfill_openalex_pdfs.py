"""Recover PDF links for OpenAlex papers that were stored without one.

The OpenAlex fetcher used to read ``primary_location.pdf_url`` only. For a
hybrid journal that field describes the paywalled version of record and is very
often empty, so 127 of 214 fetched journal papers were stored with no link at
all and settled at ``no_pdf`` permanently. The parser cannot retry what it has
no address for, which is why the ISSN-verified journal source had never
produced a single approved paper.

:func:`dipt.sources.openalex._best_pdf_url` now falls back to
``best_oa_location.pdf_url`` and then ``open_access.oa_url``. That fixes new
fetches. This script repairs the papers already in the database: it asks
OpenAlex again for each affected work, stores any link it finds, and moves the
paper back to ``fetched`` so the next parse run picks it up.

It only ever writes ``pdf_url`` and ``status``. Nothing extracted or judged
about a paper is touched, and a paper for which no link can be found is left
exactly as it was.

Usage, from the project root:

    python -m scripts.backfill_openalex_pdfs --limit 5 --dry-run   # inspect
    python -m scripts.backfill_openalex_pdfs --limit 5             # a few
    python -m scripts.backfill_openalex_pdfs                       # all of them

Some recovered links point at a publisher landing page rather than a PDF. That
is safe: the parser verifies the ``%PDF`` magic bytes before trusting a
download, so such a paper simply returns to ``no_pdf``.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from typing import Final

import requests

from dipt.config import get_settings
from dipt.database.connection import ConnectionPool
from dipt.database.repository import PaperRepository
from dipt.exceptions import DIPTError
from dipt.logging_config import configure_logging
from dipt.models.schemas import PaperStatus
from dipt.sources.openalex import _best_pdf_url

logger = logging.getLogger(__name__)

_API_URL: Final[str] = "https://api.openalex.org/works"

#: OpenAlex accepts a pipe-joined list of ids in one filter. 50 keeps the URL
#: comfortably short while cutting 127 lookups down to three requests.
_BATCH_SIZE: Final[int] = 50

_REQUEST_DELAY_SECONDS: Final[float] = 1.0

_SELECT: Final[str] = (
    "id,primary_location,best_oa_location,open_access,locations"
)


def _short_id(source_id: str) -> str:
    """Return the bare OpenAlex work id from a full OpenAlex URL.

    Args:
        source_id: A value such as ``https://openalex.org/W123``.

    Returns:
        The trailing identifier, for example ``W123``.
    """
    return source_id.rsplit("/", 1)[-1]


def _lookup_batch(
    short_ids: list[str],
    contact_email: str,
    timeout: float,
) -> dict[str, str]:
    """Ask OpenAlex for the best PDF link for each of ``short_ids``.

    Args:
        short_ids: Bare OpenAlex work ids.
        contact_email: Passed as ``mailto`` so the request is well behaved.
        timeout: Per-request timeout in seconds.

    Returns:
        A mapping of work id to recovered link. Works OpenAlex did not return,
        and works with no usable link, are simply absent.
    """
    params = {
        "filter": "ids.openalex:" + "|".join(short_ids),
        "per_page": len(short_ids),
        "mailto": contact_email,
        "select": _SELECT,
    }
    try:
        response = requests.get(_API_URL, params=params, timeout=timeout)
    except requests.RequestException as exc:
        logger.warning("OpenAlex lookup failed for a batch: %s", exc)
        return {}

    if response.status_code != 200:
        logger.warning("OpenAlex returned HTTP %d for a batch", response.status_code)
        return {}

    try:
        results = response.json().get("results", [])
    except ValueError as exc:
        logger.warning("OpenAlex returned unparseable JSON: %s", exc)
        return {}

    # Results come back in arbitrary order, so map them by id rather than
    # pairing them positionally with the request.
    recovered: dict[str, str] = {}
    for work in results:
        work_id = _short_id(work.get("id") or "")
        url = _best_pdf_url(work)
        if work_id and url:
            recovered[work_id] = url
    return recovered


def backfill(
    repo: PaperRepository,
    contact_email: str,
    timeout: float,
    limit: int | None,
    dry_run: bool,
) -> tuple[int, int]:
    """Recover and store PDF links for OpenAlex papers that lack one.

    Args:
        repo: Repository used for both the query and the updates.
        contact_email: Passed to OpenAlex as ``mailto``.
        timeout: Per-request timeout in seconds.
        limit: Maximum number of papers to consider, or ``None`` for all.
        dry_run: When true, report what would change and write nothing.

    Returns:
        A pair of (papers considered, papers updated).
    """
    candidates = repo.fetch_papers_missing_pdf_url("openalex", limit=limit)
    if not candidates:
        logger.info("No OpenAlex papers are missing a PDF link.")
        return 0, 0

    logger.info("Considering %d OpenAlex papers with no PDF link.", len(candidates))

    by_short_id = {_short_id(row["source_id"]): row for row in candidates}
    short_ids = list(by_short_id)
    updated = 0
    unmapped = 0

    for start in range(0, len(short_ids), _BATCH_SIZE):
        batch = short_ids[start : start + _BATCH_SIZE]
        if start:
            time.sleep(_REQUEST_DELAY_SECONDS)
        recovered = _lookup_batch(batch, contact_email, timeout)
        logger.info(
            "Batch %d-%d: %d of %d works yielded a link.",
            start + 1,
            start + len(batch),
            len(recovered),
            len(batch),
        )

        for short_id, url in recovered.items():
            # OpenAlex merges duplicate records, and a lookup by a superseded
            # id answers with the canonical one. That reply cannot be mapped
            # back to the paper we asked about, so it is skipped rather than
            # guessed at: the paper keeps its current state and is simply not
            # recovered.
            row = by_short_id.get(short_id)
            if row is None:
                logger.debug(
                    "OpenAlex answered with unrequested work %s; skipping.",
                    short_id,
                )
                unmapped += 1
                continue
            if dry_run:
                logger.info(
                    "would update paper %s: %s -> %s",
                    row["id"],
                    row["title"][:60],
                    url,
                )
            else:
                repo.set_pdf_url_and_status(row["id"], url, PaperStatus.FETCHED)
            updated += 1

    if unmapped:
        logger.info(
            "%d replies named a merged record and could not be mapped back.",
            unmapped,
        )
    return len(candidates), updated


def main(argv: list[str] | None = None) -> int:
    """Entry point.

    Args:
        argv: Argument list, defaulting to :data:`sys.argv`.

    Returns:
        A process exit code.
    """
    parser = argparse.ArgumentParser(
        description=(
            "Recover PDF links for OpenAlex papers stored without one, and "
            "return them to 'fetched' so the parser retries them."
        )
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Consider at most this many papers. Default: all of them.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report what would change without writing anything.",
    )
    args = parser.parse_args(argv)

    if args.limit is not None and args.limit <= 0:
        parser.error("--limit must be a positive integer")

    configure_logging()
    settings = get_settings()

    try:
        pool = ConnectionPool(settings)
        repo = PaperRepository(pool)
        considered, updated = backfill(
            repo,
            contact_email=settings.contact_email,
            timeout=settings.http_timeout_seconds,
            limit=args.limit,
            dry_run=args.dry_run,
        )
    except DIPTError as exc:
        logger.error("Backfill failed: %s", exc)
        return 1

    verb = "would be updated" if args.dry_run else "updated"
    logger.info("Done. %d considered, %d %s.", considered, updated, verb)
    return 0


if __name__ == "__main__":
    sys.exit(main())
