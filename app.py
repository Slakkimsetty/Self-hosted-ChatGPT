"""Self-hosted ChatGPT: chat, compare and rank local Ollama models.

Run:  uv run streamlit run app.py
"""

import streamlit as st

st.set_page_config(page_title="Local Chat", page_icon="💬", layout="wide")

pages = st.navigation([
    st.Page("views/chat.py", title="Chat", icon=":material/chat:", default=True),
    st.Page("views/arena.py", title="Model Arena", icon=":material/swords:"),
    st.Page("views/leaderboard.py", title="Leaderboard", icon=":material/leaderboard:"),
])
pages.run()
