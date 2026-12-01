"""Evaluation: measured numbers only; nothing is fabricated. Missing data is reported as 'Not measured'.
Never reads or logs confidential passages (fit results are used by status only)."""
from __future__ import annotations

import json
import re

from config import settings
from database import db_manager as db
from database.models import ReviewRow, SectionRow, Run
from utils import helpers as h
from utils.citation_utils import find_unsupported_claims

NM = "Not measured"

def fit_evidence_metrics(run_id: str) -> dict:
    """Relevance of the LOCAL fit evidence for a run, from numbers only (no passage text is read or returned).

    coverage     = share of offering-mapped requirements that retrieved at least one evidence passage
    confirmation = share of consultant-validated Relevant/Partially Relevant results the consultant CONFIRMED
                   (a precision measure that only exists once a consultant has validated results)
    """
    sec = h.load_section(run_id, "offering_fit")
    if not sec:
        return {"coverage": NM, "validated": 0, "confirmation_rate": NM, "mapped_requirements": 0}
    res = [r for r in sec["content"]["results"] if r["offering"] != "-"]
    cov = round(sum(1 for r in res if r["evidence"]) / len(res), 3) if res else NM
    judged = [r for r in res if r["status"] in ("Relevant", "Partially Relevant") and r.get("reviewer")]
    conf = sum(1 for r in judged if r["reviewer"]["verdict"] == "Confirmed")
    return {"coverage": cov, "mapped_requirements": len(res), "validated": len(judged),
            "confirmed": conf, "confirmation_rate": round(conf / len(judged), 3) if judged else NM}


def _claims_text(res: list[dict]) -> str:
    """Reasoning text with the system's own numeric stats removed (an 'overlap 100%' figure is not a marketing claim)."""
    import re
    return re.sub(r"overlap \d+%", "overlap n", " ".join(r["reasoning"] for r in res))


def check_guidelines(section_key: str, section: dict) -> list[dict]:
    """Rule checks derived from reviewer feedback; used to compare run 1 vs run 2 objectively."""
    res = section.get("results", [])
    unsupported = find_unsupported_claims(_claims_text(res))
    relevant = [r for r in res if r["status"] == "Relevant"]
    checks = [
        ("Every Partially Relevant / Not Established fit is flagged for consultant review",
         all(r["consultant_review"] for r in res if r["status"] in ("Partially Relevant", "Not Established"))),
        ("Relevant fits are backed by strong evidence (overlap >= 60%)",
         all(r.get("strong_evidence", False) for r in relevant)),
        ("Relevant fits state remaining evidence gaps or a confirmation note",
         all(r["missing_evidence"] for r in relevant)),
        ("No unsupported claims", not unsupported),
    ]
    return [{"rule": r, "passed": bool(p)} for r, p in checks]


