"""Render the DIPT technical dossier to PDF.

Content lives in ``dossier_content.py`` as a flat list of blocks; this module
owns only presentation: page furniture, styles, and the block renderers.

    python docs/build_dossier.py
"""

from __future__ import annotations

import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    KeepTogether,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
    Preformatted,
    Spacer,
    Table,
    TableStyle,
)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dossier_content import BLOCKS, DOC_SUBTITLE, DOC_TITLE

OUT = Path(__file__).resolve().parent / "DIPT-Technical-Dossier.pdf"

INK = colors.HexColor("#10151f")
INK2 = colors.HexColor("#39414f")
INK3 = colors.HexColor("#6a7383")
RULE = colors.HexColor("#d7dce4")
RULE_SOFT = colors.HexColor("#eceff4")
SIGNAL = colors.HexColor("#9a4a08")
SIGNAL_BG = colors.HexColor("#fdf4e7")
FAIL = colors.HexColor("#a4161a")
FAIL_BG = colors.HexColor("#fdeceb")
PASS_ = colors.HexColor("#14672f")
PASS_BG = colors.HexColor("#eaf6ee")
CODE_BG = colors.HexColor("#f4f6f8")

_ss = getSampleStyleSheet()


def _p(name, **kw):
    base = {
        "name": name, "fontName": "Helvetica", "fontSize": 9.6, "leading": 14.2,
        "textColor": INK2, "spaceAfter": 0, "spaceBefore": 0,
        "alignment": TA_LEFT,
    }
    base.update(kw)
    return ParagraphStyle(**base)


S = {
    "title": _p("title", fontName="Times-Bold", fontSize=30, leading=34,
                textColor=INK, spaceAfter=10),
    "subtitle": _p("subtitle", fontSize=12.5, leading=17.5, textColor=INK2, spaceAfter=4),
    "h1": _p("h1", fontName="Times-Bold", fontSize=20, leading=24, textColor=INK,
             spaceBefore=0, spaceAfter=10),
    "h2": _p("h2", fontName="Times-Bold", fontSize=14.5, leading=18, textColor=INK,
             spaceBefore=15, spaceAfter=6),
    "h3": _p("h3", fontName="Helvetica-Bold", fontSize=10.4, leading=14,
             textColor=INK, spaceBefore=11, spaceAfter=4),
    "body": _p("body", alignment=TA_JUSTIFY, spaceAfter=7),
    "bullet": _p("bullet", alignment=TA_JUSTIFY, leftIndent=12, bulletIndent=2, spaceAfter=4),
    "num": _p("num", alignment=TA_JUSTIFY, leftIndent=16, bulletIndent=2, spaceAfter=4),
    "caption": _p("caption", fontSize=8.3, leading=11.5, textColor=INK3, spaceAfter=8),
    "eyebrow": _p("eyebrow", fontName="Helvetica-Bold", fontSize=7.4, leading=11,
                  textColor=INK3, spaceAfter=3),
    "th": _p("th", fontName="Helvetica-Bold", fontSize=7.8, leading=10.4, textColor=INK3),
    "td": _p("td", fontSize=8.3, leading=11.4),
    "tdm": _p("tdm", fontName="Courier", fontSize=7.7, leading=11),
    "q": _p("q", fontName="Helvetica-Bold", fontSize=9.8, leading=13.4, textColor=INK,
            spaceBefore=9, spaceAfter=3),
    "a": _p("a", alignment=TA_JUSTIFY, spaceAfter=6, leftIndent=11),
    "toc": _p("toc", fontSize=9.4, leading=14.6, spaceAfter=0),
}


def _callout_style(kind):
    return {
        "note": (SIGNAL, SIGNAL_BG),
        "warn": (FAIL, FAIL_BG),
        "good": (PASS_, PASS_BG),
    }[kind]


def render(block):
    """Turn one content block into a list of flowables."""
    t = block[0]

    if t == "h1":
        return [PageBreak(), Paragraph(block[1], S["h1"]),
                _rule(1.1, INK), Spacer(1, 9)]
    if t == "h2":
        return [Paragraph(block[1], S["h2"])]
    if t == "h3":
        return [Paragraph(block[1], S["h3"])]
    if t == "p":
        return [Paragraph(block[1], S["body"])]
    if t == "caption":
        return [Paragraph(block[1], S["caption"])]
    if t == "ul":
        return [Paragraph(x, S["bullet"], bulletText="•") for x in block[1]] + [Spacer(1, 4)]
    if t == "ol":
        return [Paragraph(x, S["num"], bulletText=f"{i}.")
                for i, x in enumerate(block[1], 1)] + [Spacer(1, 4)]
    if t == "code":
        return [Spacer(1, 2), _code(block[1]), Spacer(1, 8)]
    if t == "table":
        return [_table(block[1], block[2] if len(block) > 2 else None), Spacer(1, 9)]
    if t == "callout":
        return [_callout(block[1], block[2], block[3] if len(block) > 3 else "note"),
                Spacer(1, 9)]
    if t == "q":
        return [KeepTogether([Paragraph(f"Q{block[1]}. {block[2]}", S["q"])] +
                            [Paragraph(x, S["a"]) for x in block[3]])]
    if t == "spacer":
        return [Spacer(1, block[1])]
    raise ValueError(f"unknown block type: {t}")


