"""
StationScope: how far New Yorkers live from an ambulance, and what would change it.

Run with:  streamlit run app/streamlit_app.py

engine.py   the calculations
ui.py       colours, map, shared settings
views/      one file per page
"""

import streamlit as st

import ui

st.set_page_config(page_title="StationScope: New York ambulance access",
                   page_icon=":material/emergency:", layout="wide")
st.markdown(ui.CSS, unsafe_allow_html=True)

page = st.navigation([
    st.Page("views/map.py", title="Map", icon=":material/map:", default=True),
    st.Page("views/county.py", title="County brief", icon=":material/description:"),
    st.Page("views/review.py", title="Review locations", icon=":material/fact_check:"),
    st.Page("views/what_if.py", title="What if", icon=":material/tune:"),
    st.Page("views/method.py", title="Method and data", icon=":material/menu_book:"),
], position="top")
ui.assumptions()
st.sidebar.caption("This project finished on 29 December 2026 and is no longer updated. "
                   "Station locations are as of 25 December 2026.")
page.run()
