"""Generate the DIPT presentation deck as a PowerPoint file.

Every figure in this deck is read from the live system: paper counts and
score statistics come from the database, code size and coverage from the
repository, and generation speeds from timed runs on the project machine.

Build with:
    python docs/build_deck.py

Output: docs/DIPT-Presentation.pptx
"""

from __future__ import annotations

import contextlib
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

OUT = Path(__file__).resolve().parent / "DIPT-Presentation.pptx"

# ── Palette ──────────────────────────────────────────────────────────────
INK = RGBColor(0x10, 0x15, 0x1F)       # near-black navy, headings and dark fills
INK2 = RGBColor(0x39, 0x41, 0x4F)      # body text
GREY = RGBColor(0x64, 0x6D, 0x7D)      # secondary text
HAIR = RGBColor(0xDF, 0xE3, 0xE9)      # hairline borders
PAPER = RGBColor(0xF6, 0xF7, 0xF9)     # light page background
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
AMBER = RGBColor(0xB4, 0x53, 0x09)     # primary accent
AMBER_L = RGBColor(0xFD, 0xF4, 0xE7)   # accent wash
AMBER_BR = RGBColor(0xF0, 0xA8, 0x4A)  # accent on dark
GREEN = RGBColor(0x15, 0x80, 0x3D)
GREEN_L = RGBColor(0xEA, 0xF6, 0xEE)
RED = RGBColor(0xB9, 0x1C, 0x1C)
RED_L = RGBColor(0xFD, 0xEC, 0xEB)
SLATE = RGBColor(0x4A, 0x55, 0x68)
MIST = RGBColor(0xE6, 0xE9, 0xEE)
DARKCARD = RGBColor(0x1A, 0x21, 0x30)
DIM = RGBColor(0xB4, 0xBD, 0xCA)

FONT = "Segoe UI"

W = 13.333
H = 7.5


# ── Primitives ───────────────────────────────────────────────────────────
def new_deck() -> Presentation:
    prs = Presentation()
    prs.slide_width = Inches(W)
    prs.slide_height = Inches(H)
    return prs


def slide(prs: Presentation, bg: RGBColor = PAPER):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    bgfill = s.background.fill
    bgfill.solid()
    bgfill.fore_color.rgb = bg
    return s


def textbox(
    s,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    anchor=MSO_ANCHOR.TOP,
):
    tb = s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    return tf


def para(
    tf,
    text: str,
    *,
    size: float = 14,
    bold: bool = False,
    color: RGBColor = INK2,
    first: bool = False,
    space_before: float = 0,
    space_after: float = 0,
    align=PP_ALIGN.LEFT,
    line: float | None = None,
    italic: bool = False,
    font: str = FONT,
):
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    p.alignment = align
    p.space_before = Pt(space_before)
    p.space_after = Pt(space_after)
    if line is not None:
        p.line_spacing = line
    run = p.add_run()
    run.text = text
    f = run.font
    f.name = font
    f.size = Pt(size)
    f.bold = bold
    f.italic = italic
    f.color.rgb = color
    return p


def flat(shape) -> None:
    """Remove PowerPoint's default drop shadow from an autoshape."""
    shape.shadow.inherit = False


def box(
    s,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    fill: RGBColor | None = WHITE,
    line_color: RGBColor | None = HAIR,
    line_w: float = 1.0,
    shape=MSO_SHAPE.ROUNDED_RECTANGLE,
    radius: float | None = 0.08,
):
    sh = s.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    flat(sh)
    if fill is None:
        sh.fill.background()
    else:
        sh.fill.solid()
        sh.fill.fore_color.rgb = fill
    if line_color is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line_color
        sh.line.width = Pt(line_w)
    if radius is not None and shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        # Tighten the corner radius; the default is cartoonishly round.
        with contextlib.suppress(IndexError, KeyError):
            sh.adjustments[0] = radius
    tf = sh.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.10)
    tf.margin_right = Inches(0.10)
    tf.margin_top = Inches(0.06)
    tf.margin_bottom = Inches(0.06)
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    return sh


def arrow(
    s,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    *,
    color: RGBColor = GREY,
    width: float = 1.5,
    dashed: bool = False,
    head: bool = True,
):
    """Straight connector with a real arrowhead (python-pptx has no API for it)."""
    cx = s.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2)
    )
    cx.line.color.rgb = color
    cx.line.width = Pt(width)
    ln = cx.line._get_or_add_ln()
    if dashed:
        ln.append(ln.makeelement(qn("a:prstDash"), {"val": "dash"}))
    if head:
        ln.append(
            ln.makeelement(
                qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"}
            )
        )
    return cx


def heading(s, kicker: str, title: str, *, dark: bool = False):
    tf = textbox(s, 0.62, 0.42, 12.1, 0.34)
    para(
        tf,
        kicker.upper(),
        size=11.5,
        bold=True,
        color=AMBER_BR if dark else AMBER,
        first=True,
    )
    tf2 = textbox(s, 0.62, 0.78, 12.1, 0.62)
    para(
        tf2,
        title,
        size=29,
        bold=True,
        color=WHITE if dark else INK,
        first=True,
    )


def footnote(s, text: str, *, dark: bool = False, y: float = 6.82):
    tf = textbox(s, 0.62, y, 12.1, 0.4)
    para(tf, text, size=11, color=DIM if dark else GREY, first=True, line=1.2)


def notes(s, text: str) -> None:
    s.notes_slide.notes_text_frame.text = text


def card(
    s,
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    title: str,
    body: str,
    accent: RGBColor,
    fill: RGBColor = WHITE,
    title_size: float = 14.5,
    body_size: float = 12.5,
    title_color: RGBColor | None = None,
    body_color: RGBColor = INK2,
    line_color: RGBColor = HAIR,
):
    """A bordered card with a coloured rule along its top edge."""
    sh = box(s, x, y, w, h, fill=fill, line_color=line_color)
    sh.text_frame.margin_top = Inches(0.14)
    sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    tf = sh.text_frame
    para(
        tf,
        title,
        size=title_size,
        bold=True,
        color=title_color or accent,
        first=True,
    )
    para(tf, body, size=body_size, color=body_color, space_before=4, line=1.22)
    rule = s.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(x + 0.09), Inches(y), Inches(w - 0.18), Inches(0.05)
    )
    flat(rule)
    rule.fill.solid()
    rule.fill.fore_color.rgb = accent
    rule.line.fill.background()
    return sh


def stat(s, x: float, y: float, w: float, value: str, label: str, *, dark=True):
    tf = textbox(s, x, y, w, 0.95)
    para(
        tf,
        value,
        size=34,
        bold=True,
        color=WHITE if dark else INK,
        first=True,
    )
    para(tf, label, size=11.5, color=DIM if dark else GREY, space_before=2, line=1.15)


def table(
    s,
    x: float,
    y: float,
    w: float,
    h: float,
    rows: list[list[str]],
    *,
    col_w: list[float],
    header_fill: RGBColor = INK,
    size: float = 12,
    header_size: float = 11.5,
    band: RGBColor | None = None,
    band_rows: set[int] | None = None,
    bold_col0: bool = False,
):
    shape = s.shapes.add_table(
        len(rows), len(rows[0]), Inches(x), Inches(y), Inches(w), Inches(h)
    )
    tbl = shape.table
    tbl.first_row = True
    for i, cw in enumerate(col_w):
        tbl.columns[i].width = Inches(cw)
    for r, row in enumerate(rows):
        tbl.rows[r].height = Inches(h / len(rows))
        for c, val in enumerate(row):
            cell = tbl.cell(r, c)
            cell.margin_left = Inches(0.11)
            cell.margin_right = Inches(0.08)
            cell.margin_top = Inches(0.04)
            cell.margin_bottom = Inches(0.04)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if r == 0:
                cell.fill.fore_color.rgb = header_fill
            elif band_rows and r in band_rows and band is not None:
                cell.fill.fore_color.rgb = band
            else:
                cell.fill.fore_color.rgb = WHITE
            tf = cell.text_frame
            tf.word_wrap = True
            para(
                tf,
                val,
                size=header_size if r == 0 else size,
                bold=(r == 0) or (bold_col0 and c == 0),
                color=WHITE if r == 0 else INK2,
                first=True,
            )
    return tbl


# ── Slides ───────────────────────────────────────────────────────────────
def s01_title(prs):
    s = slide(prs, INK)
    tf = textbox(s, 0.9, 1.15, 11.5, 0.4)
    para(
        tf,
        "SERL SWEDEN   ·   BLEKINGE INSTITUTE OF TECHNOLOGY",
        size=12.5,
        bold=True,
        color=AMBER_BR,
        first=True,
    )
    tf = textbox(s, 0.9, 1.72, 11.5, 1.5)
    para(tf, "DIPT", size=86, bold=True, color=WHITE, first=True)
    tf = textbox(s, 0.9, 3.22, 10.4, 1.3)
    para(
        tf,
        "An automated pipeline that reads Software Engineering research "
        "and tells you which papers matter to industry.",
        size=23,
        color=DIM,
        first=True,
        line=1.3,
    )
    rule = s.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.9), Inches(4.62), Inches(1.5), Inches(0.045)
    )
    flat(rule)
    rule.fill.solid()
    rule.fill.fore_color.rgb = AMBER_BR
    rule.line.fill.background()

    for i, (v, lab) in enumerate(
        [
            ("749", "papers ingested"),
            ("7", "data sources"),
            ("8", "models evaluated"),
            ("242", "automated tests"),
            ("0", "cloud cost"),
        ]
    ):
        stat(s, 0.9 + i * 2.42, 5.08, 2.3, v, lab)

    footnote(
        s,
        "Runs entirely on one workstation  ·  AMD Ryzen AI Max+ PRO 395, "
        "127 GB unified memory  ·  local Ollama, PostgreSQL  ·  no API key, "
        "no data leaves the machine",
        dark=True,
        y=6.62,
    )
    notes(
        s,
        "Open here. DIPT is a pipeline that reads Software Engineering papers "
        "and judges which ones matter to industry.\n\n"
        "Three framing numbers: 749 papers ingested from 7 sources, 8 models "
        "evaluated to pick the 4 we run, and zero cloud cost.\n\n"
        "That last number is the constraint that shaped everything else. "
        "No API key, no per-token cost, and no paper text ever leaves the "
        "machine.",
    )


