from pathlib import Path

import pymupdf
import pytest
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph

from config import settings
from modules import customer_response as cr, document_reader as dr, pipeline as pl
from modules import response_exporter as rex, secure_document_processor as sdp
from utils import security_utils as su
from utils.security_utils import Classification as C

ROOT = Path(__file__).resolve().parent.parent
RFP = ROOT / "data" / "mock_rfp" / "ABC_Manufacturing_SAP_RFP.pdf"
GOOD = "ITRShift supports automated creation of integration content, which shortens the effort for this connection."


@pytest.fixture
def run():
    return pl.run_pipeline(dr.read_path(RFP), "ABC.pdf", C.MOCK, apply_feedback=False)["run_id"]


def _text(pdf):
    return "\n".join(p.get_text() for p in pymupdf.open(pdf))


def test_template_cannot_be_approved_but_can_be_saved_as_draft(run):
    t = cr.draft_template("ITRShift")
    with pytest.raises(cr.ResponseError):
        cr.save_answer(run, "RFP-012", "ITRShift", "Fully addresses", t, "Alice", approve=True)
    cr.save_answer(run, "RFP-012", "ITRShift", "Fully addresses", t, "Alice", approve=False)
    assert cr.get_answers(run)["RFP-012"]["status"] == "Draft" and cr.approved_answers(run) == {}


def test_answer_validation(run):
    bad = [("short", "too short"), (GOOD + " We guarantee success.", "claims"),
           (GOOD + " See DOC-ABCD1234 page 2.", "ids"), (GOOD + " https://x.example/y", "links")]
    for text, _ in bad:
        with pytest.raises(cr.ResponseError):
            cr.save_answer(run, "RFP-012", "ITRShift", "Fully addresses", text, "Alice", approve=True)
    with pytest.raises(cr.ResponseError):
        cr.save_answer(run, "RFP-012", "ITRShift", "Fully addresses", GOOD, "", approve=True)        # needs a reviewer
    with pytest.raises(cr.ResponseError):
        cr.save_answer(run, "RFP-012", "ITRShift", "Bogus level", GOOD, "Alice", approve=True)
    cr.save_answer(run, "RFP-012", "ITRShift", "Fully addresses", GOOD, "Alice", approve=True)
    assert cr.approved_answers(run)["RFP-012"]["approved_by"] == "Alice"


def test_verbatim_document_text_is_rejected(run, tmp_path):
    doc = ("The platform automates generation of interface content using templates and mapping rules for fictional "
           "enterprise connectors with delta omega sigma lambda wording. ") * 3
    p = tmp_path / "c.pdf"
    SimpleDocTemplate(str(p)).build([Paragraph(doc, getSampleStyleSheet()["BodyText"])])
    sdp.process_document(sdp.register_document(p, "ITRShift", C.CONFIDENTIAL_INTERNAL))
    with pytest.raises(cr.ResponseError):
        cr.save_answer(run, "RFP-012", "ITRShift", "Fully addresses", doc, "Alice", approve=True)
    cr.save_answer(run, "RFP-012", "ITRShift", "Fully addresses", GOOD, "Alice", approve=True)         # own wording is fine


def test_customer_pdf_contains_only_approved_answers_and_no_internal_data(run, tmp_path):
    cr.save_answer(run, "RFP-012", "ITRShift", "Fully addresses", GOOD, "Alice", approve=True)
    cr.save_answer(run, "RFP-014", "ITRTransform", "Partially addresses",
                   "ITRTransform covers parts of the conversion preparation; the final approach follows the readiness check.", "Alice", approve=True)
    cr.save_answer(run, "RFP-001", "ITRShift", "Fully addresses", "This draft must not appear in the customer document.", "Alice", approve=False)
    out = rex.build_customer_pdf(run, "ABC Manufacturing Ltd.", tmp_path / "c.pdf")
    t = _text(out)
    assert "Response to Request for Proposal" in t and "ABC Manufacturing Ltd." in t and "RFP-012" in t and "RFP-014" in t
    assert GOOD[:40] in t and "Partially addresses" in t and "Clarifications requested" in t
    assert "This draft must not appear" not in t                       # drafts excluded
    assert "Direction of data flow" in t                                # clarification from RFP gaps
    assert "Follow-up discussion" in t and "RFP-001" in t              # unanswered listed as follow-up only
    for internal in ("Review status", "Compliance matrix", "Approval status", "similarity", "overlap", "Run:", run,
                     "DOC-", "private_data", "Not Established", "Consultant review", "fit assessment", "similarity"):
        assert internal not in t, internal


