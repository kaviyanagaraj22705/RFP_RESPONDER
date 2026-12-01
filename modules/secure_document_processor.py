"""Local-only registration, processing, rebuild and deletion of knowledge documents.

Confidential documents: copied into private_data/original_documents, text extracted locally,
chunks embedded locally and stored in Store B. Only hashes (fingerprints) and metadata
leave the private folder. Nothing here makes a network call with document content.
"""
from __future__ import annotations

import json
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from config import settings
from database import db_manager as db
from database.models import Document
from modules import document_reader as dr
from modules.document_classifier import store_for
from modules.embedding_gateway import embed_for_store, embedder_id_for
from modules.secure_vector_store import SecureVectorStore
from utils import security_utils as su
from utils.security_utils import Classification as C

CONF_CATEGORIES = ["ITRShift", "ITRTransform", "Other internal"]


def _new_id() -> str:
    return "DOC-" + uuid.uuid4().hex[:8].upper()


def _ensure_private():
    settings.ensure_dirs()
    su.restrict_folder_permissions(settings.PRIVATE_DIR)


def register_document(src: Path, category: str, classification=C.CONFIDENTIAL_INTERNAL,
                      display_name: str | None = None, source_url: str = "") -> str:
    """Register a document. Confidential docs are COPIED into private_data/original_documents."""
    cls = su.parse_classification(classification)
    src = Path(src)
    if not src.exists():
        raise FileNotFoundError("Source file not found.")
    store = store_for(cls)
    file_hash = su.sha256_file(src)  # before any move
    doc_id = _new_id()
    dest = src
    if store == "B":
        _ensure_private()
        dest = settings.ORIGINAL_DOCS_DIR / f"{doc_id}{src.suffix.lower()}"
        if src.resolve().parent == settings.ORIGINAL_DOCS_DIR.resolve():
            src.rename(dest)        # already in the protected folder: register in place, no extra copy
        else:
            shutil.copy2(src, dest)
    with db.session() as s:
        s.add(Document(doc_id=doc_id, name=display_name or src.name, classification=cls.value,
                       category=category, store=store, status="REGISTERED", file_hash=file_hash,
                       source_url=source_url))
    db.record_audit("document_registered", doc_id, cls.value, "REGISTERED")
    return doc_id


def unregistered_files() -> list[Path]:
    """Files dropped into private_data/original_documents that are not yet registered (names only)."""
    if not settings.ORIGINAL_DOCS_DIR.exists():
        return []
    return sorted(p for p in settings.ORIGINAL_DOCS_DIR.iterdir()
                  if p.suffix.lower() in settings.ALLOWED_UPLOAD_EXT and not p.stem.startswith("DOC-"))


def _path_for(doc: Document, original: Path | None) -> Path:
    if doc.store == "B":
        matches = list(settings.ORIGINAL_DOCS_DIR.glob(f"{doc.doc_id}.*"))
        if not matches:
            raise FileNotFoundError("Protected original is missing; re-register the document.")
        return matches[0]
    if original is None:
        raise FileNotFoundError("Source path required for public/mock documents.")
    return original


def process_document(doc_id: str, original: Path | None = None) -> dict:
    """Extract -> chunk -> embed -> index. Returns metadata-only summary."""
    with db.session() as s:
        doc = s.get(Document, doc_id)
        if not doc:
            raise KeyError("Unknown document.")
        store_name, cls, name, category = doc.store, doc.classification, doc.name, doc.category
        path = _path_for(doc, original)
    try:
        pages = dr.read_path(path)
        chunks = dr.chunk_pages(pages)
        if not chunks:
            raise dr.InvalidDocumentError("No extractable text found (scanned PDF?).")
        store = SecureVectorStore(store_name)
        emb_id = embedder_id_for(store_name)
        store.check_embedder(emb_id)
        vecs = embed_for_store(store_name, [c["text"] for c in chunks], cls)   # Store B is always embedded locally
        if store_name == "B":
            _ensure_private()
            settings.EXTRACTED_TEXT_DIR.mkdir(parents=True, exist_ok=True)
            (settings.EXTRACTED_TEXT_DIR / f"{doc_id}.json").write_text(
                json.dumps([{"page": p.number, "text": p.text} for p in pages]), encoding="utf-8")
            su.register_fingerprints(doc_id, " ".join(p.text for p in pages))
        store.add_document(doc_id, name, category, cls, chunks, vecs,
                           source_ref=f"{name}, p." if store_name == "A" else "", embedder=emb_id)
        status = "INDEXED"
        with db.session() as s:
            d = s.get(Document, doc_id)
            d.status, d.page_count, d.chunk_count = status, len(pages), len(chunks)
            d.processed_at = datetime.now(timezone.utc)
        db.record_audit("document_processed", doc_id, cls, status)
        return {"doc_id": doc_id, "pages": len(pages), "chunks": len(chunks), "status": status}
    except Exception as e:  # noqa: BLE001
        with db.session() as s:
            d = s.get(Document, doc_id)
            if d:
                d.status = "FAILED"
        db.record_audit("document_processed", doc_id, cls, "FAILED:" + type(e).__name__)
        raise


