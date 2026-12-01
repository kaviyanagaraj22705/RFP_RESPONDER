"""Compliance matrix: persistence, search/filter, editing, CSV export."""
from __future__ import annotations

import csv
import io
import json

from database import db_manager as db
from database.models import Run, RequirementRow
from modules.requirement_extractor import Requirement, CATEGORIES
from utils import security_utils as su

COLUMNS = ["Requirement ID", "Requirement", "Category", "Priority", "Clarity", "Missing information",
           "Source page", "Review status"]
REVIEW_STATUSES = ["Pending", "Accepted", "Edited", "Rejected", "Needs clarification"]


def create_run(rfp_name: str, classification, mode: str, parent_run_id: str = "",
               feedback_applied: bool = False) -> str:
    run_id = su.new_run_id()
    with db.session() as s:
        s.add(Run(run_id=run_id, rfp_name=rfp_name, rfp_classification=su.parse_classification(classification).value,
                  mode=mode, parent_run_id=parent_run_id, feedback_applied=feedback_applied))
    db.record_audit("run_created", "", su.parse_classification(classification).value, "CREATED", run_id)
    return run_id


def save_requirements(run_id: str, reqs: list[Requirement]) -> None:
    with db.session() as s:
        s.query(RequirementRow).filter_by(run_id=run_id).delete()
        for r in reqs:
            s.add(RequirementRow(run_id=run_id, req_id=r.requirement_id, original_text=r.original_text,
                                 normalized_text=r.normalized_text, category=r.category, priority=r.priority,
                                 clarity=r.clarity, missing_info=json.dumps(r.missing_information),
                                 source_page=r.source_page,
                                 review_status="Needs clarification" if r.clarity != "Clear" else "Pending"))


def load_rows(run_id: str) -> list[dict]:
    with db.session() as s:
        rows = s.query(RequirementRow).filter_by(run_id=run_id).order_by(RequirementRow.req_id).all()
        return [{"Requirement ID": r.req_id, "Requirement": r.normalized_text, "Original text": r.original_text,
                 "Category": r.category, "Priority": r.priority, "Clarity": r.clarity,
                 "Missing information": "; ".join(json.loads(r.missing_info or "[]")),
                 "Source page": r.source_page, "Review status": r.review_status} for r in rows]


def filter_rows(rows: list[dict], search: str = "", category: str = "", priority: str = "",
                clarity: str = "", status: str = "") -> list[dict]:
    q = search.lower().strip()
    out = []
    for r in rows:
        if category and r["Category"] != category:
            continue
        if priority and r["Priority"] != priority:
            continue
        if clarity and r["Clarity"] != clarity:
            continue
        if status and r["Review status"] != status:
            continue
        if q and q not in " ".join(str(v) for v in r.values()).lower():
            continue
        out.append(r)
    return out


def update_row(run_id: str, req_id: str, **fields) -> None:
    """Edit a requirement. Allowed: category, priority, clarity, missing_info (list), review_status, normalized_text."""
    allowed = {"category", "priority", "clarity", "missing_info", "review_status", "normalized_text"}
    bad = set(fields) - allowed
    if bad:
        raise ValueError(f"Cannot edit fields: {sorted(bad)}")
    if "category" in fields and fields["category"] not in CATEGORIES:
        raise ValueError("Unknown category")
    if "review_status" in fields and fields["review_status"] not in REVIEW_STATUSES:
        raise ValueError("Unknown review status")
    with db.session() as s:
        row = s.query(RequirementRow).filter_by(run_id=run_id, req_id=req_id).one()
        for k, v in fields.items():
            setattr(row, k, json.dumps(v) if k == "missing_info" else v)


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, extrasaction="ignore")
    w.writeheader()
    for r in rows:
        # neutralise spreadsheet formula injection
        w.writerow({k: ("'" + str(v) if str(v)[:1] in "=+-@" and k != "Source page" else v) for k, v in r.items()})
    return buf.getvalue()


def summary(run_id: str) -> dict:
    rows = load_rows(run_id)
    return {"total": len(rows),
            "unclear": sum(r["Clarity"] == "Unclear" for r in rows),
            "incomplete": sum(r["Clarity"] == "Incomplete" for r in rows),
            "clear": sum(r["Clarity"] == "Clear" for r in rows),
            "by_category": {c: sum(r["Category"] == c for r in rows) for c in CATEGORIES}}
