import json
from pathlib import Path

import pytest
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph

from config import settings
from modules import compliance_matrix as cm, document_reader as dr, requirement_extractor as rx
from modules import offering_fit_analyzer as ofa, secure_document_processor as sdp
from modules.knowledge_retriever import retrieve_public, retrieve_confidential
from modules.llm_gateway import LLMGateway
from utils.security_utils import Classification as C

ROOT = Path(__file__).resolve().parent.parent
RFP = ROOT / "data" / "mock_rfp" / "ABC_Manufacturing_SAP_RFP.pdf"
SYNTH = ("SYNTHETIC test offering: automation of integration content creation, generating integration flows and "
         "interface mappings for external applications such as CRM and supplier portal connectivity, with "
         "error handling and monitoring of integration flows. " * 3)


def _pdf(path, text):
    SimpleDocTemplate(str(path)).build([Paragraph(text, getSampleStyleSheet()["BodyText"])])


@pytest.fixture
def rows():
    run = cm.create_run("r", C.MOCK, "local")
    cm.save_requirements(run, rx.extract_local(dr.read_path(RFP)))
    return run, cm.load_rows(run)


def test_public_retrieval_relevance():
    sdp.seed_public_knowledge()
    cases = {"How are customer and vendor master data converted to Business Partner": "CVI",
             "Which adapters does Cloud Integration provide": "adapters",
             "SAP Readiness Check simplification items": "Readiness"}
    for q, kw in cases.items():
        hits = retrieve_public(q, 3, {"Public SAP reference"})
        assert any(kw in x["text"] for x in hits), q


def test_no_evidence_gives_not_established_never_relevant(rows):
    run, rs = rows
    content = ofa.analyze_run(run, rs)
    statuses = {r["status"] for r in content["results"]}
    assert "Relevant" not in statuses and "Partially Relevant" not in statuses
    assert "Not Established" in statuses and "Not Relevant" in statuses
    for r in content["results"]:
        if r["status"] == "Not Established":
            assert r["consultant_review"] and r["capability"] == "-"


def test_with_synthetic_evidence_integration_fit_and_no_text_persisted(rows, tmp_path):
    run, rs = rows
    p = tmp_path / "synthetic_itrshift.pdf"
    _pdf(p, SYNTH)
    sdp.process_document(sdp.register_document(p, "ITRShift", C.CONFIDENTIAL_INTERNAL))
    content = ofa.analyze_run(run, rs)
    r12 = [r for r in content["results"] if r["req_id"] == "RFP-012"][0]
    assert r12["offering"] == "ITRShift" and r12["status"] in ("Relevant", "Partially Relevant")
    assert r12["evidence"][0]["page"] == 1
    from database import db_manager as db
    from database.models import SectionRow
    with db.session() as s:
        stored = s.query(SectionRow).filter_by(run_id=run, section_key="offering_fit").one().content_json
    assert "SYNTHETIC test offering" not in stored and "interface mappings" not in stored   # no passage text in DB
    # migration reqs are mapped to ITRTransform which has no evidence -> not established
    r14 = [r for r in content["results"] if r["req_id"] == "RFP-014"][0]
    assert r14["offering"] == "ITRTransform" and r14["status"] == "Not Established"


def test_fit_module_never_calls_gateway(rows, monkeypatch):
    called = []
    monkeypatch.setattr(LLMGateway, "complete", lambda *a, **k: called.append(1))
    run, rs = rows
    ofa.analyze_run(run, rs)
    assert called == []


def test_summary_text_has_no_passages(rows, tmp_path):
    run, rs = rows
    p = tmp_path / "s.pdf"
    _pdf(p, SYNTH)
    sdp.process_document(sdp.register_document(p, "ITRShift"))
    content = ofa.analyze_run(run, rs)
    txt = ofa.fit_summary_text("ITRShift", content["results"])
    assert "SYNTHETIC" not in txt and "ITRShift local fit assessment" in txt


def test_schema_template_is_empty_not_invented():
    sch = ofa.load_schema("ITRShift")
    assert sch["entries"] == [] and sch["validated_by_admin"] is False
    with pytest.raises(ValueError):
        ofa.save_schema_entry("ITRShift", {"offering_name": "x"})


def test_reviewer_validation_persists(rows):
    run, rs = rows
    ofa.analyze_run(run, rs)
    ofa.set_reviewer_validation(run, "RFP-012", "Needs more evidence", "check docs")
    from utils import helpers as h
    r = [x for x in h.load_section(run, "offering_fit")["content"]["results"] if x["req_id"] == "RFP-012"][0]
    assert r["reviewer"]["verdict"] == "Needs more evidence"
