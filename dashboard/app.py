"""DIPT operator dashboard.

Run from the project root with:

    streamlit run dashboard/app.py

The dashboard asks for a password before anything else is rendered. Set it
once with ``python -m scripts.set_dashboard_password``.

Views, chosen from the sidebar:

* Run pipeline   - start fetch / parse / categorise / summarise / score / qa /
                   all / stream as background jobs, with a paper cap, and watch
                   their logs.
* Schedule       - turn the automated full-pipeline run on/off (every N hours,
                   default 24), set a per-cycle paper cap, kick a one-off
                   cycle, and watch the daemon.
* Pipeline status - paper counts per lifecycle stage and recent runs.
* Stage health   - every stage execution with its outcome, and measured speed.
* Paper browser  - filter papers and inspect categories, summary, and score.
* Selection and scores - selection grades, excluded papers with a human
                   override, the two-score comparison, summary coverage.
* QA queue       - review and clear papers the QA agent escalated.
* Feedback       - read website and dashboard feedback, and add your own.
* Settings       - manage the category list, the model each stage uses, and
                   the agent prompts, no code change required.

Rendering deliberately avoids ``st.dataframe`` / ``st.bar_chart`` (they pull in
pyarrow, which is not always loadable on the locked-down production host) in
favour of Markdown tables and text bars.
"""

from __future__ import annotations

import contextlib

import streamlit as st

from dashboard import runner, schedule
from dashboard.data import (
    AGENT_PROMPTS,
    MODEL_STAGES,
    STATUS_ORDER,
    download_model,
    env_default_model,
    get_repository,
    installed_ollama_models,
    missing_format_fields,
    model_is_installed,
)
from dipt import model_store, prompt_store
from dipt.auth import Lockout, verify_password
from dipt.config import get_settings
from dipt.exceptions import DIPTError, ModelPullError

st.set_page_config(page_title="DIPT dashboard", page_icon="📄", layout="wide")


def _repo():
    """Return the shared repository, stopping the app cleanly on failure."""
    try:
        return get_repository()
    except DIPTError as exc:
        st.error(f"Could not connect to the database: {exc}")
        st.stop()


def _cell(value) -> str:
    """Render one table cell as safe single-line Markdown."""
    if value is None:
        return ""
    text = str(value).replace("|", "\\|").replace("\n", " ")
    return text if len(text) <= 140 else text[:137] + "..."


def _table(rows, columns) -> None:
    """Render a list of dict rows as a Markdown table.

    Args:
        rows: Row dicts.
        columns: Sequence of ``(key, header)`` pairs.
    """
    if not rows:
        st.caption("Nothing to show.")
        return
    header = "| " + " | ".join(h for _, h in columns) + " |"
    rule = "| " + " | ".join("---" for _ in columns) + " |"
    body = [
        "| " + " | ".join(_cell(row.get(k)) for k, _ in columns) + " |"
        for row in rows
    ]
    st.markdown("\n".join([header, rule, *body]))


def _bars(pairs) -> None:
    """Render ``(label, count)`` pairs as a text bar chart."""
    if not pairs:
        st.caption("No data.")
        return
    peak = max(count for _, count in pairs) or 1
    for label, count in pairs:
        filled = "█" * max(1, round(30 * count / peak)) if count else ""
        st.markdown(f"`{label:<12}` {filled} **{count}**")


# ── Run pipeline ──────────────────────────────────────────────────────────
#: What each stage does, and which model stage it uses (None for no model).
#: Model names are looked up live in _stage_help, so this text never goes
#: stale when a model is changed in Settings.
_STAGE_HELP: dict[str, tuple[str, str | None]] = {
    "batch": (
        "Ingest a large batch of new papers in one go and tag them, so the "
        "schedule can work through them over the next days with progress and "
        "an estimate shown under Pipeline status. The cap is how many new "
        "papers to save.",
        "quality_gate",
    ),
    "fetch": (
        "Pull new papers from arXiv cs.SE and 14 open-access SE journals via "
        "OpenAlex. The cap limits how many NEW papers are saved this run.",
        "quality_gate",
    ),
    "parse": ("Download each fetched paper's PDF and extract its text.", None),
    "select": (
        "Grade each parsed paper on how close it sits to Software "
        "Engineering. Kept papers move on; the rest are excluded with a "
        "recorded reason, never deleted.",
        "selection",
    ),
    "categorise": ("Assign 1 to 3 SE categories to each selected paper.", "categorisation"),
    "summarise": (
        "Four-part summary. Long papers are read section by section, then "
        "combined, so the middle of the paper is not lost.",
        "summarisation",
    ),
    "score": ("Industrial relevance, 1 to 10, with a rationale.", "scoring"),
    "qa": (
        "Consistency check: auto-fix, then escalate to the QA queue.",
        "qa",
    ),
    "trl": (
        "Technology Readiness Level, 1 to 9, with quoted evidence. Written "
        "to its own table; never touches the relevance score.",
        "trl",
    ),
    "detail": (
        "One-page detailed summary from the full text, beside the short "
        "four-part one. Written to its own table; never changes a status.",
        "detail",
    ),
    "feedback": (
        "Import new website feedback from Netlify, then propose a category "
        "for each new item. Proposes only.",
        "feedback",
    ),
    "promote": (
        "Draft a short first-person post for each approved paper that does "
        "not have one yet.",
        "promote",
    ),
    "all": (
        "fetch, parse, select, categorise, summarise, score, qa, trl and "
        "promote in one go. The cap applies to every stage.",
        None,
    ),
    "stream": (
        "Carry each categorised paper through summarise, score and qa one at "
        "a time, so approvals appear sooner.",
        None,
    ),
}


def _current_model(model_stage: str) -> str:
    """Return the model a stage will use right now, override first."""
    return model_store.get(model_stage) or env_default_model(model_stage)


