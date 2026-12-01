"""Orchestrates one full run: extract -> compliance matrix -> local offering fit (with feedback guidance)."""
from __future__ import annotations

from pathlib import Path

from config import settings
from modules import compliance_matrix as cm, document_reader as dr, feedback_manager as fm
from modules import input_scanner, offering_fit_analyzer as ofa, prompt_manager as pm, requirement_extractor as rx
from modules import secure_document_processor as sdp
from modules.llm_gateway import LLMGateway
from utils.security_utils import Classification as C, parse_classification


def fit_text(content: dict) -> str:
    """Plain-text rendering of the local fit assessment: statuses, reasoning, document/page. No passages."""
    lines = []
    for r in content["results"]:
        if r["status"] == "Not Relevant":
            continue
        ev = "; ".join(f"{e['document']} p.{e['page']}" for e in r["evidence"][:2]) or "no local evidence"
        lines.append(f"{r['req_id']} [{r['offering']}] {r['status']} - {r['reasoning']} Evidence location: {ev}.")
    return "\n".join(lines)


def run_pipeline(pages: list[dr.Page], rfp_name: str, rfp_classification, *, apply_feedback: bool,
                 parent_run_id: str = "", gateway: LLMGateway | None = None, progress=None) -> dict:
    note = progress or (lambda msg: None)
    note("Preparing knowledge base...")
    sdp.seed_public_knowledge()
    fm.seed_feedback()
    cls = parse_classification(rfp_classification)
    scan = input_scanner.scan_pages(pages)
    cls = input_scanner.resolve_classification(cls, scan)      # S2: findings raise the classification
    gw = gateway or LLMGateway()
    note("Extracting requirements...")
    reqs, info = rx.extract_requirements(pages, cls, pm.load("extraction"), gw)
    if scan.warnings():
        info["warning"] = (info.get("warning", "") + " " + " ".join(scan.warnings())).strip()
    run_id = cm.create_run(rfp_name, cls, info["mode"], parent_run_id, apply_feedback)
    cm.save_requirements(run_id, reqs)
    rows = cm.load_rows(run_id)
    note(f"Assessing offering fit for {len(rows)} requirements (local)...")
    ai_ok = gw.enabled and settings.AI_FEEDBACK_ENABLED
    guidance = fm.get_guidance("offering_fit", use_ai=ai_ok, gateway=gw if ai_ok else None) if apply_feedback else None
    fit = ofa.analyze_run(run_id, rows, guidance)
    return {"run_id": run_id, "extraction": info, "requirements": len(reqs), "offering_fit": fit}


def run_pipeline_from_file(path: Path, **kw) -> dict:
    return run_pipeline(dr.read_path(path), Path(path).name, kw.pop("classification", C.MOCK), **kw)
