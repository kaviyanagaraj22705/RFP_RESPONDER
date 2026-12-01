import streamlit as st

import ui_common as ui
from database import db_manager as db
from database.models import RequirementRow, SectionRow
from modules import customer_response as cr

st.title("SAP RFP Responder")
st.caption("Customer-specific SAP solution drafting - IT Resonance intern hackathon prototype")

if st.button("New RFP", type="primary", icon=":material/add:"):
    st.switch_page("app_pages/new_rfp.py")

rid = st.session_state.run_id
with db.session() as s:
    total = s.query(RequirementRow).filter_by(run_id=rid).count() if rid else 0
    secs = s.query(SectionRow).filter_by(run_id=rid).all() if rid else []
approved = sum(x.status in ("Accepted", "Edited") for x in secs)
pending = sum(x.status == "Pending" for x in secs)

c = st.columns(4)
c[0].metric("Total requirements", total)
c[1].metric("Customer answers approved", f"{cr.progress(rid, total)['approved'] if rid else 0} / {total}")
c[2].metric("Pending reviews", pending)
c[3].metric("Processing mode", "Offline" if "Offline" in ui.mode_label() else "LLM gateway")

st.caption("New here? Open **How to use** in the sidebar for a step-by-step guide.")

st.subheader("Recent runs")
rs = ui.runs()[:8]
if rs:
    st.dataframe([{"Run": r.run_id, "RFP": r.rfp_name, "Class": r.rfp_classification, "Mode": r.mode,
                   "Feedback applied": r.feedback_applied, "Created": r.created_at.strftime("%Y-%m-%d %H:%M")} for r in rs],
                 hide_index=True, alt="Recent runs")
else:
    st.info("No runs yet.")
