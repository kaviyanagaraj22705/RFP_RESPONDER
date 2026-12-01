import streamlit as st

st.title("How to use")
st.caption("Turn a customer's RFP into a ready-to-send response PDF in 6 steps.")

st.subheader("Set up once (admin)")
st.markdown(
    "**1. Add your company documents.** Open **Document security**, copy the ITRShift and ITRTransform files into the "
    "protected folder shown there, select each one, choose its type and click *Register*. They stay on this computer."
)

st.subheader("For every RFP")
st.markdown(
    "**2. Load the RFP.** Open **New RFP**, upload the customer's PDF or Word file (or use the sample), then click *Analyze RFP*.\n\n"
    "**3. Check the requirements.** Open **Requirement analysis**. Fix anything wrong and note the unclear ones.\n\n"
    "**4. See what fits.** Turn on *Authorized local reviewer* in the sidebar, then open **Offering fit**. "
    "It shows which offering matches each requirement and why.\n\n"
    "**5. Write the answers.** Open **Customer response**. For each requirement write a short answer in your own words, "
    "pick a level (for example *Fully addresses*), optionally cite the SAP guidance, and tick *Approve*. "
    "Only approved answers go to the customer."
)

st.subheader("Finish")
st.markdown(
    "**6. Create the PDF.** Open **Final response pack**, add your name and cover letter, and click "
    "*Generate customer response PDF*."
)

st.info("Want it to learn from your reviews? In **Human review** accept or reject the fit and say why, "
        "then tick *Apply feedback* on **New RFP** for the next run.", icon=":material/lightbulb:")