def _rule(w, col):
    tbl = Table([[""]], colWidths=[165 * mm], rowHeights=[0.1])
    tbl.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), w, col)]))
    return tbl


def _code(text):
    pre = Preformatted(text, ParagraphStyle(
        "code", fontName="Courier", fontSize=7.5, leading=10.2, textColor=INK2))
    tbl = Table([[pre]], colWidths=[165 * mm])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), CODE_BG),
        ("BOX", (0, 0), (-1, -1), 0.5, RULE),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    return tbl


def _table(rows, widths=None):
    head = [Paragraph(c, S["th"]) for c in rows[0]]
    body = []
    for r in rows[1:]:
        body.append([Paragraph(str(c), S["tdm"] if str(c).startswith("`") else S["td"])
                     if not isinstance(c, Paragraph) else c for c in r])
    data = [head] + [[Paragraph(str(c).strip("`"), S["tdm"]) if str(c).startswith("`")
                      else Paragraph(str(c), S["td"]) for c in r] for r in rows[1:]]
    total = 165 * mm
    if widths:
        cw = [total * w / sum(widths) for w in widths]
    else:
        cw = [total / len(rows[0])] * len(rows[0])
    tbl = Table(data, colWidths=cw, repeatRows=1)
    tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.7, RULE),
        ("LINEBELOW", (0, 1), (-1, -2), 0.3, RULE_SOFT),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
    ]))
    return tbl


def _callout(label, body_lines, kind):
    accent, bg = _callout_style(kind)
    inner = [Paragraph(label.upper(), ParagraphStyle(
        "cl", fontName="Helvetica-Bold", fontSize=7.3, leading=10, textColor=accent,
        spaceAfter=3))]
    for line in body_lines:
        inner.append(Paragraph(line, ParagraphStyle(
            "cb", fontName="Helvetica", fontSize=9.3, leading=13.4, textColor=INK2,
            alignment=TA_JUSTIFY, spaceAfter=4)))
    tbl = Table([[inner]], colWidths=[165 * mm])
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), bg),
        ("LINEBEFORE", (0, 0), (0, -1), 2.2, accent),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    return tbl


def _furniture(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.2)
    canvas.setFillColor(INK3)
    canvas.drawString(22 * mm, 12 * mm, "DIPT Technical Dossier")
    canvas.drawRightString(188 * mm, 12 * mm, f"{doc.page}")
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.4)
    canvas.line(22 * mm, 15 * mm, 188 * mm, 15 * mm)
    canvas.restoreState()


def _cover(canvas, _doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.2)
    canvas.setFillColor(INK3)
    canvas.drawString(22 * mm, 12 * mm,
                      "SERL Sweden - Blekinge Institute of Technology - Internal")
    canvas.restoreState()


def build():
    doc = BaseDocTemplate(
        str(OUT), pagesize=A4,
        leftMargin=22 * mm, rightMargin=23 * mm,
        topMargin=20 * mm, bottomMargin=20 * mm,
        title=DOC_TITLE, author="Timothy Victor Rachuri",
        subject="DIPT architecture, evidence and defence",
    )
    frame = Frame(doc.leftMargin, doc.bottomMargin,
                  doc.width, doc.height, id="main",
                  leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([
        PageTemplate(id="cover", frames=[frame], onPage=_cover),
        PageTemplate(id="body", frames=[frame], onPage=_furniture),
    ])

    story = [
        Spacer(1, 48 * mm),
        Paragraph(DOC_TITLE, S["title"]),
        _rule(1.6, INK),
        Spacer(1, 10),
        Paragraph(DOC_SUBTITLE, S["subtitle"]),
        # Every page after the cover carries the running head and page number.
        NextPageTemplate("body"),
    ]
    for b in BLOCKS:
        story.extend(render(b))
    while isinstance(story[-1], (Spacer, PageBreak)):
        story.pop()

    doc.build(story)
    return OUT


if __name__ == "__main__":
    path = build()
    from pypdf import PdfReader
    print(f"wrote {path}  ({len(PdfReader(str(path)).pages)} pages)")