def test_export_needs_approved_answers(run, tmp_path):
    with pytest.raises(rex.ExportBlockedError):
        rex.build_customer_pdf(run, "X", tmp_path / "n.pdf")
    assert not (tmp_path / "n.pdf").exists()


def test_export_rechecks_against_documents_added_after_approval(run, tmp_path):
    leak = "a distinctive sentence that later appears in a registered confidential document about zeta theta kappa lambda omega"
    cr.save_answer(run, "RFP-012", "ITRShift", "Fully addresses", leak, "Alice", approve=True)          # no docs yet -> approved
    p = tmp_path / "c.pdf"
    SimpleDocTemplate(str(p)).build([Paragraph(leak + " " + leak, getSampleStyleSheet()["BodyText"])])
    sdp.process_document(sdp.register_document(p, "ITRShift"))
    with pytest.raises(rex.ExportBlockedError):
        rex.build_customer_pdf(run, "X", tmp_path / "leak.pdf")
    assert not (tmp_path / "leak.pdf").exists()


def test_level_defaults_follow_fit_status():
    assert cr.default_level("Relevant") == "Fully addresses"
    assert cr.default_level("Partially Relevant") == "Partially addresses"
    assert cr.default_level("Not Established") == "To be clarified"
    assert cr.default_level("Not Relevant") == "Not applicable"


def _two_answers(run):
    cr.save_answer(run, "RFP-012", "ITRShift", "Fully addresses", GOOD, "Alice", approve=True)
    cr.save_answer(run, "RFP-014", "ITRTransform", "Partially addresses",
                   "ITRTransform covers parts of the conversion preparation; the final approach follows the readiness check.", "Alice", approve=True)


def test_structure_follows_common_rfp_response_order(run, tmp_path):
    _two_answers(run)
    t = _text(rex.build_customer_pdf(run, "ABC Manufacturing Ltd.", tmp_path / "s.pdf"))
    order = ["Response to Request for Proposal", "Cover letter", "Contents", "1. Executive summary",
             "2. Our understanding of your requirements", "3. Compliance summary", "4. Our responses",
             "5. Assumptions and dependencies", "6. Clarifications requested", "7. Next steps"]
    pos = []
    for h_ in order:
        assert h_ in t, h_
        pos.append(t.index(h_, t.index("Contents") if h_ not in order[:3] else 0))
    assert pos == sorted(pos)
    assert "About IT Resonance" not in t                      # only when the consultant supplies it
    assert "Your objectives" in t and "Modernize the SAP landscape." in t     # client-first (sample customer objectives)
    assert "2 of the 40" in t or "2 of your 40" in t
    assert "4.1 " in t and "Page 3" in t                      # numbered response sections + page numbers


def test_contents_lists_headings_with_page_numbers(run, tmp_path):
    _two_answers(run)
    out = rex.build_customer_pdf(run, "ABC", tmp_path / "toc.pdf")
    toc_page = [p.get_text() for p in pymupdf.open(out)][2]
    assert "Executive summary" in toc_page and "Compliance summary" in toc_page and "Next steps" in toc_page


def test_optional_text_appears_and_is_validated(run, tmp_path):
    _two_answers(run)
    cr.save_pack_options(run, {"contact_name": "Priya Raman", "contact_title": "Pre-sales consultant",
                               "contact_info": "priya@example.com", "cover_letter": "Dear team,\nHere is our response.",
                               "key_message": "A phased approach that fits your landscape.",
                               "next_steps": "Workshop in week 1\nClarification call",
                               "about_us": "We deliver SAP projects."})
    t = _text(rex.build_customer_pdf(run, "ABC", tmp_path / "o.pdf"))
    assert "Priya Raman" in t and "Here is our response." in t and "A phased approach" in t
    assert "Workshop in week 1" in t and "8. About IT Resonance" in t and "We deliver SAP projects." in t
    with pytest.raises(cr.ResponseError):
        cr.save_pack_options(run, {"key_message": "We guarantee perfect results."})
    with pytest.raises(cr.ResponseError):
        cr.save_pack_options(run, {"bogus": "x"})
    with pytest.raises(cr.ResponseError):
        cr.save_pack_options(run, {"contact_name": "x" * 200})


