"""Export the corpus to the static-site data files.

The public site (``website/``) is a static Next.js + Fuse.js build with no
server and no database access. This module is the bridge: it reads PostgreSQL
and writes the files the site consumes at build time:

* ``website/data/papers.json``     - every paper that has a summary, whatever
                                     stage it has reached, with its four-part
                                     summary, both scores, its selection grade
                                     and its review state.
* ``website/data/excluded.json``   - papers the selection agent excluded, with
                                     the recorded reason, so the selection can
                                     be judged and not only its output.
* ``website/data/stats.json``      - corpus counts, summary coverage, and the
                                     comparison between the two scores.
* ``website/data/categories.json`` - categories present, with counts.
* ``website/public/rss.xml``       - an RSS 2.0 feed of approved papers.

Run it after any stage that changes what the site shows (the scheduler does
this at the end of every cycle). Netlify rebuilds the site whenever these files
change in the repository.

Entry point:

    python -m dipt.site_export
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from email.utils import format_datetime
from pathlib import Path
from typing import Final
from xml.sax.saxutils import escape

from dipt import share_store
from dipt.config import Settings, get_settings
from dipt.database.connection import ConnectionPool
from dipt.database.repository import PaperRepository
from dipt.exceptions import DIPTError
from dipt.logging_config import configure_logging

logger = logging.getLogger(__name__)

_SITE_DIR: Final[Path] = Path(__file__).resolve().parents[1] / "website"
_RSS_ITEM_LIMIT: Final[int] = 50

#: Below this many papers with both scores, a correlation is reported but
#: labelled indicative. It is never presented as a finding.
_MIN_PAIRS_FOR_A_FINDING: Final[int] = 30

#: How far apart the two normalised scores must be for a paper to be listed as
#: a disagreement worth a human look.
_DISAGREEMENT_GAP: Final[float] = 0.35

# Headers written by :meth:`PaperSummary.to_text`, in order.
_SUMMARY_HEADERS: Final[tuple[tuple[str, str], ...]] = (
    ("research_problem", "Research Problem:"),
    ("methodology", "Methodology:"),
    ("key_findings", "Key Findings:"),
    ("industrial_implications", "Industrial Implications:"),
)


def _slugify(name: str) -> str:
    """Return a URL-safe slug for a category name.

    Args:
        name: The category name.

    Returns:
        A lower-case, hyphen-separated slug.
    """
    out = [ch.lower() if ch.isalnum() else "-" for ch in name.strip()]
    slug = "".join(out)
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug.strip("-") or "uncategorised"


def _split_summary(summary_text: str) -> dict[str, str]:
    """Parse the stored plain-text summary back into its four sections.

    Args:
        summary_text: The headed text produced by ``PaperSummary.to_text``.

    Returns:
        A dict keyed by section name. Missing sections map to an empty string.
    """
    sections = {key: "" for key, _ in _SUMMARY_HEADERS}
    if not summary_text:
        return sections

    remainder = summary_text
    positions: list[tuple[str, int]] = []
    for key, header in _SUMMARY_HEADERS:
        idx = remainder.find(header)
        if idx != -1:
            positions.append((key, idx))

    positions.sort(key=lambda pair: pair[1])
    for order, (key, start) in enumerate(positions):
        header = dict(_SUMMARY_HEADERS)[key]
        text_start = start + len(header)
        end = (
            positions[order + 1][1]
            if order + 1 < len(positions)
            else len(remainder)
        )
        sections[key] = remainder[text_start:end].strip()
    return sections


def _original_url(row: dict) -> str:
    """Return the best link to the original paper.

    Args:
        row: A repository row.

    Returns:
        A DOI link where there is a DOI, otherwise the source's own page,
        otherwise the PDF, otherwise an empty string.
    """
    doi = (row.get("doi") or "").strip()
    if doi:
        return f"https://doi.org/{doi}"
    for key in ("source_id", "pdf_url"):
        value = (row.get(key) or "").strip()
        if value.startswith(("https://", "http://")):
            return value
    return ""


def _review_state(row: dict) -> str:
    """Return where a paper stands, in terms a reader can act on.

    Args:
        row: A repository row.

    Returns:
        ``approved``, ``flagged`` (QA raised an issue it could not fix), or
        ``in_review`` (summarised but not yet through scoring and QA).
    """
    if row["status"] == "approved":
        return "approved"
    if row.get("open_flags"):
        return "flagged"
    return "in_review"


def _paper_payload(row: dict) -> dict:
    """Shape one repository row into the site's paper record.

    Args:
        row: A row from :meth:`PaperRepository.list_published_papers`.

    Returns:
        The JSON-serialisable paper record.
    """
    coverage = row.get("summary_coverage")
    return {
        "id": row["id"],
        "title": row["title"],
        "abstract": row["abstract"],
        "authors": row["authors"],
        "doi": row["doi"],
        "url": _original_url(row),
        "source": row["source"],
        "published_date": row["published_date"],
        "review_state": _review_state(row),
        "score": row["relevance_score"],
        "score_rationale": row["score_rationale"],
        "trl": row.get("trl"),
        "trl_evidence": row.get("trl_evidence") or "",
        "trl_rubric": row.get("rubric_version") or "",
        "relevance_class": row.get("relevance_class"),
        "se_extent": row.get("se_extent"),
        "se_topics": row.get("se_topics") or [],
        "selection_reason": row.get("selection_reason") or "",
        "summary_strategy": row.get("summary_strategy"),
        "summary_coverage": round(coverage, 3) if coverage is not None else None,
        "summary_text": row["summary"],
        "summary": _split_summary(row["summary"]),
        "categories": row["categories"],
        "category_slugs": [_slugify(c) for c in row["categories"]],
        "share_post": share_store.get(row["id"]) or "",
    }


def _detailed_payload(detailed: dict[int, dict], published: set[int]) -> dict:
    """Shape the detailed summaries of published papers for the site.

    Args:
        detailed: From :meth:`PaperRepository.latest_detailed_summaries`.
        published: Ids of the papers the site lists.

    Returns:
        ``{"<paper id>": {"parts", "word_count", "coverage"}}``.
    """
    out: dict[str, dict] = {}
    for paper_id, row in sorted(detailed.items()):
        if paper_id not in published:
            continue
        total = row["chars_total"]
        out[str(paper_id)] = {
            "parts": [
                {"heading": part["heading"], "text": part["text"]}
                for part in row["parts"]
            ],
            "word_count": row["word_count"],
            "coverage": round(min(row["chars_read"] / total, 1.0), 3) if total else None,
        }
    return out


def _excluded_payload(row: dict) -> dict:
    """Shape one excluded paper for the selection page.

    Args:
        row: A row from :meth:`PaperRepository.list_excluded_papers`.

    Returns:
        The JSON-serialisable record.
    """
    return {
        "id": row["id"],
        "title": row["title"],
        "abstract": row["abstract"],
        "authors": row["authors"],
        "source": row["source"],
        "url": _original_url(row),
        "published_date": row["published_date"],
        "relevance_class": row["relevance_class"],
        "se_extent": row["se_extent"],
        "se_topics": row["se_topics"],
        "reason": row["reason"] or "",
        "confidence": row["confidence"],
        "model": row["model"],
        "decided_at": row["decided_at"],
    }


def _ranks(values: list[float]) -> list[float]:
    """Return average ranks, so tied values share a rank.

    Args:
        values: The values to rank.

    Returns:
        Ranks starting at 1, in the input order.
    """
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    position = 0
    while position < len(order):
        end = position
        while end + 1 < len(order) and values[order[end + 1]] == values[order[position]]:
            end += 1
        average = (position + end) / 2 + 1
        for k in range(position, end + 1):
            ranks[order[k]] = average
        position = end + 1
    return ranks


def spearman(xs: list[float], ys: list[float]) -> float | None:
    """Return Spearman's rank correlation, or ``None`` if it is undefined.

    Rank correlation rather than Pearson, because neither scale is interval:
    the step from TRL 4 to 5 is not the same size as from 8 to 9, and the
    relevance score was never calibrated.

    Args:
        xs: First variable.
        ys: Second variable, paired with ``xs``.

    Returns:
        The coefficient in ``[-1, 1]``, or ``None`` for fewer than three
        pairs or a constant variable.
    """
    if len(xs) != len(ys) or len(xs) < 3:
        return None
    rx, ry = _ranks(xs), _ranks(ys)
    n = len(xs)
    mean_x, mean_y = sum(rx) / n, sum(ry) / n
    cov = sum((a - mean_x) * (b - mean_y) for a, b in zip(rx, ry, strict=True))
    var_x = sum((a - mean_x) ** 2 for a in rx)
    var_y = sum((b - mean_y) ** 2 for b in ry)
    if var_x == 0 or var_y == 0:
        return None
    return cov / (var_x * var_y) ** 0.5


def _build_stats(papers: list[dict], excluded: list[dict], generated: datetime) -> dict:
    """Assemble corpus figures and the two-score comparison.

    Args:
        papers: Shaped paper records.
        excluded: Shaped excluded records.
        generated: Export time.

    Returns:
        The JSON-serialisable statistics document.
    """
    pairs = [
        (paper["score"], paper["trl"], paper)
        for paper in papers
        if paper["score"] is not None and paper["trl"] is not None
    ]
    rho = spearman([p[0] for p in pairs], [p[1] for p in pairs])
    disagreements = [
        {
            "id": paper["id"],
            "title": paper["title"],
            "score": score,
            "trl": trl,
        }
        for score, trl, paper in sorted(
            pairs,
            key=lambda item: -abs(item[0] / 10 - item[1] / 9),
        )
        if abs(score / 10 - trl / 9) >= _DISAGREEMENT_GAP
    ][:15]

    coverages = [
        paper["summary_coverage"]
        for paper in papers
        if paper["summary_coverage"] is not None
    ]
    states: dict[str, int] = {}
    for paper in papers:
        states[paper["review_state"]] = states.get(paper["review_state"], 0) + 1
    classes: dict[str, int] = {}
    for paper in papers:
        if paper["relevance_class"]:
            classes[paper["relevance_class"]] = classes.get(paper["relevance_class"], 0) + 1

    return {
        "generated_at": generated.isoformat(),
        "papers": len(papers),
        "excluded": len(excluded),
        "review_states": states,
        "relevance_classes": classes,
        "summary_coverage": {
            "measured": len(coverages),
            "median": sorted(coverages)[len(coverages) // 2] if coverages else None,
        },
        "two_scores": {
            "pairs": len(pairs),
            "spearman": round(rho, 3) if rho is not None else None,
            "indicative_only": len(pairs) < _MIN_PAIRS_FOR_A_FINDING,
            "points": [
                {"id": paper["id"], "score": score, "trl": trl}
                for score, trl, paper in pairs
            ],
            "disagreements": disagreements,
        },
    }


def _build_categories(papers: list[dict]) -> list[dict]:
    """Aggregate the category facet from the exported papers.

    Args:
        papers: The shaped paper records.

    Returns:
        A list of ``{"name", "slug", "count"}`` dicts, most populous first.
    """
    counts: dict[str, int] = {}
    for paper in papers:
        for name in paper["categories"]:
            counts[name] = counts.get(name, 0) + 1
    return [
        {"name": name, "slug": _slugify(name), "count": count}
        for name, count in sorted(
            counts.items(), key=lambda kv: (-kv[1], kv[0])
        )
    ]


def _render_rss(papers: list[dict], settings: Settings, generated: datetime) -> str:
    """Render an RSS 2.0 feed for the most recent approved papers.

    Args:
        papers: The shaped paper records (already score-ordered).
        settings: Application settings supplying the site URL and title.
        generated: The feed build time.

    Returns:
        The XML document as a string.
    """
    base = settings.site_base_url.rstrip("/")
    items: list[str] = []
    for paper in papers[:_RSS_ITEM_LIMIT]:
        link = f"{base}/papers/{paper['id']}"
        summary = paper["summary"].get("industrial_implications") or paper[
            "abstract"
        ]
        pub = ""
        if paper["published_date"]:
            try:
                pub_dt = datetime.fromisoformat(paper["published_date"]).replace(
                    tzinfo=UTC
                )
                pub = f"<pubDate>{format_datetime(pub_dt)}</pubDate>"
            except ValueError:
                pub = ""
        items.append(
            "    <item>\n"
            f"      <title>{escape(paper['title'])}</title>\n"
            f"      <link>{escape(link)}</link>\n"
            f'      <guid isPermaLink="true">{escape(link)}</guid>\n'
            f"      <description>{escape(summary)}</description>\n"
            + (f"      {pub}\n" if pub else "")
            + "    </item>"
        )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0">\n'
        "  <channel>\n"
        f"    <title>{escape(settings.site_title)}</title>\n"
        f"    <link>{escape(base)}</link>\n"
        "    <description>Newly approved Software Engineering research, "
        "summarised and scored for industrial relevance.</description>\n"
        f"    <lastBuildDate>{format_datetime(generated)}</lastBuildDate>\n"
        + "\n".join(items)
        + "\n  </channel>\n</rss>\n"
    )


def _write_json(path: Path, payload: object) -> None:
    """Write JSON atomically, so a build never reads a half-written file.

    Args:
        path: Destination.
        payload: JSON-serialisable data.
    """
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    temporary.replace(path)


def export_site_data(repo: PaperRepository, settings: Settings) -> int:
    """Write every site data file.

    Args:
        repo: The repository to read from.
        settings: Application settings.

    Returns:
        The number of papers exported.

    Raises:
        DIPTError: If the database read fails.
        OSError: If a file cannot be written.
    """
    papers = [_paper_payload(row) for row in repo.list_published_papers()]
    excluded = [_excluded_payload(row) for row in repo.list_excluded_papers()]
    approved = [paper for paper in papers if paper["review_state"] == "approved"]
    categories = _build_categories(papers)
    generated = datetime.now(UTC)

    data_dir = _SITE_DIR / "data"
    public_dir = _SITE_DIR / "public"
    data_dir.mkdir(parents=True, exist_ok=True)
    public_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        "generated_at": generated.isoformat(),
        "count": len(papers),
        "papers": papers,
    }
    _write_json(data_dir / "papers.json", payload)
    _write_json(
        data_dir / "excluded.json",
        {"generated_at": generated.isoformat(), "count": len(excluded),
         "papers": excluded},
    )
    _write_json(data_dir / "stats.json", _build_stats(papers, excluded, generated))
    # Kept out of papers.json, which every listing page inlines: only a
    # paper's own page needs its one-page summary.
    _write_json(
        data_dir / "detailed.json",
        _detailed_payload(repo.latest_detailed_summaries(), {p["id"] for p in papers}),
    )
    _write_json(data_dir / "categories.json", categories)
    (public_dir / "rss.xml").write_text(
        _render_rss(approved, settings, generated), encoding="utf-8"
    )

    logger.info(
        "Site export: %d paper(s) (%d approved), %d excluded, "
        "%d categor(y|ies) -> %s",
        len(papers),
        len(approved),
        len(excluded),
        len(categories),
        _SITE_DIR,
    )
    return len(papers)


def main(argv: list[str] | None = None) -> int:  # noqa: ARG001 - CLI symmetry
    """CLI entry point.

    Args:
        argv: Unused; present for symmetry with the other entry points.

    Returns:
        Process exit code.
    """
    try:
        settings = get_settings()
    except DIPTError:
        logging.basicConfig(level=logging.ERROR)
        logger.exception("Failed to load configuration")
        return 1

    configure_logging(settings.log_level)
    pool = ConnectionPool(settings)
    try:
        export_site_data(PaperRepository(pool), settings)
    except (DIPTError, OSError):
        logger.exception("Site export failed")
        return 1
    finally:
        pool.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