def _stage_help(stage: str) -> str:
    """Return the help line for a stage, naming its current model."""
    text, model_stage = _STAGE_HELP.get(stage, ("", None))
    if model_stage:
        text += f" Model: `{_current_model(model_stage)}`."
    return text


def _fmt_duration(seconds: float) -> str:
    """Render a second count as ``1h 04m`` / ``6m 12s`` / ``42s``."""
    seconds = int(seconds)
    if seconds >= 3600:
        return f"{seconds // 3600}h {seconds % 3600 // 60:02d}m"
    if seconds >= 60:
        return f"{seconds // 60}m {seconds % 60:02d}s"
    return f"{seconds}s"


_STATUS_ICON = {
    "running": "🟢 running",
    "finished": "✅ finished",
    "failed": "❌ failed",
    "died": "⚠️ stopped",
}


def view_run_pipeline() -> None:
    """Start pipeline stages as background jobs and watch their logs."""
    st.header("Run pipeline")
    st.caption(
        "Runs execute as background processes on the server. You can leave "
        "this page or close the browser; the run keeps going. Only one run at "
        "a time (the local models saturate the GPU)."
    )

    active = runner.active_run()
    if active is not None:
        mins = _fmt_duration(active.duration_s)
        st.info(
            f"**{active.stage}** is running (cap "
            f"{active.limit if active.limit is not None else 'none'}, "
            f"started {active.started_at.astimezone():%H:%M}, {mins} elapsed)."
        )

    col1, col2 = st.columns([1, 1])
    stage = col1.selectbox("Stage", runner.STAGES, index=runner.STAGES.index("summarise"))
    cap_label = (
        "Max new papers to save"
        if stage == "fetch"
        else "Cap for every stage"
        if stage == "all"
        else "Max papers to process"
    )
    limit = col2.number_input(
        cap_label, min_value=1, max_value=1000, value=5, step=1
    )
    days = None
    if stage in ("fetch", "batch"):
        days = st.number_input(
            "Look back how many days", min_value=1, max_value=365, value=30, step=1
        )
    st.caption(_stage_help(stage))

    start_col, refresh_col = st.columns([1, 1])
    if start_col.button("Start run", type="primary", disabled=active is not None):
        try:
            started = runner.start_run(
                stage, int(limit), days=int(days) if days else None
            )
        except runner.RunnerBusy as exc:
            st.warning(f"Cannot start: {exc}.")
        except (ValueError, OSError) as exc:
            st.error(f"Could not start run: {exc}")
        else:
            st.success(f"Started {started.stage} (cap {started.limit}).")
            st.rerun()
    if refresh_col.button("Refresh"):
        st.rerun()

    runs = runner.list_runs(limit=15)
    if not runs:
        st.caption("No runs yet.")
        return

    st.subheader("Recent runs")
    _table(
        [
            {
                "started": r.started_at.astimezone().strftime("%m-%d %H:%M"),
                "stage": r.stage,
                "cap": r.limit if r.limit is not None else "-",
                "status": _STATUS_ICON.get(r.status, r.status),
                "took": _fmt_duration(r.duration_s),
            }
            for r in runs
        ],
        [
            ("started", "Started"),
            ("stage", "Stage"),
            ("cap", "Cap"),
            ("status", "Status"),
            ("took", "Duration"),
        ],
    )

    st.subheader("Run log")
    chosen = st.selectbox(
        "Run",
        [r.run_id for r in runs],
        format_func=lambda rid: next(
            f"{r.stage} @ {r.started_at.astimezone():%m-%d %H:%M} "
            f"({_STATUS_ICON.get(r.status, r.status)})"
            for r in runs
            if r.run_id == rid
        ),
    )
    if chosen:
        sel = next(r for r in runs if r.run_id == chosen)
        if sel.status == "running" and st.button("Stop this run"):
            if runner.stop_run(chosen):
                st.warning("Stop signal sent.")
                st.rerun()
            else:
                st.info("Run already finished.")
        st.code(runner.tail_log(chosen, lines=120), language="log")
        if sel.status == "running":
            st.caption("Still running - click Refresh to update the log.")


