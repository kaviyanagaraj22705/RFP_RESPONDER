import streamlit as st

import ui_common as ui
from modules import feedback_manager as fm
from modules import pipeline as pl
from modules import document_reader as dr

st.title("Feedback history")
st.caption("Reviewer reasons and accepted/edited synthetic examples guide the next generation. This is guidance, not model fine-tuning. "
           "Rejected answers are never treated as correct. Confidential feedback is hidden and never sent to an LLM.")
hist = fm.feedback_history()
st.dataframe(hist, hide_index=True, alt="Feedback history")

st.subheader("Guidance that would be applied now")
for key, label in fm.SECTIONS.items():
    g = fm.get_guidance(key)
    with st.expander(f"{label} - {len(g['rules'])} rule(s)"):
        for r in g["rules"]:
            st.markdown(f"- {r}")
        if not g["rules"]:
            st.write("No guidance yet.")

st.subheader("AI-assisted feedback")
from config import settings
from modules.llm_gateway import LLMGateway
gw = LLMGateway()
on = gw.enabled and settings.AI_FEEDBACK_ENABLED
st.badge("AI feedback ON" if on else "AI feedback OFF", color="green" if on else "orange")
st.caption("When on, only reviewer-approved sanitized guidance lines (below) are sent to the AI model through the gateway, which blocks anything "
           "classified confidential or matching your ITR documents. The model returns consolidated rules and behaviour flags that make the "
           "next local fit run stricter. It never sees requirements, evidence or document text. To enable: set LLM_ENABLED=true, "
           "AI_FEEDBACK_ENABLED=true and LLM_API_KEY in .env, then restart.")
payload = fm.ai_payload("offering_fit")
with st.expander(f"Exactly what would be sent to the AI model ({len(payload)} line(s))"):
    for it in payload:
        st.markdown(f"- `{it.classification.value}` {it.text}")
    if not payload:
        st.write("Nothing yet.")
if st.button("Test AI consolidation now", disabled=not on or not payload):
    g = fm.get_guidance("offering_fit", use_ai=True)
    st.write("Source:", g["source"])
    if g.get("ai_note"):
        st.warning(g["ai_note"])
    for r in g["rules"]:
        st.markdown(f"- {r}")
    st.write("Flags:", g["flags"])

st.subheader("Second run with feedback")
if st.session_state.rfp_pages is None:
    st.info("Load an RFP on the **New RFP** page first (the RFP is kept in memory for this session only).")
elif st.button("Re-generate with feedback guidance", type="primary", icon=":material/replay:"):
    with st.spinner("Generating run 2..."):
        res = pl.run_pipeline(st.session_state.rfp_pages, st.session_state.rfp_name, st.session_state.rfp_cls,
                              apply_feedback=True, parent_run_id=st.session_state.run_id)
    st.session_state.run_id = res["run_id"]
    st.success(f"Run {res['run_id']} created with feedback applied. Compare runs on the Evaluation page.")
