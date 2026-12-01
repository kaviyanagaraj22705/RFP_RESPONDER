"""Embedding gateway: decides WHERE text may be embedded.

* Store B (confidential) is ALWAYS embedded locally. There is no code path that sends confidential text to a hosted API.
* Store A (public / mock) may optionally use hosted Hugging Face embeddings (HF_EMBEDDING_ENABLED=true + HF_API_TOKEN),
  but only after every text passes the same default-deny checks as the LLM gateway (allowed classification, no match to
  registered confidential documents). If the hosted call is blocked or fails, a clear error is raised - it never silently
  switches embedder (that would corrupt the existing index).
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

import numpy as np

from config import settings
from modules import local_embedding_service as local
from utils import security_utils as su
from utils.security_utils import Classification as C

PUBLIC_OK = {C.PUBLIC, C.MOCK, C.APPROVED_SANITIZED}


class EmbeddingBlockedError(PermissionError):
    pass


def hosted_enabled() -> bool:
    return settings.HF_EMBEDDING_ENABLED and bool(settings.HF_API_TOKEN)


def embedder_id_for(store: str) -> str:
    """Identifier of the embedder that Store A / Store B use right now. Stores record it to detect mismatches."""
    if store == "A" and hosted_enabled():
        return "hf:" + settings.HF_EMBEDDING_URL.split("/models/")[-1].split("/pipeline")[0]
    return local.local_embedder_id()


def check_hosted_allowed(texts: list[str], classification) -> None:
    cls = su.parse_classification(classification)
    if cls not in PUBLIC_OK:
        raise EmbeddingBlockedError(f"Blocked: {cls.value} content can only be embedded locally.")
    for t in texts:
        if su.find_confidential_overlap(t) or su.overlaps_confidential_strict(t):
            raise EmbeddingBlockedError("Blocked: text matches a registered confidential document; embed locally only.")


def _hf_call(texts: list[str]) -> list:
    req = urllib.request.Request(settings.HF_EMBEDDING_URL, method="POST",
                                 data=json.dumps({"inputs": texts, "options": {"wait_for_model": True}}).encode(),
                                 headers={"Authorization": f"Bearer {settings.HF_API_TOKEN}",
                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def embed_for_store(store: str, texts: list[str], classification, *, transport=None) -> np.ndarray:
    """Embed `texts` for the given store using that store's configured embedder."""
    if store == "B" or not hosted_enabled():
        return local.embed(texts)
    check_hosted_allowed(texts, classification)
    try:
        out = np.asarray((transport or _hf_call)(texts), dtype="float32")
    except (urllib.error.URLError, ValueError, OSError) as e:
        raise RuntimeError("Hosted embedding call failed; check HF_API_TOKEN / HF_EMBEDDING_URL (no fallback is used "
                           "because the index would become inconsistent).") from e
    if out.ndim != 2 or out.shape[0] != len(texts):
        raise RuntimeError("Hosted embedding service returned an unexpected shape.")
    su.audit("hosted_embedding", status="OK", item_count=len(texts), classification=su.parse_classification(classification))
    return local.normalize(out)
