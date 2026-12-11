"""Estimates for working through a batch, from measured speed.

A batch is a large set of papers ingested at once and then processed over
days. The estimate here answers "when will this batch be done" from what the
machine has actually measured in ``dipt_app.stage_runs``, never from a guess:
a stage that has not been measured yet makes the estimate incomplete, and the
estimate says so rather than inventing a number.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

#: The stages a paper still has to pass, given its current status.
REMAINING_STAGES: Final[dict[str, tuple[str, ...]]] = {
    "fetched": ("parse", "select", "categorise", "summarise", "score", "qa", "trl"),
    "parsed": ("select", "categorise", "summarise", "score", "qa", "trl"),
    "no_pdf": ("select", "categorise", "summarise", "score", "qa", "trl"),
    "selected": ("categorise", "summarise", "score", "qa", "trl"),
    "categorised": ("summarise", "score", "qa", "trl"),
    "summarised": ("score", "qa", "trl"),
    "scored": ("qa", "trl"),
}

#: Statuses at which a paper needs no further processing.
FINISHED: Final[frozenset[str]] = frozenset(
    {"approved", "excluded", "rejected", "no_text", "duplicate"}
)


@dataclass(frozen=True)
class Estimate:
    """How much of a batch is left, and how long it should take.

    Attributes:
        remaining_papers: Papers not yet finished.
        seconds: Estimated model seconds left, over the measured stages.
        unmeasured_stages: Stages still to run that have no measurement yet,
            so ``seconds`` leaves them out.
    """

    remaining_papers: int
    seconds: float
    unmeasured_stages: tuple[str, ...]

    @property
    def complete(self) -> bool:
        """Whether every remaining stage was measured."""
        return not self.unmeasured_stages


def estimate(by_status: dict[str, int], seconds_per_paper: dict[str, float]) -> Estimate:
    """Estimate the work left in a batch.

    This counts processing time only. Rest periods between cycles and time
    spent waiting for the next scheduled cycle come on top.

    Args:
        by_status: Papers in the batch counted by status.
        seconds_per_paper: Measured median seconds per paper for each stage.

    Returns:
        An :class:`Estimate`.
    """
    remaining = 0
    seconds = 0.0
    unmeasured: set[str] = set()
    for status, count in by_status.items():
        if status in FINISHED or count <= 0:
            continue
        stages = REMAINING_STAGES.get(status, ())
        if not stages:
            continue
        remaining += count
        for stage in stages:
            if stage in seconds_per_paper:
                seconds += count * seconds_per_paper[stage]
            else:
                unmeasured.add(stage)
    return Estimate(
        remaining_papers=remaining,
        seconds=seconds,
        unmeasured_stages=tuple(sorted(unmeasured)),
    )


def describe(est: Estimate) -> str:
    """Render an estimate as one plain-English line.

    Args:
        est: The estimate.

    Returns:
        A sentence suitable for the dashboard.
    """
    if est.remaining_papers == 0:
        return "Finished: every paper in this batch has been processed."
    hours = est.seconds / 3600
    when = f"about {hours:.1f} hours of processing" if hours >= 1 else (
        f"about {est.seconds / 60:.0f} minutes of processing"
    )
    text = f"{est.remaining_papers} papers left, {when}"
    if est.unmeasured_stages:
        text += (
            ", not counting "
            + ", ".join(est.unmeasured_stages)
            + ", which have not been timed on this machine yet"
        )
    return text + "."
