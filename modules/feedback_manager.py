"""Human review decisions + feedback used as guidance in later runs (no fine-tuning).

Rules:
- Only explicitly ACCEPTED (or EDITED) sections are approved.
- Rejected answers are never used as examples; their reasons are used as 'avoid' guidance.
- Feedback whose classification is not external-allowed, or that matches confidential fingerprints,
  is excluded from guidance (it can never reach an external LLM).
"""
from __future__ import annotations

import difflib
import json
import re

from database import db_manager as db
from database.models import ReviewRow, SectionRow
from config import settings
from utils import security_utils as su
from utils.security_utils import Classification as C, ClassifiedText

SECTIONS = {"offering_fit": "ITRShift / ITRTransform Offering Fit"}
DECISIONS = ("ACCEPT", "EDIT", "REJECT")

# reason-text -> behaviour flag (used by the local generators; also sent to LLM as plain-language rules)
ALLOWED_FLAGS = ("cautious_fit", "show_missing_evidence", "require_corroboration")
MAX_NOTE_CHARS = 400

FLAG_PATTERNS = {
    "require_corroboration": r"corroborat|second source|two sources|multiple (pages|sources)|more than one",
    "cautious_fit": r"cautious|overstat|weak|single|strict|not established",
    "show_missing_evidence": r"missing evidence|what is missing|evidence gap|gaps?|state what",
}


def edit_distance(a: str, b: str) -> int:
    """Number of changed characters (difflib-based, cheap proxy for 'amount of editing')."""
    sm = difflib.SequenceMatcher(None, a or "", b or "")
    return sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal")


class UnsafeNoteError(ValueError):
    """Sanitized guidance note rejected by the confidentiality guardrails."""


def check_sanitized_note(note: str) -> str:
    """Validate a reviewer-written general guidance note before it may ever reach the AI model."""
    note = " ".join((note or "").split())
    if not note:
        return ""
    if len(note) > MAX_NOTE_CHARS:
        raise UnsafeNoteError(f"Note too long (max {MAX_NOTE_CHARS} characters). Keep it general.")
    if re.search(r"\bRFP-\d+|\bDOC-[0-9A-F]{4,}|https?://|@\w+\.\w+", note, re.IGNORECASE):
        raise UnsafeNoteError("Remove requirement/document IDs, links and e-mail addresses from the note.")
    if su.find_confidential_overlap(note) or su.overlaps_confidential_strict(note):
        raise UnsafeNoteError("Note repeats wording from a confidential document. Rephrase it in your own general words.")
    if su.redact_secrets(note) != note:
        raise UnsafeNoteError("Note looks like it contains a key or token.")
    return note


def record_review(run_id: str, section_key: str, decision: str, reason: str, original: str,
                  edited: str = "", references: list | None = None, review_seconds: float = 0.0,
                  classification: str | C = C.MOCK, sanitized_note: str = "", sanitized_confirmed: bool = False, reviewer: str = "") -> int:
    if decision not in DECISIONS:
        raise ValueError("decision must be ACCEPT, EDIT or REJECT")
    if section_key not in SECTIONS:
        raise ValueError("unknown section")
    if decision in ("EDIT", "REJECT") and not reason.strip():
        raise ValueError("A reviewer reason is required for EDIT and REJECT.")
    if decision == "EDIT" and not edited.strip():
        raise ValueError("Edited text is required for EDIT.")
    note = ""
    if sanitized_note.strip():
        if not sanitized_confirmed:
            raise UnsafeNoteError("Tick the confirmation that the note contains no confidential content.")
        note = check_sanitized_note(sanitized_note)
    cls = su.parse_classification(classification)
    # offering fit is derived from confidential evidence -> never treat as externally usable
    if section_key == "offering_fit" and cls != C.APPROVED_SANITIZED:
        cls = C.CONFIDENTIAL_INTERNAL
    if su.find_confidential_overlap(" ".join([reason, original, edited])):
        cls = C.CONFIDENTIAL_INTERNAL
    with db.session() as s:
        row = ReviewRow(run_id=run_id, section_key=section_key, decision=decision, reason=reason,
                        original_answer=original, edited_answer=edited if decision == "EDIT" else "",
                        references_json=json.dumps(references or []), classification=cls.value,
                        edit_distance=edit_distance(original, edited) if decision == "EDIT" else 0,
                        review_seconds=review_seconds, sanitized_note=note, sanitized_approved=bool(note),
                        reviewer=(reviewer or "").strip()[:80])
        s.add(row)
        s.flush()
        rid = row.id
        sec = s.query(SectionRow).filter_by(run_id=run_id, section_key=section_key).first()
        if sec:
            sec.status = {"ACCEPT": "Accepted", "EDIT": "Edited", "REJECT": "Rejected"}[decision]
            sec.final_text = edited if decision == "EDIT" else (original if decision == "ACCEPT" else "")
    db.record_audit("review_" + decision.lower(), "", cls.value, section_key, run_id)
    return rid


def seed_feedback(path=None) -> int:
    """Load synthetic (MOCK) feedback examples once."""
    p = path or settings.MOCK_DATA_DIR / "feedback_examples.json"
    with db.session() as s:
        if s.query(ReviewRow).filter_by(run_id="SEED").count():
            return 0
    n = 0
    for f in json.loads(p.read_text(encoding="utf-8")):
        with db.session() as s:
            s.add(ReviewRow(run_id="SEED", section_key=f["section"], decision=f["decision"], reason=f["reason"],
                            original_answer=f.get("original_answer", f"(seed) {f['requirement_id']}"),
                            edited_answer=f.get("edited_answer", ""), classification=f.get("classification", "MOCK"),
                            references_json="[]"))
        n += 1
    return n