# ── Schedule ──────────────────────────────────────────────────────────────
def view_schedule() -> None:
    """Turn the automated full-pipeline schedule on/off and watch it."""
    st.header("Schedule")
    st.caption(
        "When enabled, a background daemon runs the whole pipeline (fetch, "
        "parse, select, categorise, summarise, score, qa, trl, feedback, then "
        "the site export) every N hours, fetching only papers newer than the "
        "last successful run. While papers are still waiting it keeps "
        "processing them after a short rest, without fetching again. A failed "
        "stage is recorded under Stage health and does not stop the others. "
        "The schedule resumes on its own after a reboot once the sign-in tasks "
        "are installed (scripts/windows/install_autostart.ps1)."
    )

    stat = schedule.status()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Automated schedule", "ON" if stat.enabled else "OFF")
    c2.metric("Interval", f"{stat.interval_hours} h")
    c3.metric(
        "Papers / cycle",
        "all" if stat.cycle_limit is None else str(stat.cycle_limit),
    )
    c4.metric("Daemon", "running" if stat.daemon_running else "stopped")

    if stat.enabled and not stat.daemon_running:
        st.warning(
            "Schedule is ON but the daemon is not running (it may have been "
            "killed or the machine rebooted). Click **Enable / restart** below."
        )

    hcol, lcol = st.columns(2)
    hours = hcol.number_input(
        "Interval (hours)",
        min_value=schedule.MIN_INTERVAL_HOURS,
        max_value=schedule.MAX_INTERVAL_HOURS,
        value=int(stat.interval_hours),
        step=1,
        help="Time between the start of one full run and the next.",
    )
    cap = lcol.number_input(
        "Papers per cycle (0 = whole backlog)",
        min_value=0,
        max_value=1000,
        value=int(stat.cycle_limit or 0),
        step=1,
        help="Per-stage cap for each cycle. 0 runs everything that is due.",
    )
    limit = int(cap) or None

    rest = st.number_input(
        "Rest between processing cycles while papers are waiting (minutes, "
        "0 = off)",
        min_value=0,
        max_value=schedule.MAX_REST_MINUTES,
        value=int(schedule.rest_minutes()),
        step=5,
        help=(
            "After a cycle, if papers are still waiting, the schedule rests "
            "this long and runs another cycle without fetching. A large batch "
            "is then worked through over hours instead of one capped cycle a "
            "day. New papers are still fetched once per interval. If a cycle "
            "makes no progress, the schedule stops draining and waits for the "
            "interval, so a broken stage cannot make it spin."
        ),
    )

    b1, b2, b3 = st.columns(3)
    if b1.button(
        "Enable / restart" if not stat.daemon_running else "Apply changes",
        type="primary",
    ):
        schedule.set_rest_minutes(int(rest))
        schedule.enable(int(hours), limit)
        st.success(
            f"Schedule on: every {int(hours)} h, "
            f"{'whole backlog' if limit is None else f'{limit} papers/stage'}. "
            "First cycle starts now."
            if not stat.daemon_running
            else "Settings saved (apply after the current wait)."
        )
        st.rerun()
    if b2.button("Disable", disabled=not (stat.enabled or stat.daemon_running)):
        schedule.disable()
        st.warning("Schedule off. Daemon and any running cycle are being stopped.")
        st.rerun()
    if b3.button("Run one cycle now"):
        try:
            cyc = schedule.run_once(limit)
        except runner.RunnerBusy as exc:
            st.warning(f"Cannot start: {exc}.")
        else:
            st.success(f"Started a one-off cycle ({cyc.run_id}).")
            st.rerun()

    if stat.last_cycle is not None:
        lc = stat.last_cycle
        line = (
            f"**Last cycle:** {lc.started_at.astimezone():%Y-%m-%d %H:%M} - "
            f"{_STATUS_ICON.get(lc.status, lc.status)}"
        )
        if lc.status != "running":
            line += f" after {_fmt_duration(lc.duration_s)}"
        st.markdown(line)
    if stat.next_eta is not None:
        st.markdown(
            f"**Next cycle:** ~{stat.next_eta.astimezone():%Y-%m-%d %H:%M}"
        )

    st.subheader("Recent cycles")
    cycles = schedule.scheduled_cycles(limit=12)
    if cycles:
        _table(
            [
                {
                    "started": r.started_at.astimezone().strftime("%m-%d %H:%M"),
                    "status": _STATUS_ICON.get(r.status, r.status),
                    "took": _fmt_duration(r.duration_s),
                }
                for r in cycles
            ],
            [("started", "Started"), ("status", "Status"), ("took", "Duration")],
        )
        newest = cycles[0]
        with st.expander(f"Log of the latest cycle ({newest.run_id})"):
            st.code(runner.tail_log(newest.run_id, lines=120), language="log")
    else:
        st.caption("No scheduled cycles have run yet.")

    with st.expander("Daemon log"):
        st.code(schedule.daemon_log_tail(lines=80), language="log")
    if st.button("Refresh", key="schedule_refresh"):
        st.rerun()


# ── Pipeline status ────────────────────────────────────────────────────────
def view_pipeline_status() -> None:
    """Show paper counts per lifecycle stage and recent pipeline runs."""
    st.header("Pipeline status")
    repo = _repo()

    try:
        counts = repo.count_by_status()
    except DIPTError as exc:
        st.error(f"Failed to load status counts: {exc}")
        return

    ordered = [(s, counts.get(s, 0)) for s in STATUS_ORDER if s in counts]
    for status, count in sorted(counts.items()):
        if status not in STATUS_ORDER:
            ordered.append((status, count))

    approved = counts.get("approved", 0)
    flagged = 0
    with contextlib.suppress(DIPTError):
        flagged = len(repo.list_open_qa_flags())

    col1, col2, col3 = st.columns(3)
    col1.metric("Papers total", sum(counts.values()))
    col2.metric("Approved", approved)
    col3.metric("Open QA flags", flagged)

    if ordered:
        _bars(ordered)
    else:
        st.info("No papers in the database yet.")

    _batches_section(repo)

    st.subheader("Recent pipeline runs")
    if not repo.support_tables_present():
        st.caption(
            "The fetch-log table is not installed. Apply "
            "migrations/002_dipt_app_schema.sql (the application role can do "
            "this itself) to record scheduled runs here."
        )
        return
    try:
        runs = repo.recent_fetch_runs(limit=15)
    except DIPTError as exc:
        st.warning(f"Could not load run history: {exc}")
        return
    _table(
        runs,
        [
            ("id", "Run"),
            ("started_at", "Started"),
            ("finished_at", "Finished"),
            ("papers_saved", "Saved"),
            ("status", "Status"),
        ],
    )


