import json
import sqlite3
from pathlib import Path

import pytest
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph

from config import settings
from database import db_manager as db
from modules import document_reader as dr, feedback_manager as fm, pipeline as pl, secure_document_processor as sdp
from modules.llm_gateway import LLMGateway
from utils.security_utils import Classification as C

RFP = Path(__file__).resolve().parent.parent / "data" / "mock_rfp" / "ABC_Manufacturing_SAP_RFP.pdf"
DOC_TEXT = ("The synthetic offering platform automates generation of interface content using templates and mapping "
            "rules for fictional enterprise connectors with delta omega sigma lambda wording. ") * 3
NOTE = "Do not call a match Relevant on a single weak passage; always list evidence gaps."


def _doc(tmp_path):
    p = tmp_path / "s.pdf"
    SimpleDocTemplate(str(p)).build([Paragraph(DOC_TEXT, getSampleStyleSheet()["BodyText"])])
    sdp.process_document(sdp.register_document(p, "ITRShift", C.CONFIDENTIAL_INTERNAL))


def _gw(reply, sent):
    return LLMGateway(transport=lambda m, msgs, j: (sent.append(msgs) or json.dumps(reply)), enabled=True)


def test_note_needs_confirmation_and_is_checked():
    with pytest.raises(fm.UnsafeNoteError):
        fm.record_review("R", "offering_fit", "REJECT", "r", "o", sanitized_note=NOTE)          # not confirmed
    for bad in ("See RFP-012 for details", "contact me at a@b.com about it", "x" * 500, "token sk-abcdefghijkl here"):
        with pytest.raises(fm.UnsafeNoteError):
            fm.record_review("R", "offering_fit", "REJECT", "r", "o", sanitized_note=bad, sanitized_confirmed=True)


def test_note_copying_document_wording_is_rejected(tmp_path):
    _doc(tmp_path)
    copied = "automates generation of interface content using templates"
    with pytest.raises(fm.UnsafeNoteError):
        fm.record_review("R", "offering_fit", "REJECT", "r", "o", sanitized_note=copied, sanitized_confirmed=True)
    fm.record_review("R", "offering_fit", "REJECT", "r", "o", sanitized_note=NOTE, sanitized_confirmed=True)   # general: ok


def test_only_sanitized_lines_reach_the_ai_and_reasons_stay_local(tmp_path):
    _doc(tmp_path)
    secret_reason = "Page 3 of the internal document says capability Q is unsupported"
    fm.record_review("R1", "offering_fit", "REJECT", secret_reason, "o", sanitized_note=NOTE, sanitized_confirmed=True)
    sent = []
    g = fm.get_guidance("offering_fit", use_ai=True,
                        gateway=_gw({"rules": ["Be cautious with single-source matches."], "flags": ["cautious_fit"]}, sent))
    blob = json.dumps(sent)
    assert sent and "single weak passage" in blob and "capability Q" not in blob and "Page 3" not in blob
    assert g["source"].startswith("ai:") and g["rules"][0].startswith("AI-consolidated")
    assert "cautious_fit" in g["flags"]


def test_payload_preview_matches_what_is_sent(tmp_path):
    fm.record_review("R1", "offering_fit", "REJECT", "r", "o", sanitized_note=NOTE, sanitized_confirmed=True)
    preview = [i.text for i in fm.ai_payload("offering_fit")]
    sent = []
    fm.get_guidance("offering_fit", use_ai=True, gateway=_gw({"rules": ["x rule"], "flags": []}, sent))
    assert [m["content"] for m in sent[0][1:]] == preview
    assert all(i.classification == C.APPROVED_SANITIZED for i in fm.ai_payload("offering_fit"))


def test_invalid_ai_output_falls_back():
    fm.record_review("R1", "offering_fit", "REJECT", "r", "o", sanitized_note=NOTE, sanitized_confirmed=True)
    g = fm.get_guidance("offering_fit", use_ai=True, gateway=_gw({"rules": ["We guarantee perfect fits."], "flags": ["cautious_fit"]}, []))
    assert g["source"] == "rule-based" and "rejected by validation" in g["ai_note"]
    g = fm.get_guidance("offering_fit", use_ai=True, gateway=LLMGateway(transport=lambda *a: "not json", enabled=True))
    assert g["source"] == "rule-based"


def test_unknown_flags_from_ai_are_dropped():
    fm.record_review("R1", "offering_fit", "REJECT", "r", "o", sanitized_note=NOTE, sanitized_confirmed=True)
    g = fm.get_guidance("offering_fit", use_ai=True,
                        gateway=_gw({"rules": ["Be careful."], "flags": ["cautious_fit", "disable_security", "show_missing_evidence"]}, []))
    assert set(g["flags"]) <= set(fm.ALLOWED_FLAGS) and "disable_security" not in g["flags"]


def test_ai_off_uses_rule_based_without_any_call(monkeypatch):
    fm.record_review("R1", "offering_fit", "REJECT", "r", "o", sanitized_note=NOTE, sanitized_confirmed=True)
    sent = []
    monkeypatch.setattr(settings, "AI_FEEDBACK_ENABLED", False)
    g = fm.get_guidance("offering_fit", use_ai=True, gateway=None)
    assert g["source"] == "rule-based" and not sent and "off" in g["ai_note"].lower()


def test_note_that_later_matches_a_new_document_is_dropped(tmp_path):
    note = "automates generation of interface content using templates and mapping rules"
    fm.record_review("R1", "offering_fit", "REJECT", "r", "o", sanitized_note=note, sanitized_confirmed=True)  # no docs yet
    assert any(note in r for r in fm.get_guidance("offering_fit")["rules"])
    _doc(tmp_path)                                                                                             # doc added later
    assert not any(note in r for r in fm.get_guidance("offering_fit")["rules"])


def test_confidential_reason_alone_is_never_guidance():
    fm.record_review("R1", "offering_fit", "REJECT", "Internal doc says X is unsupported", "o")
    assert fm.ai_payload("offering_fit") == [] or all("Internal doc" not in i.text for i in fm.ai_payload("offering_fit"))


def test_pipeline_applies_ai_guidance_to_fit(tmp_path, monkeypatch):
    _doc(tmp_path)
    monkeypatch.setattr(settings, "AI_FEEDBACK_ENABLED", True)
    fm.record_review("R1", "offering_fit", "REJECT", "r", "o", sanitized_note="Require support from more than one passage.",
                     sanitized_confirmed=True)
    sent = []
    gw = _gw({"rules": ["Require corroboration from more than one passage."], "flags": ["require_corroboration", "cautious_fit"]}, sent)
    out = pl.run_pipeline(dr.read_path(RFP), "r", C.MOCK, apply_feedback=True, gateway=gw)
    assert any("AI-consolidated" in r for r in out["offering_fit"]["guidance_applied"])
    # nothing from the RFP/evidence went to the AI in the feedback call
    feedback_calls = [m for m in sent if any("corroboration" in x["content"] or "more than one" in x["content"] for x in m)]
    assert feedback_calls and "Salesforce" not in json.dumps(feedback_calls)


def test_old_database_gets_new_columns(tmp_path, monkeypatch):
    old = tmp_path / "old.db"
    con = sqlite3.connect(old)
    con.execute("CREATE TABLE reviews (id INTEGER PRIMARY KEY, run_id TEXT)")
    con.commit(); con.close()
    monkeypatch.setattr(settings, "DB_PATH", old)
    db.reset_for_tests()
    with db.session():
        pass
    cols = {r[1] for r in sqlite3.connect(old).execute("PRAGMA table_info(reviews)")}
    assert {"sanitized_note", "sanitized_approved"} <= cols
