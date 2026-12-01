from modules import document_reader as dr, input_scanner as sc, pipeline as pl
from utils import security_utils as su
from utils.security_utils import Classification as C

RFP_TEXT = "RFP-001 The Bidder shall propose an integration architecture for the fictional customer."


def test_clean_text_keeps_declared_classification():
    r = sc.scan_text(RFP_TEXT)
    assert r.clean and sc.resolve_classification(C.MOCK, r) == C.MOCK


def test_secrets_pii_and_markings_raise_classification_without_echoing_content():
    for text in ("key sk" "-abcdefghijklmnopqrstu here", "mail jane.doe@example.com now", "call +1 415 555 0134 today",
                 "password: hunter22xyz", "STRICTLY CONFIDENTIAL draft"):
        r = sc.scan_text(RFP_TEXT + " " + text)
        assert not r.clean and sc.resolve_classification(C.MOCK, r) == C.UNKNOWN
        assert not any(x in " ".join(r.warnings()) for x in ("sk-abc", "jane.doe", "hunter22"))


def test_text_matching_confidential_document_is_forced_confidential():
    su.register_fingerprints("DOC-1", "fictional confidential statement about zebra quartz marmalade harbor lantern words here")
    r = sc.scan_text("intro " + "fictional confidential statement about zebra quartz marmalade harbor lantern words here")
    assert r.matches_confidential_document == "DOC-1"
    assert sc.resolve_classification(C.MOCK, r) == C.CONFIDENTIAL_INTERNAL


def test_never_lowers_classification():
    assert sc.resolve_classification(C.CONFIDENTIAL_INTERNAL, sc.scan_text(RFP_TEXT)) == C.CONFIDENTIAL_INTERNAL
    assert sc.resolve_classification(C.UNKNOWN, sc.scan_text(RFP_TEXT)) == C.UNKNOWN


def test_pipeline_rescans_even_if_ui_declared_mock():
    pages = [dr.Page(1, RFP_TEXT + " Contact: ceo@example.org")]
    out = pl.run_pipeline(pages, "x.pdf", C.MOCK, apply_feedback=False)
    assert "Personal data" in out["extraction"]["warning"]
    from database import db_manager as db
    from database.models import Run
    with db.session() as s:
        assert s.get(Run, out["run_id"]).rfp_classification == "UNKNOWN"