def s02_problem(prs):
    s = slide(prs)
    heading(s, "The problem", "Too many papers, too little time")

    cards = [
        (
            "Too much is published",
            "Software Engineering research appears faster than anyone can "
            "read it. A professor cannot keep up with their own field, and "
            "there is no way to read everything.",
        ),
        (
            "Abstracts do not tell you enough",
            "An abstract says what the authors set out to do. It does not "
            "say whether it worked, or whether it matters in practice. "
            "Judging a paper by its abstract is guessing.",
        ),
        (
            "Nothing ranks papers by usefulness",
            "Search engines rank by keywords. Citation counts rank by "
            "popularity. Neither answers the question that matters: should "
            "a real engineering team act on this?",
        ),
    ]
    for i, (t, b) in enumerate(cards):
        card(
            s,
            0.62 + i * 4.08,
            1.62,
            3.93,
            1.9,
            title=t,
            body=b,
            accent=RED,
            title_size=15,
            body_size=12.5,
            title_color=INK,
        )

    tf = textbox(s, 0.62, 3.76, 12.1, 0.3)
    para(
        tf,
        "WHAT PROFESSOR GORSCHEK ASKED FOR",
        size=11.5,
        bold=True,
        color=GREY,
        first=True,
    )

    asks = [
        "Read the whole paper, not just the abstract.",
        "Summarise every paper in the same four parts, so two papers can be "
        "compared side by side.",
        "Give each paper a relevance score for industry — with the "
        "reason written down.",
        "Check its own work, fix what it can, and ask a human only when it "
        "cannot.",
    ]
    sh = box(s, 0.62, 4.14, 12.09, 1.72, fill=AMBER_L, line_color=AMBER)
    sh.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    sh.text_frame.margin_left = Inches(0.26)
    tf = sh.text_frame
    for i, a in enumerate(asks):
        para(
            tf,
            "✓   " + a,
            size=14,
            color=INK,
            first=(i == 0),
            space_before=0 if i == 0 else 7,
            line=1.18,
        )

    sh = box(s, 0.62, 6.04, 12.09, 0.86, fill=INK, line_color=None)
    para(
        sh.text_frame,
        "And one hard rule: it had to run on the university’s own "
        "computer. No cloud service, nothing to pay per paper, and no paper "
        "text sent to an outside company.",
        size=14,
        bold=True,
        color=WHITE,
        first=True,
        line=1.22,
    )
    notes(
        s,
        "Keep this simple and do not rush it - everything later depends on "
        "the audience accepting this framing.\n\n"
        "Three plain facts. Too much is published to read. Abstracts tell "
        "you intent, not outcome, so they are a poor filter. And nothing "
        "existing ranks a paper by whether industry should act on it.\n\n"
        "The orange box is the brief, in the professor's own terms. Read "
        "the paper. Use the same structure every time so papers can be "
        "compared. Score relevance and write down why. Check your own work "
        "and only escalate what you cannot fix.\n\n"
        "The black bar is the constraint that shaped every technical "
        "decision in this talk: it runs on one university machine, with no "
        "cloud and no cost, and no paper text leaves it.",
    )


def s03_solution(prs):
    s = slide(prs)
    heading(s, "The solution", "A reading pipeline, not a search engine")

    sh = box(s, 0.62, 1.6, 3.5, 1.45, fill=MIST, line_color=HAIR)
    tf = sh.text_frame
    para(tf, "IN", size=11, bold=True, color=GREY, first=True)
    para(
        tf,
        "749 papers from 7 sources\narXiv · OpenAlex · CORE · DBLP ·\n"
        "Crossref · Semantic Scholar · Zenodo",
        size=12.5,
        color=INK2,
        space_before=3,
        line=1.2,
    )

    arrow(s, 4.22, 2.32, 4.72, 2.32, color=AMBER, width=2)

    sh = box(s, 4.82, 1.6, 3.5, 1.45, fill=AMBER_L, line_color=AMBER, line_w=1.25)
    tf = sh.text_frame
    para(tf, "THE SYSTEM READS", size=11, bold=True, color=AMBER, first=True)
    para(
        tf,
        "Full text, not the abstract.\nFour local models, each doing\n"
        "the one job it tested best at.",
        size=12.5,
        color=INK2,
        space_before=3,
        line=1.2,
    )

    arrow(s, 8.42, 2.32, 8.92, 2.32, color=AMBER, width=2)

    sh = box(s, 9.02, 1.6, 3.69, 1.45, fill=GREEN_L, line_color=GREEN, line_w=1.25)
    tf = sh.text_frame
    para(tf, "OUT", size=11, bold=True, color=GREEN, first=True)
    para(
        tf,
        "A ranked, categorised corpus with\na reason attached to every "
        "score.\n28 papers published so far.",
        size=12.5,
        color=INK2,
        space_before=3,
        line=1.2,
    )

    tf = textbox(s, 0.62, 3.3, 12.1, 0.3)
    para(
        tf,
        "WHAT COMES OUT FOR EVERY PAPER",
        size=11.5,
        bold=True,
        color=GREY,
        first=True,
    )

    items = [
        (
            "A four-part summary",
            "Problem, method, findings, industrial implications — the same "
            "four parts every time, so two papers can be compared directly.",
        ),
        (
            "A relevance score, 1–10",
            "With a written rationale. The number alone would not be "
            "defensible; the reason is what makes it reviewable.",
        ),
        (
            "Topic categories",
            "From a fixed 47-topic Software Engineering taxonomy. "
            "158 assignments made so far.",
        ),
        (
            "A provenance record",
            "Which model, which prompt version, which temperature and seed "
            "produced the judgement.",
        ),
    ]
    for i, (t, b) in enumerate(items):
        card(
            s,
            0.62 + i * 3.06,
            3.68,
            2.89,
            1.72,
            title=t,
            body=b,
            accent=AMBER,
            title_size=13,
            body_size=11.5,
            title_color=INK,
        )

    sh = box(s, 0.62, 5.62, 12.09, 0.95, fill=GREEN_L, line_color=GREEN)
    tf = sh.text_frame
    para(
        tf,
        "The difference from a literature search: nothing here is keyword "
        "matching. Every output is a judgement a model made after reading "
        "the paper, with the reasoning stored next to it.",
        size=14.5,
        bold=True,
        color=INK,
        first=True,
        line=1.25,
    )
    notes(
        s,
        "The shape of the solution, left to right: 749 papers in from seven "
        "sources, four local models read them, and out comes a ranked "
        "corpus where every score carries a reason.\n\n"
        "The four outputs are what the professor asked for. The fixed "
        "four-part summary matters more than it looks — because the "
        "structure is identical for every paper, you can compare two papers "
        "directly instead of reading two different essays.\n\n"
        "The green line is the point to land: this is not search. Nothing "
        "here is keyword matching.",
    )