def _batches_section(repo) -> None:
    """Show each ingested batch: progress, an estimate, and its best papers."""
    from dipt.batches import describe, estimate

    st.subheader("Batches")
    try:
        batches = repo.batch_progress()
        speed = repo.stage_throughput()
    except DIPTError as exc:
        st.warning(f"Could not load batches: {exc}")
        return
    if not batches:
        st.caption(
            "No batch ingested yet. Start one from Run pipeline with the "
            "'batch' stage; the cap is how many new papers to save."
        )
        return
    for batch in batches[:10]:
        done = sum(
            count
            for status, count in batch["by_status"].items()
            if status in ("approved", "excluded", "rejected", "no_text")
        )
        with st.container(border=True):
            st.markdown(
                f"**{batch['label']}** · {batch['total']} papers · "
                f"window {batch['from_date']} to {batch['to_date']}"
            )
            if batch["total"]:
                st.progress(done / batch["total"], text=f"{done} of {batch['total']} finished")
            st.caption(describe(estimate(batch["by_status"], speed)))
            with st.expander("Status breakdown and top papers in this batch"):
                _bars(sorted(batch["by_status"].items(), key=lambda kv: -kv[1]))
                try:
                    ranked = repo.batch_ranking(batch["id"], limit=10)
                except DIPTError:
                    ranked = []
                _table(
                    ranked,
                    [
                        ("id", "Paper"),
                        ("title", "Title"),
                        ("relevance_score", "Relevance"),
                        ("trl", "TRL"),
                        ("status", "Status"),
                    ],
                )


# ── Paper browser ─────────────────────────────────────────────────────────
def view_paper_browser() -> None:
    """Filter papers and inspect one paper's categories, summary, and score."""
    st.header("Paper browser")
    repo = _repo()

    try:
        counts = repo.count_by_status()
    except DIPTError as exc:
        st.error(f"Failed to load papers: {exc}")
        return

    statuses = ["(any)"] + [s for s in STATUS_ORDER if s in counts]
    left, right = st.columns([1, 1])
    status = left.selectbox("Status", statuses, index=0)
    limit = right.slider("Rows", min_value=10, max_value=200, value=50, step=10)

    try:
        rows = repo.list_papers_overview(
            status=None if status == "(any)" else status, limit=limit
        )
    except DIPTError as exc:
        st.error(f"Failed to list papers: {exc}")
        return

    if not rows:
        st.info("No papers match this filter.")
        return

    _table(
        rows,
        [
            ("id", "ID"),
            ("title", "Title"),
            ("status", "Status"),
            ("relevance_score", "Score"),
            ("categories", "Categories"),
            ("source", "Source"),
        ],
    )

    ids = [r["id"] for r in rows]
    paper_id = st.selectbox("Inspect paper", ids)
    if paper_id is None:
        return

    try:
        detail = repo.get_paper_detail(int(paper_id))
    except DIPTError as exc:
        st.error(f"Failed to load paper {paper_id}: {exc}")
        return
    if detail is None:
        st.warning("That paper no longer exists.")
        return

    st.subheader(detail["title"])
    meta = f"**Status:** {detail['status']}  |  **Source:** {detail['source']}"
    if detail["published_date"]:
        meta += f"  |  **Published:** {detail['published_date']}"
    if detail["doi"]:
        meta += f"  |  **DOI:** {detail['doi']}"
    st.markdown(meta)
    if detail["authors"]:
        st.caption(", ".join(detail["authors"]))

    if detail["categories"]:
        st.markdown("**Categories**")
        st.markdown(
            "\n".join(
                f"- {name} ({conf:.2f})" for name, conf in detail["categories"]
            )
        )
    else:
        st.caption("No categories assigned.")

    score_col, _ = st.columns([1, 3])
    if detail["score"] is not None:
        score_col.metric("Industrial relevance", f"{detail['score']:.1f} / 10")
    else:
        score_col.caption("Not scored yet.")
    if detail["rationale"]:
        st.markdown(f"**Score rationale**\n\n{detail['rationale']}")

    st.markdown("**Summary**")
    st.text(detail["summary"] or "Not summarised yet.")

    _detailed_summary_block(repo, int(paper_id))

    with st.expander("Abstract"):
        st.write(detail["abstract"] or "(no abstract)")


def _detailed_summary_block(repo, paper_id: int) -> None:
    """Show a paper's one-page detailed summary, if it has one."""
    try:
        detailed = repo.get_detailed_summary(paper_id)
    except DIPTError as exc:
        st.caption(f"Could not load the detailed summary: {exc}")
        return
    if detailed is None:
        st.caption(
            "No detailed summary yet. The `detail` stage writes one for every "
            "summarised paper with full text."
        )
        return
    read = (
        f"{detailed['chars_read'] / detailed['chars_total']:.0%} of the paper"
        if detailed["chars_total"]
        else "the paper"
    )
    with st.expander(f"Detailed summary ({detailed['word_count']} words)", expanded=False):
        st.caption(f"Read from {read} by {detailed['model']}.")
        for part in detailed["parts"]:
            st.markdown(f"**{part['heading']}**")
            st.write(part["text"])