def _usable(r: ReviewRow) -> bool:
    c = su.parse_classification(r.classification)
    if not su.is_external_allowed(c):
        return False
    return not su.find_confidential_overlap(" ".join([r.reason or "", r.edited_answer or ""]))


def _rule_based(section_key: str, limit: int = 6) -> dict:
    """Keyword-based guidance from external-safe feedback (MOCK/PUBLIC reasons and approved sanitized notes)."""
    with db.session() as s:
        rows = s.query(ReviewRow).filter_by(section_key=section_key).order_by(ReviewRow.id.desc()).all()
    rules, examples, flags, used = [], [], set(), 0
    for r in rows:
        texts = []
        if _usable(r) and (r.reason or "").strip():
            texts.append(r.reason.strip())
        if r.sanitized_approved and (r.sanitized_note or "").strip():
            try:
                texts.append(check_sanitized_note(r.sanitized_note))   # re-checked at use time
            except UnsafeNoteError:
                pass
        for t in texts:
            used += 1
            prefix = "AVOID (a reviewer rejected an answer): " if r.decision == "REJECT" else "DO: "
            rule = prefix + t
            if rule not in rules and len(rules) < limit:
                rules.append(rule)
            for flag, pat in FLAG_PATTERNS.items():
                if re.search(pat, t, re.IGNORECASE):
                    flags.add(flag)
        if r.decision == "EDIT" and _usable(r) and r.edited_answer and len(examples) < 2:
            examples.append(r.edited_answer)  # only edited (human-corrected) answers, never rejected ones
    return {"rules": rules, "examples": examples, "flags": sorted(flags), "feedback_items_used": used,
            "source": "rule-based"}


def ai_payload(section_key: str) -> list[ClassifiedText]:
    """EXACTLY what would be sent to the AI model: approved-sanitized guidance lines only."""
    base = _rule_based(section_key, limit=12)
    return [ClassifiedText(text=r, classification=C.APPROVED_SANITIZED, origin="feedback") for r in base["rules"]]


def get_guidance(section_key: str, limit: int = 6, use_ai: bool = False, gateway=None) -> dict:
    """Guidance for the next generation of a section.
    use_ai=True asks the AI model (through the gateway) to consolidate sanitized feedback into clear rules and
    behaviour flags. Any block, error or invalid output falls back to the rule-based result."""
    base = _rule_based(section_key, limit)
    if not use_ai or not base["rules"]:
        return base
    from modules import prompt_manager as pm
    from modules.llm_gateway import LLMGateway, LLMBlockedError
    from utils.citation_utils import find_unsupported_claims
    gw = gateway or LLMGateway()
    if not (settings.AI_FEEDBACK_ENABLED or gateway is not None) or not gw.enabled:
        base["ai_note"] = "AI feedback is off (set LLM_ENABLED=true and AI_FEEDBACK_ENABLED=true)."
        return base
    try:
        res = gw.complete(pm.render("feedback_guidance", allowed_flags=", ".join(ALLOWED_FLAGS)), ai_payload(section_key),
                          task="feedback_guidance", json_mode=True, required_keys=["rules", "flags"])
        if res.status != "ok":
            return base
        rules = [" ".join(str(x).split())[:200] for x in res.data["rules"] if str(x).strip()][:limit]
        flags = [f for f in res.data["flags"] if f in ALLOWED_FLAGS]
        bad = [r for r in rules if find_unsupported_claims(r) or su.find_confidential_overlap(r)
               or su.overlaps_confidential_strict(r)]
        if not rules or bad:
            base["ai_note"] = "AI output rejected by validation; rule-based guidance used."
            return base
        db.record_audit("ai_feedback_guidance", "", "APPROVED_SANITIZED", f"rules={len(rules)}")
        return {**base, "rules": ["AI-consolidated: " + r for r in rules],
                "flags": sorted(set(flags) | set(base["flags"])), "source": f"ai:{res.model}"}
    except LLMBlockedError as e:
        base["ai_note"] = f"Blocked by security policy ({e.reason_code}); rule-based guidance used."
    except Exception:  # noqa: BLE001
        base["ai_note"] = "AI call failed; rule-based guidance used."
    return base


def guidance_text(g: dict) -> str:
    if not g["rules"]:
        return ""
    out = "Reviewer guidance from earlier runs (apply it; rejected answers are not examples to copy):\n"
    out += "\n".join("- " + r for r in g["rules"])
    if g["examples"]:
        out += "\nApproved edited examples (synthetic):\n" + "\n".join("- " + e for e in g["examples"])
    return out


def feedback_history() -> list[dict]:
    with db.session() as s:
        rows = s.query(ReviewRow).order_by(ReviewRow.id.desc()).all()
        return [{"Time": r.timestamp.strftime("%Y-%m-%d %H:%M"), "Run": r.run_id, "Section": r.section_key,
                 "Decision": r.decision, "Reason": r.reason if su.is_external_allowed(su.parse_classification(r.classification)) else "[confidential - hidden]",
                 "Edit size": r.edit_distance, "Class": r.classification} for r in rows]


def approved_sections(run_id: str) -> dict[str, str]:
    """Only explicitly accepted or reviewer-edited sections are approved."""
    with db.session() as s:
        rows = s.query(SectionRow).filter_by(run_id=run_id).all()
        return {r.section_key: r.final_text for r in rows if r.status in ("Accepted", "Edited") and r.final_text}
