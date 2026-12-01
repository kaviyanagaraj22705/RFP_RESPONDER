import streamlit as st

from modules import knowledge_retriever as kr
from modules import secure_document_processor as sdp
from modules.secure_vector_store import SecureVectorStore
import ui_common as ui

st.title("Knowledge base")
a, b = st.tabs(["Store A - public / mock", "Store B - confidential (local only)"])

with a:
    st.caption("Public SAP references and fictional/synthetic data only.")
    docs = sdp.list_documents("A")
    st.dataframe([{"Document": d.name, "Category": d.category, "Class": d.classification, "Pages": d.page_count,
                   "Chunks": d.chunk_count, "Status": d.status, "Source": d.source_url} for d in docs],
                 hide_index=True, alt="Store A documents")
    if st.button("Re-seed public knowledge", icon=":material/refresh:"):
        st.success(f"Indexed {sdp.seed_public_knowledge()} new document(s).")
    st.subheader("Test retrieval")
    q = st.text_input("Query", "How is Business Partner / CVI handled in S/4HANA conversion?", key="qa")
    if q:
        for r in kr.retrieve_public(q, 3, {"Public SAP reference"}):
            with st.container(border=True):
                st.markdown(f"**{r['document']}**, p.{r['page']} - {r['category']} - score {r['score']} - `{r['classification']}`")
                st.write(r["text"][:500])

with b:
    st.caption("Metadata only is shown here. Passages are visible solely to an authorized local reviewer.")
    docs = sdp.list_documents("B")
    st.dataframe([{"Document ID": d.doc_id, "Category": d.category, "Class": d.classification, "Pages": d.page_count,
                   "Chunks": d.chunk_count, "Status": d.status} for d in docs], hide_index=True, alt="Store B documents")
    if not docs:
        st.info("No confidential documents registered. Use **Document security** to register ITRShift / ITRTransform files.")
    q = st.text_input("Local evidence query", key="qb")
    if q:
        if not st.session_state.authorized:
            st.error("Enable 'Authorized local reviewer' in the sidebar to view confidential evidence.")
        else:
            st.warning("CONFIDENTIAL_INTERNAL - local display only.", icon=":material/lock:")
            for r in kr.retrieve_confidential(q, 3, authorized_local_reviewer=True):
                with st.container(border=True):
                    st.markdown(f"**{r['document']}**, p.{r['page']} - score {r['score']} - `{r['classification']}`")
                    st.write(r["text"][:500])