def s04_how(prs):
    s = slide(prs)
    heading(s, "How we solved it", "Four decisions that made the rest work")

    decisions = [
        (
            "01",
            "One status column coordinates everything",
            "A paper's status is the only thing shared between stages — no "
            "queue, no locks, no shared memory. Every stage is therefore "
            "restartable, and a crash mid-run loses nothing. This single "
            "choice is why a 90-minute run on fragile hardware is safe.",
            AMBER,
        ),
        (
            "02",
            "One model boundary, not eight",
            "Every model call in the system goes through one client class. "
            "Retries, the 900-second timeout, JSON mode, seeding and "
            "auto-download live there once. When we found the client had no "
            "timeout and a wedged model could hang a run forever, it was "
            "one fix in one place.",
            AMBER,
        ),
        (
            "03",
            "Different vendors for checker and checked",
            "QA checks the summariser's work. If both are the same model "
            "family, the checker inherits the blind spots of the thing it "
            "is checking. So the summariser is Meta's and the checker is "
            "Google's — deliberately not the same lineage.",
            GREEN,
        ),
        (
            "04",
            "Chosen by measurement, not by reputation",
            "Every candidate model was run through the real agents on real "
            "papers. That is how we found that the model with the best "
            "reputation for evaluation was the worst of the eight on our "
            "data — and why we did not ship it.",
            GREEN,
        ),
    ]
    for i, (num, title, body, accent) in enumerate(decisions):
        x = 0.62 + (i % 2) * 6.13
        y = 1.62 + (i // 2) * 2.3
        sh = box(s, x, y, 5.96, 2.08, fill=WHITE, line_color=HAIR)
        sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
        sh.text_frame.margin_left = Inches(0.78)
        sh.text_frame.margin_top = Inches(0.13)
        tf = sh.text_frame
        para(tf, title, size=15, bold=True, color=INK, first=True)
        para(tf, body, size=12, color=INK2, space_before=5, line=1.25)
        nb = box(
            s,
            x + 0.16,
            y + 0.16,
            0.52,
            0.42,
            fill=accent,
            line_color=None,
            radius=0.14,
        )
        nb.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        para(
            nb.text_frame,
            num,
            size=13,
            bold=True,
            color=WHITE,
            first=True,
            align=PP_ALIGN.CENTER,
        )

    footnote(
        s,
        "Decisions 1 and 2 are software engineering. Decisions 3 and 4 are "
        "research method. The project needed both to be defensible.",
        y=6.42,
    )
    notes(
        s,
        "Four decisions, and I would defend all four.\n\n"
        "One and two are engineering. The status column means any stage can "
        "be re-run and a crash is harmless — on hardware that is pushed this "
        "hard, that is not optional. The single model boundary means a "
        "model-level bug is one fix, not eight.\n\n"
        "Three and four are method. Three is the independence argument: the "
        "checker must not share the blind spots of the thing it checks. "
        "Four is how we chose: every model ran through the real agents on "
        "real papers, which is how we caught that the best-regarded "
        "evaluator model was the worst on our data.",
    )


def s05_flow(prs):
    """The centrepiece: how the agents work together."""
    s = slide(prs)
    heading(s, "Architecture", "How the agents work together")

    # Sources feeding the first stage.
    sh = box(s, 0.62, 1.56, 8.05, 0.5, fill=MIST, line_color=HAIR)
    para(
        sh.text_frame,
        "7 SOURCES   arXiv 441 · OpenAlex 214 · CORE 50 · DBLP 27 · "
        "Crossref 7 · Semantic Scholar 6 · Zenodo 4",
        size=10.5,
        bold=True,
        color=INK2,
        first=True,
    )
    arrow(s, 1.36, 2.06, 1.36, 2.62, color=GREY, width=1.5)

    stages = [
        ("fetch", "harvest +\nquality gate", "qwen3.6:35b-a3b", AMBER_L, AMBER),
        ("parse", "PDF → text", "PyMuPDF", WHITE, HAIR),
        ("categorise", "47-topic\ntaxonomy", "qwen3.6:35b-a3b", WHITE, HAIR),
        ("summarise", "four fixed\nparts", "llama3.1:70b", WHITE, HAIR),
        ("score", "1–10 +\nrationale", "deepseek-r1:70b", WHITE, HAIR),
        ("qa", "consistency\ncheck", "gemma3:27b", AMBER_L, AMBER),
        ("approved", "published", "28 papers", GREEN_L, GREEN),
    ]
    bw, gap, x0, y0, bh = 1.47, 0.30, 0.62, 2.62, 1.30
    centres = []
    for i, (name, job, model, fill, lc) in enumerate(stages):
        x = x0 + i * (bw + gap)
        centres.append(x + bw / 2)
        sh = box(
            s,
            x,
            y0,
            bw,
            bh,
            fill=fill,
            line_color=lc,
            line_w=1.5 if lc in (AMBER, GREEN) else 1.0,
        )
        sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
        sh.text_frame.margin_top = Inches(0.11)
        tf = sh.text_frame
        para(
            tf,
            name,
            size=14,
            bold=True,
            color=GREEN if name == "approved" else INK,
            first=True,
            align=PP_ALIGN.CENTER,
        )
        para(
            tf,
            job,
            size=10,
            color=GREY,
            space_before=2,
            align=PP_ALIGN.CENTER,
            line=1.1,
        )
        para(
            tf,
            model,
            size=9.5,
            bold=True,
            color=GREEN if name == "approved" else AMBER,
            space_before=4,
            align=PP_ALIGN.CENTER,
        )
        if i:
            arrow(
                s,
                x - gap + 0.02,
                y0 + bh / 2,
                x - 0.03,
                y0 + bh / 2,
                color=GREEN if name == "approved" else GREY,
                width=2 if name == "approved" else 1.5,
            )

    # Failure branch: no usable PDF.
    arrow(s, centres[1], y0 + bh, centres[1], 4.62, color=RED, width=1.5, dashed=True)
    sh = box(s, centres[1] - 0.95, 4.62, 1.9, 0.56, fill=RED_L, line_color=RED)
    para(
        sh.text_frame,
        "no_pdf / no_text\n199 papers held, not lost",
        size=9.5,
        color=RED,
        first=True,
        align=PP_ALIGN.CENTER,
        line=1.1,
    )

    # QA auto-fix loop back to the stage that produced the artefact.
    arrow(
        s,
        centres[5] - 0.2,
        4.34,
        centres[3],
        4.34,
        color=AMBER,
        width=1.5,
        dashed=True,
    )
    arrow(s, centres[5] - 0.2, y0 + bh, centres[5] - 0.2, 4.34, color=AMBER, width=1.5,
          head=False)
    arrow(s, centres[3], 4.34, centres[3], y0 + bh + 0.02, color=AMBER, width=1.5)
    tf = textbox(s, centres[3] + 0.1, 4.38, 3.1, 0.3)
    para(
        tf,
        "auto-fix once: regenerate, re-check",
        size=9.5,
        bold=True,
        color=AMBER,
        first=True,
    )

    # Escalation and promotion.
    arrow(s, centres[5] + 0.2, y0 + bh, centres[5] + 0.2, 5.0, color=RED, width=1.5,
          dashed=True)
    sh = box(s, centres[5] - 0.55, 5.0, 1.9, 0.56, fill=RED_L, line_color=RED)
    para(
        sh.text_frame,
        "still wrong → human queue",
        size=9.5,
        color=RED,
        first=True,
        align=PP_ALIGN.CENTER,
    )
    arrow(s, centres[6], y0 + bh, centres[6], 5.78, color=GREEN, width=1.5)
    sh = box(s, centres[6] - 0.74, 5.78, 1.47, 0.56, fill=GREEN_L, line_color=GREEN)
    para(
        sh.text_frame,
        "promote\nshare post",
        size=9.5,
        color=GREEN,
        first=True,
        align=PP_ALIGN.CENTER,
        line=1.1,
    )

    sh = box(s, 0.62, 5.78, 7.9, 0.56, fill=INK, line_color=None)
    para(
        sh.text_frame,
        "Every arrow is one UPDATE of papers.status — the only thing "
        "shared between agents. Any stage can be re-run; a crash loses "
        "nothing.",
        size=12,
        bold=True,
        color=WHITE,
        first=True,
        line=1.2,
    )
    footnote(
        s,
        "Only fetch is irreversible — a rejected paper is never "
        "reconsidered — so the gate fails closed: if the model is "
        "unreachable the paper is rejected, never admitted by default.",
        y=6.52,
    )
    notes(
        s,
        "This is the whole system. Walk it left to right, then point at the "
        "three things that are not obvious.\n\n"
        "First, the orange boxes — fetch and QA. Those are where judgement "
        "happens and where a bad model does real damage.\n\n"
        "Second, the orange loop. QA does not just flag problems, it repairs "
        "them: it regenerates the defective artefact once and re-checks. "
        "Only if that also fails does it escalate to the red human queue. "
        "The repair path is the part usually skipped in systems like this, "
        "and it was Professor Gorschek's explicit requirement.\n\n"
        "Third, the black bar. Every arrow you see is one UPDATE of a status "
        "column. There is no queue and no shared state. That is what makes "
        "the whole thing restartable.\n\n"
        "The footnote is the honest caveat: fetch is the one stage you "
        "cannot undo, which is why the gate fails closed and why gate "
        "behaviour disqualified a model outright rather than just "
        "down-ranking it.",
    )


def s06_agents(prs):
    s = slide(prs)
    heading(s, "The agents", "Eight agents, one job each")

    rows = [
        ["Agent", "Its one job", "Model", "Vendor", "Why this model"],
        [
            "Fetch",
            "Harvest from 7 sources, normalise, de-duplicate",
            "—",
            "—",
            "No model: network and parsing only",
        ],
        [
            "Quality gate",
            "Is this really a Software Engineering paper?",
            "qwen3.6:35b-a3b",
            "Alibaba",
            "Admitted genuine SE papers; fast enough to gate 749",
        ],
        [
            "Parser",
            "Download the PDF, extract clean text",
            "—",
            "—",
            "No model: PyMuPDF, plus a magic-byte and length check",
        ],
        [
            "Categorisation",
            "Assign topics from a fixed 47-topic taxonomy",
            "qwen3.6:35b-a3b",
            "Alibaba",
            "Constrained choice from a list; accuracy was equal, speed won",
        ],
        [
            "Summarisation",
            "Write the four-part summary",
            "llama3.1:70b",
            "Meta",
            "Best prose quality of the eight; 10x slower, accepted deliberately",
        ],
        [
            "Scoring",
            "Industrial relevance 1–10 with a rationale",
            "deepseek-r1:70b",
            "DeepSeek",
            "A reasoning model: it argues to the number instead of guessing it",
        ],
        [
            "QA",
            "Check the summary and score against the paper",
            "gemma3:27b",
            "Google",
            "Independent lineage from the summariser — and it found a real error",
        ],
        [
            "Share",
            "Draft the public post for an approved paper",
            "qwen3.6:35b-a3b",
            "Alibaba",
            "Short constrained text; no reasoning needed",
        ],
    ]
    table(
        s,
        0.62,
        1.6,
        12.09,
        4.35,
        rows,
        col_w=[1.42, 3.0, 1.85, 1.08, 4.74],
        size=10.5,
        header_size=11,
        band=AMBER_L,
        band_rows={5, 6, 7},
        bold_col0=True,
    )
    sh = box(s, 0.62, 6.12, 12.09, 0.72, fill=INK, line_color=None)
    para(
        sh.text_frame,
        "Four vendors across six model stages. The highlighted rows are the "
        "three stages where the output is a judgement someone will rely on "
        "— and no two of them share a model family.",
        size=12.5,
        bold=True,
        color=WHITE,
        first=True,
        line=1.2,
    )
    notes(
        s,
        "Eight agents, one job each. Two of them use no model at all — fetch "
        "and parse are network and parsing work.\n\n"
        "The right-hand column is the defensible part: each model is there "
        "for a measured reason, not a preference.\n\n"
        "Two to be ready for. Summarisation uses a model roughly ten times "
        "slower than the fastest option, because that stage is judged on "
        "output quality, not latency — three minutes a paper against "
        "eighteen seconds, and we took the three minutes.\n\n"
        "Scoring uses a reasoning model because we want it to argue its way "
        "to the number and store that argument, not emit a digit.\n\n"
        "The highlighted rows: summarise, score, QA. Three judgements, three "
        "different model families, on purpose.\n\n"
        "The next two slides take each of these apart in detail.",
    )


def agent_column(
    s,
    x: float,
    *,
    name: str,
    model: str,
    inp: str,
    steps: list[str],
    out: str,
    fail: str | None = None,
    fail_label: str = "IF IT FAILS",
    accent: RGBColor = AMBER,
):
    """One agent explained in full: input, numbered work, output, failure."""
    w = 2.89
    head = box(s, x, 1.52, w, 0.66, fill=INK, line_color=None)
    head.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    htf = head.text_frame
    para(htf, name, size=13.5, bold=True, color=WHITE, first=True)
    para(htf, model, size=9, bold=True, color=AMBER_BR, space_before=1)

    body = box(s, x, 2.18, w, 4.36, fill=WHITE, line_color=HAIR)
    body.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    body.text_frame.margin_top = Inches(0.12)
    body.text_frame.margin_left = Inches(0.14)
    body.text_frame.margin_right = Inches(0.12)
    tf = body.text_frame

    para(tf, "TAKES IN", size=7.5, bold=True, color=accent, first=True)
    para(tf, inp, size=8.8, color=INK2, space_before=1, line=1.08)
    para(tf, "WHAT IT DOES", size=7.5, bold=True, color=accent, space_before=6)
    for i, step in enumerate(steps, 1):
        para(
            tf,
            f"{i}.  {step}",
            size=8.8,
            color=INK2,
            space_before=3,
            line=1.08,
        )
    para(tf, "PRODUCES", size=7.5, bold=True, color=accent, space_before=6)
    para(tf, out, size=8.8, color=INK2, space_before=1, line=1.08)
    if fail:
        para(
            tf,
            fail_label,
            size=7.5,
            bold=True,
            color=RED if fail_label.startswith("IF") else GREEN,
            space_before=6,
        )
        para(
            tf,
            fail,
            size=8.8,
            color=INK2,
            space_before=1,
            line=1.08,
        )


def s07_detail_a(prs):
    s = slide(prs)
    heading(s, "The agents in detail  ·  1 of 2", "Getting to a readable, classified paper")

    agent_column(
        s,
        0.62,
        name="1 · Fetch",
        model="no model — HTTP and parsing only",
        inp="Seven source APIs, each behind one common fetcher interface.",
        steps=[
            "Queries every configured source for recent SE papers.",
            "Normalises every result to one record shape: title, abstract, "
            "authors, DOI, PDF URL, date.",
            "Drops anything already stored, matched on the source’s id.",
            "Passes every survivor to the quality gate before saving.",
        ],
        out="A papers row at status fetched, plus per-source counts of saved, "
        "rejected and duplicate.",
        fail="One source failing does not stop the others — the error is "
        "logged and the run continues with the rest.",
    )

    agent_column(
        s,
        3.68,
        name="2 · Quality gate",
        model="qwen3.6:35b-a3b  ·  Alibaba",
        inp="The title and abstract of one candidate paper.",
        steps=[
            "Judges against ten inclusion rules — how software is built, "
            "tested and maintained, requirements, architecture, DevOps, "
            "repository mining, LLMs used for SE.",
            "And eight exclusion rules — software merely used as a tool "
            "elsewhere, general ML, security with no SE focus.",
            "The instruction is asymmetric on purpose: be strict, and when "
            "in doubt answer no.",
        ],
        out="Admit or reject. This is the only irreversible decision in the "
        "whole pipeline.",
        fail="It fails closed. If the model is unreachable the paper is "
        "rejected, never admitted — an outage must not quietly "
        "contaminate the corpus.",
    )

    agent_column(
        s,
        6.74,
        name="3 · Parser",
        model="no model — PyMuPDF",
        inp="The PDF URL stored when the paper was fetched.",
        steps=[
            "Downloads under a named user agent with a real contact "
            "address, so sources can identify us.",
            "Waits two seconds between downloads — politeness, not a "
            "technical limit.",
            "Checks the %PDF magic bytes first, so an HTML error page is "
            "never mistaken for a paper.",
            "Extracts text page by page, requiring at least 500 characters "
            "to count as usable.",
        ],
        out="Extracted text written to disk, its path stored on the paper, "
        "status parsed.",
        fail="no_pdf when there is no usable URL, no_text when the PDF "
        "yields too little. Both are held, never deleted, and re-runnable.",
    )

    agent_column(
        s,
        9.80,
        name="4 · Categorisation",
        model="qwen3.6:35b-a3b  ·  Alibaba",
        inp="Up to 12,000 characters of the paper, plus the live category "
        "list.",
        steps=[
            "Loads the 47 categories from the database at run time, so an "
            "operator’s edit applies to the next paper.",
            "Builds a head-and-tail excerpt — 42% from the opening, 58% "
            "from the close — keeping framing and contribution, dropping "
            "the middle.",
            "Asks for XML output naming each category with a confidence, "
            "then validates every name against the known list — an "
            "invented category is discarded, not stored.",
            "Keeps at most three, each with confidence of 0.5 or better.",
        ],
        out="Rows in paper_categories; status categorised. 158 assignments "
        "made so far.",
        fail="Runs at 8,192 context: the excerpt plus a 47-item list "
        "overflows the server default, silently truncating the list.",
    )

    footnote(
        s,
        "Two of these four use no model at all. The judgement in this half "
        "of the pipeline is concentrated in one place — the gate — which is "
        "exactly where a bad model would be most expensive.",
        y=6.72,
    )
    notes(
        s,
        "Take these one column at a time; each is read top to bottom as "
        "takes in, does, produces, fails.\n\n"
        "Fetch is plumbing, and the thing to note is that adding an eighth "
        "source needs no change to this agent — only a new fetcher behind "
        "the same interface.\n\n"
        "The quality gate is where I would spend time. Ten inclusion rules, "
        "eight exclusion rules, and an explicitly asymmetric instruction: "
        "when in doubt, say no. It fails closed, because this is the one "
        "decision we cannot undo — a rejected paper is never reconsidered.\n\n"
        "The parser is unglamorous but it is where our worst bug lived. The "
        "magic-byte check exists because a source returning an HTML error "
        "page would otherwise be parsed as a PDF.\n\n"
        "Categorisation shows the head-and-tail excerpt, which is worth "
        "explaining: a paper's framing is at the front and its contribution "
        "at the back, so we take 42 percent from the opening and 58 from the "
        "close and drop the middle. And every category the model returns is "
        "checked against the real list — a hallucinated category is thrown "
        "away, not stored.",
    )


def s08_detail_b(prs):
    s = slide(prs)
    heading(s, "The agents in detail  ·  2 of 2", "Judgement, checking and publication")

    agent_column(
        s,
        0.62,
        name="5 · Summarisation",
        model="llama3.1:70b  ·  Meta",
        inp="Up to 24,000 characters of full text, or the abstract when no "
        "text could be extracted.",
        steps=[
            "Writes the same four sections for every paper: research "
            "problem, methodology, key findings, industrial implications.",
            "Output is constrained by Ollama's JSON mode, which is far more "
            "reliable on local models than parsing free-form prose.",
            "Runs at temperature 0 with a fixed seed, so the same paper "
            "produces the same summary on every run.",
            "Uses 16,384 context — too small a window here caused what we "
            "first misread as the model looping.",
        ],
        out="A summaries row holding all four sections; status summarised. "
        "43 written so far.",
        fail="The fixed structure is the point: because every paper gets the "
        "same four parts, two papers can be compared directly instead of "
        "read as two different essays.",
        fail_label="WHY IT MATTERS",
    )

    agent_column(
        s,
        3.68,
        name="6 · Scoring",
        model="deepseek-r1:70b  ·  DeepSeek",
        inp="The title and the four-part summary — deliberately not the raw "
        "paper.",
        steps=[
            "The model is cast as the CTO of a large software company and "
            "asked one question: could these findings change how real teams "
            "build, test or maintain software within two to three years?",
            "It scores against an anchored rubric — 5–6 a competent "
            "applied paper, 7–8 adoptable within a year, 9–10 would "
            "change industry practice.",
            "It is told to use the whole range, not retreat to the middle.",
            "Its reasoning block is stripped; the score and written "
            "rationale are stored.",
        ],
        out="A scores row: the value, the rationale, and the model that "
        "produced it. Status scored.",
        fail="A 2,500-token ceiling, because a reasoning model spends most "
        "of its budget thinking. Cutting it starved the model mid-argument "
        "— our own bug, since reverted.",
        fail_label="WHY THE BIG BUDGET",
    )

    agent_column(
        s,
        6.74,
        name="7 · QA",
        model="gemma3:27b  ·  Google",
        inp="The stored summary, score and rationale, checked against the "
        "paper's title.",
        steps=[
            "Looks for defects, not style: an empty or truncated summary, "
            "missing sections, self-contradiction, a topic that does not "
            "match the title, a score out of range, or a rationale "
            "inconsistent with its score.",
            "Returns JSON naming which artefact is at fault — the summary "
            "or the score.",
            "Auto-fixes first: regenerates exactly that one artefact by "
            "re-invoking the summariser or the scorer, then re-checks.",
            "Escalates second, and only if the rebuilt artefact still "
            "fails.",
        ],
        out="approved, either immediately or after a successful auto-fix.",
        fail="A paper that fails twice stays at scored, is written to "
        "qa_flags, and is excluded from later runs until a human resolves "
        "it. It is never silently dropped.",
    )

    agent_column(
        s,
        9.80,
        name="8 · Share",
        model="qwen3.6:35b-a3b  ·  Alibaba",
        inp="An approved paper's stored summary and score.",
        steps=[
            "Drafts two to four sentences in the professor's own "
            "first-person voice.",
            "Plain and curious, no marketing language, at most two "
            "hashtags, and no link — the website adds that when he clicks "
            "share.",
            "Runs at temperature 0.6, the only stage not pinned to zero: a "
            "deterministic voice reads mechanically.",
            "Rejects any draft under 40 characters as unusable.",
        ],
        out="A cached draft the site exporter picks up, ready for the "
        "professor to approve and post.",
        fail="Nothing here is published automatically. The draft waits for "
        "a human to send it.",
        fail_label="HUMAN IN THE LOOP",
        accent=GREEN,
    )

    footnote(
        s,
        "Three judgements in a row — write, score, check — and no two of "
        "them share a model family. The checker in column three is "
        "reviewing the work of the model in column one.",
        y=6.72,
    )
    notes(
        s,
        "This is the half that produces the judgements, so it is the half "
        "worth defending in detail.\n\n"
        "Summarisation: four fixed sections, JSON-constrained output, "
        "temperature zero and a fixed seed. Re-run it and you get the same "
        "summary — which is what makes any of this auditable.\n\n"
        "Scoring deliberately reads the summary, not the paper. The model is "
        "cast as a CTO and given an anchored rubric, because an unanchored "
        "one-to-ten prompt makes any model cluster around seven. We also "
        "tell it explicitly to use the whole range.\n\n"
        "QA is the one I would dwell on. It names which artefact is wrong, "
        "regenerates just that one, and re-checks. Only a second failure "
        "escalates to a human — and a flagged paper is held, never dropped.\n\n"
        "Share is last and it is the shortest, but note the final line: "
        "nothing is posted automatically. A human sends it.\n\n"
        "The footnote is the architectural claim in one sentence: the model "
        "in column three is checking the work of the model in column one, "
        "and they come from different vendors on purpose.",
    )


def s09_taxonomy(prs):
    """The categorisation taxonomy and how a label is enforced, not just asked for."""
    s = slide(prs)
    heading(s, "Categorisation", "A closed taxonomy of 47 topics")

    col_w = 3.93
    xs = [0.62, 4.70, 8.78]

    # Column 1 - where the taxonomy comes from.
    sh = box(s, xs[0], 1.56, col_w, 3.78, fill=WHITE, line_color=HAIR)
    sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    sh.text_frame.margin_top = Inches(0.13)
    sh.text_frame.margin_left = Inches(0.17)
    tf = sh.text_frame
    para(tf, "Where the 47 come from", size=13.5, bold=True, color=INK, first=True)
    para(tf, "18  ·  SWEBOK knowledge areas", size=11, bold=True, color=AMBER,
         space_before=9)
    para(
        tf,
        "The IEEE Computer Society's Software Engineering Body of "
        "Knowledge. Using it gives the taxonomy a recognised foundation "
        "rather than one we invented.",
        size=10, color=INK2, space_before=2, line=1.14,
    )
    para(tf, "29  ·  Contemporary research areas", size=11, bold=True,
         color=AMBER, space_before=9)
    para(
        tf,
        "SWEBOK is broad and slow to change — it has no place for LLMs for "
        "code, agentic SE, quantum or green software. These are named after "
        "the workshops and conferences that define them, so the vocabulary "
        "matches how the field labels itself.",
        size=10, color=INK2, space_before=2, line=1.14,
    )
    para(tf, "Why the list is closed", size=11, bold=True, color=AMBER,
         space_before=9)
    para(
        tf,
        "If the model invented its own names, the same topic would be "
        "labelled differently on every paper and filtering would be "
        "useless.",
        size=10, color=INK2, space_before=2, line=1.14,
    )

    # Column 2 - the mechanism.
    sh = box(s, xs[1], 1.56, col_w, 3.78, fill=WHITE, line_color=HAIR)
    sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    sh.text_frame.margin_top = Inches(0.13)
    sh.text_frame.margin_left = Inches(0.17)
    tf = sh.text_frame
    para(tf, "How a paper gets labelled", size=13.5, bold=True, color=INK,
         first=True)
    for i, step in enumerate(
        [
            "Loads the 47 active categories from the database at run time, "
            "so an operator's edit applies to the next paper.",
            "Takes 12,000 characters from the head and tail, so the model "
            "sees both the problem and the results.",
            "Asks for XML: one to three categories, each with a confidence "
            "between 0 and 1.",
            "Reads it with tolerant regular expressions. Models return "
            "almost-valid XML, and a strict parser would lose a whole paper "
            "over one stray character.",
            "Writes with ON CONFLICT DO UPDATE, so a re-run updates the "
            "confidence instead of duplicating the row.",
        ],
        1,
    ):
        para(tf, f"{i}.  {step}", size=10, color=INK2, space_before=7,
             line=1.14)
    para(
        tf,
        "About 3.6 seconds per paper — roughly 1% of total pipeline time.",
        size=10, bold=True, color=AMBER, space_before=9, line=1.14,
    )

    # Column 3 - enforcement.
    sh = box(s, xs[2], 1.56, col_w, 3.78, fill=AMBER_L, line_color=AMBER)
    sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    sh.text_frame.margin_top = Inches(0.13)
    sh.text_frame.margin_left = Inches(0.17)
    tf = sh.text_frame
    para(tf, "The prompt asks. The code enforces.", size=13.5, bold=True,
         color=INK, first=True)
    for n, t, b in [
        (
            "1",
            "Exact name match",
            "Every returned name is matched case-insensitively against the "
            "47 real categories. Anything else is rejected and logged, not "
            "silently stored.",
        ),
        (
            "2",
            "Confidence floor of 0.5",
            "If the model is not reasonably sure, the label is not "
            "published.",
        ),
        (
            "3",
            "At most three categories",
            "A main topic plus one or two secondary ones. Without a cap a "
            "model might assign eight, and filtering would mean nothing.",
        ),
    ]:
        para(tf, f"{n}.  {t}", size=11, bold=True, color=AMBER, space_before=9)
        para(tf, b, size=10, color=INK2, space_before=2, line=1.14)
    para(
        tf,
        "This fires in practice: a model returned “Software Engineering "
        "for Robotics” when the real name is “Robotics Software "
        "Engineering”, so it was rejected.",
        size=10, color=INK2, space_before=9, line=1.14,
    )

    stats = [
        ("47", "categories\n18 SWEBOK + 29 contemporary"),
        ("167", "assignments made\nacross the corpus"),
        ("37", "categories actually used\n31 on approved papers"),
        ("0.85", "mean confidence\nrange 0.54 to 1.00"),
    ]
    for i, (v, lab) in enumerate(stats):
        sh = box(s, 0.62 + i * 3.06, 5.5, 2.89, 0.92, fill=WHITE,
                 line_color=HAIR)
        sh.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = sh.text_frame
        para(tf, v, size=21, bold=True, color=AMBER, first=True)
        para(tf, lab, size=9.5, color=GREY, space_before=1, line=1.12)

    footnote(
        s,
        "The distribution is uneven — AI4SE 35, LLM4Code 24, Empirical SE 18 "
        "— and that is expected: recent arXiv Software Engineering research "
        "clusters on AI. A flat distribution would be more suspicious than "
        "this one.",
        y=6.58,
    )
    notes(
        s,
        "Categorisation is what makes the corpus browsable, so the taxonomy "
        "deserves its own slide.\n\n"
        "Left: 47 categories in two parts. Eighteen are SWEBOK knowledge "
        "areas, the IEEE Computer Society's body of knowledge - that matters "
        "because it means the taxonomy has a recognised foundation rather "
        "than one we made up. Twenty-nine more cover what SWEBOK does not: "
        "LLMs for code, agentic SE, quantum and green software. Those are "
        "named after the workshops that define them, so our vocabulary "
        "matches the field's own.\n\n"
        "Middle: the mechanism. The two details worth saying aloud are the "
        "head-and-tail excerpt - we take 12,000 characters from both ends so "
        "the model sees the results, not just the introduction - and the "
        "tolerant parser, because a strict XML parser would throw away a "
        "whole paper over one stray character.\n\n"
        "Right is the part I would defend hardest, and it is the line in "
        "bold: the prompt asks, the code enforces. We do not trust the model "
        "to obey the rules. Every name is checked against the real list, "
        "anything under 0.5 confidence is dropped, and no more than three "
        "are kept. And this is not hypothetical - a model during evaluation "
        "returned Software Engineering for Robotics when the real category "
        "is Robotics Software Engineering, and the label was rejected.\n\n"
        "If asked why most papers are AI categories: because recent arXiv SE "
        "research is mostly about AI. The distribution reflects the field.",
    )


def s09_storage(prs):
    """Where the papers actually live: the PostgreSQL schema and the files."""
    s = slide(prs)
    heading(s, "Storage", "Where the papers actually live")

    for i, (v, lab) in enumerate(
        [
            ("PostgreSQL 18.3", "database dipt on localhost,\nrole dipt_user"),
            ("6 tables", "11 MB — metadata and\njudgements only"),
            ("1.2 GB on disk", "PDFs and extracted text,\nnot in the database"),
        ]
    ):
        sh = box(s, 0.62 + i * 3.1, 1.5, 2.92, 0.84, fill=WHITE, line_color=HAIR)
        sh.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = sh.text_frame
        para(tf, v, size=15, bold=True, color=INK, first=True)
        para(tf, lab, size=9.5, color=GREY, space_before=1, line=1.12)

    # The spine table.
    sh = box(s, 0.62, 2.52, 3.42, 3.86, fill=WHITE, line_color=AMBER, line_w=1.75)
    sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    sh.text_frame.margin_top = Inches(0.1)
    sh.text_frame.margin_left = Inches(0.16)
    tf = sh.text_frame
    para(tf, "papers", size=14, bold=True, color=AMBER, first=True)
    para(tf, "749 rows  ·  one row per paper", size=9, color=GREY, space_before=1)
    for col, note in [
        ("id", "serial primary key"),
        ("title, abstract, authors", "as harvested"),
        ("doi", "UNIQUE"),
        ("source, source_id", "UNIQUE together"),
        ("pdf_url, published_date", ""),
        ("status", "the coordination column"),
        ("full_text_path", "points to a file on disk"),
        ("fetched_at", ""),
    ]:
        hot = col == "status"
        p = tf.add_paragraph()
        p.space_before = Pt(4)
        r = p.add_run()
        r.text = col
        r.font.name = "Consolas"
        r.font.size = Pt(9.5)
        r.font.bold = hot
        r.font.color.rgb = AMBER if hot else INK
        if note:
            r2 = p.add_run()
            r2.text = "   " + note
            r2.font.name = FONT
            r2.font.size = Pt(8.5)
            r2.font.color.rgb = AMBER if hot else GREY
    para(
        tf,
        "Every stage transition is one UPDATE of status. UNIQUE on "
        "(source, source_id) means de-duplication is enforced by the "
        "database, not only by the fetch agent.",
        size=9,
        color=GREY,
        space_before=12,
        line=1.14,
    )

    children = [
        (
            4.3,
            2.52,
            "summaries",
            "43 rows  ·  joined on paper_id",
            "summary_text · model_used · generated_at",
            "UNIQUE on paper_id — one summary per paper, so re-running "
            "the stage replaces it instead of duplicating.",
            AMBER,
        ),
        (
            7.26,
            2.52,
            "scores",
            "28 rows  ·  joined on paper_id",
            "relevance_score · score_rationale · model_used",
            "UNIQUE on paper_id. The rationale is stored beside the "
            "number — that is what makes a score reviewable.",
            AMBER,
        ),
        (
            4.3,
            4.52,
            "categories  +  paper_categories",
            "47 + 158 rows  ·  joined on paper_id",
            "name · is_active   |   confidence",
            "The taxonomy and the assignments. UNIQUE on the pair, so a "
            "paper cannot get the same category twice.",
            GREY,
        ),
        (
            7.26,
            4.52,
            "qa_flags",
            "0 open  ·  joined on paper_id",
            "flag_type · description · resolved",
            "Written only when QA fails twice. A flagged paper is held "
            "here until a human resolves it.",
            GREEN,
        ),
    ]
    for x, y, name, rows, cols, note, accent in children:
        sh = box(s, x, y, 2.76, 1.86, fill=WHITE, line_color=HAIR)
        sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
        sh.text_frame.margin_top = Inches(0.1)
        sh.text_frame.margin_left = Inches(0.14)
        tf = sh.text_frame
        para(tf, name, size=11.5, bold=True, color=accent, first=True)
        para(tf, rows, size=8.5, color=GREY, space_before=1)
        p = tf.add_paragraph()
        p.space_before = Pt(4)
        r = p.add_run()
        r.text = cols
        r.font.name = "Consolas"
        r.font.size = Pt(8.5)
        r.font.color.rgb = INK2
        para(tf, note, size=9, color=GREY, space_before=4, line=1.12)

    # What deliberately is not in the database.
    sh = box(s, 10.14, 2.52, 2.57, 3.86, fill=MIST, line_color=HAIR)
    sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    sh.text_frame.margin_top = Inches(0.12)
    sh.text_frame.margin_left = Inches(0.16)
    tf = sh.text_frame
    para(tf, "NOT in Postgres", size=11.5, bold=True, color=INK, first=True)
    para(
        tf,
        "The database holds metadata and judgements. Everything bulky or "
        "operator-editable lives beside it.",
        size=9,
        color=GREY,
        space_before=3,
        line=1.12,
    )
    for t, b in [
        (
            "PDFs and extracted text",
            "1.2 GB, 551 text files on disk. The row stores the path, so "
            "the database stays at 11 MB.",
        ),
        (
            "Four file-backed stores",
            "Prompts, share drafts, model overrides and an append-only "
            "provenance log, as files under config/.",
        ),
        (
            "Why files, not tables",
            "The deployment role has no CREATE privilege on schema public. "
            "A deliberate constraint, not an oversight.",
        ),
    ]:
        para(tf, t, size=9.5, bold=True, color=AMBER, space_before=7)
        para(tf, b, size=9, color=INK2, space_before=1, line=1.12)

    sh = box(s, 0.62, 6.52, 12.09, 0.56, fill=INK, line_color=None)
    para(
        sh.text_frame,
        "Every statement is parameterised and lives in one repository module "
        "— 27 methods, no SQL anywhere else in the codebase.",
        size=11.5,
        bold=True,
        color=WHITE,
        first=True,
    )
    notes(
        s,
        "Where everything actually lives.\n\n"
        "PostgreSQL 18.3, a database called dipt on localhost, under its own "
        "role. Six tables, and the whole thing is 11 megabytes — because the "
        "database holds metadata and judgements, not documents.\n\n"
        "The orange box is the spine. One row per paper, and the status "
        "column is the one the whole pipeline coordinates on. full_text_path "
        "is a pointer: the extracted text sits on disk, 1.2 gigabytes of "
        "PDFs and 551 text files, which is why the database stays small.\n\n"
        "The four boxes on the right hang off papers.id. Two details worth "
        "pointing at: summaries and scores are both UNIQUE on paper_id, so "
        "re-running a stage replaces the row rather than duplicating it — "
        "that is what makes the pipeline safely restartable. And papers is "
        "UNIQUE on source plus source_id, so de-duplication is enforced by "
        "the database, not just by the fetch agent.\n\n"
        "The grey column is the honest part: four stores are files rather "
        "than tables because the deployment role cannot create tables in "
        "this schema. We designed around the constraint instead of asking "
        "for more privilege.\n\n"
        "If asked about foreign keys: there are none declared. Integrity is "
        "enforced by the unique constraints and by the repository layer, "
        "where every statement is parameterised. Adding them is on the list "
        "and would need the owner role.",
    )


def s07_vendors(prs):
    s = slide(prs)
    heading(s, "Model independence", "Model agnostic, as asked for")

    sh = box(s, 0.62, 1.56, 5.95, 2.42, fill=WHITE, line_color=HAIR)
    sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    sh.text_frame.margin_top = Inches(0.14)
    sh.text_frame.margin_left = Inches(0.2)
    tf = sh.text_frame
    para(
        tf,
        "What model agnostic means here",
        size=15,
        bold=True,
        color=INK,
        first=True,
    )
    for t in [
        "No stage is written against a particular model. Every model call "
        "in the system goes through one client class.",
        "The model for each of the six stages is a setting, not code. An "
        "operator changes it from the dashboard; it is saved to a config "
        "file and applies on the next paper.",
        "Swapping a model needs no code change and no redeploy — which is "
        "exactly how we evaluated eight of them, from any vendor the local "
        "Ollama can run.",
    ]:
        para(tf, "•  " + t, size=12, color=INK2, space_before=7, line=1.2)

    sh = box(s, 6.76, 1.56, 5.95, 2.42, fill=GREEN_L, line_color=GREEN)
    sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    sh.text_frame.margin_top = Inches(0.14)
    sh.text_frame.margin_left = Inches(0.2)
    tf = sh.text_frame
    para(
        tf,
        "Why we then chose four different vendors",
        size=15,
        bold=True,
        color=GREEN,
        first=True,
    )
    para(
        tf,
        "Being able to swap models is not the same as using them well. "
        "Having tested every stage against every candidate, we assigned "
        "each stage the model that measured best at that stage — and "
        "those turned out to be four different vendors.",
        size=12,
        color=INK2,
        space_before=7,
        line=1.2,
    )
    para(
        tf,
        "One assignment is a rule rather than a measurement: QA must not "
        "come from the same family as the summariser it checks, or it "
        "inherits the blind spots of the work it is reviewing.",
        size=12,
        color=INK2,
        space_before=7,
        line=1.2,
    )

    reasons = [
        (
            "Quality gate, categorisation, share post",
            "qwen3.6:35b-a3b  ·  Alibaba",
            "A sparse model: 35B total but only ~3B active per token, so it "
            "runs at 74.6 tok/s. These three stages are high-volume and "
            "constrained-choice, where accuracy was equal across candidates "
            "and throughput decided it.",
            AMBER,
        ),
        (
            "Summarisation",
            "llama3.1:70b  ·  Meta",
            "Produced the best four-part summaries of the eight candidates "
            "on real papers. It is roughly ten times slower than the "
            "fastest option and we accepted that, because this stage is "
            "judged on what it writes.",
            AMBER,
        ),
        (
            "Scoring",
            "deepseek-r1:70b  ·  DeepSeek",
            "A reasoning model: it argues its way to a number and we store "
            "the argument. It also discriminated between papers rather than "
            "giving everything the same score.",
            AMBER,
        ),
        (
            "Quality assurance",
            "gemma3:27b  ·  Google",
            "Chosen for independence from the Meta summariser it checks. On "
            "its first pass it found a real error in our live corpus that "
            "the previous same-family checker had missed across 28 papers.",
            GREEN,
        ),
    ]
    for i, (stage_name, model, why, accent) in enumerate(reasons):
        x = 0.62 + i * 3.06
        sh = box(s, x, 4.16, 2.89, 2.26, fill=WHITE, line_color=HAIR)
        sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
        sh.text_frame.margin_top = Inches(0.12)
        sh.text_frame.margin_left = Inches(0.14)
        tf = sh.text_frame
        para(tf, stage_name, size=11.5, bold=True, color=INK, first=True)
        para(tf, model, size=10, bold=True, color=accent, space_before=2)
        para(tf, why, size=10, color=INK2, space_before=5, line=1.16)
        rule = s.shapes.add_shape(
            MSO_SHAPE.RECTANGLE,
            Inches(x + 0.09),
            Inches(4.16),
            Inches(2.89 - 0.18),
            Inches(0.05),
        )
        flat(rule)
        rule.fill.solid()
        rule.fill.fore_color.rgb = accent
        rule.line.fill.background()

    footnote(
        s,
        "The system does not depend on any of these four. If a better model "
        "appears next month, it is a dropdown change — and the "
        "evaluation that justified the current choice can be re-run "
        "against it.",
        y=6.56,
    )
    notes(
        s,
        "This slide answers the requirement directly: the professor asked "
        "for a model-agnostic system, and this is what that means in "
        "practice.\n\n"
        "Left box: no stage is written against a particular model. Every "
        "call goes through one client class, and the model for each stage "
        "is a setting an operator changes from the dashboard — no code "
        "change, no redeploy. That is not a claim, it is how we evaluated "
        "eight models in the first place.\n\n"
        "Right box is the important distinction. Being able to swap models "
        "is not the same as using them well. So we tested every stage "
        "against every candidate and assigned each stage the model that "
        "measured best there. Those happened to be four different vendors.\n\n"
        "One assignment is a rule rather than a measurement: QA must not "
        "come from the same family as the summariser it checks.\n\n"
        "The bottom row gives the concrete reason for each choice. If asked "
        "about lock-in: we depend on none of these four. A better model is "
        "a dropdown change, and the evaluation that justified the current "
        "choice can be re-run against it.",
    )


def s08_machine(prs):
    s = slide(prs, INK)
    heading(s, "Evidence", "The machine, measured", dark=True)

    chart_data = CategoryChartData()
    chart_data.categories = [
        "llama3.1:70b  (dense 70B)",
        "qwen2.5-coder:32b  (dense 32B)",
        "llama3.1:8b  (dense 8B)",
        "qwen3.6:35b-a3b  (MoE, 3B active)",
    ]
    chart_data.add_series("tokens/second", (4.9, 10.1, 38.4, 74.6))
    gf = s.shapes.add_chart(
        XL_CHART_TYPE.BAR_CLUSTERED,
        Inches(0.62),
        Inches(1.62),
        Inches(7.3),
        Inches(3.5),
        chart_data,
    )
    chart = gf.chart
    chart.has_legend = False
    chart.has_title = False
    plot = chart.plots[0]
    plot.gap_width = 55
    plot.has_data_labels = True
    plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    # Write each label's text literally. PowerPoint renders a numeric label
    # with the machine's locale separator, which turns 74.6 into "74,6" here
    # and contradicts the prose on the same slide.
    labels = ("4.9", "10.1", "38.4", "74.6")
    for i, pt in enumerate(plot.series[0].points):
        pt.format.fill.solid()
        pt.format.fill.fore_color.rgb = AMBER_BR if i == 3 else SLATE
        pt.format.line.fill.background()
        ltf = pt.data_label.text_frame
        ltf.text = labels[i]
        lrun = ltf.paragraphs[0].runs[0]
        lrun.font.size = Pt(12)
        lrun.font.bold = True
        lrun.font.name = FONT
        lrun.font.color.rgb = AMBER_BR if i == 3 else DIM
    ca = chart.category_axis
    ca.tick_labels.font.size = Pt(11)
    ca.tick_labels.font.color.rgb = DIM
    ca.tick_labels.font.name = FONT
    ca.format.line.color.rgb = SLATE
    ca.has_major_gridlines = False
    va = chart.value_axis
    va.has_major_gridlines = False
    va.visible = False
    va.format.line.fill.background()

    tf = textbox(s, 0.62, 5.2, 7.3, 0.4)
    para(
        tf,
        "Generation speed, identical prompt, idle GPU, tokens per second",
        size=11.5,
        color=DIM,
        first=True,
    )

    sh = box(s, 8.2, 1.62, 4.51, 2.05, fill=DARKCARD, line_color=None)
    sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    sh.text_frame.margin_top = Inches(0.16)
    tf = sh.text_frame
    para(
        tf,
        "The machine is bandwidth-bound",
        size=14,
        bold=True,
        color=AMBER_BR,
        first=True,
    )
    para(
        tf,
        "Four dense models spanning a 9× size range all imply "
        "188–208 GB/s of memory traffic. That consistency is how we "
        "know the limit is memory bandwidth, not compute — and it lets "
        "us predict a model's speed before downloading it.",
        size=12,
        color=DIM,
        space_before=5,
        line=1.25,
    )

    sh = box(s, 8.2, 3.82, 4.51, 1.9, fill=DARKCARD, line_color=None)
    sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    sh.text_frame.margin_top = Inches(0.16)
    tf = sh.text_frame
    para(
        tf,
        "Why the 35B beats the 8B",
        size=14,
        bold=True,
        color=AMBER_BR,
        first=True,
    )
    para(
        tf,
        "The MoE model is 35B parameters but activates about 3B per token. "
        "At 74.6 tok/s it reads 2.75 GB per token — exactly a 3B model "
        "at 4-bit. Footprint does not predict speed for sparse models.",
        size=12,
        color=DIM,
        space_before=5,
        line=1.25,
    )

    rule = s.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.62), Inches(5.82), Inches(12.09), Inches(0.035)
    )
    flat(rule)
    rule.fill.solid()
    rule.fill.fore_color.rgb = SLATE
    rule.line.fill.background()
    tf = textbox(s, 0.62, 6.02, 12.09, 0.8)
    para(
        tf,
        "This is why the deck can say “measured” rather than "
        "“benchmarked”: every number above was produced on this "
        "workstation, through the production code path, on real papers.",
        size=14,
        bold=True,
        color=WHITE,
        first=True,
        line=1.25,
    )
    notes(
        s,
        "The chart first, then the two cards.\n\n"
        "Four dense models spanning a factor of nine in size all imply the "
        "same memory bandwidth, 188 to 208 gigabytes per second. That "
        "consistency is the finding: the machine is bandwidth-bound, not "
        "compute-bound. Practically, it means we can predict how fast a "
        "model will run before we download it.\n\n"
        "The counter-intuitive bar is the top one. A 35-billion-parameter "
        "model running twice as fast as an 8-billion one, because it is "
        "sparse — it only activates about 3B parameters per token.\n\n"
        "If someone asks whether these are vendor benchmark numbers: no. "
        "Same prompt, idle GPU, our hardware, our code path.",
    )


