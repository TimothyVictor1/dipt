"""Compare candidate models on the Software Engineering selection decision.

The review asked for the selection to use "the model that performs best for
it". This script is how that claim gets earned rather than asserted: it runs
each candidate model through the production
:class:`~dipt.agents.selection_agent.SelectionAgent` over the same sample of
real papers and reports what each one decided, how long it took, and how often
they agreed.

On ground truth, and being honest about it
------------------------------------------

Without expert labels there is no accuracy to report, and inventing labels
would make the comparison worthless. So this script reports two things it can
honestly measure:

* the grade distribution each model produces, which exposes a model that
  grades everything the same way, and
* pairwise agreement between models, which exposes a model that is an outlier.

If ``eval/selection_gold.csv`` has its ``gold_class`` column filled in by a
human, accuracy and a confusion matrix are reported as well, and that becomes
the deciding measure. ``--write-gold`` creates that file from real papers with
the column left empty, ready to be filled in.

Agreement is not correctness. Four models can agree and all be wrong. It is
reported because a lone dissenter is worth looking at, not because consensus
proves anything.

Usage, from the project root:

    python -m scripts.eval_selection --write-gold --sample 20
    python -m scripts.eval_selection --sample 20
    python -m scripts.eval_selection --gold     # once the labels are filled in
    python -m scripts.eval_selection --sample 25 --models qwen3.6:35b-a3b,gemma3:27b

Each model is loaded in turn, one at a time, because the machine runs a single
large model at a time. Expect roughly 5 to 20 seconds per paper per model once
a model is warm, plus a cold load of up to a few minutes per model.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import logging
import random
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Final

from dipt.agents.llm_client import OllamaClient
from dipt.agents.selection_agent import SelectionAgent
from dipt.config import get_settings
from dipt.database.connection import ConnectionPool
from dipt.database.repository import PaperRepository
from dipt.exceptions import DIPTError
from dipt.logging_config import configure_logging
from dipt.models.schemas import PaperStatus, RelevanceClass

logger = logging.getLogger(__name__)

_GOLD_PATH: Final[Path] = Path("eval") / "selection_gold.csv"

#: Candidates span four vendors on purpose. A selection checker that shares a
#: model family with the gate it reviews shares the blind spots of the thing it
#: is checking, which is the same reason QA does not share a family with the
#: summariser.
_DEFAULT_MODELS: Final[tuple[str, ...]] = (
    "qwen3.6:35b-a3b",
    "gemma3:27b",
    "mistral-small:latest",
    "llama3.1:70b",
)

_GOLD_FIELDS: Final[tuple[str, ...]] = (
    "paper_id",
    "title",
    "gold_class",
    "notes",
)


def _load_sample(repo: PaperRepository, sample: int, seed: int) -> list[dict]:
    """Return a random sample of parsed papers.

    Sampling randomly rather than taking the first N matters more than it
    looks. The queue is ordered by source and then by id, so the first few
    papers are all recent arXiv cs.SE submissions, which are almost all
    genuinely Software Engineering. On a sample with no negatives in it, a
    classifier that answered "core_se" to everything would score perfectly,
    which is the exact failure this comparison exists to detect.

    The seed is fixed so a re-run compares models over the same papers.

    Args:
        repo: Repository to read from.
        sample: How many papers to take.
        seed: Seed for the draw.

    Returns:
        Paper row dicts, ordered by id for stable reporting.
    """
    pool = repo.fetch_papers_by_status([PaperStatus.PARSED])
    if len(pool) <= sample:
        return pool
    # Not a security decision: a seeded draw is wanted here precisely
    # because it must be reproducible across runs.
    drawn = random.Random(seed).sample(pool, sample)  # noqa: S311
    return sorted(drawn, key=lambda paper: paper["id"])


def gold_paper_ids(path: Path = _GOLD_PATH) -> list[int]:
    """Return every paper id listed in the gold file, labelled or not.

    Args:
        path: The gold file.

    Returns:
        The ids in file order; empty when the file is absent.
    """
    if not path.exists():
        return []
    ids: list[int] = []
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                ids.append(int(row["paper_id"]))
            except (ValueError, KeyError):
                continue
    return ids


def _load_gold_papers(repo: PaperRepository, path: Path = _GOLD_PATH) -> list[dict]:
    """Return the papers listed in the gold file, whatever their status now.

    The random sample is drawn from papers waiting at ``parsed``, and that pool
    changes every time the pipeline runs. Labels are written against fixed
    papers, so a scored comparison must grade exactly those papers.

    Args:
        repo: Repository to read from.
        path: The gold file.

    Returns:
        Paper row dicts, ordered by id.
    """
    wanted = set(gold_paper_ids(path))
    if not wanted:
        return []
    rows = repo.fetch_papers_by_status(list(PaperStatus))
    return sorted(
        (row for row in rows if row["id"] in wanted), key=lambda paper: paper["id"]
    )


def write_gold_template(papers: list[dict], path: Path = _GOLD_PATH) -> Path:
    """Write a gold-label template with the judgement column left empty.

    Refuses to overwrite a file that already holds labels: those are a
    person's work and cannot be regenerated.

    Args:
        papers: Papers to list in the template.
        path: Where to write it.

    Returns:
        The path written.

    Raises:
        FileExistsError: If ``path`` already contains filled-in labels.
    """
    if read_gold(path):
        raise FileExistsError(
            f"{path} already has labels filled in; move it aside to write a new one"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(_GOLD_FIELDS))
        writer.writeheader()
        for paper in papers:
            writer.writerow(
                {
                    "paper_id": paper["id"],
                    "title": paper["title"],
                    "gold_class": "",
                    "notes": "",
                }
            )
    return path


def read_gold(path: Path = _GOLD_PATH) -> dict[int, RelevanceClass]:
    """Read filled-in gold labels, ignoring blank and unrecognised rows.

    Args:
        path: The gold file.

    Returns:
        A mapping of paper id to labelled grade. Empty when the file is
        absent or nothing has been filled in yet.
    """
    if not path.exists():
        return {}

    labels: dict[int, RelevanceClass] = {}
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            raw = (row.get("gold_class") or "").strip().lower()
            if not raw:
                continue
            try:
                labels[int(row["paper_id"])] = RelevanceClass(raw)
            except (ValueError, KeyError):
                logger.warning(
                    "Ignoring gold row with unusable values: %r", row
                )
    return labels


def run_model(
    model: str,
    papers: list[dict],
    repo: PaperRepository,
    client: OllamaClient,
) -> tuple[dict[int, RelevanceClass | None], list[float]]:
    """Grade every paper with one model.

    Args:
        model: Model tag to use.
        papers: Papers to grade.
        repo: Repository, required by the agent's constructor. Decisions are
            not persisted here: this is a comparison, not a production run.
        client: Shared LLM client.

    Returns:
        A pair of (paper id to grade or ``None``, per-paper seconds).
    """
    agent = SelectionAgent(client=client, repository=repo, model=model)
    grades: dict[int, RelevanceClass | None] = {}
    timings: list[float] = []

    for index, paper in enumerate(papers, start=1):
        started = time.monotonic()
        decision = agent.classify(paper)
        elapsed = time.monotonic() - started
        timings.append(elapsed)
        grades[paper["id"]] = (
            decision.relevance_class if decision is not None else None
        )
        logger.info(
            "  [%d/%d] %s -> %s (%.0fs)",
            index,
            len(papers),
            paper["id"],
            grades[paper["id"]].value if grades[paper["id"]] else "UNUSABLE",
            elapsed,
        )
    return grades, timings


def _report_distributions(
    results: dict[str, dict[int, RelevanceClass | None]],
    timings: dict[str, list[float]],
) -> None:
    """Print each model's grade distribution and speed."""
    print("\nGrade distribution per model")
    print("-" * 78)
    header = f"{'model':<24}" + "".join(
        f"{grade.value:>13}" for grade in RelevanceClass
    ) + f"{'unusable':>10}{'s/paper':>9}"
    print(header)
    for model, grades in results.items():
        counts = Counter(g.value if g else "unusable" for g in grades.values())
        row = f"{model:<24}"
        row += "".join(f"{counts.get(g.value, 0):>13}" for g in RelevanceClass)
        row += f"{counts.get('unusable', 0):>10}"
        row += f"{statistics.median(timings[model]):>9.1f}"
        print(row)


