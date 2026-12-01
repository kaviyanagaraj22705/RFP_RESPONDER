"""Customer-facing answers to the RFP requirements, written/approved by a consultant from local evidence.

Why a human writes the final wording: the ITR documents are confidential and may not be sent to an external model
or quoted wholesale, so the app shows the evidence locally and the consultant writes the customer-ready answer.
An answer can only be approved if it is real text (no template markers), makes no absolute claims, and does not
copy long runs of words from a confidential document. The same checks run again at export time.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from database import db_manager as db
from database.models import PackOptionRow, ResponseRow
from utils import security_utils as su
from utils.citation_utils import find_unsupported_claims

LEVELS = ["Fully addresses", "Partially addresses", "To be clarified", "Does not address", "Not applicable"]
TEMPLATE_MARK = "<<"
MIN_LEN, MAX_LEN = 25, 1500
_FIT_TO_LEVEL = {"Relevant": "Fully addresses", "Partially Relevant": "Partially addresses",
                 "Not Established": "To be clarified", "Not Relevant": "Not applicable"}


class ResponseError(ValueError):
    pass


def default_level(fit_status: str) -> str:
    return _FIT_TO_LEVEL.get(fit_status, "To be clarified")


def draft_template(offering: str) -> str:
    """Starting point only. It contains a marker, so it can never be approved or exported unchanged."""
    who = offering if offering and offering != "-" else "IT Resonance"
    return (f"{who} {TEMPLATE_MARK}describe in your own words how it addresses this requirement, "
            f"based on the evidence you reviewed{'>>'}")


def check_answer(text: str, *, for_approval: bool = True) -> str:
    t = " ".join((text or "").split())
    if for_approval:
        if TEMPLATE_MARK in t or "'>>'" in t:
            raise ResponseError("The answer still contains the template placeholder. Replace it with your own wording.")
        if len(t) < MIN_LEN:
            raise ResponseError(f"Answer is too short (at least {MIN_LEN} characters).")
    if len(t) > MAX_LEN:
        raise ResponseError(f"Answer is too long (max {MAX_LEN} characters).")
    claims = find_unsupported_claims(t)
    if claims:
        raise ResponseError("Remove absolute claims such as: " + ", ".join(sorted(set(c.lower() for c in claims))))
    if re.search(r"\bDOC-[0-9A-F]{4,}|private_data|https?://", t, re.IGNORECASE):
        raise ResponseError("Remove internal document IDs, paths and links.")
    if su.find_confidential_overlap(t):
        raise ResponseError("The answer copies text from a confidential document. Summarise it in your own words.")
    return t


CITABLE_CATEGORY = {"SAP guidance"}      # only the user-supplied SAP documentation may be cited to the customer


def citable_references() -> list[str]:
    """'Document, p.N' strings for the SAP guidance pages that can be cited in a customer answer."""
    from modules.secure_vector_store import SecureVectorStore
    return [f"{d}, p.{p}" for d, p, _ in SecureVectorStore("A").references(CITABLE_CATEGORY)]


def save_answer(run_id: str, req_id: str, offering: str, level: str, text: str, author: str, approve: bool,
                refs: list[str] | None = None) -> None:
    if level not in LEVELS:
        raise ResponseError("Unknown compliance level.")
    refs = list(dict.fromkeys(refs or []))
    bad = [r for r in refs if r not in citable_references()]
    if bad:
        raise ResponseError("Unknown SAP guidance reference: " + ", ".join(bad))
    clean = check_answer(text, for_approval=approve)
    if approve and not author.strip():
        raise ResponseError("Enter the reviewer name to approve an answer.")
    with db.session() as s:
        row = s.query(ResponseRow).filter_by(run_id=run_id, req_id=req_id).first()
        if row is None:
            row = ResponseRow(run_id=run_id, req_id=req_id)
            s.add(row)
        row.offering, row.level, row.answer_text = offering, level, clean
        row.refs_json = json.dumps(refs)
        row.status = "Approved" if approve else "Draft"
        row.approved_by = author.strip()[:80] if approve else ""
        row.updated_at = datetime.now(timezone.utc)
    db.record_audit("customer_answer_approved" if approve else "customer_answer_saved", "", "CONFIDENTIAL_INTERNAL",
                    req_id, run_id, user=author.strip()[:40])


def get_answers(run_id: str) -> dict[str, dict]:
    with db.session() as s:
        return {r.req_id: {"offering": r.offering, "level": r.level, "text": r.answer_text, "status": r.status,
                           "approved_by": r.approved_by, "refs": json.loads(r.refs_json or "[]")} for r in s.query(ResponseRow).filter_by(run_id=run_id).all()}


def approved_answers(run_id: str) -> dict[str, dict]:
    return {k: v for k, v in get_answers(run_id).items() if v["status"] == "Approved" and v["text"]}


def progress(run_id: str, total_requirements: int) -> dict:
    a = get_answers(run_id)
    return {"approved": sum(v["status"] == "Approved" for v in a.values()),
            "drafts": sum(v["status"] == "Draft" for v in a.values()), "total": total_requirements}


PACK_FIELDS = {"cover_letter": 1500, "key_message": 800, "assumptions": 1200, "next_steps": 1200, "about_us": 1500,
               "contact_name": 80, "contact_title": 80, "contact_info": 120}


def save_pack_options(run_id: str, values: dict[str, str]) -> None:
    """Optional free text for the customer PDF. Same checks as answers (no absolute claims, IDs/links, or text
    copied from confidential documents). Empty values are removed. Nothing here is invented by the app."""
    clean = {}
    for k, v in values.items():
        if k not in PACK_FIELDS:
            raise ResponseError(f"Unknown field: {k}")
        t = " ".join((v or "").split()) if k.startswith("contact") else (v or "").strip()
        if not t:
            continue
        if len(t) > PACK_FIELDS[k]:
            raise ResponseError(f"'{k}' is too long (max {PACK_FIELDS[k]} characters).")
        flat = " ".join(t.split())
        if find_unsupported_claims(flat):
            raise ResponseError(f"'{k}': remove absolute claims such as 'guaranteed'.")
        if su.find_confidential_overlap(flat):
            raise ResponseError(f"'{k}' copies text from a confidential document. Use your own wording.")
        if re.search(r"\bDOC-[0-9A-F]{4,}|private_data", flat, re.IGNORECASE):
            raise ResponseError(f"'{k}': remove internal document IDs or paths.")
        clean[k] = t
    with db.session() as s_:
        s_.query(PackOptionRow).filter_by(run_id=run_id).delete()
        for k, v in clean.items():
            s_.add(PackOptionRow(run_id=run_id, key=k, value=v))


def get_pack_options(run_id: str) -> dict[str, str]:
    with db.session() as s_:
        return {r.key: r.value for r in s_.query(PackOptionRow).filter_by(run_id=run_id).all()}
