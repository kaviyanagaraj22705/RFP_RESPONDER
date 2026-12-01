from pathlib import Path

import docx
import pytest
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph

from config import settings
from modules import document_reader as dr, feedback_manager as fm, pipeline as pl
from modules import response_exporter as rex, secure_document_processor as sdp
from utils.security_utils import Classification as C

RFP = Path(__file__).resolve().parent.parent / "data" / "mock_rfp" / "ABC_Manufacturing_SAP_RFP.pdf"


@pytest.fixture
def run():
    return pl.run_pipeline(dr.read_path(RFP), "rfp", C.MOCK, apply_feedback=False)


def _text(path):
    d = docx.Document(path)
    return "\n".join(p.text for p in d.paragraphs) + "\n".join(c.text for t in d.tables for r in t.rows for c in r.cells)


def test_pack_has_required_parts_and_no_removed_sections(run, tmp_path):
    t = _text(rex.build_pack(run["run_id"], tmp_path / "p.docx"))
    for h in ("Customer details", "RFP summary", "Compliance matrix", "fit assessment", "References", "Assumptions",
              "Open questions", "Approval status", "RFP-001"):
        assert h in t
    heads = [x.text.lower() for x in docx.Document(tmp_path / "p.docx").paragraphs if x.style.name.startswith("Heading")]
    assert not any("integration architecture" in x or "migration approach" in x for x in heads)


def test_fit_excluded_unless_enabled_and_approved(run, tmp_path):
    rid = run["run_id"]
    t0 = _text(rex.build_pack(rid, tmp_path / "a.docx", include_internal_fit=True))
    assert "NOT APPROVED" in t0
    fm.record_review(rid, "offering_fit", "ACCEPT", "", pl.fit_text(run["offering_fit"]) or "fit text")
    assert "Excluded" in _text(rex.build_pack(rid, tmp_path / "b.docx"))
    t2 = _text(rex.build_pack(rid, tmp_path / "c.docx", include_internal_fit=True))
    assert "Excluded" not in t2 and "NOT APPROVED" not in t2


def test6_original_confidential_export_blocked(tmp_path):
    p = tmp_path / "s.pdf"
    SimpleDocTemplate(str(p)).build([Paragraph("synthetic internal offering text " * 20, getSampleStyleSheet()["BodyText"])])
    did = sdp.register_document(p, "ITRShift", C.CONFIDENTIAL_INTERNAL)
    sdp.process_document(did)
    with pytest.raises(rex.ExportBlockedError):
        rex.export_original_document(did, tmp_path / "x.pdf")
    with pytest.raises(rex.ExportBlockedError):
        rex.export_private_artifact(next(settings.ORIGINAL_DOCS_DIR.glob("*")), tmp_path / "y")
    with pytest.raises(rex.ExportBlockedError):
        rex.export_original_document("DOC-NOPE", tmp_path / "z")


def test_export_blocked_if_confidential_text_leaks_into_approved_section(run, tmp_path):
    leak = "unique confidential sentence about internal offering delta omega sigma lambda kappa theta zeta"
    p = tmp_path / "c.pdf"
    SimpleDocTemplate(str(p)).build([Paragraph(leak + " " + leak, getSampleStyleSheet()["BodyText"])])
    sdp.process_document(sdp.register_document(p, "ITRShift"))
    rid = run["run_id"]
    fm.record_review(rid, "offering_fit", "EDIT", "reason", "o", leak)
    with pytest.raises(rex.ExportBlockedError):
        rex.build_pack(rid, tmp_path / "leak.docx", include_internal_fit=True)
    assert not (tmp_path / "leak.docx").exists()


def test10_demo_data_contains_no_company_content():
    from utils import security_utils as su
    su.register_fingerprints("PROBE", "sample probe words alpha beta gamma delta epsilon zeta eta theta")
    for f in settings.MOCK_DATA_DIR.glob("*.json"):
        assert su.find_confidential_overlap(f.read_text(encoding="utf-8")) is None
    root = Path(__file__).resolve().parent.parent / "data"
    assert not any("private_data" in str(p) for p in root.rglob("*"))
