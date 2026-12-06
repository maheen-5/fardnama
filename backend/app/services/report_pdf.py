"""PDF report template (Section 9, FR11). Renders the dictionary from ``report_builder``.

English only in FYP-1 (the built-in PDF fonts have no Urdu glyphs). The output is deterministic:
the same data gives the same bytes, so the SHA-256 recorded in the custody log can be reproduced.
"""
from __future__ import annotations

import io
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

NAVY = colors.HexColor("#1F3864")
GRID = colors.HexColor("#B7B7B7")
LEVEL_COLOURS = {
    "Low": "#2E7D32", "Medium": "#B26A00", "High": "#C62828", "Critical": "#7B1FA2",
}


def _styles() -> dict:
    base = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=base["BodyText"], fontName="Helvetica", fontSize=9.5,
                          leading=13, alignment=TA_LEFT)
    return {
        "title": ParagraphStyle("title", parent=base["Title"], fontName="Helvetica-Bold",
                                fontSize=20, textColor=NAVY, alignment=TA_LEFT, spaceAfter=4),
        "h": ParagraphStyle("h", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=13,
                            textColor=NAVY, spaceBefore=12, spaceAfter=5),
        "body": body,
        "small": ParagraphStyle("small", parent=body, fontSize=8, leading=10.5),
        "mono": ParagraphStyle("mono", parent=body, fontName="Courier", fontSize=7, leading=9),
        "cell": ParagraphStyle("cell", parent=body, fontSize=8, leading=10),
        "head": ParagraphStyle("head", parent=body, fontName="Helvetica-Bold", fontSize=8,
                               leading=10, textColor=colors.white),
        "note": ParagraphStyle("note", parent=body, fontSize=8.5, leading=11.5,
                               textColor=colors.HexColor("#444444")),
    }


def _p(text, style) -> Paragraph:
    return Paragraph(escape("" if text is None else str(text)).replace("\n", "<br/>"), style)


def _table(rows, widths, st, header=True) -> Table:
    data = [[_p(c, st["head"] if header and r == 0 else st["cell"]) for c in row]
            for r, row in enumerate(rows)]
    table = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [("GRID", (0, 0), (-1, -1), 0.4, GRID), ("VALIGN", (0, 0), (-1, -1), "TOP"),
             ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), NAVY))
    table.setStyle(TableStyle(style))
    return table


def _footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor("#666666"))
    canvas.drawString(18 * mm, 10 * mm,
                      "FardNama evidence report. Automated indicators for a human reviewer; "
                      "not a finding.")
    canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
    canvas.restoreState()


def _severity_block(sev: dict, st: dict) -> list:
    out = [Paragraph("Severity", st["h"])]
    level = sev.get("level")
    if level:
        colour = LEVEL_COLOURS.get(level, "#000000")
        label = f'<font color="{colour}"><b>{escape(level)}</b></font>'
        if sev.get("provisional"):
            possible = sev.get("possible_level")
            label += " (provisional" + (f", could be {escape(possible)} after review" if possible
                                        else "") + ")"
        out.append(Paragraph("Level: " + label, st["body"]))
    else:
        out.append(Paragraph("Level: <b>not assigned</b>. " + escape(
            {"needs_review": "Items need human review first.",
             "no_indicators": "No abusive item was found with enough confidence.",
             "incomplete": "Some items have not been classified yet."}.get(sev.get("status"), "")),
            st["body"]))
    for line in sev.get("rationale") or []:
        out.append(Paragraph("&bull; " + escape(line), st["body"]))
    review = sev.get("review_items") or []
    if review:
        out.append(Paragraph(
            f"Items needing human review: {len(review)} "
            "(low-confidence or unrecognised label). They do not set the level.", st["body"]))
    out.append(Paragraph("What this level does not measure: " + escape(" ".join(
        sev.get("limits") or [])), st["note"]))
    return out


