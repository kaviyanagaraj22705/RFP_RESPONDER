import json

import streamlit as st

import ui_common as ui
from config import settings
from modules import compliance_matrix as cm
from modules import requirement_extractor as rx

st.title("Requirement analysis")
rid = ui.require_run()
rows = cm.load_rows(rid)
sm = cm.summary(rid)
c = st.columns(4)
c[0].metric("Requirements", sm["total"])
c[1].metric("Clear", sm["clear"])
c[2].metric("Unclear", sm["unclear"])
c[3].metric("Incomplete", sm["incomplete"])

with st.container(horizontal=True, vertical_alignment="bottom"):
    q = st.text_input("Search", placeholder="e.g. Salesforce")
    cat = st.selectbox("Category", [""] + rx.CATEGORIES, format_func=lambda x: x or "All")
    pri = st.selectbox("Priority", ["", "Must", "Should", "Could"], format_func=lambda x: x or "All")
    cla = st.selectbox("Clarity", ["", "Clear", "Unclear", "Incomplete"], format_func=lambda x: x or "All")
    sta = st.selectbox("Review status", [""] + cm.REVIEW_STATUSES, format_func=lambda x: x or "All")

view = cm.filter_rows(rows, q, cat, pri, cla, sta)
cols = cm.COLUMNS
edited = st.data_editor(
    [{k: r[k] for k in cols} for r in view], hide_index=True, key=f"matrix_{rid}_{len(view)}", num_rows="fixed",
    disabled=["Requirement ID", "Requirement", "Missing information", "Source page"],
    column_config={"Category": st.column_config.SelectboxColumn(options=rx.CATEGORIES),
                   "Priority": st.column_config.SelectboxColumn(options=["Must", "Should", "Could"]),
                   "Clarity": st.column_config.SelectboxColumn(options=["Clear", "Unclear", "Incomplete"]),
                   "Review status": st.column_config.SelectboxColumn(options=cm.REVIEW_STATUSES)},
    alt="Compliance matrix")

c1, c2 = st.columns(2)
if c1.button("Save edits", type="primary", icon=":material/save:"):
    by = {r["Requirement ID"]: r for r in view}
    n = 0
    for e in edited:
        o = by[e["Requirement ID"]]
        diff = {}
        for src, dst in (("Category", "category"), ("Priority", "priority"), ("Clarity", "clarity"), ("Review status", "review_status")):
            if e[src] != o[src]:
                diff[dst] = e[src]
        if diff:
            cm.update_row(rid, e["Requirement ID"], **diff)
            n += 1
    st.success(f"Saved {n} edited requirement(s).")
    st.rerun()
c2.download_button("Download CSV", cm.to_csv(view), file_name=f"compliance_matrix_{rid}.csv", mime="text/csv",
                   icon=":material/download:")

gt_path = settings.MOCK_DATA_DIR / "rfp_ground_truth.json"
if gt_path.exists() and st.session_state.rfp_name == ui.SAMPLE_RFP.name:
    with st.expander("Extraction accuracy vs. ground truth (sample RFP only)"):
        gt = json.loads(gt_path.read_text())
        by = {r["Requirement ID"]: r for r in rows}
        n = len(gt)
        st.write({"recall": sum(t["requirement_id"] in by for t in gt) / n,
                  "category accuracy": sum(by.get(t["requirement_id"], {}).get("Category") == t["category"] for t in gt) / n,
                  "clarity accuracy": sum(by.get(t["requirement_id"], {}).get("Clarity") == t["clarity"] for t in gt) / n})
        st.caption("Rules were tuned on this synthetic RFP; accuracy on other RFPs is not claimed.")
