"""Classification metadata, fingerprinting, safe logging, folder protection.

No custom cryptography is implemented here. Use BitLocker / company-approved
full-disk encryption for encryption at rest.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import subprocess
import sys
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Iterable

from config import settings


class Classification(str, Enum):
    CONFIDENTIAL_INTERNAL = "CONFIDENTIAL_INTERNAL"
    PUBLIC = "PUBLIC"
    MOCK = "MOCK"
    APPROVED_SANITIZED = "APPROVED_SANITIZED"  # explicitly approved by an administrator
    UNKNOWN = "UNKNOWN"                        # treated as confidential (default-deny)


# Only these may ever be sent to an external LLM.
EXTERNAL_ALLOWED = frozenset({Classification.PUBLIC, Classification.MOCK, Classification.APPROVED_SANITIZED})


def parse_classification(value) -> Classification:
    """Unknown/garbage values become UNKNOWN (=> confidential)."""
    try:
        return value if isinstance(value, Classification) else Classification(str(value))
    except ValueError:
        return Classification.UNKNOWN


def is_external_allowed(c: Classification) -> bool:
    return parse_classification(c) in EXTERNAL_ALLOWED


@dataclass
class ClassifiedText:
    """A piece of text carrying its classification metadata wherever it goes."""
    text: str
    classification: Classification = Classification.UNKNOWN
    source_id: str = ""
    origin: str = ""  # e.g. "retrieval", "rfp", "feedback"
    meta: dict = field(default_factory=dict)

    def __post_init__(self):
        self.classification = parse_classification(self.classification)


def combine_classification(items: Iterable[Classification]) -> Classification:
    """Mixing rule: any non-allowed member taints the whole set."""
    items = [parse_classification(i) for i in items]
    if not items:
        return Classification.UNKNOWN
    for bad in (Classification.CONFIDENTIAL_INTERNAL, Classification.UNKNOWN):
        if bad in items:
            return bad
    for c in (Classification.MOCK, Classification.PUBLIC, Classification.APPROVED_SANITIZED):
        if c in items:
            return c
    return Classification.UNKNOWN


# ---------- content fingerprinting (defence in depth, hashes only) ----------
_WORD = re.compile(r"[a-z0-9]+")
SHINGLE = 8  # words per fingerprint


def _shingles(text: str) -> set[str]:
    words = _WORD.findall(text.lower())
    if len(words) < SHINGLE:
        return {hashlib.sha256(" ".join(words).encode()).hexdigest()} if words else set()
    return {hashlib.sha256(" ".join(words[i:i + SHINGLE]).encode()).hexdigest()
            for i in range(len(words) - SHINGLE + 1)}


def fingerprint_path() -> Path:
    return settings.CONF_META_DIR / "fingerprints.json"


def load_fingerprints() -> dict[str, list[str]]:
    p = fingerprint_path()
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    return {}


def register_fingerprints(doc_id: str, text: str) -> int:
    """Store only hashes of confidential text so the gateway can detect leaks."""
    settings.CONF_META_DIR.mkdir(parents=True, exist_ok=True)
    data = load_fingerprints()
    data[doc_id] = sorted(_shingles(text))
    fingerprint_path().write_text(json.dumps(data), encoding="utf-8")
    return len(data[doc_id])


def remove_fingerprints(doc_id: str) -> None:
    data = load_fingerprints()
    if data.pop(doc_id, None) is not None:
        fingerprint_path().write_text(json.dumps(data), encoding="utf-8")


def find_confidential_overlap(text: str) -> str | None:
    """Return the doc_id whose fingerprints appear in text, else None."""
    shingles = _shingles(text)
    if not shingles:
        return None
    for doc_id, hashes in load_fingerprints().items():
        if shingles & set(hashes):
            return doc_id
    return None


# ---------- safe logging ----------
SAFE_FIELDS = {"run_id", "document_id", "classification", "status", "model", "request_status",
               "error_category", "reviewer_action", "event", "latency_ms", "item_count",
               "reason_code", "chunk_count", "page_count", "user"}
_SECRET_PAT = re.compile(r"(sk-[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9._\-]{8,})")


def new_run_id() -> str:
    return uuid.uuid4().hex[:12]


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def redact_secrets(s: str) -> str:
    return _SECRET_PAT.sub("[REDACTED]", s)


_logger: logging.Logger | None = None


def _get_logger() -> logging.Logger:
    global _logger
    if _logger is None:
        settings.LOG_DIR.mkdir(parents=True, exist_ok=True)
        _logger = logging.getLogger("rfp_audit")
        _logger.setLevel(logging.INFO)
        _logger.propagate = False
        for old in list(_logger.handlers):
            old.close()
            _logger.removeHandler(old)
        h = logging.FileHandler(settings.LOG_DIR / "audit.log", encoding="utf-8")
        h.setFormatter(logging.Formatter("%(message)s"))
        _logger.addHandler(h)
    return _logger


def audit(event: str, **fields) -> dict:
    """Metadata-only audit log. Any field not on the allow-list is dropped,
    and string values are length-capped so raw passages cannot slip in."""
    rec = {"timestamp": utc_now(), "event": event}
    for k, v in fields.items():
        if k not in SAFE_FIELDS:
            rec.setdefault("dropped_fields", []).append(k)
            continue
        if isinstance(v, Classification):
            v = v.value
        if isinstance(v, str):
            v = redact_secrets(v)[:80]
        rec[k] = v
    _get_logger().info(json.dumps(rec))
    return rec


# ---------- file / folder protection ----------
def restrict_folder_permissions(path: Path) -> str:
    """Restrict a folder to the current user (Windows icacls; chmod 700 elsewhere).
    Returns a short status string. This is access control, not encryption."""
    path.mkdir(parents=True, exist_ok=True)
    try:
        if sys.platform == "win32":
            # Use the user's SID: a bare name can be ambiguous (e.g. machine name == user name)
            who = subprocess.run(["whoami", "/user", "/fo", "csv", "/nh"], capture_output=True, text=True,
                                 timeout=30).stdout.strip().split(",")
            if len(who) < 2:
                return "skipped: cannot resolve user"
            sid = who[1].strip().strip('"')
            r = subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"*{sid}:(OI)(CI)F"],
                               capture_output=True, text=True, timeout=30)
            if r.returncode != 0:
                return "failed"
            # verify we did not lock ourselves out
            try:
                list(os.scandir(path))
            except OSError:
                subprocess.run(["icacls", str(path), "/reset", "/t"], capture_output=True, timeout=30)
                return "failed (reverted)"
            return "restricted"
        os.chmod(path, 0o700)
        return "restricted"
    except Exception:  # noqa: BLE001
        return "failed"


def is_inside_private_dir(path: Path) -> bool:
    try:
        Path(path).resolve().relative_to(settings.PRIVATE_DIR.resolve())
        return True
    except ValueError:
        return False


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def overlaps_confidential_strict(text: str, n: int = 5) -> bool:
    """Stricter local check for short reviewer notes: True if ANY n consecutive words of `text` also appear in
    the locally stored extracted text of a confidential document. Returns only a boolean (never content)."""
    words = _WORD.findall(text.lower())
    if len(words) < n:
        return False
    mine = {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}
    d = settings.EXTRACTED_TEXT_DIR
    if not d.exists():
        return False
    for f in d.glob("*.json"):
        try:
            pages = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for p in pages:
            w = _WORD.findall(str(p.get("text", "")).lower())
            if mine & {" ".join(w[i:i + n]) for i in range(len(w) - n + 1)}:
                return True
    return False


def ensure_private_protection() -> dict:
    """Apply and verify access restriction on private_data/ and storage/ (the database lives there).
    Windows: icacls grant to the current user only. macOS/Linux: chmod 700 (owner only). Returns a status dict."""
    out = {}
    for name, path in (("private_data", settings.PRIVATE_DIR), ("storage", settings.STORAGE_DIR)):
        out[name] = restrict_folder_permissions(path)
    audit("private_protection", status=";".join(f"{k}={v}" for k, v in out.items()))
    return out
