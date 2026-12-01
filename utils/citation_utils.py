"""Citation building/validation and unsupported-claim detection."""
from __future__ import annotations

import re

FORBIDDEN_CLAIMS = [r"\bguarantee[sd]?\b", r"\b100\s?%", r"\bzero[- ]downtime\b", r"\bcertified at many customers\b",
                    r"\bsuccessfully delivered at many customers\b", r"\bnever fail", r"\bwithout any risk\b"]
CITE_RE = re.compile(r"\[(REF-[A-Z]+-\d+)\]")


def make_citation(hit: dict, ref_id: str | None = None) -> dict:
    """Citation record from a public retrieval hit."""
    return {"ref": ref_id or hit.get("ref", ""), "document": hit["document"], "page": hit["page"],
            "classification": hit["classification"], "source": hit.get("source_ref", ""),
            "score": hit["score"], "snippet_id": f'{hit["doc_id"]}:{hit["page"]}'}


def dedupe(cites: list[dict]) -> list[dict]:
    seen, out = set(), []
    for c in cites:
        k = (c["document"], c["page"])
        if k not in seen:
            seen.add(k)
            out.append(c)
    return out


def format_citation(c: dict) -> str:
    return f"{c['document']}, p.{c['page']}"


def find_unsupported_claims(text: str) -> list[str]:
    return [m.group(0) for p in FORBIDDEN_CLAIMS for m in re.finditer(p, text, re.IGNORECASE)]


def validate_citations(cites: list[dict], allowed_docs: set[str]) -> tuple[int, int]:
    """(valid, total): a citation is valid only if its document is in the retrieved/allowed set."""
    valid = sum(1 for c in cites if c["document"] in allowed_docs and c.get("page"))
    return valid, len(cites)


def section_text(section: dict) -> str:
    """Flatten a generated section dict to plain text (used for diffing / export / checks)."""
    parts = []
    for blk in section.get("blocks", []):
        parts.append(f"## {blk['heading']}")
        body = blk.get("body", "")
        if isinstance(body, list):
            parts += [f"- {b}" for b in body]
        else:
            parts.append(str(body))
        for row in blk.get("table", []) or []:
            parts.append(" | ".join(str(v) for v in row.values()))
    return "\n".join(parts)
