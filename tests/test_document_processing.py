import json

import numpy as np
import pytest
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, PageBreak

from config import settings
from modules import document_reader as dr
from modules import secure_document_processor as sdp
from modules.document_classifier import classify_path, classify_upload
from modules.llm_gateway import LLMGateway, LLMBlockedError
from modules.knowledge_retriever import (retrieve_confidential, retrieve_public, to_classified,
                                         UnauthorizedRetrievalError)
from modules.secure_vector_store import SecureVectorStore, ClassificationMixError
from utils.security_utils import Classification as C, ClassifiedText

SYN = ("The synthetic offering platform automates generation of interface content using templates and "
       "mapping rules for fictional enterprise connectors. ")


def make_pdf(path, pages):
    st = getSampleStyleSheet()
    el = []
    for i, t in enumerate(pages):
        el.append(Paragraph(t, st["BodyText"]))
        if i < len(pages) - 1:
            el.append(PageBreak())
    SimpleDocTemplate(str(path)).build(el)


@pytest.fixture
def conf_pdf(tmp_path):
    p = tmp_path / "synthetic_offering.pdf"
    make_pdf(p, [SYN * 3 + " Page one zebra quartz marmalade.", "Second page covers fictional limitations " * 12])
    return p


def test_validate_upload():
    with pytest.raises(dr.InvalidDocumentError):
        dr.validate_upload("a.exe", b"x")
    with pytest.raises(dr.InvalidDocumentError):
        dr.validate_upload("a.pdf", b"notpdf")
    with pytest.raises(dr.InvalidDocumentError):
        dr.validate_upload("a.pdf", b"")
    assert dr.validate_upload("a.pdf", b"%PDF-1.4 x") == ".pdf"


def test_page_tracking_and_chunks(conf_pdf):
    pages = dr.read_path(conf_pdf)
    assert len(pages) == 2
    assert {c["page"] for c in dr.chunk_pages(pages)} == {1, 2}


def test1_register_and_process_locally(conf_pdf):
    did = sdp.register_document(conf_pdf, "ITRShift", C.CONFIDENTIAL_INTERNAL)
    assert list(settings.ORIGINAL_DOCS_DIR.glob(f"{did}.*"))
    r = sdp.process_document(did)
    assert r["status"] == "INDEXED" and r["chunks"] >= 2
    st = sdp.storage_status(did)
    assert st["llm_eligible"] is False and st["vectors"] == r["chunks"]
    assert (settings.EXTRACTED_TEXT_DIR / f"{did}.json").exists()


def test_stores_refuse_wrong_classification(conf_pdf):
    did = sdp.register_document(conf_pdf, "ITRShift")
    sdp.process_document(did)
    assert SecureVectorStore("A").count() == 0
    z = np.zeros((1, 384), "float32")
    with pytest.raises(ClassificationMixError):
        SecureVectorStore("A").add_document("x", "x", "c", C.CONFIDENTIAL_INTERNAL, [{"page": 1, "text": "t"}], z)
    with pytest.raises(ClassificationMixError):
        SecureVectorStore("B").add_document("x", "x", "c", C.MOCK, [{"page": 1, "text": "t"}], z)


def test3_retrieved_confidential_chunk_blocked_by_gateway(conf_pdf):
    did = sdp.register_document(conf_pdf, "ITRShift")
    sdp.process_document(did)
    hits = retrieve_confidential("interface content templates mapping", 2, authorized_local_reviewer=True)
    assert hits and hits[0]["classification"] == "CONFIDENTIAL_INTERNAL" and hits[0]["page"] in (1, 2)
    with pytest.raises(LLMBlockedError):
        LLMGateway(transport=lambda *a: "{}", enabled=True).complete("s", [to_classified(hits[0])])


def test_confidential_retrieval_requires_authorization(conf_pdf):
    with pytest.raises(UnauthorizedRetrievalError):
        retrieve_confidential("anything")


