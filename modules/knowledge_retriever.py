"""Classification-aware retrieval. Store B results are tagged CONFIDENTIAL_INTERNAL, so the
LLM gateway will always block them. Store B requires explicit local authorization."""
from __future__ import annotations

from modules.embedding_gateway import embed_for_store, embedder_id_for
from modules.secure_vector_store import SecureVectorStore
from utils import security_utils as su
from utils.security_utils import ClassifiedText
from database import db_manager as db


class UnauthorizedRetrievalError(PermissionError):
    pass


def _to_result(hit: dict) -> dict:
    return {"doc_id": hit["doc_id"], "document": hit["doc_name"], "category": hit["category"],
            "page": hit["page"], "score": round(hit["score"], 3), "classification": hit["classification"],
            "text": hit["text"], "source_ref": hit.get("source_ref", "")}


def retrieve_public(query: str, k: int = 3, categories: set[str] | None = None,
                    query_classification="PUBLIC") -> list[dict]:
    """`query_classification` is the classification of the QUERY text: with hosted embeddings enabled for Store A,
    a query that is not PUBLIC/MOCK/sanitized is refused (it would have to leave the machine)."""
    store = SecureVectorStore("A")
    store.check_embedder(embedder_id_for("A"))
    hits = store.search(embed_for_store("A", [query], query_classification), k, categories)
    return [_to_result(h) for h in hits]


def retrieve_confidential(query: str, k: int = 3, *, authorized_local_reviewer: bool = False,
                          categories: set[str] | None = None, run_id: str = "") -> list[dict]:
    """LOCAL USE ONLY. Display within the authorized review UI; never pass to the LLM gateway."""
    if not authorized_local_reviewer:
        db.record_audit("retrieval_denied", "", "CONFIDENTIAL_INTERNAL", "UNAUTHORIZED", run_id)
        raise UnauthorizedRetrievalError("Confidential retrieval requires an authorized local reviewer.")
    store = SecureVectorStore("B")
    store.check_embedder(embedder_id_for("B"))
    hits = store.search(embed_for_store("B", [query], "CONFIDENTIAL_INTERNAL"), k, categories)
    db.record_audit("confidential_retrieval", ",".join(sorted({h["doc_id"] for h in hits})),
                    "CONFIDENTIAL_INTERNAL", f"hits={len(hits)}", run_id)
    return [_to_result(h) for h in hits]


def to_classified(result: dict) -> ClassifiedText:
    """Wrap a retrieval result so it carries its classification into the gateway."""
    return ClassifiedText(text=result["text"], classification=result["classification"],
                          source_id=result["doc_id"], origin="retrieval",
                          meta={"is_embedding_derived": not su.is_external_allowed(
                                    su.parse_classification(result["classification"])),
                                "document": result["document"], "page": result["page"]})


def citation(result: dict) -> str:
    return f"[{result['document']}, p.{result['page']}]"
