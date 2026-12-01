"""Requirement extraction: deterministic local extractor + optional LLM refinement via the gateway."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, field_validator

from config import settings

from modules.document_reader import Page
from modules.llm_gateway import LLMGateway, LLMBlockedError
from utils.security_utils import Classification, ClassifiedText

CATEGORIES = ["Integration", "Migration", "Custom Code", "Data Migration", "Testing", "Dependencies",
              "Project Expectations"]
ID_RE = re.compile(r"^\s*((?:RFP|REQ|R)-?\d{1,4})\b[\s:.\-)]*", re.IGNORECASE)
MODAL_RE = re.compile(r"\b(shall|must|should|may|required|is required|will be required)\b", re.IGNORECASE)


class Requirement(BaseModel):
    requirement_id: str
    original_text: str
    normalized_text: str
    category: str
    priority: Literal["Must", "Should", "Could"]
    clarity: Literal["Clear", "Unclear", "Incomplete"]
    missing_information: list[str] = []
    source_page: int = 1

    @field_validator("category")
    @classmethod
    def _cat(cls, v):
        return v if v in CATEGORIES else "Project Expectations"


# ---- heuristics -------------------------------------------------------------
CATEGORY_RULES = [  # ordered; first match wins
    ("Project Expectations", r"accelerator|offerings? relevant"),
    ("Migration", r"business partner|\bcvi\b"),
    ("Custom Code", r"custom (abap )?code|abap|modification"),
    ("Data Migration", r"data (migration|quality|reconcil)|master and transactional|historical data|cleansing"),
    ("Testing", r"\btest(ing|s)?\b|regression|user acceptance"),
    ("Dependencies", r"dependenc|prerequisite"),
    ("Integration", r"integrat|interface|connect|api\b|odata|soap|synchronous|authentication|scalab"),
    ("Migration", r"migrat|s/4hana|conversion|simplification|readiness|clean core|downtime|sizing|business partner|cvi|deployment model"),
]
VAGUE = [r"\bas soon as (feasible|possible)\b", r"\bfuture growth\b", r"\bminimi[sz]e\b", r"\bwhere possible\b",
         r"\bshould be considered\b", r"\bis required\.?$", r"\bclean core principles\b", r"\bshould be scalable\b",
         r"\bshould be minimi[sz]ed\b", r"\bautomation should be considered\b"]
# (trigger regex, [details a good requirement would give])
DETAIL_RULES = [
    (r"salesforce|crm", ["Direction of data flow", "Volume and frequency"]),
    (r"warehouse management", ["WMS product and available interfaces"]),
    (r"payroll", ["Scope of data exchanged", "Protocol", "Direction"]),
    (r"pi/po", ["PI/PO version", "Number of interfaces"]),
    (r"simplification item", ["ECC enhancement package level", "Active business functions"]),
    (r"sizing", ["Current database size", "Growth assumptions"]),
    (r"downtime", ["Acceptable downtime window"]),
    (r"go-live", ["Target go-live date"]),
    (r"obsolete custom code", ["Volume of custom code"]),
    (r"modifications to standard", ["Number of modifications"]),
    (r"deployment model", ["Customer hosting preference"]),
    (r"performance testing", ["Performance targets"]),
    (r"team structure", ["Customer team availability"]),
    (r"clean core principles", ["Customer definition of Clean Core"]),
    (r"future growth", ["Expected growth figures"]),
    (r"reuse of existing interfaces", ["Which interfaces are reusable"]),
    (r"historical data", ["Retention requirements"]),
    (r"test automation", ["Scope of automation"]),
]


def infer_category(text: str) -> str:
    t = text.lower()
    for cat, pat in CATEGORY_RULES:
        if re.search(pat, t):
            return cat
    return "Project Expectations"


def infer_priority(text: str) -> str:
    t = text.lower()
    if re.search(r"\b(shall|must|required)\b", t):
        return "Must"
    if re.search(r"\bshould\b", t):
        return "Should"
    if re.search(r"\bmay\b", t):
        return "Could"
    return "Should"


def assess_clarity(text: str) -> tuple[str, list[str]]:
    t = text.lower().strip()
    missing: list[str] = []
    for trig, details in DETAIL_RULES:
        if re.search(trig, t):
            missing += [d for d in details if d not in missing]
    vague = any(re.search(p, t) for p in VAGUE) or len(t.split()) < 8
    if vague:
        return "Unclear", missing
    if missing:
        return "Incomplete", missing
    return "Clear", []


def normalize(text: str) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    t = re.sub(r"^(the )?bidder (shall|should|may)\s+", "", t, flags=re.IGNORECASE)
    t = t[:1].upper() + t[1:]
    return t if t.endswith(".") else t + "."


# ---- parsing ----------------------------------------------------------------
def _split_requirements(pages: list[Page]) -> list[tuple[str, str, int]]:
    """Return (id, text, page). Uses printed IDs; falls back to modal-verb sentences with generated IDs."""
    found: list[tuple[str, list[str], int]] = []
    for pg in pages:
        cur = None
        for line in pg.text.splitlines():
            line = line.strip()
            if not line:
                continue
            m = ID_RE.match(line)
            if m:
                cur = (m.group(1).upper(), [line[m.end():].strip()], pg.number)
                found.append(cur)
            elif cur and cur[2] == pg.number and not re.match(r"^\d+\.\s", line) and len(line) > 3:
                cur[1].append(line)  # wrapped continuation line
            else:
                cur = None
    if found:
        return [(i, " ".join(p), pg) for i, p, pg in found if " ".join(p).strip()]
    # fallback: sentences with modal verbs
    out, n = [], 1
    for pg in pages:
        for sent in re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", pg.text)):
            if MODAL_RE.search(sent) and len(sent.split()) >= 5:
                out.append((f"REQ-{n:03d}", sent.strip(), pg.number))
                n += 1
    return out


def extract_local(pages: list[Page]) -> list[Requirement]:
    reqs, seen = [], set()
    for rid, text, page in _split_requirements(pages):
        if rid in seen:
            continue
        seen.add(rid)
        clarity, missing = assess_clarity(text)
        reqs.append(Requirement(requirement_id=rid, original_text=text, normalized_text=normalize(text),
                                category=infer_category(text), priority=infer_priority(text),
                                clarity=clarity, missing_information=missing, source_page=page))
    return reqs


def extract_requirements(pages: list[Page], rfp_classification, prompt_text: str = "",
                         gateway: LLMGateway | None = None, use_llm: bool | None = None) -> tuple[list[Requirement], dict]:
    """Extract with the local extractor; if an LLM is enabled and the RFP is allowed (MOCK/PUBLIC),
    ask the gateway to refine, validate the JSON, and fall back to local results on any problem.
    Returns (requirements, info) where info describes the mode and any block warning."""
    local = extract_local(pages)
    info = {"mode": "local-deterministic", "warning": ""}
    gw = gateway or LLMGateway()
    use_llm = settings.AI_EXTRACTION_ENABLED if use_llm is None else use_llm
    if not gw.enabled or not use_llm:
        return local, info
    text = "\n".join(f"[page {p.number}]\n{p.text}" for p in pages)
    try:
        res = gw.complete(prompt_text, [ClassifiedText(text, rfp_classification, origin="rfp")],
                          task="extraction", json_mode=True, required_keys=["requirements"])
        if res.status != "ok":
            return local, info
        items = [Requirement(**r) for r in res.data["requirements"]]
        known = {r.requirement_id for r in local}
        if known and not {i.requirement_id for i in items} <= known:
            raise ValueError("LLM returned unknown IDs")
        if items:
            info["mode"] = f"llm:{res.model}"
            return items, info
    except LLMBlockedError as e:
        info["warning"] = f"LLM blocked by security policy ({e.reason_code}); local extraction used."
    except Exception:  # noqa: BLE001
        info["warning"] = "LLM output invalid; local extraction used."
    return local, info


def evaluate_extraction(extracted: list[Requirement], truth: list[dict]) -> dict:
    """Compare against ground-truth JSON (mock data only). Real measured numbers."""
    by_id = {r.requirement_id: r for r in extracted}
    n = len(truth)
    found = sum(1 for t in truth if t["requirement_id"] in by_id)
    def acc(field):
        ok = sum(1 for t in truth if t["requirement_id"] in by_id and getattr(by_id[t["requirement_id"]], field) == t[field])
        return round(ok / n, 3)
    miss_ok = sum(1 for t in truth if t["requirement_id"] in by_id and
                  set(by_id[t["requirement_id"]].missing_information) == set(t["missing_information"]))
    return {"truth_count": n, "extracted_count": len(extracted), "recall": round(found / n, 3),
            "category_accuracy": acc("category"), "priority_accuracy": acc("priority"),
            "clarity_accuracy": acc("clarity"), "missing_info_accuracy": round(miss_ok / n, 3)}
