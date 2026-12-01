import streamlit as st

st.set_page_config(page_title="SAP RFP Responder", page_icon=":material/description:", layout="wide")

import ui_common as ui  # noqa: E402

ui.bootstrap()
ui.login_gate()

pages = [
    st.Page("app_pages/dashboard.py", title="Dashboard", icon=":material/dashboard:", default=True),
    st.Page("app_pages/how_to_use.py", title="How to use", icon=":material/help:"),
    st.Page("app_pages/new_rfp.py", title="New RFP", icon=":material/upload_file:"),
    st.Page("app_pages/requirements.py", title="Requirement analysis", icon=":material/fact_check:"),
    st.Page("app_pages/knowledge.py", title="Knowledge base", icon=":material/menu_book:"),
    st.Page("app_pages/security.py", title="Document security", icon=":material/lock:"),
    st.Page("app_pages/offering_fit.py", title="Offering fit", icon=":material/verified:"),
    st.Page("app_pages/customer_response.py", title="Customer response", icon=":material/edit_note:"),
    st.Page("app_pages/review.py", title="Human review", icon=":material/rate_review:"),
    st.Page("app_pages/feedback.py", title="Feedback history", icon=":material/history:"),
    st.Page("app_pages/evaluation.py", title="Evaluation", icon=":material/analytics:"),
    st.Page("app_pages/pack.py", title="Final response pack", icon=":material/description:"),
]
pg = st.navigation(pages)
ui.sidebar()
pg.run()
