from pathlib import Path

import pytest
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph

from modules import document_reader as dr, evaluation as ev, feedback_manager as fm, pipeline as pl
from modules import secure_document_processor as sdp
from utils import helpers as h
from utils.security_utils import Classification as C

RFP = Path(__file__).resolve().parent.parent / "data" / "mock_rfp" / "ABC_Manufacturing_SAP_RFP.pdf"
SYNTH = ("SYNTHETIC test offering: automation of integration content creation, generating integration flows and "
         "interface mappings for external applications such as CRM and supplier portal connectivity, with "
         "error handling and monitoring of integration flows. " * 3)


@pytest.fixture
def run1(tmp_path):
    p = tmp_path / "synthetic_itrshift.pdf"
    SimpleDocTemplate(str(p)).build([Paragraph(SYNTH, getSampleStyleSheet()["BodyText"])])
    sdp.process_document(sdp.register_document(p, "ITRShift", C.CONFIDENTIAL_INTERNAL))
    return pl.run_pipeline(dr.read_path(RFP), "rfp", C.MOCK, apply_feedback=False)


def test_only_offering_fit_section_exists(run1):
    assert list(fm.SECTIONS) == ["offering_fit"]
    assert set(run1) == {"run_id", "extraction", "requirements", "offering_fit"}


def test_record_review_validations(run1):
    rid = run1["run_id"]
    with pytest.raises(ValueError):
        fm.record_review(rid, "offering_fit", "REJECT", "", "x")
    with pytest.raises(ValueError):
        fm.record_review(rid, "offering_fit", "EDIT", "why", "x", edited="")
    with pytest.raises(ValueError):
        fm.record_review(rid, "migration_approach", "ACCEPT", "", "x")      # removed section


def test_only_accepted_or_edited_are_approved(run1):
    rid = run1["run_id"]
    assert fm.approved_sections(rid) == {}
    fm.record_review(rid, "offering_fit", "REJECT", "Too generous.", pl.fit_text(run1["offering_fit"]))
    assert fm.approved_sections(rid) == {} and h.load_section(rid, "offering_fit")["status"] == "Rejected"
    fm.record_review(rid, "offering_fit", "ACCEPT", "", pl.fit_text(run1["offering_fit"]))
    assert list(fm.approved_sections(rid)) == ["offering_fit"]


def test_edit_stores_original_edited_reason_and_distance(run1):
    rid = run1["run_id"]
    fm.record_review(rid, "offering_fit", "EDIT", "Be cautious.", "abc def", "abc XYZ def", [{"document": "d", "page": 1}])
    assert fm.approved_sections(rid)["offering_fit"] == "abc XYZ def"
    from database import db_manager as db
    from database.models import ReviewRow
    with db.session() as s:
        r = s.query(ReviewRow).filter_by(run_id=rid).one()
    assert r.original_answer == "abc def" and r.edited_answer == "abc XYZ def" and r.edit_distance > 0
    assert r.classification == "CONFIDENTIAL_INTERNAL"          # fit feedback is confidential-derived


def test_confidential_feedback_never_used_as_guidance(run1):
    fm.record_review(run1["run_id"], "offering_fit", "REJECT", "Cautious: single weak match, show gaps.", "o")
    fm.seed_feedback()
    g = fm.get_guidance("offering_fit")
    assert g["feedback_items_used"] == 3                       # only the 3 synthetic MOCK seeds
    assert "cautious_fit" in g["flags"] and "show_missing_evidence" in g["flags"]
    assert any(r.startswith("AVOID") for r in g["rules"])
    assert all("single weak match" not in e for e in g["examples"])  # rejected text never an example


def test_fingerprint_matching_feedback_is_excluded():
    from utils import security_utils as su
    words = "fictional internal capability statement with zebra quartz marmalade harbor lantern words"
    su.register_fingerprints("D1", words)
    fm.record_review("RUNX", "offering_fit", "EDIT", words, "o", "e")
    assert fm.get_guidance("offering_fit")["rules"] == []


def test_second_run_with_feedback_is_stricter_and_passes_guideline_checks(run1):
    fm.seed_feedback()
    run2 = pl.run_pipeline(dr.read_path(RFP), "rfp", C.MOCK, apply_feedback=True, parent_run_id=run1["run_id"])
    assert run2["offering_fit"]["guidance_applied"]
    c = ev.compare_runs(run1["run_id"], run2["run_id"])
    assert c["run2"]["guideline_failure_count"] <= c["run1"]["guideline_failure_count"]
    assert c["run2"]["guideline_failure_count"] == 0
    s1 = ev.evaluate_run(run1["run_id"])["fit_status_counts"]
    s2 = ev.evaluate_run(run2["run_id"])["fit_status_counts"]
    assert s2["Relevant"] <= s1["Relevant"]


def test_evaluation_reports_not_measured_when_no_data(run1):
    m = ev.evaluate_run(run1["run_id"])
    assert m["human_acceptance_rate"] == ev.NM and m["consultant_review_seconds"] == ev.NM
    assert m["manual_drafting_seconds"] == ev.NM


def test_time_comparison_only_with_recorded_manual_time(run1):
    rid = run1["run_id"]
    ev.record_manual_time(rid, 3600)
    fm.record_review(rid, "offering_fit", "ACCEPT", "", "t", review_seconds=120)
    m = ev.evaluate_run(rid)
    assert m["time_saved_pct"] != ev.NM and 0 < m["time_saved_pct"] < 100