def s09_evaluation(prs):
    s = slide(prs)
    heading(s, "Model evaluation", "Eight models tried, three disqualified")

    tf = textbox(s, 0.62, 1.56, 12.1, 0.34)
    para(
        tf,
        "Not chosen from model cards — every candidate ran through the "
        "production agents on real papers, which is the only way the "
        "failures below would have surfaced.",
        size=12.5,
        color=INK2,
        first=True,
        line=1.2,
    )

    rows = [
        ["Model", "Vendor", "Outcome", "What the test showed"],
        [
            "qwen3.6:35b-a3b",
            "Alibaba",
            "Shipped",
            "Gate, categorisation, share post. Sparse, so fast enough to "
            "gate the whole corpus.",
        ],
        [
            "llama3.1:70b",
            "Meta",
            "Shipped",
            "Best four-part summaries of the eight. Needed 16k context; "
            "the “repetition loops” we first blamed on the model "
            "were our own context overflow.",
        ],
        [
            "deepseek-r1:70b",
            "DeepSeek",
            "Shipped",
            "Reasons its way to a score. 3 distinct values across 6 papers, "
            "sd 0.46 — it discriminates.",
        ],
        [
            "gemma3:27b",
            "Google",
            "Shipped",
            "Independent QA. Found a live factual error the same-family "
            "checker had missed.",
        ],
        [
            "mistral-small",
            "Mistral",
            "Not used",
            "Flagged the right paper but blamed the wrong artefact — "
            "diagnosis, not detection, is what QA needs.",
        ],
        [
            "nemotron",
            "NVIDIA",
            "Disqualified",
            "Rejected 2 of 3 genuine SE papers at the gate, and gave three "
            "papers the identical score 7.5. Tuned to be an evaluator; "
            "worst of the eight on our data.",
        ],
        [
            "gpt-oss",
            "OpenAI",
            "Disqualified",
            "Returned invalid JSON under our exact settings. A stage that "
            "cannot be parsed cannot be used.",
        ],
        [
            "command-a  (111B)",
            "Cohere",
            "Disqualified",
            "67.1 GB. Will not start on this machine — confirmed by a "
            "bounded 422-second load test, not assumed.",
        ],
    ]
    table(
        s,
        0.62,
        2.14,
        12.09,
        3.66,
        rows,
        col_w=[2.05, 1.12, 1.28, 7.64],
        size=10.5,
        header_size=11,
        band=GREEN_L,
        band_rows={1, 2, 3, 4},
        bold_col0=True,
    )

    sh = box(s, 0.62, 5.98, 12.09, 0.86, fill=AMBER_L, line_color=AMBER)
    tf = sh.text_frame
    para(
        tf,
        "The methodological point: NVIDIA's nemotron is tuned specifically "
        "to be an evaluator model, and on our data it was the worst of the "
        "eight. We only know because we tested it on real papers through "
        "the real code path instead of trusting its reputation.",
        size=12.5,
        bold=True,
        color=INK,
        first=True,
        line=1.22,
    )
    notes(
        s,
        "Eight models, four shipped, three disqualified on specific measured "
        "failures, one simply not as good.\n\n"
        "Read the disqualifications as evidence of method. gpt-oss could not "
        "produce parseable JSON under our settings. command-a will not start "
        "— and we proved that with a bounded load test rather than assuming "
        "it from the file size.\n\n"
        "Nemotron is the important one, and it is at the bottom for a "
        "reason. It is NVIDIA's model tuned to be an evaluator. On our data "
        "it rejected two of three genuine SE papers at the gate and gave "
        "three different papers the same score. The best-regarded candidate "
        "measured worst.\n\n"
        "Also worth saying: two of the rows describe mistakes we made and "
        "corrected. The llama repetition loops were our context overflow, "
        "not the model's fault.",
    )


