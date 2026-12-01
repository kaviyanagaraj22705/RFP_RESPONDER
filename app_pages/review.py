import streamlit as st

import ui_common as ui
from modules import feedback_manager as fm
from modules import pipeline as pl
from utils import helpers as h
from utils.citation_utils import section_text

st.title("Human review")
st.caption("Only explicitly accepted (or reviewer-edited) sections are approved. Edit and reject require a reason.")
rid = ui.require_run()
if ui.reviewer_name():
    reviewer = ui.reviewer_name()
    st.caption(f"Reviewing as **{reviewer}**")
else:
    reviewer = st.text_input("Reviewer name", key="reviewer_name",
                             help="Recorded with each decision. Use a different person for run 1 and run 2 when you time them.")

for key, label in fm.SECTIONS.items():
    sec = h.load_section(rid, key)
    if not sec:
        continue
    if key == "offering_fit":
        text = pl.fit_text(sec["content"])
        if not st.session_state.authorized:
            with st.container(border=True):
                st.subheader(label)
                st.error("Confidential-derived section. Enable 'Authorized local reviewer' to review.", icon=":material/lock:")
            continue
    else:
        text = section_text(sec["content"])
    ui.start_timer(f"{rid}:{key}")
    with st.container(border=True):
        st.subheader(label)
        st.badge(sec["status"], color="green" if sec["status"] in ("Accepted", "Edited") else "red" if sec["status"] == "Rejected" else "orange")
        with st.expander("Generated answer", expanded=False):
            st.text(text)
        with st.form(f"rev_{key}"):
            decision = st.segmented_control("Decision", ["ACCEPT", "EDIT", "REJECT"], default="ACCEPT", key=f"dec_{key}")
            edited = st.text_area("Edited answer (used when EDIT)", value=text, height=200, key=f"ed_{key}")
            reason = st.text_input("Reviewer reason (required for EDIT / REJECT)", key=f"rs_{key}")
            st.caption("Your reason above stays local (it may mention confidential material). To let the AI model learn from this "
                       "review, write a separate GENERAL rule below, in your own words, with no document wording, "
                       "product details, customer names or IDs.")
            note = st.text_area("General guidance for future runs (optional, sanitized)", key=f"sn_{key}", max_chars=400,
                                placeholder="e.g. Do not call a match Relevant on a single weak passage; always list evidence gaps.")
            confirmed = st.checkbox("I confirm this guidance contains no confidential content and may be sent to the AI model",
                                    key=f"sc_{key}")
            go = st.form_submit_button("Submit review", type="primary")
        if go and not reviewer.strip():
            st.error("Enter the reviewer name above.")
            go = False
        if go:
            try:
                refs = [c for c in sec["references"] if "document" in c]
                fm.record_review(rid, key, decision, reason, text, edited if decision == "EDIT" else "", refs,
                                 review_seconds=ui.elapsed(f"{rid}:{key}"), sanitized_note=note, sanitized_confirmed=confirmed,
                                 reviewer=reviewer)
                st.session_state.t0.pop(f"{rid}:{key}", None)
                st.success(f"{decision} recorded.")
                st.rerun()
            except (ValueError, fm.UnsafeNoteError) as e:
                st.error(str(e))
