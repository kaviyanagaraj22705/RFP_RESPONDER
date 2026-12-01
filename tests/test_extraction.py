import json
from pathlib import Path

import pytest

from config import settings
from modules import compliance_matrix as cm
from modules import document_reader as dr
from modules import requirement_extractor as rx
from modules.llm_gateway import LLMGateway
from utils.security_utils import Classification as C

ROOT = Path(__file__).resolve().parent.parent
RFP = ROOT / "data" / "mock_rfp" / "ABC_Manufacturing_SAP_RFP.pdf"
TRUTH = json.loads((ROOT / "data" / "mock_data" / "rfp_ground_truth.json").read_text())


@pytest.fixture(scope="module")
def reqs():
    return rx.extract_local(dr.read_path(RFP))


def test_extracts_all_40_with_unique_ids_and_pages(reqs):
    assert len(reqs) == 40 and len({r.requirement_id for r in reqs}) == 40
    assert all(r.source_page >= 2 for r in reqs)


def test_measured_accuracy_on_mock_rfp(reqs):
    m = rx.evaluate_extraction(reqs, TRUTH)
    assert m["recall"] == 1.0 and m["clarity_accuracy"] >= 0.9 and m["category_accuracy"] >= 0.9


def test_unclear_and_missing_detected(reqs):
    by = {r.requirement_id: r for r in reqs}
    assert by["RFP-005"].clarity == "Unclear" and "Protocol" in by["RFP-005"].missing_information
    assert by["RFP-017"].clarity == "Incomplete"
    assert by["RFP-001"].clarity == "Clear" and by["RFP-001"].missing_information == []


def test_fallback_for_rfp_without_ids():
    pages = [dr.Page(1, "The vendor shall provide monitoring for all interfaces. Background text only.")]
    out = rx.extract_local(pages)
    assert len(out) == 1 and out[0].requirement_id == "REQ-001"


def test_unknown_classified_rfp_is_blocked_from_llm_and_falls_back():
    sent = []
    gw = LLMGateway(transport=lambda m, msgs, j: sent.append(1) or "{}", enabled=True)
    out, info = rx.extract_requirements(dr.read_path(RFP), C.UNKNOWN, "p", gw, use_llm=True)
    assert sent == [] and len(out) == 40 and "blocked" in info["warning"].lower()


def test_mock_rfp_goes_through_gateway_and_invalid_llm_falls_back():
    gw = LLMGateway(transport=lambda m, msgs, j: "not json", enabled=True)
    out, info = rx.extract_requirements(dr.read_path(RFP), C.MOCK, "p", gw, use_llm=True)
    assert len(out) == 40 and info["mode"] == "local-deterministic"


def test_matrix_persist_filter_edit_csv(reqs):
    run = cm.create_run("x.pdf", C.MOCK, "local")
    cm.save_requirements(run, reqs)
    rows = cm.load_rows(run)
    assert len(rows) == 40
    assert all(set(cm.COLUMNS) <= set(r) for r in rows)
    assert len(cm.filter_rows(rows, clarity="Unclear")) == cm.summary(run)["unclear"]
    assert cm.filter_rows(rows, search="salesforce")[0]["Requirement ID"] == "RFP-002"
    cm.update_row(run, "RFP-002", review_status="Accepted", priority="Should")
    r2 = [r for r in cm.load_rows(run) if r["Requirement ID"] == "RFP-002"][0]
    assert r2["Review status"] == "Accepted" and r2["Priority"] == "Should"
    with pytest.raises(ValueError):
        cm.update_row(run, "RFP-002", original_text="hack")
    assert cm.to_csv(rows).startswith("Requirement ID,Requirement")


def test_csv_formula_injection_neutralised():
    out = cm.to_csv([{"Requirement ID": "R1", "Requirement": "=HYPERLINK(1)", "Category": "x", "Priority": "Must",
                      "Clarity": "Clear", "Missing information": "", "Source page": 1, "Review status": "Pending"}])
    assert "'=HYPERLINK" in out


def test_llm_extraction_is_opt_in_so_analysis_stays_fast():
    calls = []
    gw = LLMGateway(transport=lambda m, msgs, j: calls.append(1) or "{}", enabled=True)
    out, info = rx.extract_requirements(dr.read_path(RFP), C.MOCK, "p", gw)          # default: no model call
    assert calls == [] and len(out) == 40 and info["mode"] == "local-deterministic"
