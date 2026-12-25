"""Chat page: streaming chat with saved history and image attachments (vision)."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from ollama_client import OllamaError
from shared import get_client, get_store, require_models, stats_caption, stats_dict
from storage import title_from, to_markdown, to_ollama_messages

IMAGE_TYPES = ["png", "jpg", "jpeg", "webp"]

store, client = get_store(), get_client()
conv_id = st.session_state.get("conv_id")
conversations = store.list_conversations()
current = next((c for c in conversations if c["id"] == conv_id), None)

# ---------- sidebar: settings + conversations ----------
with st.sidebar:
    st.title("💬 Local Chat")
    st.caption("Private chat with models running on your own machine.")

    models = require_models(client)
    model = st.selectbox("Model", models, key="model")
    vision = client.supports_vision(model)
    st.caption(":material/visibility: Vision: can read images" if vision
               else ":material/visibility_off: Text only. For images try `gemma3` or `llava`")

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
                       type="tertiary" if active else "secondary"):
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
        "Export", to_markdown(current["title"], current["model"], history),
        file_name=f"chat-{conv_id}.md", mime="text/markdown",
        icon=":material/download:", use_container_width=True,
    )
else:
    st.markdown("### What can I help with?")
    st.caption(f"Chatting with **{model}**. Everything stays on this computer."
               + (" Attach an image with the 📎 button to ask about it." if vision else ""))


def show_images(paths: list[str]) -> None:
    existing = [p for p in paths if Path(p).exists()]
    if existing:
        st.image(existing, width=260)


for i, msg in enumerate(history):
    with st.chat_message(msg["role"]):
        show_images(msg.get("images", []))
        st.markdown(msg["content"])
        stats = st.session_state.get("last_stats")
        if stats and i == len(history) - 1 and msg["role"] == "assistant":
            st.caption(stats_caption(stats))

submission = st.chat_input(
    "Message your local model…",
    accept_file="multiple" if vision else False,
    file_type=IMAGE_TYPES if vision else None,
)

if submission:
    text = submission if isinstance(submission, str) else (submission.text or "")
    files = [] if isinstance(submission, str) else list(submission.files or [])
    image_paths = [store.save_image(f.getvalue(), Path(f.name).suffix or ".png") for f in files]
    if image_paths and not text.strip():
        text = "Describe this image."

    if conv_id is None:
        conv_id = store.create_conversation(model, title_from(text))
        st.session_state.conv_id = conv_id
    else:
        store.set_model(conv_id, model)

    store.add_message(conv_id, "user", text, image_paths)
    with st.chat_message("user"):
        show_images(image_paths)
        st.markdown(text)

    messages = [{"role": "system", "content": system_prompt}] if system_prompt.strip() else []
    messages += to_ollama_messages(history + [{"role": "user", "content": text, "images": image_paths}])

    with st.chat_message("assistant"):
        try:
            reply = st.write_stream(client.chat_stream(model, messages, temperature))
        except OllamaError as e:
            st.error(str(e))
            reply = None

    if reply:
        store.add_message(conv_id, "assistant", reply)
        st.session_state.last_stats = stats_dict(client.last_stats, model)
    st.rerun()