# ── Add a paper ───────────────────────────────────────────────────────────
def view_add_paper() -> None:
    """Add one paper by link or upload, ahead of the backlog."""
    from dipt import manual_ingest
    from dipt.models.schemas import RelevanceClass

    st.header("Add a paper")
    st.caption(
        "Give DIPT a paper of your choice: an arXiv link, a DOI, or a PDF. It "
        "is read in full, however long, and goes ahead of the backlog. It gets "
        "the short four-part summary, both scores, and a one-page detailed "
        "summary, and appears on the website once summarised."
    )
    repo = _repo()
    settings = get_settings()

    grade = st.selectbox(
        "Your Software Engineering grade for it",
        ("core_se", "se_adjacent"),
        help="Recorded as your decision, so the selection model cannot exclude it.",
    )
    by_link, by_upload = st.tabs(["Link or DOI", "Upload a PDF"])

    with by_link, st.form("add_by_link"):
        reference_text = st.text_input(
            "arXiv link or id, or DOI",
            placeholder="https://arxiv.org/abs/2401.12345 or 10.1145/1234567.1234568",
        )
        submitted = st.form_submit_button("Add paper")
    if submitted:
        reference = manual_ingest.parse_reference(reference_text)
        if reference is None:
            st.error("That is not an arXiv link or id, or a DOI.")
        else:
            try:
                with st.spinner("Looking it up and reading the PDF..."):
                    if reference.kind == "arxiv":
                        record = manual_ingest.lookup_arxiv(reference.value, settings)
                    else:
                        record = manual_ingest.lookup_doi(reference.value, settings)
                    result = manual_ingest.add_paper(
                        repo, settings, record, RelevanceClass(grade)
                    )
            except DIPTError as exc:
                st.error(str(exc))
            else:
                st.session_state["added_paper"] = result

    with by_upload, st.form("add_by_upload"):
        title = st.text_input("Title")
        authors = st.text_input("Authors (optional, separated by commas)")
        upload = st.file_uploader("PDF", type=["pdf"])
        uploaded = st.form_submit_button("Add paper")
    if uploaded:
        if upload is None:
            st.error("Choose a PDF first.")
        else:
            data = upload.getvalue()
            try:
                record = manual_ingest.upload_record(title, data, authors)
                with st.spinner("Reading the PDF..."):
                    result = manual_ingest.add_paper(
                        repo, settings, record, RelevanceClass(grade), pdf_bytes=data
                    )
            except DIPTError as exc:
                st.error(str(exc))
            else:
                st.session_state["added_paper"] = result

    result = st.session_state.get("added_paper")
    if result is None:
        return
    st.success(result.message)
    st.markdown(
        "The next pipeline cycle takes it first. Or process it now: this runs "
        "one short cycle that carries it through every stage. A long paper "
        "can take 10 to 30 minutes. It shows here at once, and on the public "
        "website at the next publish, at most two days later; to publish "
        "sooner, run `python -m dipt.site_publish` on the research machine."
    )
    if st.button("Process it now", key="process_added"):
        try:
            run = runner.start_scheduled_cycle(limit=1, fetch=False)
        except runner.RunnerBusy as exc:
            st.warning(
                f"{exc} It will be processed first when that run finishes; "
                "nothing else is needed."
            )
        else:
            st.info(f"Started run {run.run_id}. Follow it under Run pipeline.")


# ── QA queue ──────────────────────────────────────────────────────────────
def view_qa_queue() -> None:
    """List escalated papers and let the operator clear a flag after review."""
    st.header("QA queue")
    repo = _repo()

    try:
        flags = repo.list_open_qa_flags()
    except DIPTError as exc:
        st.error(f"Failed to load QA flags: {exc}")
        return

    if not flags:
        st.success("No open QA flags. Every scored paper passed review.")
        return

    st.caption(
        f"{len(flags)} paper(s) awaiting human review. The QA agent already "
        "tried to auto-fix each one."
    )

    for flag in flags:
        with st.container(border=True):
            st.markdown(f"**Paper {flag['paper_id']}** - {flag['title']}")
            st.markdown(
                f"`{flag['flag_type']}`  ·  flagged {flag['flagged_at']}"
            )
            st.write(flag["description"])

            try:
                detail = repo.get_paper_detail(flag["paper_id"])
            except DIPTError:
                detail = None
            if detail is not None:
                with st.expander("Stored summary and score"):
                    if detail["score"] is not None:
                        st.write(f"Score: {detail['score']:.1f} / 10")
                    if detail["rationale"]:
                        st.write(detail["rationale"])
                    st.text(detail["summary"] or "(no summary)")

            if st.button("Mark resolved", key=f"resolve_{flag['id']}"):
                try:
                    repo.resolve_qa_flag(flag["id"])
                except DIPTError as exc:
                    st.error(f"Could not resolve flag: {exc}")
                else:
                    st.success("Flag resolved. It will clear on the next run.")
                    st.rerun()


# ── Feedback ──────────────────────────────────────────────────────────────
_RATING_LABELS: dict[str, str] = {
    "relevant": "Relevant to SE",
    "not_relevant": "Should not be listed",
    "summary_wrong": "Summary wrong",
    "score_wrong": "Score looks wrong",
    "other": "Other",
}


def view_feedback() -> None:
    """Read feedback from the website and the dashboard, and add new feedback."""
    st.header("Feedback")
    repo = _repo()

    st.caption(
        "Website feedback is imported from Netlify on every scheduled cycle, "
        "or run the 'feedback' stage to import now. The category is a local "
        "model's proposal only; it changes nothing by itself."
    )

    with st.expander("Add feedback on a paper"):
        with st.form("add_feedback", clear_on_submit=True):
            paper_id = st.number_input("Paper id", min_value=1, step=1)
            rating = st.selectbox(
                "About", list(_RATING_LABELS), format_func=_RATING_LABELS.get
            )
            comment = st.text_area("Comment", max_chars=2000)
            submitted = st.form_submit_button("Save feedback")
        if submitted:
            from dipt.feedback import FeedbackRejected, clean_feedback

            try:
                if int(paper_id) not in repo.known_paper_ids():
                    st.error(f"There is no paper {int(paper_id)}.")
                else:
                    record = clean_feedback(paper_id, rating, comment)
                    repo.save_feedback(record, source="dashboard")
                    st.success("Saved.")
            except (FeedbackRejected, DIPTError) as exc:
                st.error(f"Could not save: {exc}")

    status = st.radio(
        "Show",
        ["new", "reviewed", "actioned", "dismissed", "all"],
        horizontal=True,
    )
    try:
        items = repo.list_feedback(status=None if status == "all" else status)
    except DIPTError as exc:
        st.error(f"Could not load feedback: {exc}")
        return
    if not items:
        st.info("No feedback in this state.")
        return

    for item in items:
        with st.container(border=True):
            st.markdown(
                f"**Paper {item['paper_id']}**: {item['title']}  \n"
                f"{_RATING_LABELS.get(item['rating'], item['rating'] or '')} · "
                f"{item['source']} · {item['submitted_at']:%Y-%m-%d %H:%M} · "
                f"`{item['status']}`"
            )
            if item["comment"]:
                # Shown as plain text, never rendered as Markdown: it was
                # written by a member of the public.
                st.text(item["comment"])
            if item["submitter_name"]:
                st.caption(f"From: {item['submitter_name']}")
            if item["classification"]:
                st.caption(
                    f"Proposed: {item['classification']}. "
                    f"{item['review_summary'] or ''}"
                )
            left, right, _ = st.columns([1, 1, 4])
            for column, new_status, label in (
                (left, "actioned", "Mark actioned"),
                (right, "dismissed", "Dismiss"),
            ):
                if item["status"] != new_status and column.button(
                    label, key=f"fb_{new_status}_{item['id']}"
                ):
                    try:
                        repo.set_feedback_status(item["id"], new_status)
                    except DIPTError as exc:
                        st.error(f"Could not update: {exc}")
                    else:
                        st.rerun()


