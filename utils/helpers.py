import json
import time

from config import settings
from database import db_manager as db
from database.models import SectionRow
from modules import knowledge_retriever as kr
from utils.citation_utils import make_citation, dedupe
from utils.security_utils import Classification, ClassifiedText


def load_profile() -> dict:
    return json.loads((settings.MOCK_DATA_DIR / "customer_profile.json").read_text(encoding="utf-8"))


def profile_text(p: dict) -> str:
    lp = p["known_landscape"]
    return (f"Customer: {p['name']} ({p['industry']}). Existing ERP: {p['existing_erp']}; target: {p['target_erp']}. "
            f"ECC modules: {', '.join(lp['ecc_modules'])}. External applications: {', '.join(lp['external_applications'])}. "
            f"Integration tooling: {lp['current_integration_tools']} Custom code: {lp['custom_code']} "
            f"Not stated by customer: {', '.join(p['not_stated'])}.")


def retrieve_refs(queries: list[str], per_query: int = 2, categories: set[str] | None = None) -> tuple[list[dict], list[dict]]:
    """Public/mock retrieval only. Returns (hits, deduped citations)."""
    categories = categories or {"Public SAP reference"}  # generic past proposals are a baseline, never a citation
    hits, seen = [], set()
    for q in queries:
        for h in kr.retrieve_public(q, per_query, categories):
            k = (h["doc_id"], h["page"], h["text"][:40])
            if k not in seen:
                seen.add(k)
                hits.append(h)
    return hits, dedupe([make_citation(h) for h in hits])


def ref_ids_from_text(hits: list[dict]) -> dict[str, dict]:
    """Map REF-xxx IDs (printed in the reference PDFs) to the retrieved hit that contains them."""
    import re
    out = {}
    for h in hits:
        for m in re.finditer(r"REF-[A-Z]+-\d+", h["text"]):
            out.setdefault(m.group(0), h)
    return out


def save_section(run_id: str, key: str, content: dict, references: list, ms: int) -> None:
    with db.session() as s:
        s.query(SectionRow).filter_by(run_id=run_id, section_key=key).delete()
        s.add(SectionRow(run_id=run_id, section_key=key, content_json=json.dumps(content),
                         references_json=json.dumps(references), generation_ms=ms))


def load_section(run_id: str, key: str) -> dict | None:
    with db.session() as s:
        r = s.query(SectionRow).filter_by(run_id=run_id, section_key=key).first()
        if not r:
            return None
        return {"content": json.loads(r.content_json), "references": json.loads(r.references_json),
                "generation_ms": r.generation_ms, "status": r.status, "final_text": r.final_text}


class Timer:
    def __enter__(self):
        self.t = time.time()
        return self

    def __exit__(self, *a):
        self.ms = int((time.time() - self.t) * 1000)
