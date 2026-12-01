"""Input validation + confidential/sensitive-data detection for uploaded RFPs (security control S2).

Returns findings as counts/flags only - never the matched text. A finding raises the classification so the
LLM gateway blocks the document from external AI; processing continues locally.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from modules.document_reader import Page
from utils import security_utils as su
from utils.security_utils import Classification as C

SECRET_PATTERNS = {
    "api key / token": re.compile(r"\b(sk-[A-Za-z0-9_\-]{16,}|AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|hf_[A-Za-z0-9]{20,})\b"),
    "bearer token": re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{16,}"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "password assignment": re.compile(r"\b(password|passwd|pwd|secret)\s*[:=]\s*\S{4,}", re.IGNORECASE),
}
PII_PATTERNS = {
    "e-mail address": re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b"),
    "phone number": re.compile(r"(?<!\d)(?:\+\d{1,3}[ -]?)?(?:\(\d{3}\)|\d{3})[ -]?\d{3}[ -]?\d{4}(?!\d)"),
    "payment card number": re.compile(r"(?<!\d)(?:\d[ -]?){13,16}(?!\d)"),
}
MARKINGS = re.compile(r"\b(strictly confidential|confidential[ -]internal|internal use only|do not distribute)\b", re.IGNORECASE)


@dataclass
class ScanResult:
    matches_confidential_document: str = ""        # doc id only
    secrets: dict = field(default_factory=dict)
    pii: dict = field(default_factory=dict)
    confidential_marking: bool = False

    @property
    def clean(self) -> bool:
        return not (self.matches_confidential_document or self.secrets or self.pii or self.confidential_marking)

    def warnings(self) -> list[str]:
        w = []
        if self.matches_confidential_document:
            w.append("Text matches a registered confidential document - classified CONFIDENTIAL_INTERNAL.")
        if self.secrets:
            w.append("Possible secrets found (" + ", ".join(f"{k}: {v}" for k, v in self.secrets.items()) + ") - external AI blocked.")
        if self.pii:
            w.append("Personal data found (" + ", ".join(f"{k}: {v}" for k, v in self.pii.items()) + ") - external AI blocked.")
        if self.confidential_marking:
            w.append("Document carries a confidentiality marking - external AI blocked until classified explicitly.")
        return w


def scan_text(text: str) -> ScanResult:
    r = ScanResult()
    r.matches_confidential_document = su.find_confidential_overlap(text) or ""
    r.secrets = {k: len(p.findall(text)) for k, p in SECRET_PATTERNS.items() if p.search(text)}
    r.pii = {k: len(p.findall(text)) for k, p in PII_PATTERNS.items() if p.search(text)}
    r.confidential_marking = bool(MARKINGS.search(text))
    return r


def scan_pages(pages: list[Page]) -> ScanResult:
    return scan_text("\n".join(p.text for p in pages))


def resolve_classification(declared, scan: ScanResult) -> C:
    """Never lower a classification; any finding raises it (default-deny)."""
    cls = su.parse_classification(declared)
    if scan.matches_confidential_document:
        return C.CONFIDENTIAL_INTERNAL
    if (scan.secrets or scan.pii or scan.confidential_marking) and cls in (C.MOCK, C.PUBLIC, C.APPROVED_SANITIZED):
        return C.UNKNOWN
    return cls