def rebuild_index(doc_id: str, original: Path | None = None) -> dict:
    """Rebuild one document's index entries from its protected original."""
    with db.session() as s:
        doc = s.get(Document, doc_id)
        store_name = doc.store if doc else None
        cls = doc.classification if doc else ""
    if store_name is None:
        raise KeyError("Unknown document.")
    SecureVectorStore(store_name).remove_document(doc_id)
    db.record_audit("index_rebuild", doc_id, cls, "STARTED")
    return process_document(doc_id, original)


def delete_document(doc_id: str) -> dict:
    """Delete original, extracted text, vectors, fingerprints. Keeps only non-sensitive audit metadata."""
    with db.session() as s:
        doc = s.get(Document, doc_id)
        if not doc:
            raise KeyError("Unknown document.")
        store_name, cls = doc.store, doc.classification
    removed = SecureVectorStore(store_name).remove_document(doc_id)
    files = 0
    if store_name == "B":
        for p in list(settings.ORIGINAL_DOCS_DIR.glob(f"{doc_id}.*")) + [settings.EXTRACTED_TEXT_DIR / f"{doc_id}.json"]:
            if p.exists():
                p.unlink()
                files += 1
        su.remove_fingerprints(doc_id)
    with db.session() as s:
        d = s.get(Document, doc_id)
        d.status, d.chunk_count, d.page_count, d.file_hash, d.name = "DELETED", 0, 0, "", "[deleted]"
    db.record_audit("document_deleted", doc_id, cls, "DELETED")
    return {"vectors_removed": removed, "files_removed": files,
            "note": "Deleted from this application only. Copies in backups, version control, "
                    "cloud sync or other systems are NOT removed automatically."}


def list_documents(store: str | None = None) -> list[Document]:
    with db.session() as s:
        q = s.query(Document)
        if store:
            q = q.filter(Document.store == store)
        return q.order_by(Document.registered_at.desc()).all()


def storage_status(doc_id: str) -> dict:
    """Metadata-only status for the Document Security page."""
    with db.session() as s:
        d = s.get(Document, doc_id)
    if not d:
        return {}
    has_orig = bool(list(settings.ORIGINAL_DOCS_DIR.glob(f"{doc_id}.*"))) if d.store == "B" else None
    has_text = (settings.EXTRACTED_TEXT_DIR / f"{doc_id}.json").exists() if d.store == "B" else None
    return {"classification": d.classification, "store": d.store, "status": d.status,
            "original_stored_locally": has_orig, "extracted_text_stored_locally": has_text,
            "vectors": SecureVectorStore(d.store).count(doc_id),
            "llm_eligible": su.is_external_allowed(su.parse_classification(d.classification)),
            "last_processed": d.processed_at}


def _purge_unused_public_docs() -> None:
    """Mock previous proposals are no longer part of the app: remove any earlier registrations."""
    for d in list_documents("A"):
        if d.category == "Mock previous proposal" and d.status != "DELETED":
            delete_document(d.doc_id)


def _dedupe_public_docs() -> int:
    """If the same public file was registered twice (for example by two sessions seeding at once), keep the oldest."""
    seen, removed = {}, 0
    for d in sorted(list_documents("A"), key=lambda x: x.registered_at):
        if d.status != "INDEXED":
            continue
        key = (d.name, d.category)
        if key in seen:
            delete_document(d.doc_id)
            removed += 1
        else:
            seen[key] = d.doc_id
    return removed


_seed_lock = __import__("threading").Lock()


def seed_public_knowledge() -> int:
    with _seed_lock:
        n = _seed_public_knowledge()
        _dedupe_public_docs()
        return n


def _seed_public_knowledge() -> int:
    """Index the public SAP references into Store A (idempotent). If the configured public embedder changed,
    Store A (which is rebuilt from public/mock files) is cleared and re-indexed so vectors are never mixed."""
    _purge_unused_public_docs()
    store = SecureVectorStore("A")
    current = embedder_id_for("A")
    rec = store.recorded_embedder()
    if rec is not None and rec != current:
        for d in list_documents("A"):
            if d.status != "DELETED":
                store.remove_document(d.doc_id)
                with db.session() as s_:
                    s_.get(Document, d.doc_id).status = "STALE"
        db.record_audit("public_index_rebuild", "", "PUBLIC", f"{rec}->{current}")
    existing = {d.name for d in list_documents("A") if d.status == "INDEXED"}
    n = 0
    meta = {}
    mp = settings.MOCK_REF_DIR / "sources.json"
    if mp.exists():
        for r in json.loads(mp.read_text(encoding="utf-8")):
            meta.setdefault(r["file"], r["url"])
    for folder, category, note in ((settings.MOCK_REF_DIR, "Public SAP reference", None),
                                   (settings.SAP_GUIDANCE_DIR, "SAP guidance", "Public SAP documentation supplied by the user")):
        for f in sorted(folder.glob("*.pdf")):
            if f.name in existing:
                continue
            did = register_document(f, category, C.PUBLIC, source_url=note or meta.get(f.name, ""))
            process_document(did, f)
            n += 1
    return n
