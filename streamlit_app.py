"""Streamlit version, for hosting on Streamlit Community Cloud. Run: streamlit run streamlit_app.py

The interface in web/ is shown as a Streamlit component. It sends requests to this script,
which answers them with the same handlers the local server uses.
"""
from pathlib import Path
from urllib.parse import parse_qs, urlparse
import streamlit as st
import streamlit.components.v1 as components
from api import State, handle

st.set_page_config(page_title="Transaction ROI", layout="wide", initial_sidebar_state="collapsed")
st.markdown("""<style>
header[data-testid="stHeader"], footer {display: none}
.stApp, [data-testid="stMain"] {overflow: hidden}
[data-testid="stMainBlockContainer"], .block-container {padding: 0 !important; max-width: 100% !important}
[data-testid="stVerticalBlock"] {gap: 0 !important}
[data-testid="stElementContainer"], [data-testid="stCustomComponentV1"] {opacity: 1 !important; transition: none !important}
iframe[data-testid="stCustomComponentV1"] {position: fixed; inset: 0; width: 100vw !important; height: 100vh !important; height: 100dvh !important; display: block}
</style>""", unsafe_allow_html=True)

ui = components.declare_component("transaction_roi", path=str(Path(__file__).parent / "web"))

if "engine" not in st.session_state:
    st.session_state.engine = State()          # one per visitor
    st.session_state.answers = None

batch = ui(answers=st.session_state.answers, key="ui", default=None)
if batch and batch["id"] != (st.session_state.answers or {}).get("id"):
    out = []
    for q in batch["requests"]:
        url = urlparse(q["path"])
        post = q["body"] is not None
        code, data = handle(st.session_state.engine, "/api/" + url.path, q["body"] if post else parse_qs(url.query), post)
        out.append({"ok": code == 200, "data": data})
    st.session_state.answers = {"id": batch["id"], "results": out}
    st.rerun()