# ── Selection and scores ──────────────────────────────────────────────────
_GRADES = ("core_se", "se_adjacent", "general_cs", "not_se")


def view_selection_scores() -> None:
    """Show the selection grades, exclusions, and the two-score comparison."""
    st.header("Selection and scores")
    repo = _repo()

    st.subheader("Selection grades")
    try:
        distribution = repo.selection_distribution()
    except DIPTError as exc:
        st.error(f"Could not load selection decisions: {exc}")
        return
    _bars([(grade, distribution.get(grade, 0)) for grade in _GRADES])

    st.subheader("Excluded papers")
    st.caption(
        "Restoring a paper records your decision as a human override and "
        "sends it on to categorisation. The model's decision stays on record."
    )
    try:
        excluded = repo.list_excluded_papers()
    except DIPTError as exc:
        st.error(f"Could not load excluded papers: {exc}")
        excluded = []
    if not excluded:
        st.caption("No paper has been excluded yet.")
    for paper in excluded[:100]:
        with st.container(border=True):
            st.markdown(f"**Paper {paper['id']}**: {paper['title']}")
            st.caption(
                f"{paper['relevance_class']} · {paper['se_extent']} · "
                f"{paper['model']}"
            )
            st.write(paper["reason"] or "")
            grade_col, button_col = st.columns([2, 1])
            grade = grade_col.selectbox(
                "Your grade",
                ("core_se", "se_adjacent"),
                key=f"grade_{paper['id']}",
            )
            if button_col.button("Restore", key=f"restore_{paper['id']}"):
                _restore_paper(repo, paper["id"], grade)

    st.subheader("Two scores compared")
    try:
        rows = repo.two_score_comparison()
    except DIPTError as exc:
        st.error(f"Could not compare scores: {exc}")
        rows = []
    if not rows:
        st.caption("No paper has both a relevance score and a TRL yet.")
    else:
        from dipt.site_export import spearman

        rho = spearman(
            [float(r["relevance_score"]) for r in rows],
            [float(r["trl"]) for r in rows],
        )
        note = " (indicative only, fewer than 30 papers)" if len(rows) < 30 else ""
        st.markdown(
            f"**{len(rows)}** papers with both scores. Spearman rank "
            f"correlation: **{'n/a' if rho is None else f'{rho:.2f}'}**{note}."
        )
        _table(
            rows[:20],
            [
                ("paper_id", "Paper"),
                ("title", "Title"),
                ("relevance_score", "Relevance"),
                ("trl", "TRL"),
                ("status", "Status"),
            ],
        )

    st.subheader("Summary coverage")
    try:
        coverage = repo.summary_coverage_stats()
    except DIPTError as exc:
        st.error(f"Could not load coverage: {exc}")
        coverage = []
    for row in coverage:
        row["median_coverage"] = (
            f"{row['median_coverage']:.0%}" if row["median_coverage"] is not None else ""
        )
        row["mean_sections"] = (
            f"{row['mean_sections']:.1f}" if row["mean_sections"] is not None else ""
        )
    _table(
        coverage,
        [
            ("strategy", "Strategy"),
            ("runs", "Runs"),
            ("median_coverage", "Median share of paper read"),
            ("mean_sections", "Sections per paper"),
        ],
    )


def _restore_paper(repo, paper_id: int, grade: str) -> None:
    """Record a human override and send an excluded paper back into the flow."""
    from dipt.models.schemas import (
        PaperStatus,
        RelevanceClass,
        SelectionDecision,
        SelectionStage,
    )

    try:
        repo.save_selection_decision(
            paper_id=paper_id,
            stage=SelectionStage.HUMAN,
            model="operator",
            decision=SelectionDecision(
                relevance_class=RelevanceClass(grade),
                reason="Restored by an operator from the dashboard.",
                confidence=1.0,
            ),
            human_override=True,
            overridden_by="dashboard",
        )
        repo.update_status(paper_id, PaperStatus.SELECTED)
    except DIPTError as exc:
        st.error(f"Could not restore: {exc}")
        return
    st.success(f"Paper {paper_id} restored. It will be categorised next run.")
    st.rerun()


