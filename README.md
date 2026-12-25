# 💬 Self-Hosted ChatGPT

A private, ChatGPT-style chat app that runs **100% on your own machine**. It talks to open-source LLMs (Llama, Qwen, Gemma, Mistral…) through [Ollama](https://ollama.com), streams replies token by token, and keeps your conversations in a local SQLite database. Nothing leaves your computer.

![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-ff4b4b)
![Ollama](https://img.shields.io/badge/LLM-Ollama-black)
![License](https://img.shields.io/badge/license-MIT-green)
![Tests](https://github.com/Slakkimsetty/self-hosted-chatgpt/actions/workflows/ci.yml/badge.svg)

![Chat screen](docs/images/chat.png)

## ✨ Features

| | |
|---|---|
| ⚡ **Streaming replies** | Tokens appear as the model generates them |
| 🔀 **Model picker** | Switch between any model you've pulled with Ollama, even mid-conversation |
| 💾 **Persistent history** | Every chat is saved to SQLite — reopen or delete from the sidebar |
| 🎛️ **Settings** | Temperature and a custom system prompt |
| 📊 **Speed readout** | Tokens generated and tokens/sec for each reply |
| ⬇️ **Export** | Download any conversation as Markdown |
| 🔒 **Private by design** | No API keys, no telemetry, no cloud calls |

## 🚀 Quick start

**Prerequisites:** Python 3.11+, [uv](https://docs.astral.sh/uv/) (or pip), and [Ollama](https://ollama.com/download).

```bash
# 1. Pull a model (≈2 GB)
ollama pull llama3.2

# 2. Clone and run
git clone https://github.com/Slakkimsetty/self-hosted-chatgpt.git
cd self-hosted-chatgpt
uv sync
uv run streamlit run app.py
```

Open **http://localhost:8501** and start chatting.

<details>
<summary>Using pip instead of uv</summary>

```bash
python -m venv .venv && source .venv/bin/activate
pip install streamlit httpx
streamlit run app.py
```
</details>

### Configuration

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_HOST` | `http://localhost:11434` | Where Ollama is running (e.g. a GPU box on your network) |

```bash
OLLAMA_HOST=http://192.168.1.50:11434 uv run streamlit run app.py
```

Good models to try: `llama3.2` (fast, 3B), `qwen2.5:7b` (strong all-rounder), `gemma3:4b`, `mistral`.

## 🏗️ How it works

```mermaid
flowchart LR
    U[You] -->|prompt| UI[Streamlit UI<br/>app.py]
    UI -->|history + prompt| C[OllamaClient<br/>ollama_client.py]
    C -->|POST /api/chat stream=true| O[(Ollama)]
    O -->|NDJSON token chunks| C
    C -->|st.write_stream| UI
    UI <-->|save / load| DB[(SQLite<br/>storage.py)]
```

1. On each turn the app sends the **system prompt + full saved history + new message** to Ollama, so the model keeps context.
2. Ollama streams newline-delimited JSON; the client yields each text chunk and Streamlit renders it live.
3. The final chunk carries `eval_count` / `eval_duration`, which become the tokens/sec readout.
4. Both sides of the conversation are written to SQLite, so chats survive restarts.

More detail in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## 📁 Project structure

```
self-hosted-chatgpt/
├── app.py              # Streamlit UI: sidebar, chat, export
├── ollama_client.py    # Streaming client for the Ollama HTTP API
├── storage.py          # SQLite store for conversations + messages
├── tests/              # pytest suite (Ollama is mocked)
├── docs/
│   ├── ARCHITECTURE.md
│   └── images/
└── .streamlit/config.toml
```

## 🧪 Tests

```bash
uv run pytest
```

The suite mocks Ollama with `httpx.MockTransport`, so it runs anywhere — no model or GPU needed. CI runs it on every push.

## 🗺️ Roadmap

- [ ] Regenerate / edit the last message
- [ ] Upload a file and chat about it
- [ ] Rename conversations inline
- [ ] Docker Compose bundle (app + Ollama)

## 📚 What I learned

- How Ollama's streaming chat API works (NDJSON chunks, final stats chunk)
- Managing chat state across Streamlit reruns with `session_state` + a database
- Testing network code without a network using `httpx.MockTransport`

## 🙏 Inspiration

Inspired by [Open WebUI](https://github.com/open-webui/open-webui). This is my own from-scratch implementation for learning.

## 📄 License

[MIT](LICENSE) © 2026 Srikar Lakkimsetti