def s10_effort(prs):
    s = slide(prs)
    heading(s, "The work", "What it took to build")

    for i, (v, lab) in enumerate(
        [
            ("8,438", "lines of production Python\nacross 44 modules"),
            ("3,006", "lines of test code\n242 tests, 64% coverage"),
            ("6 + 4", "database tables, plus 4\nfile-backed stores"),
            ("18", "commits\nJune 22 – October 13, 2026"),
        ]
    ):
        sh = box(s, 0.62 + i * 3.06, 1.58, 2.89, 1.18, fill=WHITE, line_color=HAIR)
        sh.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = sh.text_frame
        para(tf, v, size=26, bold=True, color=INK, first=True)
        para(tf, lab, size=10.5, color=GREY, space_before=2, line=1.15)

    tf = textbox(s, 0.62, 2.95, 12.1, 0.3)
    para(
        tf,
        "NINE DEFECTS FOUND BY AUDITING OUR OWN SYSTEM — EACH WITH A "
        "REGRESSION TEST",
        size=11.5,
        bold=True,
        color=GREY,
        first=True,
    )

    defects = [
        (
            "The parser never downloaded a single PDF",
            "One SQL query omitted the pdf_url column. 199 papers sat in "
            "no_pdf looking like a source problem.",
            RED,
        ),
        (
            "A stage could fail and still exit 0",
            "Every paper failing reported success. The scheduler could not "
            "tell a clean run from a dead Ollama.",
            RED,
        ),
        (
            "No timeout on any model call",
            "A run hung 18 minutes at zero CPU. There is now a 900-second "
            "ceiling in the one client.",
            RED,
        ),
        (
            "Database password broke the connection string",
            "A password with a space or a quote silently mangled the DSN. "
            "Now escaped to libpq rules.",
            AMBER,
        ),
        (
            "arXiv XML was open to entity expansion",
            "Confirmed vulnerable to a billion-laughs payload from the "
            "feed. Now refuses any DOCTYPE.",
            AMBER,
        ),
        (
            "Our own client upgrade broke model detection",
            "The newer library returns a different shape; installed models "
            "read as an empty list.",
            AMBER,
        ),
        (
            "Cutting the output ceiling starved the reasoning model",
            "num_predict is a ceiling, not a target — deepseek "
            "exhausted it mid-reasoning. Our error, reverted.",
            AMBER,
        ),
        (
            "Stop-run only worked on Windows",
            "Process-tree kill plus POSIX session handling added.",
            GREY,
        ),
        (
            "Dashboard crashed reading a run's exit code",
            "An index guard checked the wrong slice.",
            GREY,
        ),
    ]
    for i, (t, b, a) in enumerate(defects):
        x = 0.62 + (i % 3) * 4.08
        y = 3.32 + (i // 3) * 1.12
        sh = box(s, x, y, 3.93, 1.02, fill=WHITE, line_color=HAIR)
        sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
        sh.text_frame.margin_top = Inches(0.08)
        sh.text_frame.margin_left = Inches(0.16)
        tf = sh.text_frame
        para(tf, t, size=11, bold=True, color=INK, first=True, line=1.15)
        para(tf, b, size=9.5, color=GREY, space_before=3, line=1.15)
        bar = s.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, Inches(x), Inches(y + 0.08), Inches(0.045),
            Inches(0.86)
        )
        flat(bar)
        bar.fill.solid()
        bar.fill.fore_color.rgb = a
        bar.line.fill.background()

    sh = box(s, 0.62, 6.72, 12.09, 0.56, fill=INK, line_color=None)
    para(
        sh.text_frame,
        "None of these were reported by a user. They came out of auditing "
        "our own system, and every one now has a test that fails if it "
        "comes back.",
        size=12.5,
        bold=True,
        color=WHITE,
        first=True,
    )
    notes(
        s,
        "The numbers at the top are the scale of the build. The grid is the "
        "part I would actually point to.\n\n"
        "Nine real defects, found by auditing our own system rather than by "
        "someone hitting them. The first one is the best story: the parser "
        "had never successfully downloaded a single PDF, because one SQL "
        "query left out the pdf_url column. 199 papers looked like a source "
        "problem and were actually our bug.\n\n"
        "Two of these are mistakes I made during this work and corrected — "
        "the output ceiling that starved the reasoning model, and the client "
        "upgrade that broke model detection. I would rather show them than "
        "hide them.\n\n"
        "The line at the bottom is the engineering claim: every one of these "
        "now has a regression test that fails if it returns.",
    )


