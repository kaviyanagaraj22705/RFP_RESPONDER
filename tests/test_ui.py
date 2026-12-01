"""Headless smoke tests: every page renders without exception, key buttons work."""
import time
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from modules import document_reader as dr, pipeline as pl
from utils.security_utils import Classification as C

ROOT = Path(__file__).resolve().parent.parent
PAGES = ["dashboard", "how_to_use", "new_rfp", "requirements", "knowledge", "security", "offering_fit", "customer_response", "review",
         "feedback", "evaluation", "pack"]


@pytest.fixture
def run_id():
    return pl.run_pipeline(dr.read_path(ROOT / "data/mock_rfp/ABC_Manufacturing_SAP_RFP.pdf"), "sample.pdf", C.MOCK,
                           apply_feedback=False)["run_id"]


def _app(run_id):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["run_id"] = run_id
    at.session_state["authorized"] = True
    at.session_state["auth_at"] = time.time()
    return at


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(page, run_id):
    at = _app(run_id)
    at.run()
    at.switch_page(f"app_pages/{page}.py").run()
    assert not at.exception, [e.value for e in at.exception]


def test_review_accept_flow(run_id):
    at = _app(run_id)
    at.run()
    at.switch_page("app_pages/review.py").run()
    assert not at.exception
    at.text_input(key="reviewer_name").set_value("Alice").run()
    forms = [b for b in at.button if b.label == "Submit review"]
    assert len(forms) == 1
    forms[0].click().run()
    assert not at.exception
    from modules import feedback_manager as fm
    assert "offering_fit" in fm.approved_sections(run_id)


def test_locked_fit_page_without_authorization(run_id):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["run_id"] = run_id
    at.run()
    at.switch_page("app_pages/offering_fit.py").run()
    assert not at.exception and any("Authorized local reviewer" in e.value for e in at.error)


def test_authorized_mode_expires(run_id):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["run_id"] = run_id
    at.session_state["authorized"] = True
    at.session_state["auth_at"] = time.time() - 31 * 60
    at.run()
    assert at.session_state["authorized"] is False
