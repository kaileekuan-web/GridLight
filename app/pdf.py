"""Server-side PDF of a memo (ReportLab, pure Python). Mirrors the HTML memo, without the interactive map."""
from __future__ import annotations

import io
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

GREEN, TINT, PALE = colors.HexColor("#0B4A36"), colors.HexColor("#D4EADF"), colors.HexColor("#F2F8F5")


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    return Paragraph(escape(str(text)), style)


def render_pdf(run: dict[str, Any], memo: dict[str, Any], issues: list[dict[str, Any]], counts: dict[str, int],
               comments: list[dict[str, Any]], audit_rows: list[dict[str, Any]]) -> bytes:
    approved = run["status"] == "approved"
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["Normal"], fontName="Times-Roman", fontSize=9.5, leading=12.5)
    small = ParagraphStyle("s", parent=body, fontSize=8, leading=10, textColor=colors.HexColor("#555555"))
    h1 = ParagraphStyle("h1", parent=body, fontName="Times-Bold", fontSize=18, textColor=GREEN, spaceAfter=6)
    h2 = ParagraphStyle("h2", parent=body, fontName="Times-Bold", fontSize=13, textColor=GREEN, spaceBefore=12, spaceAfter=4)
    h3 = ParagraphStyle("h3", parent=body, fontName="Times-Bold", fontSize=10.5, textColor=GREEN, spaceBefore=7)
    cell = ParagraphStyle("c", parent=body, fontSize=8.5, leading=10.5)
    cellw = ParagraphStyle("cw", parent=cell, textColor=colors.white, fontName="Times-Bold")
    ev = {e["id"]: e for e in memo["evidence"]}

    def on_page(canvas, doc):  # noqa: ANN001
        canvas.saveState()
        if not approved:
            canvas.setFont("Times-Bold", 120)
            canvas.setFillColorRGB(0.043, 0.29, 0.21, alpha=0.07)
            canvas.translate(letter[0] / 2, letter[1] / 2)
            canvas.rotate(35)
            canvas.drawCentredString(0, 0, "DRAFT")
        canvas.restoreState()
        canvas.saveState()
        canvas.setFont("Times-Roman", 7.5)
        canvas.setFillColor(colors.HexColor("#555555"))
        canvas.drawString(0.7 * inch, 0.45 * inch, f"GridLight Site Memo #{run['id']} | {memo['disclaimer']}"
                          + ("" if approved else " Not expert-reviewed."))
        canvas.drawRightString(letter[0] - 0.7 * inch, 0.45 * inch, f"Page {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=0.7 * inch, rightMargin=0.7 * inch,
                            topMargin=0.7 * inch, bottomMargin=0.75 * inch, title=f"GridLight Site Memo #{run['id']}")
    s: list[Any] = [_p("Site Environmental Screening Memo", h1)]
    if approved:
        s.append(_p(f"APPROVED by {run['reviewer']} on {run['approved_at']}. Reviewer comments: {run['comments'] or 'none'}. "
                    f"Integrity hash (SHA-256): {run['content_hash']}", body))
    else:
        s.append(_p("DRAFT. Not expert-reviewed. Grades come from placeholder thresholds and are not final until a reviewer approves.", body))
    if memo["uses_demo"]:
        s.append(Spacer(1, 4))
        s.append(_p("DEMO DATA in use: at least one live data source failed; items marked DEMO DATA are illustrative, not real.", body))

    s.append(_p("1. Site summary", h2))
    st = memo["site"]
    s.append(_p(f"Location {st['lat']}, {st['lon']} | radius {st['radius_km']} km | generated {memo['generated_at']} | "
                f"grading config version {memo.get('config_version')}", body))
    s.append(_p(f"Result: {counts['Small']} Small, {counts['Moderate']} Moderate, {counts['Large']} Large, "
                f"{counts['Not assessed']} not assessed (final grades, after any reviewer overrides).", body))

    s.append(_p("2. Issue table (NUREG-2249 Category 2 issues)", h2))
    rows = [[_p(h, cellw) for h in ("Issue (section)", "Tool grade", "Final grade", "Next step", "Evidence")]]
    for i in issues:
        final = i["final_label"] + (" (reviewer)" if i["override"] else "") + (" [DEMO DATA]" if i["uses_demo"] else "")
        rows.append([_p(f"{i['name']} ({i['nrc_section']}, {i['phase']})", cell), _p(i["label"], cell), _p(final, cell),
                     _p(i["final_next_step"], cell), _p(", ".join(i["evidence_ids"]) or "-", cell)])
    t = Table(rows, colWidths=[2.7 * inch, 1.0 * inch, 1.0 * inch, 0.95 * inch, 0.8 * inch], repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), GREEN), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                           ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, PALE]),
                           ("LINEBELOW", (0, 0), (-1, -1), 0.25, TINT)]))
    s += [t, _p("Thresholds and next-step mapping are PLACEHOLDERS pending expert review.", small)]

    s.append(_p("3. Evidence by issue", h2))
    for i in issues:
        if i["applicant_provided"]:
            continue
        s.append(_p(f"{i['name']} ({i['nrc_section']}): {i['final_label']}", h3))
        if i["override"]:
            o = i["override"]
            s.append(_p(f"Reviewer override by {o['reviewer']} ({o['created_at']}): {o['grade']}. Reason: {o['reason']}", body))
        for tr in i["triggers"]:
            s.append(_p("Rule: " + tr, small))
        for eid in i["evidence_ids"] + [x for x in i["related_evidence_ids"] if x not in i["evidence_ids"]]:
            e = ev[eid]
            used = eid in i["evidence_ids"]
            tag = " [DEMO DATA]" if e["is_demo"] else (" [manual evidence required]" if e["manual_required"] else "")
            s.append(_p(f"{e['id']} {e['source']}{tag}{'' if used else ' (context, not used for grading)'}: {e['summary']}", body))
            s.append(_p(f"Retrieved {e['retrieved_at']} | {e['url']}", small))
        for c in [c for c in comments if c["issue_id"] == i["issue_id"]]:
            s.append(_p(f"Comment, {c['author']} ({c['created_at']}): {c['body']}", body))
        s.append(_p("Expert notes: " + i["expert_notes"], small))

    s.append(_p("4. Data gaps", h2))
    for g in memo["data_gaps"] or ["No automated data gaps detected."]:
        s.append(_p("- " + g, body))

    s.append(_p("5. Cost and delay flags", h2))
    flags = [i for i in issues if i["final_flag"]]
    if flags:
        for i in flags:
            s.append(_p(f"- {i['name']} ({i['final_label']}): {i['final_flag']} Next step: {i['final_next_step']}.", body))
        s.append(_p("Qualitative flags only. No cost or schedule figures are estimated.", small))
    else:
        s.append(_p("No flags raised.", body))

    general = [c for c in comments if not c["issue_id"]]
    if general:
        s.append(_p("6. General reviewer comments", h2))
        for c in general:
            s.append(_p(f"{c['author']} ({c['created_at']}): {c['body']}", body))
    s.append(_p("7. Audit trail", h2))
    for a in audit_rows:
        s.append(_p(f"{a['ts']} | {a['actor']} | {a['action']} | {a['detail']}", small))
    s.append(Spacer(1, 14))
    s.append(_p(memo["disclaimer"] + ("" if approved else " Not expert-reviewed."), ParagraphStyle("d", parent=body, fontName="Times-Bold")))
    doc.build(s, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()
