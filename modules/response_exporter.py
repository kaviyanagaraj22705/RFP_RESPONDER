"""Approved response pack (DOCX) with safe export controls.

- Only explicitly Accepted/Edited sections are included.
- Original confidential documents, extracted raw text and embeddings can never be exported.
- Final text is scanned against confidential fingerprints before saving.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import docx

from config import settings
from database import db_manager as db
from database.models import Run, SectionRow, Document
from modules import compliance_matrix as cm
from modules import feedback_manager as fm
from utils import helpers as h
from utils import security_utils as su
from utils.citation_utils import section_text


class ExportBlockedError(PermissionError):
    pass


def export_original_document(doc_id: str, dest: Path):
    """Always refuses for confidential/unknown sources (Test 6)."""
    with db.session() as s:
        d = s.get(Document, doc_id)
    if d is None or not su.is_external_allowed(su.parse_classification(d.classification)):
        db.record_audit("export_blocked", doc_id, d.classification if d else "UNKNOWN", "BLOCKED")
        raise ExportBlockedError("Export of confidential or unclassified source documents is blocked.")
    raise ExportBlockedError("Source documents are not part of the response pack export.")


def export_private_artifact(path: Path, dest: Path):
    """Generic guard: nothing from private_data may be copied out."""
    if su.is_inside_private_dir(path):
        db.record_audit("export_blocked", "", "CONFIDENTIAL_INTERNAL", "BLOCKED")
        raise ExportBlockedError("Files inside private_data cannot be exported.")


def _table(doc, rows: list[dict], cols: list[str]):
    t = doc.add_table(rows=1, cols=len(cols))
    t.style = "Light Grid Accent 1"
    for i, c in enumerate(cols):
        t.rows[0].cells[i].text = c
    for r in rows:
        cells = t.add_row().cells
        for i, c in enumerate(cols):
            cells[i].text = str(r.get(c, ""))


def build_pack(run_id: str, out_path: Path | None = None, include_internal_fit: bool = False) -> Path:
    profile = h.load_profile()
    rows = cm.load_rows(run_id)
    approved = fm.approved_sections(run_id)
    with db.session() as s:
        run = s.get(Run, run_id)
        secs = {r.section_key: r.status for r in s.query(SectionRow).filter_by(run_id=run_id).all()}
    if run is None:
        raise KeyError("Unknown run")
    d = docx.Document()
    d.add_heading("SAP RFP Response Pack", 0)
    d.add_paragraph(f"Run: {run_id}   Generated: {datetime.now():%Y-%m-%d %H:%M}   RFP: {run.rfp_name}")
    d.add_paragraph("Only sections explicitly approved by a reviewer are included. Draft prototype - fictional customer data.")

    d.add_heading("1. Customer details", 1)
    lp = profile["known_landscape"]
    for k, v in (("Customer", profile["name"]), ("Industry", profile["industry"]), ("Existing ERP", profile["existing_erp"]),
                 ("Target", profile["target_erp"]), ("ECC modules", ", ".join(lp["ecc_modules"])),
                 ("External applications", ", ".join(lp["external_applications"]))):
        d.add_paragraph(f"{k}: {v}")

    sm = cm.summary(run_id)
    d.add_heading("2. RFP summary", 1)
    d.add_paragraph(f"{sm['total']} requirements: {sm['clear']} clear, {sm['unclear']} unclear, {sm['incomplete']} incomplete.")
    for c, n in sm["by_category"].items():
        if n:
            d.add_paragraph(f"{c}: {n}", style="List Bullet")

    d.add_heading("3. Compliance matrix", 1)
    _table(d, rows, ["Requirement ID", "Requirement", "Category", "Priority", "Clarity", "Missing information",
                     "Source page", "Review status"])

    d.add_heading("4. ITRShift / ITRTransform fit assessment", 1)
    refs, assumptions = [], []
    if not include_internal_fit:
        d.add_paragraph("Excluded: the fit assessment is derived from internal confidential material and is not "
                        "exported unless an authorized reviewer enables 'include internal fit assessment'.")
    elif "offering_fit" in approved:
        for line in approved["offering_fit"].splitlines():
            if line.strip():
                d.add_paragraph(line)
        sec = h.load_section(run_id, "offering_fit")
        if sec:
            refs += [f"{c['document']}, p.{c['page']}" for c in sec["references"] if "document" in c]
        assumptions.append("Fit statuses are based on locally indexed company evidence and require consultant validation.")
    else:
        d.add_paragraph(f"NOT APPROVED (status: {secs.get('offering_fit', 'not generated')}). Section excluded from the approved response.")

    d.add_heading("5. References", 1)
    for r in sorted(set(refs)):
        d.add_paragraph(r, style="List Bullet")
    if not refs:
        d.add_paragraph("No references (fit assessment not included).")
    d.add_heading("6. Assumptions", 1)
    for a_ in dict.fromkeys(assumptions or ["No assumptions recorded."]):
        d.add_paragraph(a_, style="List Bullet")
    d.add_heading("7. Open questions", 1)
    open_q = [f"{r['Requirement ID']}: {r['Missing information']}" for r in rows if r["Missing information"]]
    for q in open_q or ["None identified."]:
        d.add_paragraph(q, style="List Bullet")
    d.add_heading("8. Approval status", 1)
    _table(d, [{"Section": "ITRShift / ITRTransform fit assessment", "Status": secs.get("offering_fit", "Not generated"),
                "In approved pack": "Yes" if "offering_fit" in approved and include_internal_fit else "No"}],
           ["Section", "Status", "In approved pack"])

    full_text = "\n".join(p.text for p in d.paragraphs)
    hit = su.find_confidential_overlap(full_text)
    if hit:
        db.record_audit("export_blocked", hit, "CONFIDENTIAL_INTERNAL", "FINGERPRINT_MATCH", run_id)
        raise ExportBlockedError("Export blocked: content matches registered confidential source text.")
    settings.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    out = out_path or settings.EXPORT_DIR / f"Response_Pack_{run_id}.docx"
    d.save(out)
    db.record_audit("pack_exported", "", "MOCK", "OK", run_id)
    return out


def build_pack_pdf(run_id: str, out_path: Path | None = None, include_internal_fit: bool = False) -> Path:
    """PDF version of the approved response pack. It is rendered from the Word pack that build_pack() has already
    guarded (approved sections only, confidential-match scan), so it contains exactly the same content."""
    from xml.sax.saxutils import escape

    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph as DPara
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table as RTable, TableStyle

    docx_path = build_pack(run_id, include_internal_fit=include_internal_fit,
                           out_path=settings.EXPORT_DIR / f".tmp_{run_id}.docx")
    try:
        d = docx.Document(docx_path)
        st_ = getSampleStyleSheet()
        small = st_["BodyText"].clone("small")
        small.fontSize = 7
        small.leading = 8.5
        story = []
        for child in d.element.body.iterchildren():
            if child.tag == qn("w:p"):
                p = DPara(child, d)
                if not p.text.strip():
                    continue
                name = p.style.name if p.style is not None else ""
                if name == "Title":
                    story.append(Paragraph(escape(p.text), st_["Title"]))
                elif name.startswith("Heading 1"):
                    story.append(Paragraph(escape(p.text), st_["Heading2"]))
                elif name.startswith("Heading"):
                    story.append(Paragraph(escape(p.text), st_["Heading3"]))
                elif "List" in name:
                    story.append(Paragraph("&bull; " + escape(p.text), st_["BodyText"]))
                else:
                    story.append(Paragraph(escape(p.text), st_["BodyText"]))
            elif child.tag == qn("w:tbl"):
                t = Table(child, d)
                data = [[Paragraph(escape(c.text), small) for c in r.cells] for r in t.rows]
                rt = RTable(data, repeatRows=1)
                rt.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E6F2F1")),
                                        ("VALIGN", (0, 0), (-1, -1), "TOP")]))
                story += [Spacer(1, 4), rt, Spacer(1, 6)]
        out = out_path or settings.EXPORT_DIR / f"Response_Pack_{run_id}.pdf"
        SimpleDocTemplate(str(out), pagesize=landscape(A4), title="SAP RFP Response Pack",
                          leftMargin=28, rightMargin=28, topMargin=28, bottomMargin=28).build(story)
    finally:
        Path(docx_path).unlink(missing_ok=True)
    db.record_audit("pack_exported", "", "MOCK", "PDF", run_id)
    return out


def build_customer_pdf(run_id: str, customer_name: str = "", out_path: Path | None = None,
                       company: str = "IT Resonance") -> Path:
    """Customer-facing response in the order used by well-regarded RFP responses:
    cover page, cover letter, contents, executive summary, understanding of requirements, compliance summary,
    detailed responses, assumptions, clarifications, next steps, (optional) about us.
    It contains ONLY consultant-approved answers and facts taken from the RFP. No internal analysis (matrix status,
    fit reasoning/scores, evidence locations, run or approval details). Text is re-checked before saving."""
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (BaseDocTemplate, Frame, NextPageTemplate, PageBreak, PageTemplate, Paragraph,
                                    Spacer, Table as RTable, TableStyle)
    from reportlab.platypus.tableofcontents import TableOfContents

    from modules import customer_response as cr
    from utils.citation_utils import find_unsupported_claims

    answers = cr.approved_answers(run_id)
    if not answers:
        db.record_audit("export_blocked", "", "MOCK", "NO_APPROVED_ANSWERS", run_id)
        raise ExportBlockedError("No approved answers yet. Approve at least one answer on the Customer response page.")
    rows = {r["Requirement ID"]: r for r in cm.load_rows(run_id)}
    with db.session() as s_:
        run = s_.get(Run, run_id)
    if run is None:
        raise KeyError("Unknown run")
    opts = cr.get_pack_options(run_id)
    customer = customer_name.strip() or "the Customer"

    printed = " ".join([a["text"] for a in answers.values()] + list(opts.values()))
    if su.find_confidential_overlap(printed) or find_unsupported_claims(printed):
        db.record_audit("export_blocked", "", "CONFIDENTIAL_INTERNAL", "ANSWER_GUARD", run_id)
        raise ExportBlockedError("Export blocked: an approved answer or pack text matches confidential source text or "
                                 "contains an absolute claim. Edit and re-approve it.")

    navy, teal, grey = colors.HexColor("#0B2545"), colors.HexColor("#0F9D94"), colors.HexColor("#5B6B7B")
    grid, head_bg = colors.HexColor("#C7D3DD"), colors.HexColor("#E6F2F1")
    ss = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=ss["BodyText"], fontSize=10, leading=14, spaceAfter=5)
    cell = ParagraphStyle("cell", parent=body, fontSize=8.6, leading=11.2, spaceAfter=0)
    lvl = ParagraphStyle("lvl", parent=cell, textColor=teal, fontName="Helvetica-Bold")
    h1 = ParagraphStyle("H1", parent=ss["Heading1"], textColor=navy, fontSize=16, spaceBefore=4, spaceAfter=8, keepWithNext=1)
    h2 = ParagraphStyle("H2", parent=ss["Heading2"], textColor=teal, fontSize=12, spaceBefore=10, spaceAfter=4, keepWithNext=1)
    cover_t = ParagraphStyle("cover_t", parent=ss["Title"], textColor=navy, fontSize=28, leading=33, alignment=0)
    cover_s = ParagraphStyle("cover_s", parent=body, fontSize=13, textColor=grey, leading=18)
    bullet = ParagraphStyle("bullet", parent=body, leftIndent=12, bulletIndent=2, spaceAfter=2)

    class Doc(BaseDocTemplate):
        def afterFlowable(self, f):
            if isinstance(f, Paragraph) and f.style.name in ("H1", "H2"):
                self.notify("TOCEntry", (0 if f.style.name == "H1" else 1, f.getPlainText(), self.page))

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(grey)
        canvas.drawString(20 * mm, 10 * mm, f"{company}  |  Response to the {customer} RFP  |  Confidential: prepared for {customer}")
        canvas.drawRightString(190 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    def cover_page(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(navy)
        canvas.rect(0, 0, 14 * mm, A4[1], stroke=0, fill=1)
        canvas.setFillColor(teal)
        canvas.rect(14 * mm, 0, 3 * mm, A4[1], stroke=0, fill=1)
        canvas.restoreState()

    def tbl(data, widths, repeat=1):
        t = RTable(data, colWidths=widths, repeatRows=repeat)
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, grid), ("BACKGROUND", (0, 0), (-1, 0), head_bg),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        return t

    def P(text, style=body):
        return Paragraph(escape(text).replace("\n", "<br/>"), style)

    def paras(text):
        return [P(x.strip()) for x in text.split("\n") if x.strip()]

    settings.EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    out = out_path or settings.EXPORT_DIR / f"Customer_Response_{run_id}.pdf"
    frame = Frame(20 * mm, 18 * mm, 170 * mm, 255 * mm, id="f")
    cover_frame = Frame(30 * mm, 40 * mm, 150 * mm, 220 * mm, id="c")
    doc = Doc(str(out), pagesize=A4, title=f"Response to the {customer} RFP", author=company,
              pageTemplates=[PageTemplate("cover", [cover_frame], onPage=cover_page),
                             PageTemplate("main", [frame], onPage=footer)])

    n_req, n_ans = len(rows), len(answers)
    levels = {}
    for a in answers.values():
        levels[a["level"]] = levels.get(a["level"], 0) + 1
    offs = sorted({a["offering"] for a in answers.values() if a["offering"] and a["offering"] != "-"})
    cats = list(dict.fromkeys(r["Category"] for _, r in sorted(rows.items())))
    clar = [(rid, r["Missing information"]) for rid, r in sorted(rows.items()) if r["Missing information"]]
    open_ids = [rid for rid in sorted(rows) if rid not in answers]
    num = {c: f"4.{i + 1}" for i, c in enumerate(c_ for c_ in cats if any(rows[r]["Category"] == c_ and r in answers for r in rows))}

    story = [Spacer(1, 30 * mm), Paragraph("Response to Request for Proposal", cover_s),
             Paragraph(escape(customer), cover_t), Spacer(1, 6 * mm),
             Paragraph(f"SAP integration and S/4HANA migration scope", cover_s), Spacer(1, 40 * mm),
             Paragraph(f"Prepared by <b>{escape(company)}</b>", cover_s),
             Paragraph(datetime.now().strftime("%d %B %Y"), cover_s)]
    contact = " | ".join(x for x in (opts.get("contact_name"), opts.get("contact_title"), opts.get("contact_info")) if x)
    if contact:
        story.append(Paragraph(escape(contact), cover_s))
    story += [NextPageTemplate("main"), PageBreak()]

    # cover letter
    story.append(Paragraph("Cover letter", h1))
    if opts.get("cover_letter"):
        story += paras(opts["cover_letter"])
    else:
        story += [P(f"Dear {customer},"),
                  P(f"Thank you for the opportunity to respond to your RFP. This document answers {n_ans} of your {n_req} "
                    "requirements, states how each is addressed, and lists the information we still need from you to give firm answers."),
                  P("We look forward to discussing it with you.")]
    story += [Spacer(1, 6), P("Kind regards,"), P(opts.get("contact_name") or company)]
    if opts.get("contact_title") or opts.get("contact_info"):
        story.append(P(" | ".join(x for x in (opts.get("contact_title"), company if opts.get("contact_name") else "", opts.get("contact_info")) if x)))
    story.append(PageBreak())

    # contents
    story.append(Paragraph("Contents", h1))
    toc = TableOfContents()
    toc.levelStyles = [ParagraphStyle("t0", fontSize=10.5, leading=15, leftIndent=0, fontName="Helvetica-Bold"),
                       ParagraphStyle("t1", fontSize=9.5, leading=13, leftIndent=14)]
    story += [toc, PageBreak()]

    # 1 executive summary (client first)
    story.append(Paragraph("1. Executive summary", h1))
    prof = None
    try:
        prof = h.load_profile()
    except Exception:  # noqa: BLE001
        prof = None
    if prof and customer.strip().lower() == prof["name"].strip().lower():
        story += [Paragraph("Your objectives", h2)] + [Paragraph(escape(o), bullet, bulletText="\u2022") for o in prof["business_objectives"]]
    if opts.get("key_message"):
        story += [Paragraph("Our key message", h2)] + paras(opts["key_message"])
    lv = ", ".join(f"{n} {k.lower()}" for k, n in sorted(levels.items(), key=lambda kv: -kv[1]))
    story += [Paragraph("Our response in brief", h2),
              Paragraph(escape(f"We answer {n_ans} of your {n_req} requirements: {lv}."), bullet, bulletText="\u2022")]
    if offs:
        story.append(Paragraph(escape("Solutions referred to: " + " and ".join(offs) + "."), bullet, bulletText="\u2022"))
    if clar:
        story.append(Paragraph(escape(f"{len(clar)} requirements need more information from you before we can commit to a firm answer (section 6)."),
                               bullet, bulletText="\u2022"))
    if open_ids:
        story.append(Paragraph(escape(f"{len(open_ids)} requirements will be covered in follow-up discussions (section 3)."), bullet, bulletText="\u2022"))

    # 2 understanding of requirements
    story.append(Paragraph("2. Our understanding of your requirements", h1))
    story.append(P("Your RFP contains the requirements below. Mandatory means the RFP uses 'shall', 'must' or 'required'."))
    data = [[Paragraph("<b>Area</b>", cell), Paragraph("<b>Requirements</b>", cell), Paragraph("<b>Mandatory</b>", cell),
             Paragraph("<b>Need clarification</b>", cell)]]
    for c in cats:
        rs = [r for r in rows.values() if r["Category"] == c]
        data.append([Paragraph(escape(c), cell), Paragraph(str(len(rs)), cell),
                     Paragraph(str(sum(r["Priority"] == "Must" for r in rs)), cell),
                     Paragraph(str(sum(r["Clarity"] != "Clear" for r in rs)), cell)])
    story.append(tbl(data, [70 * mm, 30 * mm, 30 * mm, 40 * mm]))

    # 3 compliance summary
    story += [Paragraph("3. Compliance summary", h1),
              P("One line per requirement, with the section of this document that contains our full response.")]
    data = [[Paragraph("<b>Ref</b>", cell), Paragraph("<b>Requirement</b>", cell), Paragraph("<b>Our position</b>", cell),
             Paragraph("<b>Section</b>", cell)]]
    for rid, r in sorted(rows.items()):
        a = answers.get(rid)
        txt = r["Original text"] if len(r["Original text"]) <= 120 else r["Original text"][:117] + "..."
        data.append([Paragraph(escape(rid), cell), Paragraph(escape(txt), cell),
                     Paragraph(escape(a["level"]) if a else "Follow-up discussion", lvl if a else cell),
                     Paragraph(num.get(r["Category"], "-") if a else "-", cell)])
    story.append(tbl(data, [18 * mm, 86 * mm, 42 * mm, 24 * mm]))

    # 4 detailed responses
    story.append(Paragraph("4. Our responses", h1))
    for cat, sec in num.items():
        story.append(Paragraph(f"{sec} {escape(cat)}", h2))
        data = [[Paragraph("<b>Ref</b>", cell), Paragraph("<b>Requirement</b>", cell), Paragraph("<b>Our response</b>", cell)]]
        for rid, r in sorted(rows.items()):
            if r["Category"] != cat or rid not in answers:
                continue
            a = answers[rid]
            resp = [Paragraph(escape(a["level"]), lvl), Paragraph(escape(a["text"]), cell)]
            if a["offering"] and a["offering"] != "-":
                resp.append(Paragraph(f"<i>{escape(a['offering'])}</i>", cell))
            if a.get("refs"):
                resp.append(Paragraph("<font color='#5B6B7B'>Reference: " + escape("; ".join(a["refs"])) + "</font>", cell))
            data.append([Paragraph(escape(rid), cell), Paragraph(escape(r["Original text"]), cell), resp])
        story.append(tbl(data, [18 * mm, 62 * mm, 90 * mm]))

    # 5 assumptions
    story.append(Paragraph("5. Assumptions and dependencies", h1))
    base = ["This response is based only on the information in your RFP.",
            "Where information is missing (section 6), our answers are indicative and will be confirmed once you provide it."]
    for b in base:
        story.append(Paragraph(escape(b), bullet, bulletText="\u2022"))
    if opts.get("assumptions"):
        for line in [x.strip() for x in opts["assumptions"].split("\n") if x.strip()]:
            story.append(Paragraph(escape(line), bullet, bulletText="\u2022"))

    # 6 clarifications
    if clar:
        story += [Paragraph("6. Clarifications requested", h1),
                  P("To give you a firm answer on the points below we need the following information.")]
        data = [[Paragraph("<b>Ref</b>", cell), Paragraph("<b>Information needed</b>", cell)]]
        data += [[Paragraph(escape(i), cell), Paragraph(escape(m), cell)] for i, m in clar]
        story.append(tbl(data, [18 * mm, 152 * mm]))

    # references (only if the consultant cited SAP guidance)
    sec_no = 7
    cited = {}
    for a in answers.values():
        for ref in a.get("refs", []):
            doc_, _, pg = ref.rpartition(", p.")
            cited.setdefault(doc_, set()).add(int(pg))
    if cited:
        story += [Paragraph("7. References", h1),
                  P("Public SAP documentation referred to in our responses:")]
        for doc_, pgs in sorted(cited.items()):
            story.append(Paragraph(escape(f"{doc_}, page{'s' if len(pgs) > 1 else ''} " + ", ".join(str(x) for x in sorted(pgs))),
                                   bullet, bulletText="\u2022"))
        sec_no = 8

    # next steps
    story.append(Paragraph(f"{sec_no}. Next steps", h1))
    steps = [x.strip() for x in opts.get("next_steps", "").split("\n") if x.strip()] or [
        "Review this response and send us the information listed under Clarifications.",
        "We update the affected answers and confirm the remaining items.",
        "We walk you through the response and agree the way forward."]
    for i, st_ in enumerate(steps, 1):
        story.append(Paragraph(escape(st_), bullet, bulletText=f"{i}."))

    # 8 about us (only if the consultant supplied it)
    if opts.get("about_us"):
        story += [Paragraph(f"{sec_no + 1}. About {escape(company)}", h1)] + paras(opts["about_us"])

    doc.multiBuild(story)
    db.record_audit("customer_pdf_exported", "", "MOCK", f"answers={n_ans}", run_id)
    return out
