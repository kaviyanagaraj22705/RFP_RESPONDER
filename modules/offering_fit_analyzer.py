"""Protected, LOCAL-ONLY offering-fit analysis (ITRShift / ITRTransform).

Deterministic matching + evidence rules. Confidential passages are retrieved locally and used only to
compute scores; results persisted to SQLite contain statuses, document names, pages and scores - never
passage text. The evidence viewer re-retrieves passages on demand for the authorized local reviewer.
No function in this module calls the LLM gateway.
"""
from __future__ import annotations

import json
import re

from config import settings
from database import db_manager as db
from modules import knowledge_retriever as kr
from utils import helpers as h
from utils import security_utils as su

STATUSES = ["Relevant", "Partially Relevant", "Not Established", "Not Relevant"]
OFFERING_BY_CATEGORY = {"Integration": ["ITRShift"], "Migration": ["ITRTransform"], "Custom Code": ["ITRTransform"],
                        "Data Migration": ["ITRTransform"], "Testing": ["ITRTransform"],
                        "Dependencies": [], "Project Expectations": []}
STOP = set("the and for with that this from will shall should must may are was were have has been being their there "
           "into onto such also than then them they which what when where who whom how any all each per via its "
           "bidder solution propose describe include included including address ensure provide proposed required "
           "requirement requirements sap".split())
# configurable evidence thresholds (documented; tune with the consultant after real documents are loaded)
REL_OVERLAP, REL_COS = 0.45, 0.30
PART_OVERLAP, PART_COS = 0.20, 0.20

SCHEMA_FIELDS = ["document_id", "offering_name", "capabilities", "technical_components", "use_cases", "inputs",
                 "outputs", "limitations", "source_page"]


# ---------- expected schema (empty template; filled only by the administrator) ----------
def schema_path(offering: str):
    return settings.CONF_META_DIR / f"{offering.lower()}_schema.json"


def empty_schema(offering: str) -> dict:
    return {"offering": offering, "validated_by_admin": False, "entries": []}


def load_schema(offering: str) -> dict:
    p = schema_path(offering)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return empty_schema(offering)


def save_schema_entry(offering: str, entry: dict) -> None:
    missing = [f for f in SCHEMA_FIELDS if f not in entry]
    if missing:
        raise ValueError(f"Missing fields: {missing}")
    settings.CONF_META_DIR.mkdir(parents=True, exist_ok=True)
    sch = load_schema(offering)
    sch["entries"].append(entry)
    schema_path(offering).write_text(json.dumps(sch, indent=2), encoding="utf-8")


def _terms(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9/\-]+", text.lower()) if len(w) > 3 and w not in STOP}


def _match_capability(offering: str, req_terms: set[str]) -> str:
    """Capability name only if the administrator catalogued it; otherwise explicitly not catalogued."""
    best, best_n = "", 0
    for e in load_schema(offering)["entries"]:
        caps = e.get("capabilities") or []
        for c in caps if isinstance(caps, list) else [caps]:
            n = len(_terms(str(c)) & req_terms)
            if n > best_n:
                best, best_n = str(c), n
    return best or "Not catalogued (administrator schema empty or no match)"


def assess_requirement(row: dict, *, run_id: str = "", flags: frozenset = frozenset()) -> dict:
    cat = row["Category"]
    offerings = list(OFFERING_BY_CATEGORY.get(cat, []))
    text = row["Original text"]
    if re.search(r"accelerator|offerings? relevant", text, re.IGNORECASE):
        offerings = ["ITRShift", "ITRTransform"]
    if not offerings:
        return {"req_id": row["Requirement ID"], "offering": "-", "status": "Not Relevant",
                "capability": "-", "reasoning": f"Category '{cat}' is not mapped to an offering; no fit assessment applies.",
                "missing_evidence": [], "evidence": [], "consultant_review": False}
    req_terms = _terms(text)
    best = None
    for off in offerings:
        hits = kr.retrieve_confidential(row["Requirement"], 3, authorized_local_reviewer=True,
                                        categories={off}, run_id=run_id)
        top_cos = hits[0]["score"] if hits else 0.0
        ev_terms = set()
        for hit in hits[:2]:
            ev_terms |= _terms(hit["text"]) & req_terms
        overlap = len(ev_terms) / max(1, len(req_terms))
        cand = {"offering": off, "hits": hits, "cos": top_cos, "overlap": overlap, "terms": sorted(ev_terms)}
        if best is None or (cand["overlap"] + cand["cos"]) > (best["overlap"] + best["cos"]):
            best = cand
    hits = best["hits"]
    if not hits:
        status = "Not Established"
        reason = (f"No locally indexed {best['offering']} evidence is available for this requirement. "
                  "Consultant review is required; no capability is claimed.")
    elif best["overlap"] >= REL_OVERLAP and best["cos"] >= REL_COS and len(best["terms"]) >= 3:
        status = "Relevant"
        reason = (f"Local evidence for {best['offering']} shares {len(best['terms'])} key terms with the requirement "
                  f"(overlap {best['overlap']:.0%}, similarity {best['cos']:.2f}). Confirm in the evidence viewer.")
    elif best["overlap"] >= PART_OVERLAP and best["cos"] >= PART_COS:
        status = "Partially Relevant"
        reason = (f"Local evidence for {best['offering']} covers part of the requirement (overlap {best['overlap']:.0%}, "
                  f"similarity {best['cos']:.2f}). Consultant must confirm scope and limitations.")
    else:
        status = "Not Established"
        reason = (f"Best local {best['offering']} evidence is weak (overlap {best['overlap']:.0%}, similarity {best['cos']:.2f}); "
                  "suitability is not established. Consultant review requested.")
    if "cautious_fit" in flags and status == "Relevant" and (len(best["terms"]) < 5 or best["overlap"] < 0.6):
        status = "Partially Relevant"   # reviewer feedback: do not call weakly supported matches Relevant
        reason += " Downgraded to Partially Relevant under reviewer guidance (evidence too thin to call it Relevant)."
    if "require_corroboration" in flags and status == "Relevant":
        supporting = sum(1 for x in hits if len(_terms(x["text"]) & req_terms) >= 2)
        if supporting < 2:
            status = "Partially Relevant"   # reviewer feedback: one passage is not enough for 'Relevant'
            reason += " Downgraded to Partially Relevant: only one supporting evidence passage (corroboration required)."
    missing = [t for t in sorted(req_terms - set(best["terms"]))[:8]]
    if "show_missing_evidence" in flags and status == "Relevant" and not missing:
        missing = ["No gaps found automatically - consultant to confirm scope and limitations"]
    return {"req_id": row["Requirement ID"], "offering": best["offering"], "status": status,
            "capability": _match_capability(best["offering"], req_terms) if status != "Not Established" else "-",
            "strong_evidence": bool(len(best["terms"]) >= 5 and best["overlap"] >= 0.6),
            "reasoning": reason, "missing_evidence": missing if (status != "Relevant" or "show_missing_evidence" in flags) else [],
            "evidence": [{"document": x["document"], "page": x["page"], "score": x["score"], "doc_id": x["doc_id"]}
                         for x in hits],
            "consultant_review": status in ("Not Established", "Partially Relevant")}