def _report_agreement(
    results: dict[str, dict[int, RelevanceClass | None]],
) -> None:
    """Print pairwise agreement, over papers both models could grade."""
    models = list(results)
    if len(models) < 2:
        return

    print("\nPairwise agreement (papers both models graded)")
    print("-" * 78)
    for left, right in itertools.combinations(models, 2):
        shared = [
            paper_id
            for paper_id in results[left]
            if results[left][paper_id] and results[right].get(paper_id)
        ]
        if not shared:
            print(f"  {left} vs {right}: no comparable papers")
            continue
        same = sum(
            1
            for paper_id in shared
            if results[left][paper_id] == results[right][paper_id]
        )
        print(
            f"  {left:<22} vs {right:<22} "
            f"{same}/{len(shared)} ({100 * same / len(shared):.0f}%)"
        )
    print(
        "\n  Agreement is not correctness. Models can agree and all be wrong."
    )


def _report_against_gold(
    results: dict[str, dict[int, RelevanceClass | None]],
    gold: dict[int, RelevanceClass],
) -> None:
    """Print accuracy and a confusion matrix against human labels."""
    print(f"\nAccuracy against {len(gold)} human labels")
    print("-" * 78)
    for model, grades in results.items():
        scored = [
            (gold[pid], grades[pid])
            for pid in gold
            if grades.get(pid) is not None
        ]
        if not scored:
            print(f"  {model:<24} no labelled papers were graded")
            continue
        correct = sum(1 for expected, got in scored if expected == got)
        print(
            f"  {model:<24} {correct}/{len(scored)} "
            f"({100 * correct / len(scored):.0f}%)"
        )
        confusion = Counter(
            (expected.value, got.value)
            for expected, got in scored
            if expected != got
        )
        for (expected, got), count in confusion.most_common(4):
            print(f"      labelled {expected:<12} graded {got:<12} x{count}")


