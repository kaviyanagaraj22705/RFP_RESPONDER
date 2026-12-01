import json

import streamlit as st

import ui_common as ui
from config import settings
from modules import compliance_matrix as cm
from modules import evaluation as ev

st.title("Evaluation")
st.caption("Measured values only. Anything not measured is shown as 'Not measured'. No confidential content is read or displayed here.")
rid = ui.run_picker("eval_run")

gt_path = settings.MOCK_DATA_DIR / "rfp_ground_truth.json"
gt = json.loads(gt_path.read_text()) if gt_path.exists() else None
rows = cm.load_rows(rid)
use_gt = bool(gt) and len(rows) == len(gt)
m = ev.evaluate_run(rid, gt if use_gt else None, rows if use_gt else None)

c = st.columns(4)
c[0].metric("Extraction recall", m["extraction_recall"])
c[1].metric("Classification correctness", m["classification_correctness"])
c[2].metric("Evidence citation validity", m["evidence_citation_validity"])
c[3].metric("Unsupported claims", m["unsupported_claim_count"])
c = st.columns(4)
c[0].metric("Fit evidence coverage", m["fit_evidence"]["coverage"])
c[1].metric("Human acceptance rate", m["human_acceptance_rate"])
c[2].metric("Sections edited / edit size", f"{m['sections_edited']} / {m['edit_size_chars']} chars")
c[3].metric("Guideline check failures", m["guideline_failures"])

st.write("Fit status counts:", m["fit_status_counts"])
fe = m["fit_evidence"]
st.caption(f"Fit evidence: coverage = mapped requirements with at least one local evidence passage ({fe['mapped_requirements']} mapped). "
           f"Consultant confirmation rate = {fe['confirmation_rate']} ({fe.get('confirmed', 0)} confirmed of {fe['validated']} validated "
           "on the Offering fit page).")
st.subheader("Time: manual vs AI-assisted")
st.write(f"Generation time: **{m['generation_seconds']} s**; consultant review time: **{m['consultant_review_seconds']} s**")
with st.form("manual"):
    mins = st.number_input("Manual time to assess offering fit for this RFP (minutes), measured by a consultant", 0.0, 600.0, 0.0, 1.0)
    if st.form_submit_button("Record manual time") and mins > 0:
        ev.record_manual_time(rid, mins * 60)
        st.rerun()
st.write(f"Manual: **{m['manual_drafting_seconds']}** s | AI-assisted: **{m['ai_assisted_seconds']}** s | saved: **{m['time_saved_pct']}** %")
st.caption("Use a different person for each timed run so the second is not faster from familiarity.")

with st.expander("Guideline checks (rules derived from reviewer feedback)"):
    for k, checks in m["guideline_checks"].items():
        st.markdown(f"**{k}**")
        for ck in checks:
            st.markdown(f"- {':green[PASS]' if ck['passed'] else ':red[FAIL]'} {ck['rule']}")

st.subheader("Run 1 vs run 2 (feedback improvement)")
st.info("Demo protocol: (1) reviewer A reviews run 1 (edit or reject with reasons, add a general guidance note); "
        "(2) run again with *Apply feedback*; (3) reviewer B, a different person, reviews run 2; (4) compare below. "
        "Only real reviews count toward 'fewer edits'.", icon=":material/rule:")
ids = [r.run_id for r in ui.runs()]
if len(ids) >= 2:
    a_ = st.selectbox("Run 1 (before feedback)", ids, index=min(1, len(ids) - 1))
    b_ = st.selectbox("Run 2 (after feedback)", ids, index=0)
    if st.button("Compare runs"):
        cmp_ = ev.compare_runs(a_, b_)
        st.write("**Real edit comparison:**", cmp_["real_edit_comparison"])
        for w in cmp_["warnings"]:
            st.warning(w)
        st.dataframe([{"Run": n, "Reviewer(s)": ", ".join(cmp_[k]["reviewers"]) or "-", "Decisions": ", ".join(cmp_[k]["decisions"]) or "-",
                       "Edited characters": cmp_[k]["edit_size_chars"], "Review seconds": cmp_[k]["review_seconds"],
                       "Rule-check failures (proxy)": cmp_[k]["guideline_failure_count"]}
                      for n, k in (("Run 1", "run1"), ("Run 2", "run2"))], hide_index=True, alt="Run comparison")
else:
    st.info("Create a second run with feedback to compare.")