# ── Stage health ──────────────────────────────────────────────────────────
def view_stage_health() -> None:
    """Show every recent stage execution, failures included."""
    st.header("Stage health")
    repo = _repo()
    st.caption(
        "Every stage of every run, scheduled or manual, recorded as it "
        "happened. A failed stage no longer stops the stages after it, so "
        "this is where a failure shows up."
    )
    try:
        runs = repo.recent_stage_runs(limit=60)
        throughput = repo.stage_throughput()
    except DIPTError as exc:
        st.error(f"Could not load stage runs: {exc}")
        return

    failures = [r for r in runs if r["outcome"] == "failed"]
    col1, col2 = st.columns(2)
    col1.metric("Stage runs shown", len(runs))
    col2.metric("Failed", len(failures))

    for run in runs:
        run["duration"] = (
            _fmt_duration(float(run["duration_s"])) if run["duration_s"] else ""
        )
        run["done"] = f"{run['papers_succeeded']}/{run['papers_attempted']}"
    _table(
        runs,
        [
            ("started_at", "Started"),
            ("stage", "Stage"),
            ("model", "Model"),
            ("outcome", "Outcome"),
            ("done", "Done"),
            ("duration", "Took"),
            ("error_class", "Error"),
        ],
    )

    if failures:
        st.subheader("Latest failure")
        latest = failures[0]
        st.markdown(f"**{latest['stage']}** at {latest['started_at']}")
        st.code(latest["error_detail"] or "(no detail recorded)", language=None)

    if throughput:
        st.subheader("Measured speed")
        _table(
            [
                {"stage": stage, "spp": f"{seconds:.1f} s"}
                for stage, seconds in sorted(throughput.items())
            ],
            [("stage", "Stage"), ("spp", "Seconds per paper (median)")],
        )


# ── Settings ──────────────────────────────────────────────────────────────
def _settings_categories(repo) -> None:
    """Render the category-management section."""
    st.subheader("Categories")
    try:
        categories = repo.list_all_categories()
    except DIPTError as exc:
        st.error(f"Failed to load categories: {exc}")
        return

    active = sum(1 for c in categories if c["is_active"])
    st.caption(f"{len(categories)} categories, {active} active.")
    _table(
        categories,
        [
            ("id", "ID"),
            ("name", "Name"),
            ("is_active", "Active"),
            ("paper_count", "Papers"),
            ("description", "Description"),
        ],
    )

    with st.expander("Add a category"):
        new_name = st.text_input("Name", key="new_cat_name")
        new_desc = st.text_area("Description", key="new_cat_desc")
        if st.button("Add category"):
            if not new_name.strip():
                st.warning("A name is required.")
            else:
                try:
                    repo.add_category(new_name, new_desc)
                except DIPTError as exc:
                    st.error(f"Could not add category: {exc}")
                else:
                    st.success(f"Added '{new_name.strip()}'.")
                    st.rerun()

    with st.expander("Edit or deactivate a category"):
        by_id = {c["id"]: c for c in categories}
        chosen = st.selectbox(
            "Category",
            list(by_id),
            format_func=lambda cid: f"{cid} - {by_id[cid]['name']}",
        )
        if chosen is not None:
            current = by_id[chosen]
            name = st.text_input(
                "Name", value=current["name"], key="edit_cat_name"
            )
            desc = st.text_area(
                "Description",
                value=current["description"],
                key="edit_cat_desc",
            )
            is_active = st.checkbox(
                "Active", value=current["is_active"], key="edit_cat_active"
            )
            if st.button("Save category"):
                try:
                    repo.update_category(chosen, name, desc)
                    if is_active != current["is_active"]:
                        repo.set_category_active(chosen, is_active)
                except DIPTError as exc:
                    st.error(f"Could not save category: {exc}")
                else:
                    st.success("Category saved.")
                    st.rerun()


def _settings_prompts() -> None:
    """Render the agent-prompt editing section.

    Overrides are stored as files under ``config/agent_prompts/`` - no database
    table and no special privileges needed. The pipeline picks up a saved
    prompt on its next run.
    """
    st.subheader("Agent prompts")
    st.caption(
        "Edit the prompt an agent sends to its model. Saving writes an "
        "override file; the next run of that stage uses it. Reset removes the "
        "override and the agent falls back to its built-in default."
    )

    labels = {key: label for key, (label, _d, _f) in AGENT_PROMPTS.items()}
    key = st.selectbox(
        "Agent", list(AGENT_PROMPTS), format_func=lambda k: labels[k]
    )
    label, default, required = AGENT_PROMPTS[key]

    override = prompt_store.get(key)
    if override is not None:
        st.caption("This agent currently uses a **custom** prompt.")
    else:
        st.caption("This agent currently uses its **built-in** prompt.")

    st.caption(
        "Must keep these placeholders: "
        + ", ".join("`{" + f + "}`" for f in required)
    )
    text = st.text_area(
        "Prompt template",
        value=override if override is not None else default,
        height=360,
        key=f"prompt_{key}",
    )

    missing = missing_format_fields(text, required)
    if missing:
        st.warning(
            "Missing placeholder(s): "
            + ", ".join("{" + m + "}" for m in missing)
        )

    save_col, reset_col = st.columns(2)
    if save_col.button("Save prompt", disabled=bool(missing)):
        try:
            prompt_store.set(key, text)
        except (ValueError, OSError) as exc:
            st.error(f"Could not save: {exc}")
        else:
            st.success(f"Saved the {label} prompt. It applies on the next run.")
            st.rerun()
    if reset_col.button("Reset to default", disabled=override is None):
        if prompt_store.delete(key):
            st.success(f"{label} prompt reset to the built-in default.")
            st.rerun()
        else:
            st.info("Already using the default.")


def _run_download(tag: str) -> bool:
    """Download ``tag`` with a live progress readout. Returns True on success."""
    box = st.status(f"Downloading `{tag}` ...", expanded=True)
    bar = box.progress(0.0, text="starting")

    def _progress(status: str, done: int, total: int) -> None:
        if total > 0:
            frac = max(0.0, min(1.0, done / total))
            mb = f"{done / 1e6:.0f} / {total / 1e6:.0f} MB"
            bar.progress(frac, text=f"{status or 'downloading'} - {mb}")
        elif status:
            box.write(status)

    try:
        download_model(tag, _progress)
    except ModelPullError as exc:
        box.update(label=f"Download failed: {tag}", state="error")
        st.error(str(exc))
        return False
    bar.progress(1.0, text="done")
    box.update(label=f"`{tag}` downloaded", state="complete")
    return True