def analyze_run(run_id: str, rows: list[dict], guidance: dict | None = None) -> dict:
    """Assess all requirements locally; persist metadata-only results; return summary.
    `guidance` (from feedback_manager.get_guidance) can make the local rules stricter."""
    flags = frozenset((guidance or {}).get("flags", []))
    with h.Timer() as t:
        results = [assess_requirement(r, run_id=run_id, flags=flags) for r in rows]
    summary = summarize(results)
    content = {"key": "offering_fit", "title": "ITRShift / ITRTransform Offering Fit", "results": results,
               "summary": summary, "contains_confidential_derived_data": True,
               "guidance_applied": (guidance or {}).get("rules", [])}
    refs = sorted({(e["document"], e["page"]) for r in results for e in r["evidence"]})
    h.save_section(run_id, "offering_fit", content, [{"document": d, "page": p} for d, p in refs], t.ms)
    db.record_audit("offering_fit_analysis", "", "CONFIDENTIAL_INTERNAL", f"n={len(results)}", run_id)
    return content


def summarize(results: list[dict]) -> dict:
    out = {}
    for off in ("ITRShift", "ITRTransform"):
        rs = [r for r in results if r["offering"] == off]
        out[off] = {s: sum(r["status"] == s for r in rs) for s in STATUSES if s != "Not Relevant"}
        out[off]["total"] = len(rs)
    out["Not Relevant"] = sum(r["status"] == "Not Relevant" for r in results)
    return out


def fit_summary_text(offering: str, results: list[dict]) -> str:
    """Status-only text for the proposal sections. Contains no evidence passages."""
    rs = [r for r in results if r["offering"] == offering]
    if not rs:
        return f"No {offering} fit assessment is available yet."
    c = {s: sum(r["status"] == s for r in rs) for s in STATUSES}
    ids = [r["req_id"] for r in rs if r["status"] in ("Relevant", "Partially Relevant")]
    return (f"{offering} local fit assessment ({len(rs)} requirements): {c['Relevant']} Relevant, "
            f"{c['Partially Relevant']} Partially Relevant, {c['Not Established']} Not Established. "
            + (f"Requirements with supporting local evidence: {', '.join(ids)}. " if ids else "")
            + "Statuses require consultant validation; no capability is claimed beyond the validated evidence.")


def evidence_passages(offering: str, requirement_text: str, k: int = 3) -> list[dict]:
    """LOCAL VIEWER ONLY: returns confidential passages for the authorized reviewer's screen."""
    return kr.retrieve_confidential(requirement_text, k, authorized_local_reviewer=True, categories={offering})


def set_reviewer_validation(run_id: str, req_id: str, verdict: str, note: str = "") -> None:
    """Consultant validates a fit result (Confirmed / Overridden). Stored with the confidential-derived section."""
    if verdict not in ("Confirmed", "Overridden", "Needs more evidence"):
        raise ValueError("invalid verdict")
    sec = h.load_section(run_id, "offering_fit")
    if not sec:
        raise KeyError("No offering-fit analysis for this run.")
    content = sec["content"]
    for r in content["results"]:
        if r["req_id"] == req_id:
            r["reviewer"] = {"verdict": verdict, "note": note[:500], "at": su.utc_now()}
    h.save_section(run_id, "offering_fit", content, sec["references"], sec["generation_ms"])
    db.record_audit("fit_validation", "", "CONFIDENTIAL_INTERNAL", verdict, run_id)
