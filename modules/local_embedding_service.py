"""Local-only embeddings. Text never leaves the machine.

Model: all-MiniLM-L6-v2. Loading order (production-safe):
  1. bundled weights in EMBEDDING_MODEL_DIR (no network needed; create with scripts/download_embedding_model.py)
  2. the model cache / hub download (skipped when EMBEDDING_OFFLINE=true)
There is NO silent fallback: if the model cannot be loaded, EmbedderUnavailableError is raised, because switching
embedders silently would corrupt search against an existing index. The deterministic hashing embedder is used only
when RFP_EMBEDDER=hashing is set explicitly (tests / demos without the model).
"""
from __future__ import annotations

import hashlib
import os
import re

import numpy as np

from config import settings

DIM_HASH = 384
_WORD = re.compile(r"[a-z0-9]+")
_model = None


class EmbedderUnavailableError(RuntimeError):
    pass


def _hash_embed(texts: list[str]) -> np.ndarray:
    out = np.zeros((len(texts), DIM_HASH), dtype="float32")
    for i, t in enumerate(texts):
        words = _WORD.findall(t.lower())
        feats = words + [a + "_" + b for a, b in zip(words, words[1:])]
        for f in feats:
            h = int(hashlib.md5(f.encode()).hexdigest(), 16)
            out[i, h % DIM_HASH] += 1.0 if (h >> 64) & 1 else -1.0
    return out


def normalize(m: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(m, axis=1, keepdims=True)
    n[n == 0] = 1
    return (m / n).astype("float32")


def use_hashing() -> bool:
    return os.getenv("RFP_EMBEDDER", "").lower() == "hashing"


def local_embedder_id() -> str:
    return "hashing" if use_hashing() else settings.EMBEDDING_ID


def backend_name() -> str:
    return local_embedder_id()


def _bundled() -> bool:
    d = settings.EMBEDDING_MODEL_DIR
    return d.is_dir() and any(d.glob("*.safetensors")) or d.is_dir() and any(d.glob("pytorch_model*.bin"))


def _load_model():
    global _model
    if _model is not None:
        return _model
    from sentence_transformers import SentenceTransformer
    try:
        if _bundled():
            _model = SentenceTransformer(str(settings.EMBEDDING_MODEL_DIR), device="cpu", local_files_only=True)
        else:
            _model = SentenceTransformer(settings.EMBEDDING_MODEL, device="cpu",
                                         local_files_only=settings.EMBEDDING_OFFLINE)
    except Exception as e:  # noqa: BLE001
        raise EmbedderUnavailableError(
            "The local embedding model could not be loaded. For production, bundle the weights: run "
            "'python scripts/download_embedding_model.py' once on a machine with internet and copy the 'models' folder "
            "next to the app (or set EMBEDDING_MODEL_DIR). Dev only: set RFP_EMBEDDER=hashing.") from e
    return _model


def embed(texts: list[str]) -> np.ndarray:
    """L2-normalised float32 embeddings (n, dim), computed locally."""
    if not texts:
        return np.zeros((0, DIM_HASH), dtype="float32")
    if use_hashing():
        return normalize(_hash_embed(texts))
    return normalize(np.asarray(_load_model().encode(texts, batch_size=16, show_progress_bar=False), dtype="float32"))
