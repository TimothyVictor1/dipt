"""Mark papers already stored twice, usually a preprint and its journal version.

New duplicates are refused at insert time (see
:meth:`PaperRepository.insert_paper`). This script finds the ones stored
before that rule existed.

In each group of papers with the same normalised title, the copy that has
progressed furthest through the pipeline is kept, so no completed model work
is thrown away; on a tie the oldest copy is kept. Every other copy moves to
status ``duplicate``. Nothing is deleted, and only the status column changes.

Usage, from the project root:

    python -m scripts.mark_duplicates --dry-run    # show what would change
    python -m scripts.mark_duplicates              # apply it
"""

from __future__ import annotations

import argparse
import logging
import sys
from typing import Final

from dipt.config import get_settings
from dipt.database.connection import ConnectionPool
from dipt.database.repository import PaperRepository, normalise_title
from dipt.exceptions import DIPTError
from dipt.logging_config import configure_logging
from dipt.models.schemas import PaperStatus

logger = logging.getLogger(__name__)

#: How far along each status is. A higher rank holds more finished work.
_PROGRESS: Final[dict[str, int]] = {
    "approved": 9,
    "scored": 8,
    "summarised": 7,
    "categorised": 6,
    "selected": 5,
    "parsed": 4,
    "no_pdf": 3,
    "fetched": 2,
    "excluded": 1,
    "rejected": 1,
    "no_text": 1,
}

_MIN_TITLE_CHARS: Final[int] = 20


def plan(rows: list[tuple[int, str, str]]) -> list[tuple[int, int]]:
    """Decide which papers are duplicates of which.

    Args:
        rows: ``(id, title, status)`` for every paper.

    Returns:
        ``(duplicate_id, kept_id)`` pairs. Papers already marked duplicate are
        ignored.
    """
    groups: dict[str, list[tuple[int, str]]] = {}
    for paper_id, title, status in rows:
        if status == PaperStatus.DUPLICATE.value:
            continue
        key = normalise_title(title)
        if len(key) < _MIN_TITLE_CHARS:
            continue
        groups.setdefault(key, []).append((paper_id, status))

    pairs: list[tuple[int, int]] = []
    for members in groups.values():
        if len(members) < 2:
            continue
        keeper = max(members, key=lambda m: (_PROGRESS.get(m[1], 0), -m[0]))
        pairs.extend((m[0], keeper[0]) for m in members if m[0] != keeper[0])
    return sorted(pairs)


def main(argv: list[str] | None = None) -> int:
    """Entry point.

    Args:
        argv: Argument list, defaulting to :data:`sys.argv`.

    Returns:
        A process exit code.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="Change nothing.")
    args = parser.parse_args(argv)

    configure_logging()
    pool = None
    try:
        pool = ConnectionPool(get_settings())
        repo = PaperRepository(pool)
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT id, title, status FROM papers")
                rows = cur.fetchall()
        pairs = plan(rows)
        titles = {paper_id: title for paper_id, title, _ in rows}
        for duplicate, kept in pairs:
            logger.info(
                "%s paper %d as a duplicate of %d: %s",
                "would mark" if args.dry_run else "marking",
                duplicate,
                kept,
                titles[duplicate][:70],
            )
            if not args.dry_run:
                repo.update_status(duplicate, PaperStatus.DUPLICATE)
    except DIPTError as exc:
        logger.error("Could not mark duplicates: %s", exc)
        return 1
    finally:
        if pool is not None:
            pool.close()

    logger.info("%d duplicate(s) %s.", len(pairs), "found" if args.dry_run else "marked")
    return 0


if __name__ == "__main__":
    sys.exit(main())
