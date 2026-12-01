"""Shared Streamlit helpers (state, sidebar, section rendering)."""
import os
import time
from pathlib import Path

import streamlit as st

from config import settings
from database import db_manager as db
from database.models import Run, SectionRow
from modules import compliance_matrix as cm
from modules import feedback_manager as fm
from modules import secure_document_processor as sdp
from modules.llm_gateway import LLMGateway
from utils import helpers as h
from utils import security_utils as su

AUTH_TTL_S = 30 * 60
SAMPLE_RFP = settings.MOCK_RFP_DIR / "ABC_Manufacturing_SAP_RFP.pdf"
SECTION_LABELS = fm.SECTIONS


@st.cache_resource(show_spinner="Preparing local knowledge base (first run downloads the public embedding model)...")
def _bootstrap():
    settings.ensure_dirs()
    su.ensure_private_protection()
    sdp.seed_public_knowledge()
    fm.seed_feedback()
    return True


def bootstrap():
    _bootstrap()
    for k, v in {"run_id": "", "rfp_pages": None, "rfp_name": "", "rfp_cls": "UNKNOWN", "authorized": False,
                 "admin_ok": not os.getenv("ADMIN_PIN") and not settings.AUTH_REQUIRED, "t0": {},
                 "user": None, "role": "admin" if not settings.AUTH_REQUIRED else "viewer"}.items():
        st.session_state.setdefault(k, v)


def login_gate():
    """With AUTH_REQUIRED=true nothing is shown until the user signs in (local accounts, see modules/auth.py)."""
    if not settings.AUTH_REQUIRED or st.session_state.user:
        return
    from modules import auth
    st.title("Sign in")
    if auth.user_count() == 0:
        st.error("No users exist yet. Create one in the terminal:  python scripts/create_user.py <name> admin")
        st.stop()
    with st.form("login"):
        u = st.text_input("Username")
        p = st.text_input("Password", type="password")
        go = st.form_submit_button("Sign in", type="primary")
    if go:
        res = auth.authenticate(u.strip(), p)
        if res:
            st.session_state.user, st.session_state.role = res["username"], res["role"]
            st.session_state.admin_ok = res["role"] == "admin"
            st.rerun()
        st.error("Sign-in failed (wrong credentials, or the account is temporarily locked).")
    st.stop()


def reviewer_name() -> str:
    return st.session_state.user or ""


def can_see_confidential() -> bool:
    from modules import auth
    return (not settings.AUTH_REQUIRED) or auth.can(st.session_state.role, "confidential_evidence")


def mode_label() -> str:
    return "External LLM via gateway (MOCK/PUBLIC only)" if LLMGateway().enabled else "Offline - local deterministic"


def sidebar():
    with st.sidebar:
        st.divider()
        st.caption("Processing mode")
        st.write(mode_label())
        was = st.session_state.authorized
        if was and time.time() - st.session_state.get("auth_at", 0) > AUTH_TTL_S:
            st.session_state.authorized = was = False
            db.record_audit("authorized_mode", "", "CONFIDENTIAL_INTERNAL", "EXPIRED")
            st.info("Authorized reviewer mode expired; switch it on again.")
        want = st.toggle("Authorized local reviewer", value=st.session_state.authorized, key="auth_toggle",
                         help="Allows confidential evidence to be shown on THIS screen only. It is never sent to an external LLM. "
                              f"Expires after {AUTH_TTL_S // 60} minutes.")
        if want and not was and not can_see_confidential():
            st.error("Your role does not allow access to confidential evidence.")
            want = False
        if want and not was and os.getenv("ADMIN_PIN") and not st.session_state.admin_ok and not settings.AUTH_REQUIRED:
            st.error("Enter the Admin PIN below to enable authorized mode.")
            want = False
        if want != was:
            st.session_state.auth_at = time.time()
            db.record_audit("authorized_mode", "", "CONFIDENTIAL_INTERNAL", "ON" if want else "OFF")
        st.session_state.authorized = want
        if st.session_state.authorized:
            st.warning("Confidential evidence may be visible. Do not screenshot or share this screen.", icon=":material/lock:")
        if os.getenv("ADMIN_PIN") and not st.session_state.admin_ok:
            pin = st.text_input("Admin PIN", type="password")
            if pin and pin == os.getenv("ADMIN_PIN"):
                st.session_state.admin_ok = True
                st.rerun()
        if st.session_state.user:
            st.caption(f"Signed in as {st.session_state.user} ({st.session_state.role})")
            if st.button("Sign out"):
                db.record_audit("logout", "", "", "OK", user=st.session_state.user)
                for k in ("user", "authorized", "admin_ok"):
                    st.session_state[k] = None if k == "user" else False
                st.session_state.role = "viewer"
                st.rerun()
        st.caption("Team: " + ", ".join(settings.TEAM))


def runs() -> list[Run]:
    with db.session() as s:
        return s.query(Run).order_by(Run.created_at.desc()).all()


def require_run() -> str:
    rid = st.session_state.run_id
    if not rid:
        st.info("No run yet. Go to **New RFP** to upload an RFP or use the sample ABC Manufacturing RFP.", icon=":material/info:")
        st.stop()
    return rid


def run_picker(key: str, label="Run") -> str:
    rs = runs()
    if not rs:
        require_run()
    ids = [r.run_id for r in rs]
    default = ids.index(st.session_state.run_id) if st.session_state.run_id in ids else 0
    names = {r.run_id: f"{r.run_id} - {r.rfp_name} ({'feedback applied' if r.feedback_applied else 'no feedback'})" for r in rs}
    return st.selectbox(label, ids, index=default, format_func=names.get, key=key)


def render_section(section: dict):
    if section.get("warning"):
        st.warning(section["warning"])
    st.caption(f"Generation mode: {section.get('mode', '-')}  |  guidance rules applied: {len(section.get('guidance_applied', []))}")
    for b in section["blocks"]:
        with st.expander(b["heading"], expanded=not b["heading"].startswith(("10.", "13."))):
            body = b["body"]
            if isinstance(body, list):
                for x in body:
                    st.markdown(f"- {x}")
            else:
                st.write(body)
            if b.get("table"):
                st.dataframe(b["table"], hide_index=True, alt=f"Table for {b['heading']}")
            if b.get("citations") and not b["heading"].startswith(("10.", "13.")):
                st.caption("Sources: " + "; ".join(f"{c['document']} p.{c['page']}" for c in b["citations"]))


def start_timer(key: str):
    st.session_state.t0.setdefault(key, time.time())


def elapsed(key: str) -> float:
    return round(time.time() - st.session_state.t0.get(key, time.time()), 1)
