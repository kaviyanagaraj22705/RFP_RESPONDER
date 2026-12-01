import logging
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    """Every test runs against temp storage with the fast local hashing embedder."""
    from config import settings
    from utils import security_utils
    from database import db_manager
    monkeypatch.setenv("RFP_EMBEDDER", "hashing")
    # hermetic: never use a real .env key / network, whatever the developer has configured
    monkeypatch.setattr(settings, "LLM_ENABLED", False)
    monkeypatch.setattr(settings, "LLM_API_KEY", "")
    monkeypatch.setattr(settings, "AI_FEEDBACK_ENABLED", False)
    monkeypatch.delenv("ADMIN_PIN", raising=False)
    priv, stor = tmp_path / "private", tmp_path / "storage"
    for name, val in (("PRIVATE_DIR", priv), ("ORIGINAL_DOCS_DIR", priv / "original_documents"),
                      ("EXTRACTED_TEXT_DIR", priv / "extracted_text"), ("VECTOR_INDEX_DIR", priv / "vector_index"),
                      ("CONF_META_DIR", priv / "confidential_metadata"), ("STORAGE_DIR", stor),
                      ("LOG_DIR", stor / "logs"), ("DB_PATH", stor / "t.db"), ("PUBLIC_INDEX_DIR", stor / "public_index"),
                      ("EXPORT_DIR", tmp_path / "exports")):
        monkeypatch.setattr(settings, name, val)
    monkeypatch.setattr(security_utils, "_logger", None)
    db_manager.reset_for_tests()
    yield tmp_path
    db_manager.reset_for_tests()
    lg = logging.getLogger("rfp_audit")
    for h in list(lg.handlers):
        h.close()
        lg.removeHandler(h)
