import importlib
import json
import logging
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Redirect all private/storage paths into tmp so tests never touch real data."""
    from config import settings
    monkeypatch.setattr(settings, "PRIVATE_DIR", tmp_path / "private")
    monkeypatch.setattr(settings, "CONF_META_DIR", tmp_path / "private" / "confidential_metadata")
    monkeypatch.setattr(settings, "STORAGE_DIR", tmp_path / "storage")
    monkeypatch.setattr(settings, "LOG_DIR", tmp_path / "storage" / "logs")
    from utils import security_utils
    monkeypatch.setattr(security_utils, "_logger", None)
    yield tmp_path
    lg = logging.getLogger("rfp_audit")
    for h in list(lg.handlers):
        h.close(); lg.removeHandler(h)


CONF_TEXT = ("Synthetic stand-in confidential passage about a fictional internal offering "
             "capability with several distinctive words zebra quartz marmalade harbor lantern.")


def _gw(sent):
    from modules.llm_gateway import LLMGateway
    return LLMGateway(transport=lambda m, msgs, j: (sent.append(msgs) or "{}"), enabled=True)


def _item(text, cls):
    from utils.security_utils import ClassifiedText
    return ClassifiedText(text=text, classification=cls)


def test2_confidential_text_blocked():
    from modules.llm_gateway import LLMBlockedError
    sent = []
    with pytest.raises(LLMBlockedError):
        _gw(sent).complete("sys", [_item(CONF_TEXT, "CONFIDENTIAL_INTERNAL")])
    assert sent == []


def test3_embedding_derived_chunk_blocked():
    from modules.llm_gateway import LLMBlockedError
    from utils.security_utils import ClassifiedText
    it = ClassifiedText(CONF_TEXT, "MOCK", meta={"is_embedding_derived": True})
    with pytest.raises(LLMBlockedError):
        _gw([]).complete("sys", [it])


def test_unknown_and_garbage_classification_blocked():
    from modules.llm_gateway import LLMBlockedError
    for c in ("UNKNOWN", "whatever", None):
        with pytest.raises(LLMBlockedError):
            _gw([]).complete("sys", [_item("hello", c)])


def test_relabelled_confidential_caught_by_fingerprint():
    from modules.llm_gateway import LLMBlockedError
    from utils import security_utils as su
    su.register_fingerprints("DOC1", CONF_TEXT)
    with pytest.raises(LLMBlockedError) as e:
        _gw([]).complete("sys", [_item("Context: " + CONF_TEXT, "MOCK")])
    assert e.value.reason_code == "CONTENT_FINGERPRINT_MATCH"


def test4_5_mock_and_public_allowed():
    sent = []
    gw = _gw(sent)
    gw.complete("sys", [_item("ABC Manufacturing Ltd. runs SAP ECC 6.0.", "MOCK")])
    gw.complete("sys", [_item("SAP Integration Suite provides integration flows.", "PUBLIC")])
    assert len(sent) == 2


def test_mixing_taints():
    from utils.security_utils import combine_classification, Classification as C
    assert combine_classification([C.MOCK, C.CONFIDENTIAL_INTERNAL]) == C.CONFIDENTIAL_INTERNAL
    assert combine_classification([C.MOCK, C.UNKNOWN]) == C.UNKNOWN
    assert combine_classification([]) == C.UNKNOWN


def test_offline_mode_makes_no_call():
    from modules.llm_gateway import LLMGateway
    r = LLMGateway(enabled=False).complete("sys", [_item("hi", "MOCK")])
    assert r.status == "offline"


def test_json_validation_and_retry():
    from modules.llm_gateway import LLMGateway
    calls = []
    def t(m, msgs, j):
        calls.append(1)
        return "not json" if len(calls) == 1 else '```json\n{"a": 1}\n```'
    r = LLMGateway(transport=t, enabled=True).complete("s", [_item("x", "MOCK")], json_mode=True,
                                                       required_keys=["a"])
    assert r.data == {"a": 1} and len(calls) == 2


def test9_logging_is_metadata_only(isolated):
    from utils import security_utils as su
    su.audit("probe", run_id="r1", text=CONF_TEXT, prompt=CONF_TEXT, document_id="D1",
             status="Bearer abcdefgh12345678 sk-abcdefghijkl")
    log = (isolated / "storage" / "logs" / "audit.log").read_text()
    assert "zebra" not in log and "marmalade" not in log
    assert "abcdefgh12345678" not in log and "sk-abcdefghijkl" not in log
    rec = json.loads(log.strip().splitlines()[-1])
    assert "text" not in rec and "prompt" not in rec and rec["document_id"] == "D1"


def test9_blocked_request_log_has_no_content(isolated):
    from modules.llm_gateway import LLMBlockedError
    with pytest.raises(LLMBlockedError):
        _gw([]).complete("sys", [_item(CONF_TEXT, "CONFIDENTIAL_INTERNAL")])
    log = (isolated / "storage" / "logs" / "audit.log").read_text()
    assert "BLOCKED" in log and "zebra" not in log


def test7_gitignore_covers_protected_paths():
    gi = (ROOT / ".gitignore").read_text().splitlines()
    required = [".env", ".env.*", "!.env.example", "private_data/", "data/company_documents/", "storage/",
                "*.db", "*.sqlite", "*.sqlite3", "*.faiss", "*.index", "*.log", "__pycache__/",
                ".pytest_cache/", ".venv/", "venv/", "uploads/", "extracted_text/", "confidential_metadata/"]
    for r in required:
        assert r in gi, r


def test7_git_does_not_track_private_files():
    if not (ROOT / ".git").exists():
        pytest.skip("not a git repo")
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout
    for bad in ("private_data/", ".env\n", ".db", ".sqlite", ".faiss"):
        assert bad not in out


def test_no_hardcoded_secrets_in_source():
    import re
    pat = re.compile(r"sk-[A-Za-z0-9]{20,}")
    for p in list(ROOT.glob("**/*.py")):
        if ".venv" in p.parts:
            continue
        assert not pat.search(p.read_text(encoding="utf-8", errors="ignore")), p


def test_private_llm_disabled_by_default():
    from config import settings
    assert settings.PRIVATE_LLM_ENABLED is False


def test_fallback_model_used_when_main_model_fails(monkeypatch):
    from config import settings
    from modules.llm_gateway import LLMGateway
    monkeypatch.setattr(settings, "LLM_FALLBACK_MODEL", "backup/model")
    monkeypatch.setattr(settings, "LLM_MAX_RETRIES", 0)
    seen = []

    def transport(model, msgs, j):
        seen.append(model)
        if model != "backup/model":
            raise RuntimeError("rate limited")
        return "{}"
    gw = LLMGateway(transport=transport, enabled=True)
    r = gw.complete("s", [_item("hello", "MOCK")])
    assert r.model == "backup/model" and seen == [gw.model, "backup/model"]


def test_fallback_never_bypasses_security_policy(monkeypatch):
    import pytest
    from config import settings
    from modules.llm_gateway import LLMBlockedError, LLMGateway
    monkeypatch.setattr(settings, "LLM_FALLBACK_MODEL", "backup/model")
    seen = []
    gw = LLMGateway(transport=lambda m, msgs, j: seen.append(m) or "{}", enabled=True)
    with pytest.raises(LLMBlockedError):
        gw.complete("s", [_item("secret", "CONFIDENTIAL_INTERNAL")])
    assert seen == []      # blocked before ANY model, including the fallback


def test_transport_failure_goes_straight_to_fallback_without_same_model_retry(monkeypatch):
    from config import settings
    from modules.llm_gateway import LLMGateway
    monkeypatch.setattr(settings, "LLM_FALLBACK_MODEL", "backup/model")
    monkeypatch.setattr(settings, "LLM_MAX_RETRIES", 3)
    seen = []

    def transport(model, msgs, j):
        seen.append(model)
        if model != "backup/model":
            raise RuntimeError("429")
        return "{}"
    gw = LLMGateway(transport=transport, enabled=True)
    assert gw.complete("s", [_item("hi", "MOCK")]).model == "backup/model"
    assert seen == [gw.model, "backup/model"]            # main model tried once only