def test_pack_text_is_rechecked_at_export(run, tmp_path):
    _two_answers(run)
    leak = "this exact sentence will later appear inside a registered confidential document about omega delta sigma theta kappa"
    cr.save_pack_options(run, {"about_us": leak})
    p = tmp_path / "c.pdf"
    SimpleDocTemplate(str(p)).build([Paragraph(leak + " " + leak, getSampleStyleSheet()["BodyText"])])
    sdp.process_document(sdp.register_document(p, "ITRShift"))
    with pytest.raises(rex.ExportBlockedError):
        rex.build_customer_pdf(run, "X", tmp_path / "leak.pdf")


# ---------------- SAP guidance (public documentation supplied by the user)
def test_sap_guidance_is_indexed_as_public_and_retrievable():
    from modules.document_classifier import classify_path
    from modules.knowledge_retriever import retrieve_public
    from modules.secure_vector_store import SecureVectorStore
    assert classify_path(settings.SAP_GUIDANCE_DIR / "SAP_Public_Documentation.pdf") == C.PUBLIC
    sdp.seed_public_knowledge()
    docs = {d.name: d for d in sdp.list_documents("A")}
    g = docs["SAP_Public_Documentation.pdf"]
    assert g.category == "SAP guidance" and g.classification == "PUBLIC" and g.status == "INDEXED" and g.chunk_count > 0
    hits = retrieve_public("SAP guidance", 6, {"SAP guidance"})
    assert hits and all(h["classification"] == "PUBLIC" and h["document"] == "SAP_Public_Documentation.pdf" for h in hits)
    assert SecureVectorStore("B").count() == 0                       # never mixed into the confidential store


def test_only_sap_guidance_pages_are_citable(run):
    sdp.seed_public_knowledge()
    refs = cr.citable_references()
    assert refs and all(r.startswith("SAP_Public_Documentation.pdf, p.") for r in refs)
    with pytest.raises(cr.ResponseError):                              # mock reference summaries cannot be cited
        cr.save_answer(run, "RFP-012", "ITRShift", "Fully addresses", GOOD, "Alice", True,
                       refs=["Mock_SAP_Integration_Reference.pdf, p.1"])
    with pytest.raises(cr.ResponseError):
        cr.save_answer(run, "RFP-012", "ITRShift", "Fully addresses", GOOD, "Alice", True, refs=["SAP_Public_Documentation.pdf, p.99"])
    cr.save_answer(run, "RFP-012", "ITRShift", "Fully addresses", GOOD, "Alice", True, refs=[refs[0], refs[0]])
    assert cr.get_answers(run)["RFP-012"]["refs"] == [refs[0]]


def test_cited_guidance_appears_in_customer_pdf(run, tmp_path):
    sdp.seed_public_knowledge()
    ref = cr.citable_references()[0]
    cr.save_answer(run, "RFP-012", "ITRShift", "Fully addresses", GOOD, "Alice", True, refs=[ref])
    cr.save_answer(run, "RFP-014", "ITRTransform", "Partially addresses",
                   "ITRTransform covers parts of the conversion preparation; the final approach follows the readiness check.", "Alice", True)
    cr.save_pack_options(run, {"about_us": "We deliver SAP projects."})
    t = _text(rex.build_customer_pdf(run, "ABC", tmp_path / "r.pdf"))
    assert f"Reference: {ref}" in t and "7. References" in t and "SAP_Public_Documentation.pdf, page" in t
    assert "8. Next steps" in t and "9. About IT Resonance" in t       # numbering shifts only when references exist


def test_pdf_without_references_has_no_references_section(run, tmp_path):
    _two_answers(run)
    t = _text(rex.build_customer_pdf(run, "ABC", tmp_path / "n.pdf"))
    assert "References" not in t and "7. Next steps" in t
