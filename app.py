"""Self-hosted ChatGPT: a Streamlit chat UI over local Ollama models.

Run:  uv run streamlit run app.py
"""

from __future__ import annotations

import streamlit as st

from ollama_client import OllamaClient, OllamaError
from storage import ChatStore, title_from, to_markdown

st.set_page_config(page_title="Local Chat", page_icon="💬", layout="wide")


@st.cache_resource
def get_store() -> ChatStore:
    return ChatStore("data/chats.db")


@st.cache_resource
def get_client() -> OllamaClient:
    return OllamaClient()


store, client = get_store(), get_client()
conv_id = st.session_state.get("conv_id")
conversations = store.list_conversations()
current = next((c for c in conversations if c["id"] == conv_id), None)

# ---------- sidebar: settings + conversations ----------
with st.sidebar:
    st.title("💬 Local Chat")
    st.caption("Private chat with models running on your own machine.")

    try:
        models = client.list_models()
    except OllamaError as e:
        st.error(str(e))
        st.stop()
    if not models:
        st.warning("No models found. Pull one first:  `ollama pull llama3.2`")
        st.stop()

    model = st.selectbox("Model", models, key="model")
    with st.expander("Settings"):
        temperature = st.slider("Temperature", 0.0, 1.5, 0.7, 0.1)
        system_prompt = st.text_area("System prompt", "You are a helpful, concise assistant.", height=90)

    if st.button("New chat", icon=":material/add:", use_container_width=True, type="primary"):
        st.session_state.conv_id = None
        st.session_state.pop("last_stats", None)
        st.rerun()

    st.subheader("History", divider="gray")
    if not conversations:
        st.caption("No chats yet.")
    for conv in conversations:
        col1, col2 = st.columns([6, 1])
        active = conv["id"] == conv_id
        if col1.button(conv["title"], key=f"open-{conv['id']}", use_container_width=True,
                       type="secondary" if not active else "tertiary"):
            st.session_state.conv_id = conv["id"]
            st.session_state.pop("last_stats", None)
            st.rerun()
        if col2.button("", icon=":material/delete:", key=f"del-{conv['id']}", help="Delete chat"):
            store.delete(conv["id"])
            if active:
                st.session_state.conv_id = None
            st.rerun()

# ---------- main: messages ----------
history = store.get_messages(conv_id) if conv_id else []

if current:
    head, export = st.columns([5, 1])
    head.markdown(f"#### {current['title']}")
    export.download_button(
        "Export",
        to_markdown(current["title"], current["model"], history),
        file_name=f"chat-{conv_id}.md",
        mime="text/markdown",
        icon=":material/download:",
        use_container_width=True,
    )
elif not history:
    st.markdown("### What can I help with?")
    st.caption(f"Chatting with **{model}** — everything stays on this computer.")

for i, msg in enumerate(history):
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        stats = st.session_state.get("last_stats")
        if stats and i == len(history) - 1 and msg["role"] == "assistant":
            st.caption(f"{stats['tokens']} tokens · {stats['tps']:.1f} tok/s · {stats['model']}")

if prompt := st.chat_input("Message your local model…"):
    if conv_id is None:
        conv_id = store.create_conversation(model, title_from(prompt))
        st.session_state.conv_id = conv_id
    else:
        store.set_model(conv_id, model)

    store.add_message(conv_id, "user", prompt)
    with st.chat_message("user"):
        st.markdown(prompt)

    messages = [{"role": "system", "content": system_prompt}] if system_prompt.strip() else []
    messages += history + [{"role": "user", "content": prompt}]

    with st.chat_message("assistant"):
        try:
            reply = st.write_stream(client.chat_stream(model, messages, temperature))
        except OllamaError as e:
            st.error(str(e))
            reply = None

    if reply:
        store.add_message(conv_id, "assistant", reply)
        s = client.last_stats
        st.session_state.last_stats = (
            {"tokens": s.tokens, "tps": s.tokens_per_second, "model": model} if s else None
        )
    st.rerun()
