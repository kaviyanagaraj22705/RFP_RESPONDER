"""Path/metadata-based classification. Anything uncertain is UNKNOWN (treated as confidential)."""
from __future__ import annotations

from pathlib import Path

from config import settings
from utils import security_utils as su
from utils.security_utils import Classification as C


def _under(path: Path, base: Path) -> bool:
    try:
        Path(path).resolve().relative_to(Path(base).resolve())
        return True
    except ValueError:
        return False


def classify_path(path: Path) -> C:
    """Classify by location. Not sufficient alone: classification is stored as metadata per doc/chunk."""
    p = Path(path)
    if su.is_inside_private_dir(p):
        return C.CONFIDENTIAL_INTERNAL
    if _under(p, settings.MOCK_REF_DIR) or _under(p, settings.SAP_GUIDANCE_DIR):
        return C.PUBLIC
    if any(_under(p, d) for d in (settings.MOCK_RFP_DIR, settings.MOCK_DATA_DIR)):
        return C.MOCK
    return C.UNKNOWN


def classify_upload(name: str, user_declared_mock: bool) -> C:
    """Uploaded RFPs are MOCK only if the user explicitly declares it fictional; otherwise UNKNOWN."""
    return C.MOCK if user_declared_mock else C.UNKNOWN


def store_for(classification: C) -> str:
    """'A' for public/mock knowledge, 'B' for confidential. UNKNOWN goes to B (default-deny)."""
    return "A" if classification in (C.PUBLIC, C.MOCK, C.APPROVED_SANITIZED) else "B"