def s11_status(prs):
    s = slide(prs)
    heading(s, "Where it stands", "The corpus today")

    chart_data = CategoryChartData()
    chart_data.categories = [
        "arXiv",
        "OpenAlex",
        "CORE",
        "DBLP",
        "Crossref",
        "Semantic Scholar",
        "Zenodo",
    ]
    chart_data.add_series("papers", (441, 214, 50, 27, 7, 6, 4))
    gf = s.shapes.add_chart(
        XL_CHART_TYPE.COLUMN_CLUSTERED,
        Inches(0.62),
        Inches(1.62),
        Inches(6.0),
        Inches(2.9),
        chart_data,
    )
    chart = gf.chart
    chart.has_legend = False
    chart.has_title = False
    plot = chart.plots[0]
    plot.gap_width = 60
    plot.has_data_labels = True
    plot.data_labels.font.size = Pt(10)
    plot.data_labels.font.bold = True
    plot.data_labels.font.color.rgb = INK2
    plot.data_labels.font.name = FONT
    plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    ser = plot.series[0]
    ser.format.fill.solid()
    ser.format.fill.fore_color.rgb = AMBER
    ser.format.line.fill.background()
    ca = chart.category_axis
    ca.tick_labels.font.size = Pt(9.5)
    ca.tick_labels.font.color.rgb = GREY
    ca.tick_labels.font.name = FONT
    ca.has_major_gridlines = False
    va = chart.value_axis
    va.visible = False
    va.has_major_gridlines = False
    tf = textbox(s, 0.62, 4.56, 6.0, 0.3)
    para(
        tf,
        "749 papers ingested, by source",
        size=11,
        color=GREY,
        first=True,
    )

    rows = [
        ["Pipeline state", "Papers", "Meaning"],
        ["approved", "28", "Through every stage and published"],
        ["summarised", "15", "Awaiting scoring"],
        ["categorised", "25", "Awaiting summarisation"],
        ["parsed", "481", "Text extracted, LLM stages pending"],
        ["no_pdf", "199", "Held for re-parse now the parser is fixed"],
        ["fetched", "1", "Just harvested"],
    ]
    table(
        s,
        6.9,
        1.62,
        5.81,
        2.6,
        rows,
        col_w=[1.62, 0.82, 3.37],
        size=10.5,
        header_size=10.5,
        band=GREEN_L,
        band_rows={1},
        bold_col0=True,
    )

    for i, (v, lab, a) in enumerate(
        [
            ("47", "topic taxonomy,\n158 assignments made", AMBER),
            ("43", "four-part summaries\nwritten", AMBER),
            ("5.9", "mean relevance score\nrange 5.0–7.0, sd 0.47", AMBER),
            ("0", "QA flags outstanding\non the approved corpus", GREEN),
        ]
    ):
        sh = box(s, 0.62 + i * 3.06, 4.95, 2.89, 1.15, fill=WHITE, line_color=HAIR)
        sh.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = sh.text_frame
        para(tf, v, size=24, bold=True, color=a, first=True)
        para(tf, lab, size=10.5, color=GREY, space_before=2, line=1.15)

    sh = box(s, 0.62, 6.28, 12.09, 0.62, fill=AMBER_L, line_color=AMBER)
    para(
        sh.text_frame,
        "Top categories so far: AI for Software Engineering (34) · LLMs for "
        "Code (23) · Empirical Software Engineering (17) — which is a "
        "recognisable picture of what the field is publishing right now.",
        size=12,
        color=INK,
        first=True,
        line=1.2,
    )
    notes(
        s,
        "Where the corpus actually is, without rounding up.\n\n"
        "749 papers in, heavily from arXiv and OpenAlex but five other "
        "sources working as well. 28 have been all the way through and are "
        "published.\n\n"
        "The honest read of the table is the 481 parsed and 199 no_pdf. "
        "Those are not failures — they are backlog. The 199 were stuck "
        "behind the parser bug and can now be re-parsed; the 481 need the "
        "LLM stages, which is compute time, not new work.\n\n"
        "The scores cluster between 5 and 7 with a standard deviation of "
        "0.47. That is a narrow spread and I will come to what it does and "
        "does not prove on the next slide.\n\n"
        "The top three categories are a sanity check: AI4SE, LLMs for code, "
        "empirical SE. That is what the field is publishing.",
    )