def evaluate_run(run_id: str, ground_truth: list[dict] | None = None, rows: list[dict] | None = None) -> dict:
    out = {"run_id": run_id}
    secs = {"offering_fit": h.load_section(run_id, "offering_fit")}
    fit = secs["offering_fit"]
    guide, unsupported = {}, 0
    if fit:
        res = fit["content"]["results"]
        located = [r for r in res if r["status"] in ("Relevant", "Partially Relevant")]
        ok = sum(1 for r in located if r["evidence"] and all(e.get("page") and e.get("document") for e in r["evidence"]))
        out["evidence_citation_validity"] = round(ok / len(located), 3) if located else NM
        out["fit_status_counts"] = {s: sum(r["status"] == s for r in res) for s in
                                    ("Relevant", "Partially Relevant", "Not Established", "Not Relevant")}
        unsupported = len(find_unsupported_claims(_claims_text(res)))
        guide["offering_fit"] = check_guidelines("offering_fit", fit["content"])
    else:
        out["evidence_citation_validity"] = NM
        out["fit_status_counts"] = NM
    out["unsupported_claim_count"] = unsupported
    fails = sum(1 for g in guide.values() for c in g if not c["passed"])
    total = sum(len(g) for g in guide.values())
    out["guideline_checks"] = guide
    out["guideline_failures"] = f"{fails}/{total}"
    out["guideline_failure_count"] = fails
    # generation time
    ms = [s["generation_ms"] for s in secs.values() if s]
    out["generation_seconds"] = round(sum(ms) / 1000, 2) if ms else NM
    # human review
    with db.session() as s:
        revs = s.query(ReviewRow).filter_by(run_id=run_id).all()
        run = s.get(Run, run_id)
    n = len(revs)
    out["reviews"] = n
    out["human_acceptance_rate"] = round(sum(r.decision == "ACCEPT" for r in revs) / n, 3) if n else NM
    out["sections_edited"] = sum(r.decision == "EDIT" for r in revs)
    out["edit_size_chars"] = sum(r.edit_distance or 0 for r in revs)
    secs_review = sum(r.review_seconds or 0 for r in revs)
    out["consultant_review_seconds"] = round(secs_review, 1) if n and secs_review else NM
    # manual baseline (entered by user)
    manual = load_timings().get(run_id, {}).get("manual_seconds")
    out["manual_drafting_seconds"] = manual if manual else NM
    if manual and ms and out["consultant_review_seconds"] != NM:
        ai_total = sum(ms) / 1000 + secs_review
        out["ai_assisted_seconds"] = round(ai_total, 1)
        out["time_saved_pct"] = round(100 * (manual - ai_total) / manual, 1)
    else:
        out["ai_assisted_seconds"] = out["time_saved_pct"] = NM
    out["feedback_applied"] = bool(run and run.feedback_applied)
    if ground_truth and rows is not None:
        from modules.requirement_extractor import Requirement
        by = {r["Requirement ID"]: r for r in rows}
        n_t = len(ground_truth)
        out["extraction_recall"] = round(sum(t["requirement_id"] in by for t in ground_truth) / n_t, 3)
        out["classification_correctness"] = round(sum(by.get(t["requirement_id"], {}).get("Category") == t["category"]
                                                      for t in ground_truth) / n_t, 3)
        out["clarity_correctness"] = round(sum(by.get(t["requirement_id"], {}).get("Clarity") == t["clarity"]
                                               for t in ground_truth) / n_t, 3)
    else:
        out["extraction_recall"] = out["classification_correctness"] = out["clarity_correctness"] = NM
    out["fit_evidence"] = fit_evidence_metrics(run_id)
    return out


def _review_summary(run_id: str) -> dict:
    with db.session() as s_:
        revs = s_.query(ReviewRow).filter_by(run_id=run_id).order_by(ReviewRow.id).all()
    if not revs:
        return {"reviewed": False, "reviewers": [], "decisions": [], "edit_size_chars": None, "review_seconds": None}
    return {"reviewed": True, "reviewers": sorted({r.reviewer for r in revs if r.reviewer}),
            "decisions": [r.decision for r in revs],
            "edit_size_chars": sum(r.edit_distance or 0 for r in revs),
            "review_seconds": round(sum(r.review_seconds or 0 for r in revs), 1)}


def compare_runs(run1: str, run2: str) -> dict:
    """Run 1 (no feedback) vs run 2 (feedback applied). 'Fewer edits' is only concluded from REAL reviews of both runs
    (edit size recorded when a consultant edited the section); rule-check failures are shown as a supporting proxy."""
    a, b = evaluate_run(run1), evaluate_run(run2)
    r1, r2 = _review_summary(run1), _review_summary(run2)
    keys = ["guideline_failure_count", "unsupported_claim_count"]
    out = {"run1": {**{k: a[k] for k in keys}, **r1}, "run2": {**{k: b[k] for k in keys}, **r2},
           "guideline_failures_reduced": a["guideline_failure_count"] - b["guideline_failure_count"]}
    warnings = []
    if not (r1["reviewed"] and r2["reviewed"]):
        out["real_edit_comparison"] = "Not measured: both runs must be reviewed by a consultant first."
    else:
        d = r1["edit_size_chars"] - r2["edit_size_chars"]
        out["real_edit_comparison"] = (f"Run 2 needed {d} fewer edited characters than run 1." if d > 0 else
                                       f"Run 2 needed {-d} MORE edited characters than run 1." if d < 0 else
                                       "Both runs needed the same amount of editing.")
        out["edit_size_reduction_chars"] = d
        if set(r1["reviewers"]) & set(r2["reviewers"]) or not (r1["reviewers"] and r2["reviewers"]):
            warnings.append("The same person (or an unnamed reviewer) reviewed both runs: timing and edit comparisons "
                            "may be biased by familiarity. Use a different reviewer for each run.")
    out["warnings"] = warnings
    return out


# ---- manual-vs-assisted timing record ----
def _timings_path():
    return settings.STORAGE_DIR / "timings.json"


def load_timings() -> dict:
    p = _timings_path()
    return json.loads(p.read_text()) if p.exists() else {}


def record_manual_time(run_id: str, seconds: float) -> None:
    t = load_timings()
    t.setdefault(run_id, {})["manual_seconds"] = float(seconds)
    settings.STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    _timings_path().write_text(json.dumps(t))
