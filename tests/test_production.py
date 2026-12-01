"""Production-hardening tests: accounts, DB encryption, embedder safety, PDF export, run comparison, protection."""
import sqlite3
from pathlib import Path

import pytest
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph
from streamlit.testing.v1 import AppTest

from config import settings
from database import db_manager as db, encryption
from database.models import Run
from modules import auth, document_reader as dr, evaluation as ev, feedback_manager as fm, pipeline as pl
from modules import embedding_gateway as eg, local_embedding_service as local, offering_fit_analyzer as ofa
from modules import response_exporter as rex, secure_document_processor as sdp
from modules.knowledge_retriever import retrieve_public
from modules.secure_vector_store import EmbedderMismatchError, SecureVectorStore
from utils import security_utils as su
from utils.security_utils import Classification as C

ROOT = Path(__file__).resolve().parent.parent
RFP = ROOT / "data" / "mock_rfp" / "ABC_Manufacturing_SAP_RFP.pdf"
SYNTH = ("SYNTHETIC test offering: automation of integration content creation, generating integration flows and "
         "interface mappings for external applications such as CRM and supplier portal connectivity, with "
         "error handling and monitoring of integration flows. " * 3)


def _pdf(path, text):
    SimpleDocTemplate(str(path)).build([Paragraph(text, getSampleStyleSheet()["BodyText"])])


# ------------------------------------------------------------------ accounts
def test_password_hashing_and_policy():
    h = auth.hash_password("correct horse battery")
    assert "correct" not in h and h.startswith("scrypt$")
    assert auth.verify_password("correct horse battery", h) and not auth.verify_password("wrong", h)
    with pytest.raises(ValueError):
        auth.create_user("bob", "short", "viewer")
    with pytest.raises(ValueError):
        auth.create_user("b", "long enough password", "viewer")
    with pytest.raises(ValueError):
        auth.create_user("bobby", "long enough password", "root")


def test_login_lockout_and_roles():
    auth.create_user("alice", "a-long-password-1", "reviewer")
    assert auth.authenticate("alice", "nope") is None and auth.authenticate("ghost", "x") is None
    assert auth.authenticate("alice", "a-long-password-1")["role"] == "reviewer"
    for _ in range(auth.MAX_FAILURES):
        auth.authenticate("alice", "bad")
    assert auth.authenticate("alice", "a-long-password-1") is None          # locked even with the right password
    assert auth.can("reviewer", "review") and not auth.can("reviewer", "admin")
    assert auth.can("admin", "confidential_evidence") and not auth.can("viewer", "confidential_evidence")