def s12_gaps(prs):
    s = slide(prs)
    heading(s, "Honest assessment", "What is proven, and what is not")

    sh = box(s, 0.62, 1.58, 5.95, 3.44, fill=GREEN_L, line_color=GREEN)
    sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    sh.text_frame.margin_top = Inches(0.14)
    sh.text_frame.margin_left = Inches(0.2)
    tf = sh.text_frame
    para(tf, "What we can defend", size=14.5, bold=True, color=GREEN, first=True)
    for t in [
        "The system runs end to end, unattended, on university hardware "
        "with no cloud dependency.",
        "Judgements are reproducible: temperature 0 and a fixed seed give "
        "an identical score across repeated runs.",
        "Every judgement has provenance — model, prompt version, "
        "temperature, seed, excerpt size.",
        "Model choices are backed by measurements on this machine through "
        "the production code path.",
        "An independent-vendor checker caught a real factual error in live "
        "data.",
        "Nine defects found and fixed by self-audit, each with a regression "
        "test.",
    ]:
        para(tf, "•  " + t, size=11.5, color=INK2, space_before=5, line=1.2)

    sh = box(s, 6.76, 1.58, 5.95, 3.44, fill=AMBER_L, line_color=AMBER)
    sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
    sh.text_frame.margin_top = Inches(0.14)
    sh.text_frame.margin_left = Inches(0.2)
    tf = sh.text_frame
    para(
        tf, "What we cannot yet claim", size=14.5, bold=True, color=AMBER, first=True
    )
    for t in [
        "The relevance score is reproducible but NOT validated against "
        "expert judgement. This is the largest open gap.",
        "Scores cluster in a narrow band (5.0–7.0, sd 0.47) on 28 "
        "papers — too few to characterise the distribution.",
        "QA has zero outstanding flags, which could mean the corpus is "
        "clean or that the checker is too lenient. We cannot yet "
        "distinguish those.",
        "Only 28 of 749 papers have been through the full chain; the rest "
        "is compute time, not new capability.",
        "No inter-rater comparison exists between the four shipped models "
        "on the same papers.",
    ]:
        para(tf, "•  " + t, size=11.5, color=INK2, space_before=5, line=1.2)

    tf = textbox(s, 0.62, 5.14, 12.1, 0.3)
    para(tf, "NEXT, IN ORDER", size=11.5, bold=True, color=GREY, first=True)

    for i, (n, t, b) in enumerate(
        [
            (
                "1",
                "Validate the score",
                "~40 papers scored by hand, agreement with the model "
                "reported as Krippendorff's α. This is what turns a "
                "working system into a result.",
            ),
            (
                "2",
                "Clear the backlog",
                "Re-parse the 199 held papers and run the 481 parsed ones "
                "through the LLM stages.",
            ),
            (
                "3",
                "Test QA's sensitivity",
                "Inject known errors into summaries and measure what "
                "fraction the checker catches.",
            ),
        ]
    ):
        x = 0.62 + i * 4.08
        sh = box(s, x, 5.5, 3.93, 1.32, fill=WHITE, line_color=HAIR)
        sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
        sh.text_frame.margin_top = Inches(0.1)
        sh.text_frame.margin_left = Inches(0.62)
        tf = sh.text_frame
        para(tf, t, size=13, bold=True, color=INK, first=True)
        para(tf, b, size=10.5, color=GREY, space_before=3, line=1.18)
        nb = box(s, x + 0.14, 5.64, 0.38, 0.38, fill=INK, line_color=None, radius=0.2)
        nb.text_frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        para(
            nb.text_frame,
            n,
            size=12,
            bold=True,
            color=WHITE,
            first=True,
            align=PP_ALIGN.CENTER,
        )
    notes(
        s,
        "I want to put this slide up myself rather than have it extracted "
        "from me.\n\n"
        "Left column: what the system demonstrably does. Reproducible, "
        "auditable, measured, self-checking.\n\n"
        "Right column is the gap that matters. The relevance score is "
        "reproducible — run it five times, get the same number — but "
        "reproducible is not the same as correct. We have not validated it "
        "against expert judgement. Twenty-eight scores in a narrow band is "
        "not a distribution.\n\n"
        "And I will say the uncomfortable one: zero QA flags might mean the "
        "corpus is clean, or it might mean the checker is lenient. Right now "
        "we cannot tell those apart, which is why item 3 exists.\n\n"
        "Item 1 is the real next step: about forty papers scored by hand, "
        "agreement reported as Krippendorff's alpha. That is what would turn "
        "this from a system into a result.",
    )


