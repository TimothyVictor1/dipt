"""Check that every number in detailed summaries appears in the paper's text.

A cheap, repeatable guard against an invented result: a number in the
one-page summary that is nowhere in the paper is listed for a person to look
at. It does not show that a number is attached to the right claim; read a
few summaries against their papers for that (see docs/SUMMARIES.md).

Usage::

    python -m scripts.check_detailed_summaries            # every published paper
    python -m scripts.check_detailed_summaries --ids 953,1076
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from dipt.config import get_settings
from dipt.database.connection import ConnectionPool
from dipt.database.repository import PaperRepository
from dipt.exceptions import DIPTError
from dipt.models.schemas import PaperStatus

_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)?%?")


def numbers_not_in_text(summary: str, text: str) -> list[str]:
    """Return the numbers in ``summary`` that do not occur in ``text``.

    A number is matched with or without a percent sign, with a comma or a
    point as the decimal mark, and with or without a leading zero.

    Args:
        summary: The detailed summary.
        text: The paper's extracted text.

    Returns:
        The unmatched numbers, sorted.
    """
    flat = re.sub(r"\s+", " ", text)
    # PDF extraction often splits a thousands separator: "50, 354".
    flat = re.sub(r"(\d), (\d{3})\b", r"\1,\2", flat)
    missing = []
    for number in sorted(set(_NUMBER.findall(summary))):
        bare = number.rstrip("%")
        variants = {bare, bare.replace(".", ","), bare.replace(",", "")}
        if bare.startswith("0."):
            variants.add(bare[1:])
        if number.endswith("%"):
            # A percentage is often a ratio in the paper: 92.86% from 0.9286.
            try:
                ratio = float(bare.replace(",", "")) / 100
            except ValueError:
                ratio = None
            if ratio is not None and ratio < 1:
                variants.add(f"{ratio:.4f}".rstrip("0").rstrip("."))
        if not any(v in flat for v in variants):
            missing.append(number)
    return missing


def main(argv: list[str] | None = None) -> int:
    """CLI entry point.

    Args:
        argv: Arguments, defaulting to ``sys.argv``.

    Returns:
        ``0`` if every number was found, ``1`` otherwise.
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ids", help="Comma-separated paper ids.")
    args = parser.parse_args(argv)

    try:
        pool = ConnectionPool(get_settings())
    except DIPTError as exc:
        print(f"Could not start: {exc}")
        return 1
    repo = PaperRepository(pool)
    try:
        detailed = repo.latest_detailed_summaries()
        papers = repo.fetch_papers_by_status(list(PaperStatus))
    finally:
        pool.close()

    wanted = {int(i) for i in args.ids.split(",")} if args.ids else None
    checked = flagged = 0
    for paper in papers:
        pid = paper["id"]
        if pid not in detailed or (wanted and pid not in wanted):
            continue
        if not wanted and paper["status"] != PaperStatus.APPROVED.value:
            continue
        path = Path(paper["full_text_path"] or "")
        if not path.is_file():
            continue
        body = "\n".join(part["text"] for part in detailed[pid]["parts"])
        missing = numbers_not_in_text(body, path.read_text(encoding="utf-8", errors="replace"))
        checked += 1
        if missing:
            flagged += 1
            print(f"paper {pid}: not in the text: {', '.join(missing)}")
    print(f"{checked} summaries checked, {flagged} with a number not found in the paper")
    return 1 if flagged else 0


if __name__ == "__main__":
    sys.exit(main())
