"""Two physically separate FAISS stores.

Store A  (public/mock)  -> storage/public_index        accepts PUBLIC / MOCK / APPROVED_SANITIZED only
Store B  (confidential) -> private_data/vector_index   accepts CONFIDENTIAL_INTERNAL / UNKNOWN only

Every chunk carries its classification. A store refuses chunks of the wrong class, so the
two classifications can never be mixed.
"""
from __future__ import annotations

import json
from pathlib import Path

import faiss
import numpy as np

from config import settings
from utils.security_utils import Classification as C, parse_classification

STORE_A_OK = {C.PUBLIC, C.MOCK, C.APPROVED_SANITIZED}
STORE_B_OK = {C.CONFIDENTIAL_INTERNAL, C.UNKNOWN}


class ClassificationMixError(Exception):
    pass


class EmbedderMismatchError(RuntimeError):
    """The index was built with a different embedder than the one now configured."""


class SecureVectorStore:
    def __init__(self, store: str):
        assert store in ("A", "B")
        self.store = store
        self.allowed = STORE_A_OK if store == "A" else STORE_B_OK

    @property
    def dir(self) -> Path:
        return settings.PUBLIC_INDEX_DIR if self.store == "A" else settings.VECTOR_INDEX_DIR

    @property
    def _idx(self) -> Path:
        return self.dir / "index.faiss"

    @property
    def _meta(self) -> Path:
        return self.dir / "chunks.json"

    # ---- embedder tracking (vectors from different embedders must never be mixed) ----
    @property
    def _emb_file(self) -> Path:
        return self.dir / "embedder.txt"

    def recorded_embedder(self) -> str | None:
        """Embedder id the index was built with. Indexes created before tracking existed used MiniLM."""
        if self._emb_file.exists():
            return self._emb_file.read_text(encoding="utf-8").strip()
        return settings.EMBEDDING_ID if self._meta.exists() else None

    def check_embedder(self, current: str) -> None:
        rec = self.recorded_embedder()
        if rec is not None and rec != current:
            raise EmbedderMismatchError(
                f"Store {self.store} was indexed with '{rec}' but the configured embedder is '{current}'. "
                "Rebuild the index (Document security -> Rebuild index, or re-seed the public knowledge).")

    def set_embedder(self, current: str) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        self._emb_file.write_text(current, encoding="utf-8")

    # ---- persistence ----
    def _load_meta(self) -> list[dict]:
        if self._meta.exists():
            return json.loads(self._meta.read_text(encoding="utf-8"))
        return []

    def _load_vecs(self, n: int) -> np.ndarray:
        if n == 0 or not self._idx.exists():
            return np.zeros((0, 384), dtype="float32")
        index = faiss.read_index(str(self._idx))
        return index.reconstruct_n(0, index.ntotal)

    def _save(self, meta: list[dict], vecs: np.ndarray) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        if not meta:
            self._idx.unlink(missing_ok=True)
            self._meta.unlink(missing_ok=True)
            self._emb_file.unlink(missing_ok=True)
            return
        index = faiss.IndexFlatIP(vecs.shape[1])
        index.add(np.ascontiguousarray(vecs, dtype="float32"))
        faiss.write_index(index, str(self._idx))
        self._meta.write_text(json.dumps(meta), encoding="utf-8")

    # ---- operations ----
    def add_document(self, doc_id: str, doc_name: str, category: str, classification, chunks: list[dict],
                     vectors: np.ndarray, source_ref: str = "", embedder: str | None = None) -> int:
        cls = parse_classification(classification)
        if cls not in self.allowed:
            raise ClassificationMixError(f"Store {self.store} does not accept {cls.value} content.")
        if embedder:
            self.check_embedder(embedder)
        # replace any previous version of this doc, keeping vectors aligned with metadata
        old_meta = self._load_meta()
        old_vecs = self._load_vecs(len(old_meta))
        keep = [i for i, m in enumerate(old_meta) if m["doc_id"] != doc_id]
        meta = [old_meta[i] for i in keep]
        vecs = old_vecs[keep] if len(keep) else np.zeros((0, vectors.shape[1]), dtype="float32")
        for c in chunks:
            meta.append({"doc_id": doc_id, "doc_name": doc_name, "category": category, "page": c["page"],
                         "text": c["text"], "classification": cls.value, "source_ref": source_ref})
        vecs = np.vstack([vecs, vectors]) if len(vecs) else vectors
        self._save(meta, vecs)
        if embedder:
            self.set_embedder(embedder)
        return len(chunks)

    def remove_document(self, doc_id: str) -> int:
        """Remove a document's vectors and chunk text, rebuilding the index without it."""
        old_meta = self._load_meta()
        old_vecs = self._load_vecs(len(old_meta))
        keep = [i for i, m in enumerate(old_meta) if m["doc_id"] != doc_id]
        removed = len(old_meta) - len(keep)
        if removed:
            self._save([old_meta[i] for i in keep], old_vecs[keep] if keep else np.zeros((0, 384), "float32"))
        return removed

    def references(self, categories: set[str] | None = None) -> list[tuple[str, int, str]]:
        """(document, page, category) for every indexed page; used to validate cited references."""
        return sorted({(m["doc_name"], m["page"], m["category"]) for m in self._load_meta()
                       if not categories or m["category"] in categories})

    def doc_ids(self) -> list[str]:
        return sorted({m["doc_id"] for m in self._load_meta()})

    def count(self, doc_id: str | None = None) -> int:
        return len([m for m in self._load_meta() if doc_id is None or m["doc_id"] == doc_id])

    def search(self, qvec: np.ndarray, k: int = 5, categories: set[str] | None = None) -> list[dict]:
        meta = self._load_meta()
        if not meta or not self._idx.exists():
            return []
        index = faiss.read_index(str(self._idx))
        qvec = np.ascontiguousarray(qvec.reshape(1, -1), dtype="float32")
        # with a category filter, rank the whole (small) index so filtering cannot starve the results
        scores, ids = index.search(qvec, len(meta) if categories else min(len(meta), max(k * 4, k)))
        out = []
        for s, i in zip(scores[0], ids[0]):
            if i < 0:
                continue
            m = meta[i]
            if categories and m["category"] not in categories:
                continue
            if parse_classification(m["classification"]) not in self.allowed:
                continue  # defence in depth
            out.append({**m, "score": float(s)})
            if len(out) >= k:
                break
        return out
