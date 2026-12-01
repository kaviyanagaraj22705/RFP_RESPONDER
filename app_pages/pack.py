from pathlib import Path

import streamlit as st

import ui_common as ui
from modules import compliance_matrix as cm
from modules import customer_response as cr
from modules import feedback_manager as fm
from modules import response_exporter as rex
from utils import helpers as h

st.title("Final response pack")
st.caption("The customer-facing PDF contains only the approved answers to the customer's requirements, plus the clarifications "
           "we need. No internal analysis is included.")
rid = ui.run_picker("pack_run")
pr = cr.progress(rid, len(cm.load_rows(rid)))
c = st.columns(3)
c[0].metric("Approved answers", f"{pr['approved']} / {pr['total']}")
c[1].metric("Drafts (not included)", pr["drafts"])
c[2].metric("Not started (listed as follow-up)", pr["total"] - pr["approved"] - pr["drafts"])

name_default = h.load_profile()["name"] if st.session_state.rfp_name == ui.SAMPLE_RFP.name else ""
customer = st.text_input("Customer name (shown on the cover)", value=name_default)
opts = cr.get_pack_options(rid)
with st.expander("Cover letter and optional sections (your own text; nothing is invented by the app)"):
    st.caption("Leave a box empty to use the neutral default (cover letter, next steps) or to omit the section (key message, assumptions, about us). "
               "The same checks apply as for answers: no absolute claims, IDs or text copied from the company documents.")
    with st.form("pack_opts"):
        v = {}
        c1, c2, c3 = st.columns(3)
        v["contact_name"] = c1.text_input("Your name", opts.get("contact_name", ""))
        v["contact_title"] = c2.text_input("Title", opts.get("contact_title", ""))
        v["contact_info"] = c3.text_input("E-mail / phone", opts.get("contact_info", ""))
        v["cover_letter"] = st.text_area("Cover letter", opts.get("cover_letter", ""), height=120)
        v["key_message"] = st.text_area("Key message for the executive summary (why this response fits their needs)",
                                        opts.get("key_message", ""), height=90)
        v["assumptions"] = st.text_area("Additional assumptions and dependencies (one per line)", opts.get("assumptions", ""), height=80)
        v["next_steps"] = st.text_area("Next steps (one per line)", opts.get("next_steps", ""), height=80)
        v["about_us"] = st.text_area("About your company (credentials, team, references: only what you can support)",
                                     opts.get("about_us", ""), height=100)
        if st.form_submit_button("Save pack text"):
            try:
                cr.save_pack_options(rid, v)
                st.success("Saved.")
                st.rerun()
            except cr.ResponseError as e:
                st.error(str(e))
if pr["approved"] == 0:
    st.warning("No approved answers yet. Write and approve answers on the **Customer response** page.")
if st.button("Generate customer response PDF", type="primary", icon=":material/picture_as_pdf:", disabled=pr["approved"] == 0):
    try:
        path = rex.build_customer_pdf(rid, customer)
        st.session_state["pack_pdf"] = str(path)
        st.success(f"Created {path.name}")
    except rex.ExportBlockedError as e:
        st.error(str(e))
p = st.session_state.get("pack_pdf")
if p and Path(p).exists():
    st.download_button("Download customer response PDF", Path(p).read_bytes(), file_name=Path(p).name, mime="application/pdf",
                       icon=":material/download:")

with st.expander("Internal review pack (not for the customer)"):
    st.caption("Full internal record: compliance matrix, approval status and the fit assessment (statuses only). "
               "Contains internal analysis; do not send to the customer.")
    inc = st.checkbox("Include internal fit assessment (statuses only, no passages)", value=False,
                      disabled=not st.session_state.authorized)
    if st.button("Generate internal Word pack"):
        try:
            ip = rex.build_pack(rid, include_internal_fit=inc)
            st.session_state["pack_path"] = str(ip)
            st.success(f"Created {ip.name}")
        except rex.ExportBlockedError as e:
            st.error(str(e))
    ipath = st.session_state.get("pack_path")
    if ipath and Path(ipath).exists():
        st.download_button("Download internal Word pack", Path(ipath).read_bytes(), file_name=Path(ipath).name,
                           mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