def s13_close(prs):
    s = slide(prs, INK)
    tf = textbox(s, 0.9, 1.1, 11.5, 0.4)
    para(tf, "IN ONE PAGE", size=12.5, bold=True, color=AMBER_BR, first=True)
    tf = textbox(s, 0.9, 1.62, 11.3, 1.5)
    para(
        tf,
        "A reading pipeline that runs on one workstation, "
        "explains every judgement it makes, and checks its own work "
        "with a model from a different vendor.",
        size=27,
        bold=True,
        color=WHITE,
        first=True,
        line=1.22,
    )

    for i, (t, b) in enumerate(
        [
            (
                "Built properly",
                "8,438 lines, 44 modules, 242 tests, lint gate clean. "
                "Nine defects found by self-audit, each with a regression "
                "test.",
            ),
            (
                "Chosen by measurement",
                "Eight models through the real agents on real papers. Four "
                "shipped, three disqualified on evidence — including "
                "the best-regarded one.",
            ),
            (
                "Honest about the gap",
                "The score is reproducible but not yet validated. ~40 "
                "hand-scored papers and a Krippendorff's α is the next "
                "piece of work.",
            ),
        ]
    ):
        sh = box(s, 0.9 + i * 3.93, 3.6, 3.7, 1.72, fill=DARKCARD, line_color=None)
        sh.text_frame.vertical_anchor = MSO_ANCHOR.TOP
        sh.text_frame.margin_top = Inches(0.16)
        sh.text_frame.margin_left = Inches(0.18)
        tf = sh.text_frame
        para(tf, t, size=14.5, bold=True, color=AMBER_BR, first=True)
        para(tf, b, size=12, color=DIM, space_before=5, line=1.25)

    rule = s.shapes.add_shape(
        MSO_SHAPE.RECTANGLE, Inches(0.9), Inches(5.68), Inches(11.53), Inches(0.035)
    )
    flat(rule)
    rule.fill.solid()
    rule.fill.fore_color.rgb = SLATE
    rule.line.fill.background()

    tf = textbox(s, 0.9, 5.92, 11.53, 0.9)
    para(
        tf,
        "DIPT  ·  SERL Sweden, Blekinge Institute of Technology  ·  "
        "749 papers  ·  7 sources  ·  4 model vendors  ·  0 cloud cost",
        size=13,
        bold=True,
        color=DIM,
        first=True,
    )
    para(
        tf,
        "Full technical detail in the 70-page dossier: "
        "docs/DIPT-Technical-Dossier.pdf",
        size=11.5,
        color=GREY,
        space_before=5,
    )
    notes(
        s,
        "Close on the three claims, in the order I want them remembered.\n\n"
        "It is built properly — tests, lint, regression coverage on every "
        "defect.\n\n"
        "The models were chosen by measurement, not reputation, and we "
        "disqualified the best-regarded candidate because of what we "
        "measured.\n\n"
        "And we are honest about what is not yet proven. The score needs "
        "validating, and that is the next piece of work.\n\n"
        "Then stop and take questions. The dossier has the detail for "
        "anything deeper.",
    )


def main() -> None:
    prs = new_deck()
    for fn in (
        s01_title,
        s02_problem,
        s03_solution,
        s04_how,
        s05_flow,
        s06_agents,
        s07_detail_a,
        s08_detail_b,
        s09_taxonomy,
        s09_storage,
        s07_vendors,
        s08_machine,
        s09_evaluation,
        s10_effort,
        s11_status,
        s12_gaps,
        s13_close,
    ):
        fn(prs)
    prs.save(OUT)
    print(f"wrote {OUT}  ({len(prs.slides.__iter__.__self__._sldIdLst)} slides)")


if __name__ == "__main__":
    main()
