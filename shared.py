"""Objects shared by every page (created once per server process)."""

from __future__ import annotations

import streamlit as st

from ollama_client import OllamaClient, OllamaError
from storage import ChatStore


@st.cache_resource
def get_store() -> ChatStore:
    return ChatStore("data/chats.db")


@st.cache_resource
def get_client() -> OllamaClient:
    return OllamaClient()


def require_models(client: OllamaClient, minimum: int = 1) -> list[str]:
    """List local models, or stop the page with a helpful message."""
    try:
        models = client.list_models()
    except OllamaError as e:
        st.error(str(e))
        st.stop()
    if len(models) < minimum:
        need = "a model" if minimum == 1 else f"at least {minimum} models"
        st.warning(f"You need {need}. Pull one with:  `ollama pull llama3.2`" +
                   ("  and  `ollama pull qwen2.5:3b`" if minimum > 1 else ""))
        st.stop()
    return models


def stats_caption(stats: dict | None) -> str:
    if not stats:
        return ""
    parts = [f"{stats['tokens']} tokens", f"{stats['tps']:.1f} tok/s"]
    if stats.get("ttft") is not None:
        parts.append(f"first token {stats['ttft']:.2f}s")
    if stats.get("model"):
        parts.append(stats["model"])
    return " · ".join(parts)


def stats_dict(s, model: str | None = None) -> dict | None:
    if s is None:
        return None
    return {"tokens": s.tokens, "tps": s.tokens_per_second, "ttft": s.ttft, "model": model}