def _settings_models() -> None:
    """Let an admin point a stage at a different model when a better one ships.

    Typing any model name is enough - if it is not on the machine yet it is
    downloaded here (and re-downloading a name updates it to the latest
    version). Overrides are stored in ``config/model_overrides.json`` - no
    ``.env`` edit, no restart; the stage uses the new model on its next run.
    """
    st.subheader("Agent models")
    st.caption(
        "Each stage uses a model set in `.env`. Point a stage at a different "
        "one here - just type its name. If it is not downloaded yet it will "
        "be fetched automatically (here on save, or on the stage's next run)."
    )

    installed = installed_ollama_models()
    if installed:
        st.caption("Already downloaded: " + ", ".join(f"`{m}`" for m in installed))
    else:
        st.caption("_Could not reach Ollama to list downloaded models._")

    labels = dict(MODEL_STAGES)
    stage = st.selectbox(
        "Stage", [s for s, _ in MODEL_STAGES], format_func=lambda s: labels[s]
    )
    default_tag = env_default_model(stage)
    override = model_store.get(stage)
    current = override or default_tag

    if override:
        st.caption(
            f"Using a **custom** model: `{override}`  "
            f"(`.env` default is `{default_tag}`)."
        )
    else:
        st.caption(f"Using the `.env` default: `{default_tag}`.")

    choices = [current] + [m for m in installed if m != current] + ["- type a name -"]
    picked = st.selectbox("Model", choices, key=f"model_pick_{stage}")
    tag = picked
    if picked == "- type a name -":
        tag = st.text_input(
            "Model name",
            value=current,
            key=f"model_tag_{stage}",
            placeholder="e.g. llama3.3  or  qwen2.5:72b",
            help="Any name from ollama.com/library. A bare name means its "
            "latest version.",
        ).strip()

    on_machine = bool(tag) and (tag in installed or model_is_installed(tag))
    if tag and not on_machine:
        st.info(
            f"`{tag}` is not on this machine yet - Save will download it "
            "(large models can take several minutes; keep this tab open)."
        )

    save_col, upd_col, reset_col = st.columns(3)
    if save_col.button(
        "Save model", type="primary", disabled=not tag or tag == current
    ):
        ok = True
        if not on_machine:
            ok = _run_download(tag)
        if ok:
            try:
                model_store.set(stage, tag)
            except (ValueError, OSError) as exc:
                st.error(f"Could not save: {exc}")
            else:
                st.success(f"{labels[stage]} will use `{tag}` on its next run.")
                st.rerun()

    if upd_col.button(
        "Update model", disabled=not tag,
        help="Re-download this model to get its latest published version.",
    ) and _run_download(tag):
        st.success(f"`{tag}` updated to the latest version.")

    if reset_col.button("Reset to .env default", disabled=override is None):
        if model_store.delete(stage):
            st.success(f"{labels[stage]} reset to `{default_tag}`.")
            st.rerun()
        else:
            st.info("Already using the default.")

    active = model_store.all_overrides()
    if active:
        st.markdown("**Current overrides**")
        _table(
            [
                {"stage": labels.get(s, s), "model": t,
                 "env default": env_default_model(s)}
                for s, t in active.items()
            ],
            [("stage", "Stage"), ("model", "Model in use"),
             ("env default", ".env default")],
        )


def view_settings() -> None:
    """Manage categories, agent prompts and models - no code changes."""
    st.header("Settings")
    repo = _repo()
    _settings_categories(repo)
    st.divider()
    _settings_models()
    st.divider()
    _settings_prompts()


VIEWS = {
    "Run pipeline": view_run_pipeline,
    "Schedule": view_schedule,
    "Pipeline status": view_pipeline_status,
    "Stage health": view_stage_health,
    "Paper browser": view_paper_browser,
    "Add a paper": view_add_paper,
    "Selection and scores": view_selection_scores,
    "QA queue": view_qa_queue,
    "Feedback": view_feedback,
    "Settings": view_settings,
}


@st.cache_resource(show_spinner=False)
def _lockout() -> Lockout:
    """One lockout shared by every browser session on this server."""
    return Lockout()


def _require_login() -> bool:
    """Render the login form until the operator signs in.

    Fails closed: with no password configured the dashboard does not open.
    This is a render gate, so nothing below it is built for a visitor who has
    not signed in.

    Returns:
        ``True`` once this browser session is signed in.
    """
    if st.session_state.get("signed_in"):
        return True

    stored = get_settings().dashboard_password_hash
    st.title("DIPT dashboard")
    if not stored:
        st.error(
            "No dashboard password is set, so the dashboard stays locked. On "
            "the research machine, run `python -m scripts.set_dashboard_password` "
            "from the project folder, then restart the dashboard."
        )
        return False

    lockout = _lockout()
    remaining = lockout.seconds_remaining()
    if remaining:
        st.error(
            f"Too many wrong attempts. Try again in {int(remaining // 60) + 1} "
            "minute(s)."
        )
        return False

    with st.form("login"):
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Sign in", type="primary")
    if submitted:
        if verify_password(password, stored):
            lockout.record_success()
            st.session_state["signed_in"] = True
            st.rerun()
        else:
            lockout.record_failure()
            st.error("Wrong password.")
    return False


def main() -> None:
    """Sign the operator in, then render the sidebar and the chosen view."""
    if not _require_login():
        return
    st.sidebar.title("DIPT")
    choice = st.sidebar.radio("View", list(VIEWS))
    st.sidebar.caption(
        "Automated SE research-paper monitoring pipeline.\n\n"
        "SERL Sweden, BTH."
    )
    if st.sidebar.button("Sign out"):
        st.session_state["signed_in"] = False
        st.rerun()
    VIEWS[choice]()


main()