def test2_extracted_text_blocked_even_if_mislabelled(conf_pdf):
    did = sdp.register_document(conf_pdf, "ITRShift")
    sdp.process_document(did)
    raw = json.loads((settings.EXTRACTED_TEXT_DIR / f"{did}.json").read_text())[0]["text"]
    with pytest.raises(LLMBlockedError):
        LLMGateway(transport=lambda *a: "{}", enabled=True).complete("s", [ClassifiedText(raw, C.MOCK)])


def test8_delete_removes_everything(conf_pdf):
    did = sdp.register_document(conf_pdf, "ITRShift")
    sdp.process_document(did)
    res = sdp.delete_document(did)
    assert res["vectors_removed"] > 0 and "backups" in res["note"]
    assert not list(settings.ORIGINAL_DOCS_DIR.glob(f"{did}.*"))
    assert not (settings.EXTRACTED_TEXT_DIR / f"{did}.json").exists()
    assert SecureVectorStore("B").count() == 0
    from utils.security_utils import find_confidential_overlap
    assert find_confidential_overlap(SYN * 3) is None
    assert sdp.storage_status(did)["status"] == "DELETED"


def test_rebuild_index(conf_pdf):
    did = sdp.register_document(conf_pdf, "ITRShift")
    sdp.process_document(did)
    n = SecureVectorStore("B").count()
    sdp.rebuild_index(did)
    assert SecureVectorStore("B").count() == n


def test_classifier_defaults():
    assert classify_path(settings.MOCK_RFP_DIR / "x.pdf") == C.MOCK
    assert classify_path(settings.MOCK_REF_DIR / "x.pdf") == C.PUBLIC
    assert classify_path(settings.ORIGINAL_DOCS_DIR / "x.pdf") == C.CONFIDENTIAL_INTERNAL
    assert classify_upload("x.pdf", False) == C.UNKNOWN and classify_upload("x.pdf", True) == C.MOCK


def test_public_seed_and_retrieval():
    assert sdp.seed_public_knowledge() == 3   # 2 mock references + SAP guidance
    assert sdp.seed_public_knowledge() == 0  # idempotent
    r = retrieve_public("Business Partner CVI conversion customer vendor", 3)
    assert r and all(x["classification"] in ("PUBLIC", "MOCK") for x in r)
    assert any("CVI" in x["text"] for x in r)
    LLMGateway(transport=lambda *a: "{}", enabled=True).complete("s", [to_classified(r[0])])


def test_register_in_place_from_protected_folder(conf_pdf):
    settings.ORIGINAL_DOCS_DIR.mkdir(parents=True, exist_ok=True)
    dropped = settings.ORIGINAL_DOCS_DIR / "my_itr_file.pdf"
    dropped.write_bytes(conf_pdf.read_bytes())
    assert [p.name for p in sdp.unregistered_files()] == ["my_itr_file.pdf"]
    did = sdp.register_document(dropped, "ITRShift", C.CONFIDENTIAL_INTERNAL, display_name="ITRShift document")
    assert not dropped.exists() and (settings.ORIGINAL_DOCS_DIR / f"{did}.pdf").exists()   # renamed, no extra copy
    assert sdp.process_document(did)["status"] == "INDEXED"
    assert sdp.unregistered_files() == []


def test_duplicate_public_registrations_are_removed():
    sdp.seed_public_knowledge()
    dup = sdp.register_document(settings.SAP_GUIDANCE_DIR / "SAP_Public_Documentation.pdf", "SAP guidance", C.PUBLIC)
    sdp.process_document(dup, settings.SAP_GUIDANCE_DIR / "SAP_Public_Documentation.pdf")
    names = [d.name for d in sdp.list_documents("A") if d.status == "INDEXED"]
    assert names.count("SAP_Public_Documentation.pdf") == 2
    sdp.seed_public_knowledge()
    names = [d.name for d in sdp.list_documents("A") if d.status == "INDEXED"]
    assert names.count("SAP_Public_Documentation.pdf") == 1
    assert SecureVectorStore("A").count() == sum(d.chunk_count for d in sdp.list_documents("A") if d.status == "INDEXED")
