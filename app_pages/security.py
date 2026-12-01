import tempfile
from pathlib import Path

import streamlit as st

from config import settings
from modules import document_reader as dr
from modules import offering_fit_analyzer as ofa
from modules import secure_document_processor as sdp
from utils import security_utils as su

st.title("Document security")
if not st.session_state.admin_ok:
    st.error("Administrator PIN required (sidebar).")
    st.stop()

st.info("Confidential ITR documents are processed **locally only**: PyMuPDF extraction, local embeddings, local FAISS index. "
        "They are never sent to an external LLM or embedding API. Deleting here does not remove backups, Git history or cloud copies. "
        "Use BitLocker or company-approved disk encryption.", icon=":material/shield:")

st.subheader("Recommended: register from the protected folder (no browser upload)")
st.write("1. In Windows Explorer, copy your file into this folder:")
st.code(str(settings.ORIGINAL_DOCS_DIR))
st.write("2. Refresh, pick the file below (only the file name is shown), choose the category, and register.")
pending = sdp.unregistered_files()
if pending:
    with st.form("register_in_place"):
        pick = st.selectbox("File in protected folder", [p.name for p in pending])
        cat2 = st.selectbox("Document category", sdp.CONF_CATEGORIES, key="cat_ip")
        go = st.form_submit_button("Register and process locally", type="primary")
    if go:
        try:
            did = sdp.register_document(settings.ORIGINAL_DOCS_DIR / pick, cat2, su.Classification.CONFIDENTIAL_INTERNAL,
                                        display_name=cat2 + " document")
            r = sdp.process_document(did)
            st.success(f"Registered {did}: {r['pages']} pages, {r['chunks']} chunks indexed. File renamed to {did}.")
            st.rerun()
        except Exception as e:  # noqa: BLE001
            st.error(f"Failed: {type(e).__name__}: {e}")
else:
    st.caption("No unregistered PDF/DOCX files found in the protected folder yet.")

with st.expander("Alternative: browser upload (still local, goes only to this machine)"):
    st.caption("Streamlit runs on localhost; the file is not sent to the internet. Prefer the folder method above if you can.")
with st.form("register", clear_on_submit=True):
    f = st.file_uploader("ITR document (PDF/DOCX)", type=["pdf", "docx"])
    c1, c2 = st.columns(2)
    cat = c1.selectbox("Document category", sdp.CONF_CATEGORIES)
    c2.text_input("Classification", "CONFIDENTIAL_INTERNAL", disabled=True)
    process_now = st.checkbox("Process locally after registering", value=True)
    ok = st.form_submit_button("Register", type="primary")
if ok and f:
    try:
        dr.validate_upload(f.name, f.getvalue())
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td) / f"upload{Path(f.name).suffix.lower()}"
            tmp.write_bytes(f.getvalue())
            did = sdp.register_document(tmp, cat, su.Classification.CONFIDENTIAL_INTERNAL, display_name=cat + " document")
        st.success(f"Registered {did} (original stored in protected folder).")
        if process_now:
            with st.spinner("Processing locally..."):
                r = sdp.process_document(did)
            st.success(f"Indexed: {r['pages']} pages, {r['chunks']} chunks.")
    except Exception as e:  # noqa: BLE001
        st.error(f"Registration failed: {type(e).__name__}: {e}")

st.subheader("Registered documents")
docs = sdp.list_documents()
if not docs:
    st.caption("None yet.")
for d in docs:
    st_ = sdp.storage_status(d.doc_id)
    with st.container(border=True):
        top = st.columns([3, 2, 2, 2])
        top[0].markdown(f"**{d.doc_id}** - {d.category}")
        top[1].badge(d.classification, color="red" if "CONF" in d.classification else "green")
        top[2].badge(d.status, color="green" if d.status == "INDEXED" else "orange")
        top[3].badge("LLM eligible" if st_.get("llm_eligible") else "LLM blocked", color="green" if st_.get("llm_eligible") else "red")
        st.caption(f"Store {d.store} | original stored locally: {st_.get('original_stored_locally')} | extracted text stored: "
                   f"{st_.get('extracted_text_stored_locally')} | vectors: {st_.get('vectors')} | pages: {d.page_count} | "
                   f"last processed: {d.processed_at or '-'}")
        if d.status == "DELETED":
            continue
        b = st.columns(4)
        if b[0].button("Process", key=f"p_{d.doc_id}", disabled=d.store != "B"):
            try:
                sdp.process_document(d.doc_id)
                st.rerun()
            except Exception as e:  # noqa: BLE001
                st.error(f"Failed: {type(e).__name__}")
        if b[1].button("Rebuild index", key=f"r_{d.doc_id}", disabled=d.store != "B"):
            try:
                sdp.rebuild_index(d.doc_id)
                st.rerun()
            except Exception as e:  # noqa: BLE001
                st.error(f"Failed: {type(e).__name__}")
        with b[2].popover("Delete", icon=":material/delete:"):
            st.write("Deletes original, extracted text, vectors and fingerprints.")
            if st.checkbox("I confirm deletion", key=f"c_{d.doc_id}") and st.button("Delete permanently", key=f"d_{d.doc_id}"):
                res = sdp.delete_document(d.doc_id)
                st.success(f"Removed {res['vectors_removed']} vectors and {res['files_removed']} files. {res['note']}")
                st.rerun()

st.subheader("Folder protection")
st.code(str(settings.PRIVATE_DIR))
if st.button("Restrict private_data to current Windows user"):
    st.write("Result:", su.restrict_folder_permissions(settings.PRIVATE_DIR))

with st.expander("Expected offering schema (admin-validated entries only)"):
    st.caption("Empty by default. No company information is pre-filled; enter only validated facts from the source documents.")
    off = st.selectbox("Offering", ["ITRShift", "ITRTransform"])
    sch = ofa.load_schema(off)
    st.write(f"{len(sch['entries'])} entries")
    with st.form("schema"):
        vals = {k: st.text_input(k) for k in ofa.SCHEMA_FIELDS}
        if st.form_submit_button("Add entry"):
            for k in ("capabilities", "technical_components", "use_cases", "inputs", "outputs", "limitations"):
                vals[k] = [x.strip() for x in vals[k].split(";") if x.strip()]
            ofa.save_schema_entry(off, vals)
            st.success("Saved to the protected metadata folder.")