def test_login_gate_blocks_app_until_sign_in(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_REQUIRED", True)
    auth.create_user("carol", "carol-long-password", "viewer")
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.run()
    assert at.title[0].value == "Sign in" and not at.exception
    at.text_input[0].set_value("carol")
    at.text_input[1].set_value("wrong-password-xx")
    at.button[0].click().run()
    assert at.session_state["user"] is None and any("failed" in e.value for e in at.error)
    at.text_input[1].set_value("carol-long-password")
    at.button[0].click().run()
    assert at.session_state["user"] == "carol" and at.session_state["role"] == "viewer"
    assert at.session_state["admin_ok"] is False


# ------------------------------------------------------------------ database encryption
def test_database_encrypted_at_rest_and_plain_db_converted(monkeypatch):
    from database.models import Run as R
    with db.session() as s:                                # starts as a normal (plain) database
        s.add(R(run_id="plainrun", rfp_name="x"))
    assert encryption.is_plain_sqlite(settings.DB_PATH)
    monkeypatch.setattr(settings, "DB_ENCRYPTION_KEY", "unit-test-key")
    db.reset_for_tests()
    with db.session() as s:                                # reopening converts it and keeps the data
        assert s.get(R, "plainrun") is not None
        s.add(R(run_id="secretrun", rfp_name="confidential-ish"))
    raw = settings.DB_PATH.read_bytes()
    assert not encryption.is_plain_sqlite(settings.DB_PATH) and b"secretrun" not in raw and b"plainrun" not in raw
    assert encryption.encryption_status(settings.DB_PATH).startswith("encrypted")
    import sqlcipher3
    with pytest.raises(sqlcipher3.DatabaseError):
        c = encryption.connect(settings.DB_PATH, "wrong-key")
        c.execute("select count(*) from sqlite_master").fetchone()
    db.reset_for_tests()
    monkeypatch.setattr(settings, "DB_ENCRYPTION_KEY", "")
    with pytest.raises(db.DatabaseEncryptionError):        # encrypted file but no key supplied
        with db.session():
            pass


# ------------------------------------------------------------------ embeddings
def test_no_silent_embedder_fallback(monkeypatch, tmp_path):
    monkeypatch.setenv("RFP_EMBEDDER", "")
    monkeypatch.setattr(local, "_model", None)
    monkeypatch.setattr(settings, "EMBEDDING_MODEL_DIR", tmp_path / "none")
    monkeypatch.setattr(settings, "EMBEDDING_OFFLINE", True)
    monkeypatch.setattr(settings, "EMBEDDING_MODEL", "nonexistent-org/nonexistent-model")
    with pytest.raises(local.EmbedderUnavailableError) as e:
        local.embed(["hello"])
    assert "bundle" in str(e.value).lower()


def test_bundled_weights_detected(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "EMBEDDING_MODEL_DIR", tmp_path / "m")
    assert not local._bundled()
    (tmp_path / "m").mkdir()
    (tmp_path / "m" / "model.safetensors").write_bytes(b"x")
    assert local._bundled()


def test_index_refuses_a_different_embedder():
    sdp.seed_public_knowledge()
    store = SecureVectorStore("A")
    assert store.recorded_embedder() == "hashing"
    with pytest.raises(EmbedderMismatchError):
        store.check_embedder("some-other-model")


def _hf_fake(calls):
    def fake(texts):
        calls.append(list(texts))
        return local.embed(texts).tolist()
    return fake


def test_hosted_embeddings_only_for_public_store_and_rebuild_on_switch(monkeypatch):
    sdp.seed_public_knowledge()
    calls = []
    monkeypatch.setattr(settings, "HF_EMBEDDING_ENABLED", True)
    monkeypatch.setattr(settings, "HF_API_TOKEN", "hf_test_token_value")
    monkeypatch.setattr(eg, "_hf_call", _hf_fake(calls))
    with pytest.raises(EmbedderMismatchError):               # switching embedder without a rebuild is refused
        retrieve_public("business partner cvi", 2)
    sdp.seed_public_knowledge()                              # public store is rebuilt with the hosted embedder
    assert SecureVectorStore("A").recorded_embedder().startswith("hf:") and calls
    assert retrieve_public("business partner cvi", 2, query_classification="MOCK")
    with pytest.raises(eg.EmbeddingBlockedError):            # an UNKNOWN / confidential query may not leave the machine
        retrieve_public("something", 2, query_classification="UNKNOWN")
    with pytest.raises(eg.EmbeddingBlockedError):
        retrieve_public("something", 2, query_classification="CONFIDENTIAL_INTERNAL")


def test_confidential_never_uses_hosted_embedding(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(settings, "HF_EMBEDDING_ENABLED", True)
    monkeypatch.setattr(settings, "HF_API_TOKEN", "hf_test_token_value")
    monkeypatch.setattr(eg, "_hf_call", _hf_fake(calls))
    p = tmp_path / "c.pdf"
    _pdf(p, SYNTH)
    did = sdp.register_document(p, "ITRShift", C.CONFIDENTIAL_INTERNAL)
    sdp.process_document(did)                                # ingestion
    from modules.knowledge_retriever import retrieve_confidential
    assert retrieve_confidential("integration flows", 2, authorized_local_reviewer=True)   # query
    assert calls == []                                       # the hosted API was never called
    assert SecureVectorStore("B").recorded_embedder() == "hashing"


def test_hosted_embedding_blocked_for_text_matching_confidential_docs():
    su.register_fingerprints("D1", "fictional confidential statement about zebra quartz marmalade harbor lantern words here")
    with pytest.raises(eg.EmbeddingBlockedError):
        eg.check_hosted_allowed(["intro fictional confidential statement about zebra quartz marmalade harbor lantern words here"], C.MOCK)
    with pytest.raises(eg.EmbeddingBlockedError):
        eg.check_hosted_allowed(["harmless"], C.CONFIDENTIAL_INTERNAL)


# ------------------------------------------------------------------ leftovers
def test_mock_previous_proposals_are_purged_and_not_generated():
    assert not (ROOT / "data" / "mock_past_proposals").exists()
    did = sdp.register_document(RFP, "Mock previous proposal", C.MOCK)
    sdp.process_document(did, RFP)
    sdp.seed_public_knowledge()
    assert sdp.storage_status(did)["status"] == "DELETED"


def test_pdf_export_matches_guards(tmp_path):
    run = pl.run_pipeline(dr.read_path(RFP), "r", C.MOCK, apply_feedback=False)
    out = rex.build_pack_pdf(run["run_id"], tmp_path / "p.pdf")
    data = out.read_bytes()
    assert data.startswith(b"%PDF") and len(data) > 3000
    assert not list(settings.EXPORT_DIR.glob(".tmp_*"))      # temporary Word file removed
    import pymupdf
    text = "".join(pg.get_text() for pg in pymupdf.open(out))
    assert "Compliance matrix" in text and "RFP-001" in text and "Approval status" in text


def test_pdf_export_blocked_on_confidential_leak(tmp_path):
    leak = "unique confidential sentence about internal offering delta omega sigma lambda kappa theta zeta"
    p = tmp_path / "c.pdf"
    _pdf(p, leak + " " + leak)
    sdp.process_document(sdp.register_document(p, "ITRShift"))
    run = pl.run_pipeline(dr.read_path(RFP), "r", C.MOCK, apply_feedback=False)
    fm.record_review(run["run_id"], "offering_fit", "EDIT", "reason", "o", leak)
    with pytest.raises(rex.ExportBlockedError):
        rex.build_pack_pdf(run["run_id"], tmp_path / "leak.pdf", include_internal_fit=True)
    assert not (tmp_path / "leak.pdf").exists() and not list(settings.EXPORT_DIR.glob(".tmp_*"))


def test_git_does_not_track_or_expose_private_files():
    import subprocess
    if not (ROOT / ".git").exists():
        pytest.skip("not a git repo")
    for path in ("private_data/original_documents/x.pdf", "storage/rfp_responder.db", ".env", "models/m/model.safetensors",
                 "private_data/vector_index/index.faiss", "storage/logs/audit.log"):
        r = subprocess.run(["git", "check-ignore", "-q", path], cwd=ROOT)
        assert r.returncode == 0, f"{path} is not git-ignored"
    assert subprocess.run(["git", "check-ignore", "-q", ".env.example"], cwd=ROOT).returncode == 1   # example stays trackable


# ------------------------------------------------------------------ protection
def test_private_folder_protection_posix_branch(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(su.sys, "platform", "linux")
    monkeypatch.setattr(su.os, "chmod", lambda p, m: seen.append((Path(p).name, oct(m))))
    out = su.ensure_private_protection()
    assert out == {"private_data": "restricted", "storage": "restricted"}
    assert ("private", "0o700") in seen and ("storage", "0o700") in seen


def test_private_folder_protection_status_on_this_platform():
    out = su.ensure_private_protection()
    assert all(v in ("restricted", "failed", "failed (reverted)") or v.startswith("skipped") for v in out.values())
    assert out["private_data"] == "restricted"


# ------------------------------------------------------------------ evaluation: real edits + fit evidence
def _two_runs(tmp_path):
    p = tmp_path / "s.pdf"
    _pdf(p, SYNTH)
    sdp.process_document(sdp.register_document(p, "ITRShift", C.CONFIDENTIAL_INTERNAL))
    r1 = pl.run_pipeline(dr.read_path(RFP), "r", C.MOCK, apply_feedback=False)["run_id"]
    fm.seed_feedback()
    r2 = pl.run_pipeline(dr.read_path(RFP), "r", C.MOCK, apply_feedback=True, parent_run_id=r1)["run_id"]
    return r1, r2


def test_compare_runs_needs_real_reviews_and_flags_same_reviewer(tmp_path):
    r1, r2 = _two_runs(tmp_path)
    c = ev.compare_runs(r1, r2)
    assert c["real_edit_comparison"].startswith("Not measured")
    fm.record_review(r1, "offering_fit", "EDIT", "too generous", "x" * 200, "y" * 50, reviewer="Alice", review_seconds=300)
    fm.record_review(r2, "offering_fit", "ACCEPT", "", "ok", reviewer="Alice", review_seconds=60)
    c = ev.compare_runs(r1, r2)
    assert c["edit_size_reduction_chars"] > 0 and "fewer edited characters" in c["real_edit_comparison"]
    assert c["warnings"] and "same person" in c["warnings"][0]
    assert c["run1"]["reviewers"] == ["Alice"] and c["run2"]["review_seconds"] == 60
    # a different reviewer for run 2 removes the bias warning
    with db.session() as s:
        from database.models import ReviewRow
        s.query(ReviewRow).filter_by(run_id=r2).one().reviewer = "Bob"
    assert ev.compare_runs(r1, r2)["warnings"] == []


def test_fit_evidence_metrics_use_consultant_verdicts(tmp_path):
    r1, _ = _two_runs(tmp_path)
    m = ev.fit_evidence_metrics(r1)
    assert m["coverage"] != ev.NM and 0 < m["coverage"] <= 1 and m["validated"] == 0 and m["confirmation_rate"] == ev.NM
    from utils import helpers as h
    res = [x for x in h.load_section(r1, "offering_fit")["content"]["results"] if x["status"] in ("Relevant", "Partially Relevant")]
    assert res, "synthetic evidence should produce at least one supported result"
    ofa.set_reviewer_validation(r1, res[0]["req_id"], "Confirmed", "")
    m = ev.fit_evidence_metrics(r1)
    assert m["validated"] == 1 and m["confirmation_rate"] == 1.0
    assert "retrieval_relevance" not in ev.evaluate_run(r1) and "fit_evidence" in ev.evaluate_run(r1)
