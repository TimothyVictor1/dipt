"""Validate the industrial relevance score against people: Krippendorff's alpha.

The relevance score is reproducible, but nobody has shown it agrees with
expert judgement. This is that check. Two people score the same 40 papers on
the same 1 to 10 scale, without seeing the model's score, and this script
reports:

- **alpha between the people**: how much two experts agree. This is the
  ceiling; a model cannot be expected to agree with people better than they
  agree with each other.
- **alpha between the people's mean and the model**: the headline number.
- **Spearman's rank correlation**, people's mean against the model, because a
  ranking can be right even when the numbers are offset.

Krippendorff's alpha uses the interval metric. By the usual reading, 0.8 or
more is reliable, 0.667 to 0.8 allows tentative conclusions, and below 0.667
the scores should not be relied on.

Usage::

    python -m scripts.eval_relevance --write-gold     # once, to make the file
    python -m scripts.eval_relevance                  # once people have scored

The file is ``eval/relevance_gold.csv``. Fill in ``rater_1`` and ``rater_2``
(1 to 10, decimals allowed) for each paper; read the paper itself or its
detailed summary on the website, not DIPT's score. ``--write-gold`` refuses
to overwrite a file that already has scores in it.
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from itertools import permutations
from pathlib import Path
from typing import Final

from dipt.config import get_settings
from dipt.database.connection import ConnectionPool
from dipt.database.repository import PaperRepository
from dipt.exceptions import DIPTError

GOLD_PATH: Final[Path] = Path("eval") / "relevance_gold.csv"
FIELDS: Final[tuple[str, ...]] = ("paper_id", "title", "page", "rater_1", "rater_2", "notes")
_SITE: Final[str] = "https://dipt-serl.netlify.app/papers/{id}/"
_SEED: Final[int] = 20260101


def krippendorff_interval(units: list[list[float]]) -> float | None:
    """Return Krippendorff's alpha with the interval metric.

    Args:
        units: One list of values per paper, one value per rater. Papers with
            fewer than two values are not pairable and are ignored.

    Returns:
        Alpha, or ``None`` when there is no variation to measure against.
    """
    pairable = [u for u in units if len(u) >= 2]
    values = [v for u in pairable for v in u]
    n = len(values)
    if n < 2:
        return None
    observed = sum(
        sum((a - b) ** 2 for a, b in permutations(u, 2)) / (len(u) - 1) for u in pairable
    ) / n
    expected = sum((a - b) ** 2 for a, b in permutations(values, 2)) / (n * (n - 1))
    if expected == 0:
        return None
    return 1 - observed / expected


def spearman(x: list[float], y: list[float]) -> float | None:
    """Return Spearman's rank correlation, with average ranks for ties."""
    if len(x) < 3:
        return None

    def ranks(values: list[float]) -> list[float]:
        order = sorted(range(len(values)), key=lambda i: values[i])
        out = [0.0] * len(values)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
                j += 1
            for k in range(i, j + 1):
                out[order[k]] = (i + j) / 2 + 1
            i = j + 1
        return out

    rx, ry = ranks(x), ranks(y)
    mx, my = sum(rx) / len(rx), sum(ry) / len(ry)
    cov = sum((a - mx) * (b - my) for a, b in zip(rx, ry, strict=True))
    vx = sum((a - mx) ** 2 for a in rx)
    vy = sum((b - my) ** 2 for b in ry)
    if vx == 0 or vy == 0:
        return None
    return cov / (vx * vy) ** 0.5


def read_gold(path: Path = GOLD_PATH) -> dict[int, list[float]]:
    """Return ``{paper_id: [scores]}`` for every row with at least one score."""
    out: dict[int, list[float]] = {}
    if not path.exists():
        return out
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            scores = []
            for column in ("rater_1", "rater_2"):
                raw = (row.get(column) or "").strip().replace(",", ".")
                if raw:
                    try:
                        value = float(raw)
                    except ValueError:
                        continue
                    if 1 <= value <= 10:
                        scores.append(value)
            if scores:
                out[int(row["paper_id"])] = scores
    return out


def sample_papers(rows: list[dict], size: int = 40, seed: int = _SEED) -> list[dict]:
    """Draw a sample spread across the model's score range.

    Stratified by the model's score so the check covers low, middle and high
    scores rather than mostly the crowded middle.

    Args:
        rows: Approved papers with ``id``, ``title`` and ``relevance_score``.
        size: How many to draw.
        seed: Random seed, so the draw can be repeated.

    Returns:
        The sample, ordered by paper id (not by score, which would hint at it).
    """
    rng = random.Random(seed)  # noqa: S311 - a reproducible sample, not security
    bands: dict[int, list[dict]] = {}
    for row in rows:
        bands.setdefault(int(float(row["relevance_score"])), []).append(row)
    for band in bands.values():
        rng.shuffle(band)
    picked: list[dict] = []
    while len(picked) < min(size, len(rows)):
        for key in sorted(bands):
            if bands[key] and len(picked) < size:
                picked.append(bands[key].pop())
    return sorted(picked, key=lambda r: r["id"])


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write-gold", action="store_true", help="Create the file to score.")
    parser.add_argument("--size", type=int, default=40)
    args = parser.parse_args(argv)

    try:
        pool = ConnectionPool(get_settings())
    except DIPTError as exc:
        print(f"Could not start: {exc}")
        return 1
    repo = PaperRepository(pool)
    try:
        scores = repo.approved_relevance_scores()
    finally:
        pool.close()

    if args.write_gold:
        if read_gold():
            print(f"{GOLD_PATH} already has scores in it; not overwriting.")
            return 1
        GOLD_PATH.parent.mkdir(exist_ok=True)
        with GOLD_PATH.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(FIELDS))
            writer.writeheader()
            for row in sample_papers(scores, args.size):
                writer.writerow(
                    {"paper_id": row["id"], "title": row["title"],
                     "page": _SITE.format(id=row["id"]), "rater_1": "", "rater_2": "", "notes": ""}
                )
        print(f"Wrote {GOLD_PATH} with {min(args.size, len(scores))} papers.")
        return 0

    gold = read_gold()
    if not gold:
        print(f"No scores in {GOLD_PATH} yet. Fill in rater_1 and rater_2 first.")
        return 1
    model = {row["id"]: float(row["relevance_score"]) for row in scores}
    both = [s for s in gold.values() if len(s) == 2]
    people = [(pid, sum(s) / len(s)) for pid, s in gold.items() if pid in model]

    between_people = krippendorff_interval(both)
    with_model = krippendorff_interval([[mean, model[pid]] for pid, mean in people])
    rho = spearman([m for _, m in people], [model[pid] for pid, _ in people])

    def fmt(value: float | None) -> str:
        return "n/a" if value is None else f"{value:.3f}"

    print(f"Papers scored: {len(gold)} ({len(both)} by both raters)")
    print(f"Krippendorff's alpha, rater 1 against rater 2: {fmt(between_people)}")
    print(f"Krippendorff's alpha, raters' mean against DIPT: {fmt(with_model)}")
    print(f"Spearman's rho, raters' mean against DIPT: {fmt(rho)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
