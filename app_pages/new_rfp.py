import streamlit as st

import ui_common as ui
from modules import document_reader as dr
from modules import input_scanner
from modules import pipeline as pl
from modules.document_classifier import classify_path, classify_upload
from utils.security_utils import Classification as C

st.title("New RFP")
st.caption("Upload a fictional (MOCK) RFP, or use the bundled sample. PDF or DOCX, up to 15 MB.")

left, right = st.columns([3, 2])
with left:
    up = st.file_uploader("RFP file", type=["pdf", "docx"])
    declared = st.checkbox("This RFP is fictional / mock data", value=True,
                           help="Uncertain documents stay UNKNOWN and are blocked from the external LLM.")
with right:
    st.write("")
    use_sample = st.button("Use sample ABC Manufacturing RFP", icon=":material/description:")

if use_sample:
    pages = dr.read_path(ui.SAMPLE_RFP)
    st.session_state.update(rfp_pages=pages, rfp_name=ui.SAMPLE_RFP.name, rfp_cls=classify_path(ui.SAMPLE_RFP).value)
elif up is not None:
    try:
        data = up.getvalue()
        ext = dr.validate_upload(up.name, data)
        pages = dr.read_bytes(data, ext)
        st.session_state.update(rfp_pages=pages, rfp_name=up.name, rfp_cls=classify_upload(up.name, declared).value)
    except dr.InvalidDocumentError as e:
        st.error(str(e))
        st.stop()

pages = st.session_state.rfp_pages
if not pages:
    st.stop()

scan = input_scanner.scan_pages(pages)
cls = input_scanner.resolve_classification(st.session_state.rfp_cls, scan).value
st.session_state.rfp_cls = cls
for w in scan.warnings():
    st.warning(w, icon=":material/shield:")
if scan.clean:
    st.caption(":material/verified_user: Input scan: no secrets, personal data, confidentiality markings or confidential-document matches found.")
c = st.columns(4)
c[0].metric("Filename", st.session_state.rfp_name)
c[1].metric("Pages", len(pages))
c[2].metric("Classification", cls)
c[3].metric("Status", "Ready")
if cls == "UNKNOWN":
    st.warning("Classification is UNKNOWN: treated as confidential. Nothing will be sent to an external LLM.")
with st.expander("Extracted text preview"):
    st.text("\n\n".join(f"--- page {p.number} ---\n{p.text[:600]}" for p in pages[:3]))

apply_fb = st.checkbox("Apply feedback from earlier reviews (second-run mode)", value=False)
if st.button("Analyze RFP and draft sections", type="primary", icon=":material/play_arrow:"):
    with st.status("Running pipeline...", expanded=True) as status:
        import time
        t0 = time.time()
        parent = st.session_state.run_id if apply_fb else ""
        res = pl.run_pipeline(pages, st.session_state.rfp_name, cls, apply_feedback=apply_fb, parent_run_id=parent,
                              progress=lambda m: st.write(f"{m}  ({time.time() - t0:.0f}s)"))
        st.session_state.run_id = res["run_id"]
        status.update(label=f"Done in {time.time() - t0:.0f}s - run {res['run_id']}: {res['requirements']} requirements",
                      state="complete")
    if res["extraction"]["warning"]:
        st.warning(res["extraction"]["warning"])
    st.success("Open **Requirement analysis** or the section pages from the sidebar.")