def main(argv: list[str] | None = None) -> int:
    """Entry point.

    Args:
        argv: Argument list, defaulting to :data:`sys.argv`.

    Returns:
        A process exit code.
    """
    parser = argparse.ArgumentParser(
        description=(
            "Compare candidate models on the Software Engineering selection "
            "decision over the same sample of real papers."
        )
    )
    parser.add_argument(
        "--sample",
        type=int,
        default=5,
        help="Papers to grade. Keep this small while iterating. Default: 5.",
    )
    parser.add_argument(
        "--models",
        default=",".join(_DEFAULT_MODELS),
        help="Comma-separated model tags to compare.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=20260101,
        help="Seed for the random sample, so re-runs compare the same papers.",
    )
    parser.add_argument(
        "--write-gold",
        action="store_true",
        help=(
            "Write eval/selection_gold.csv from the sample with the "
            "gold_class column empty, then exit without calling any model."
        ),
    )
    parser.add_argument(
        "--gold",
        action="store_true",
        help=(
            "Grade exactly the papers listed in eval/selection_gold.csv instead "
            "of a random sample. Use this once the labels are filled in."
        ),
    )
    args = parser.parse_args(argv)

    if args.sample <= 0:
        parser.error("--sample must be a positive integer")
    if args.gold and args.write_gold:
        parser.error("--gold and --write-gold cannot be combined")

    configure_logging()
    settings = get_settings()

    try:
        pool = ConnectionPool(settings)
        repo = PaperRepository(pool)
        if args.gold:
            papers = _load_gold_papers(repo)
        else:
            papers = _load_sample(repo, args.sample, args.seed)
    except DIPTError as exc:
        logger.error("Could not load a sample: %s", exc)
        return 1

    if not papers:
        if args.gold:
            logger.error("None of the papers in %s were found.", _GOLD_PATH)
        else:
            logger.error("No parsed papers are available to evaluate.")
        return 1

    if args.write_gold:
        try:
            path = write_gold_template(papers)
        except FileExistsError as exc:
            logger.error("%s", exc)
            return 1
        print(f"\nWrote {path} with {len(papers)} papers.")
        print(
            "Fill in gold_class with one of: "
            + ", ".join(grade.value for grade in RelevanceClass)
        )
        print("Then run with --gold to score the models against it.")
        return 0

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    if not models:
        parser.error("--models listed no usable model tags")

    client = OllamaClient(host=settings.ollama_base_url)
    results: dict[str, dict[int, RelevanceClass | None]] = {}
    timings: dict[str, list[float]] = {}

    for model in models:
        logger.info("Evaluating %s over %d papers", model, len(papers))
        grades, elapsed = run_model(model, papers, repo, client)
        results[model] = grades
        timings[model] = elapsed

    _report_distributions(results, timings)
    _report_agreement(results)

    gold = read_gold()
    if gold:
        _report_against_gold(results, gold)
    else:
        print(
            f"\nNo human labels found in {_GOLD_PATH}. Distribution and "
            "agreement are reported above; accuracy needs those labels."
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
