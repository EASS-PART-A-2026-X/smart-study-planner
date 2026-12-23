"""What `streamlit run` starts: the page, and the route that sets the login cookie."""

import streamlit as st

import remember

app = st.App("streamlit_app.py", routes=remember.routes)