def render_report_pdf(data: dict) -> bytes:
    """Return the PDF bytes for a ``build_report_data`` dictionary."""
    st = _styles()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
        bottomMargin=18 * mm, title="FardNama evidence report", author="FardNama",
        invariant=True,
    )
    width = A4[0] - 36 * mm
    story = [Paragraph("FardNama evidence report", st["title"]),
             Paragraph(escape(data["disclaimer"]), st["note"]), Spacer(1, 6)]

    story.append(Paragraph("Case", st["h"]))
    story.append(_table([
        ["Case ID", data["case_id"]],
        ["Case created", data["case_created_at"]],
        ["Report generated", data["generated_at"]],
        ["Evidence items", len(data["evidence"])],
        ["OCR text in this report", "excerpts included" if data["text_included"]
         else "not included"],
    ], [40 * mm, width - 40 * mm], st, header=False))

    story.extend(_severity_block(data["severity"], st))

    story.append(Paragraph("Summary", st["h"]))
    summary = data.get("summary")
    if summary:
        story.append(Paragraph(escape(summary["text"]), st["body"]))
        for gap in summary.get("missing_info") or []:
            story.append(Paragraph("&bull; Not found in the evidence: " + escape(gap), st["body"]))
        if summary.get("disclaimer"):
            story.append(Paragraph(escape(summary["disclaimer"]), st["note"]))
    else:
        story.append(Paragraph("No summary has been generated for this case yet.", st["body"]))

    story.append(Paragraph("Evidence", st["h"]))
    rows = [["Item", "Added / type", "Result", "Hashes (SHA-256)"]]
    for ev in data["evidence"]:
        cls, forensics = ev.get("classification"), ev.get("forensics")
        if cls is None:
            result = "Not classified"
        elif cls.get("label") is None:
            result = "No readable text"
        else:
            conf = cls.get("confidence")
            result = f"{cls['label']} ({conf:.0%})" if isinstance(conf, (int, float)) \
                else cls["label"]
            if cls.get("low_confidence"):
                result += ", low confidence: needs review"
            if cls.get("doxxing_detected"):
                result += "; personal identifier found: " + ", ".join(cls.get("doxxing_types"))
        if forensics:
            near = [s for s in forensics["similar_evidence"]
                    if s.get("verdict") in ("near_duplicate", "possibly_related")]
            if near:
                result += "; similar to " + ", ".join(
                    f"{s['evidence_id'][:8]} ({s['verdict']})" for s in near)
        rows.append([ev["item_number"], f"{ev['added_at']}\n{ev['file_type']}, "
                     f"{ev['size_bytes']} bytes", result,
                     f"original: {ev['sha256_original']}\ncopy: {ev['sha256_working_copy']}"])
    story.append(_table(rows, [11 * mm, 34 * mm, 48 * mm, width - 93 * mm], st))
    for ev in data["evidence"]:
        if ev.get("text_excerpt"):
            story.append(Spacer(1, 4))
            story.append(Paragraph(f"Item {ev['item_number']} text excerpt: "
                                   + escape(ev["text_excerpt"]), st["small"]))
    for ev in data["evidence"]:
        for note in (ev.get("forensics") or {}).get("notes") or []:
            story.append(Paragraph(f"Item {ev['item_number']} forensic note: " + escape(note),
                                   st["small"]))

    story.append(Paragraph("Timeline", st["h"]))
    story.append(Paragraph("When each step was recorded in the custody log. This shows when "
                           "evidence was preserved and processed, not when the messages were "
                           "sent.", st["note"]))
    rows = [["#", "Time (UTC)", "Item", "Step", "Result hash"]]
    for entry in data["timeline"]:
        rows.append([entry["position"], entry["timestamp"],
                     "case" if entry["case_level"] else entry["item_number"],
                     entry["description"], entry["output_hash"][:16] + "..."])
    story.append(_table(rows, [9 * mm, 36 * mm, 12 * mm, width - 90 * mm, 33 * mm], st))

    integrity = data["integrity"]
    verdict = "passed" if integrity["ledger_verified"] else "FAILED"
    block = [Paragraph("Integrity and anchoring", st["h"]),
             Paragraph(f"Custody log check: <b>{verdict}</b> ({integrity['event_count']} events).",
                       st["body"])]
    for problem in integrity["problems"]:
        block.append(Paragraph("&bull; " + escape(problem), st["body"]))
    if integrity["roots"]:
        rows = [["Root", "Events", "Recorded (UTC)", "Anchored on chain"]]
        for root in integrity["roots"]:
            anchor = (f"tx {root['tx_hash']}, block {root['block_number']}" if root["anchored"]
                      else "not anchored")
            rows.append([f"#{root['index']} {root['root']}", root["event_count"],
                         root["recorded_at"], anchor])
        block.append(_table(rows, [58 * mm, 14 * mm, 34 * mm, width - 106 * mm], st))
        block.append(Paragraph("The report itself is recorded in the custody log after it is "
                               "generated, so it is covered by the next root.", st["note"]))
    else:
        block.append(Paragraph("No Merkle root has been recorded for this case yet.", st["body"]))
    story.append(KeepTogether(block))

    story.append(Paragraph("Not included", st["h"]))
    story.append(Paragraph(escape(data["not_included"]), st["body"]))

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()
