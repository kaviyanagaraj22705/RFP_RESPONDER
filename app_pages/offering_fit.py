import streamlit as st

import ui_common as ui
from modules import offering_fit_analyzer as ofa
from modules import compliance_matrix as cm
from utils import helpers as h

st.title("Offering fit")
st.caption("ITRShift / ITRTransform fit is assessed **locally** with deterministic evidence rules. "
           "Nothing on this page is sent to an external LLM.")
rid = ui.require_run()
sec = h.load_section(rid, "offering_fit")
if not sec:
    st.info("No fit analysis for this run.")
    st.stop()
if not st.session_state.authorized:
    st.error("This page contains internal assessments derived from confidential documents. "
             "Enable 'Authorized local reviewer' in the sidebar.", icon=":material/lock:")
    st.stop()

content = sec["content"]
rows = {r["Requirement ID"]: r for r in cm.load_rows(rid)}
summ = content["summary"]
c = st.columns(2)
for col, off in zip(c, ("ITRShift", "ITRTransform")):
    s = summ[off]
    col.metric(off, f"{s['Relevant']} relevant / {s['Partially Relevant']} partial", f"{s['Not Established']} not established",
               delta_color="off")
st.caption(f"{summ['Not Relevant']} requirement(s) not mapped to an offering.")

f1, f2 = st.columns(2)
status = f1.segmented_control("Status", ["Relevant", "Partially Relevant", "Not Established", "Not Relevant"],
                              selection_mode="multi", default=["Relevant", "Partially Relevant", "Not Established"])
off = f2.segmented_control("Offering", ["ITRShift", "ITRTransform"], selection_mode="multi", default=["ITRShift", "ITRTransform"])
res = [r for r in content["results"] if r["status"] in (status or []) and (r["offering"] in (off or []) or r["offering"] == "-")]
st.dataframe([{"Req": r["req_id"], "Offering": r["offering"], "Status": r["status"], "Capability": r["capability"],
               "Evidence": "; ".join(f"{e['document']} p.{e['page']}" for e in r["evidence"][:2]),
               "Consultant review": r["consultant_review"], "Reviewer": r.get("reviewer", {}).get("verdict", "")} for r in res],
             hide_index=True, alt="Offering fit results")

st.subheader("Evidence and validation")
ids = [r["req_id"] for r in res if r["offering"] != "-"]
if ids:
    sel = st.selectbox("Requirement", ids)
    r = next(x for x in res if x["req_id"] == sel)
    st.write(f"**{r['status']}** - {r['reasoning']}")
    if r["missing_evidence"]:
        st.caption("Requirement terms without supporting evidence: " + ", ".join(r["missing_evidence"]))
    if r["consultant_review"]:
        st.warning("Local evidence is insufficient to establish suitability - consultant review requested.")
    with st.expander("Show protected evidence passages (local only)"):
        passages = ofa.evidence_passages(r["offering"], rows[sel]["Requirement"])
        if not passages:
            st.write("No indexed evidence.")
        for p in passages:
            st.markdown(f"**{p['document']}**, page {p['page']} (score {p['score']})")
            st.write(p["text"])
    with st.form(f"val_{sel}"):
        verdict = st.segmented_control("Consultant verdict", ["Confirmed", "Overridden", "Needs more evidence"], default="Needs more evidence")
        note = st.text_input("Note")
        if st.form_submit_button("Save validation"):
            ofa.set_reviewer_validation(rid, sel, verdict, note)
            st.success("Saved.")
            st.rerun()
