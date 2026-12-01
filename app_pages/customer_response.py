import streamlit as st

import ui_common as ui
from modules import compliance_matrix as cm
from modules import customer_response as cr
from modules import offering_fit_analyzer as ofa
from utils import helpers as h

st.title("Customer response")
st.caption("Write the customer-facing answer for each requirement, based on the evidence from the company documents. "
           "Only approved answers appear in the final PDF.")
rid = ui.require_run()
if not st.session_state.authorized:
    st.error("Enable 'Authorized local reviewer' in the sidebar: this page shows internal evidence.", icon=":material/lock:")
    st.stop()

rows = cm.load_rows(rid)
fit = h.load_section(rid, "offering_fit")
fit_by = {r["req_id"]: r for r in fit["content"]["results"]} if fit else {}
answers = cr.get_answers(rid)
pr = cr.progress(rid, len(rows))
c = st.columns(3)
c[0].metric("Approved answers", f"{pr['approved']} / {pr['total']}")
c[1].metric("Drafts", pr["drafts"])
c[2].metric("Not started", pr["total"] - pr["approved"] - pr["drafts"])
st.progress(pr["approved"] / max(1, pr["total"]))

f1, f2 = st.columns(2)
cat = f1.selectbox("Category", ["All"] + sorted({r["Category"] for r in rows}))
show = f2.segmented_control("Show", ["All", "Not approved", "Approved"], default="Not approved")
view = [r for r in rows if (cat == "All" or r["Category"] == cat)
        and (show == "All" or (show == "Approved") == (answers.get(r["Requirement ID"], {}).get("status") == "Approved"))]
if not view:
    st.info("Nothing to show with these filters.")
    st.stop()
sel = st.selectbox("Requirement", [r["Requirement ID"] for r in view],
                   format_func=lambda i: f"{i} [{answers.get(i, {}).get('status', 'Not started')}] - "
                                         + next(r["Requirement"] for r in view if r["Requirement ID"] == i)[:90])
row = next(r for r in rows if r["Requirement ID"] == sel)
f = fit_by.get(sel, {})
cur = answers.get(sel, {})

with st.container(border=True):
    st.markdown(f"**{sel}** - {row['Original text']}")
    st.caption(f"Priority: {row['Priority']} | Clarity: {row['Clarity']}"
               + (f" | Missing from RFP: {row['Missing information']}" if row["Missing information"] else ""))
    if f:
        st.write(f"**Internal fit:** {f['offering']} - {f['status']}  (not shown to the customer)")
        if f["offering"] != "-":
            with st.expander("Local evidence (internal, do not copy verbatim)"):
                for p in ofa.evidence_passages(f["offering"], row["Requirement"]):
                    st.markdown(f"**{p['document']}**, page {p['page']}")
                    st.write(p["text"])
from modules import knowledge_retriever as kr
guide = kr.retrieve_public(row["Requirement"], 4, {"SAP guidance", "Public SAP reference"})
citable = set(cr.citable_references())
with st.expander("SAP guidance for this requirement (public documentation)", expanded=False):
    if not guide:
        st.write("No SAP guidance indexed.")
    for g in guide:
        tag = "can be cited" if f"{g['document']}, p.{g['page']}" in citable else "reference only (mock summary, not citable)"
        st.markdown(f"**{g['document']}**, p.{g['page']} - {g['category']} - *{tag}*")
        st.write(g["text"][:600])
cite_options = sorted({f"{g['document']}, p.{g['page']}" for g in guide} & citable | set(cur.get("refs", [])))
with st.form(f"resp_{sel}"):
    level = st.selectbox("Compliance level shown to the customer", cr.LEVELS,
                         index=cr.LEVELS.index(cur.get("level") or cr.default_level(f.get("status", ""))))
    text = st.text_area("Customer-facing answer (your own wording)", height=150, max_chars=cr.MAX_LEN,
                        value=cur.get("text") or cr.draft_template(f.get("offering", "")))
    refs = st.multiselect("Cite SAP guidance in this answer (optional)", cite_options, default=cur.get("refs", []),
                          help="Only the SAP documentation you supplied can be cited. Cited pages are listed in the PDF.")
    who = ui.reviewer_name() or st.text_input("Reviewer name", key="resp_reviewer")
    ok = st.checkbox("Approve for the customer: no internal-only information, no text copied from the documents")
    b1, b2 = st.columns(2)
    save = b1.form_submit_button("Save", type="primary")
    if save:
        try:
            cr.save_answer(rid, sel, f.get("offering", "-"), level, text, who, approve=ok, refs=refs)
            st.success("Approved." if ok else "Saved as draft.")
            st.rerun()
        except cr.ResponseError as e:
            st.error(str(e))
