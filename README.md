# 💬 Self-Hosted ChatGPT

**Chat with, compare and rank open-source LLMs, 100% on your own machine.**

A private ChatGPT-style app for local models served by [Ollama](https://ollama.com). It streams replies, remembers your conversations and reads images. It also has a **Model Arena**: two models answer the same prompt side by side, you vote blind, and an **Elo leaderboard** ranks the models from your votes. No API keys, no cloud, nothing leaves your computer.

![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![Streamlit](https://img.shields.io/badge/UI-Streamlit-ff4b4b)
![Ollama](https://img.shields.io/badge/LLM-Ollama-black)
![License](https://img.shields.io/badge/license-MIT-green)
![Tests](https://github.com/Slakkimsetty/self-hosted-chatgpt/actions/workflows/ci.yml/badge.svg)

![Chat screen](docs/images/chat.png)

## ✨ Features

| | |
|---|---|
| ⚡ **Streaming chat** | Tokens appear as the model generates them |
| 🖼️ **Vision** | Attach images and ask about them. The app detects which models can see (e.g. `gemma3`, `llava`) |
| ⚔️ **Model Arena** | One prompt, two models streaming side by side, with blind mode so names stay hidden until you vote |
| 🏆 **Elo leaderboard** | Your votes rank the models, with win rates and average speed |
| 💾 **Persistent history** | Chats, images and votes are saved locally in SQLite |
| 📊 **Speed readout** | Tokens, tokens/sec and time to first token for every reply |
| 🎛️ **Settings** | Model picker, temperature, custom system prompt |
| ⬇️ **Export** | Download any conversation as Markdown |
| 🔒 **Private by design** | No API keys, no telemetry, no cloud calls |

## 🖼️ Vision

Pick a vision model and attach an image with the **+** button. Past images stay in the conversation, so you can ask follow-up questions.

![Vision](docs/images/vision.png)

## ⚔️ Model Arena + 🏆 Leaderboard

Benchmarks tell you how a model does on someone else's tests. The arena tells you which model is best **for your own questions on your own hardware**. In blind mode two random models answer, you pick the better answer, and only then are the names revealed. Each vote updates the models' Elo ratings, the same rating system used in chess and by the [LMArena](https://lmarena.ai) leaderboard.

![Model Arena](docs/images/arena.png)

![Leaderboard](docs/images/leaderboard.png)

## 🚀 Quick start

**Prerequisites:** Python 3.11+, [uv](https://docs.astral.sh/uv/) (or pip), and [Ollama](https://ollama.com/download).

```bash
# 1. Pull a couple of models (the arena needs at least two)
ollama pull llama3.2        # fast general model, ~2 GB
ollama pull gemma3:4b       # can read images, ~3 GB

# 2. Clone and run
git clone https://github.com/Slakkimsetty/self-hosted-chatgpt.git
cd self-hosted-chatgpt
uv sync
uv run streamlit run app.py
```

Open **http://localhost:8501**.

<details>
<summary>Using pip instead of uv</summary>

```bash
python -m venv .venv && source .venv/bin/activate
pip install streamlit pandas httpx
streamlit run app.py
```
</details>

### Configuration

| Variable | Default | Purpose |
|---|---|---|
| `OLLAMA_HOST` | `http://localhost:11434` | Where Ollama is running (e.g. a GPU box on your network) |

Good models to try: `llama3.2` (fast), `qwen2.5:7b` (strong all-rounder), `gemma3:4b` (vision), `llava` (vision), `mistral`.

## 🏗️ How it works

```mermaid
flowchart LR
    subgraph UI[Streamlit app]
        CH[Chat page] 
        AR[Arena page]
        LB[Leaderboard page]
    end
    CH -->|history + images| C[OllamaClient]
    AR -->|race: 2 threads| C
    C -->|POST /api/chat stream| O[(Ollama)]
    C -->|POST /api/show| O
    O -->|NDJSON chunks| C
    CH <--> DB[(SQLite)]
    AR -->|votes| DB
    DB -->|battles| E[Elo ratings] --> LB
```

- **Chat:** every turn sends the system prompt, the full saved history and the new message. Images are stored on disk and sent to Ollama as base64.
- **Vision detection:** `POST /api/show` returns a model's capabilities. Image upload only appears for models that list `vision`.
- **Arena:** `race()` streams both models in parallel threads through a queue, so you watch two answers grow at once.
- **Elo:** every vote is saved. The leaderboard replays them in order. Each model starts at 1000, and the update is `R' = R + 32 × (score − expected)`, where `expected = 1 / (1 + 10^((R_opp − R)/400))`.

More detail in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## 📁 Project structure

```
self-hosted-chatgpt/
├── app.py              # Entry point: page navigation
├── views/
│   ├── chat.py         # Chat page (streaming, history, vision, export)
│   ├── arena.py        # Model Arena page (side-by-side, blind voting)
│   └── leaderboard.py  # Elo leaderboard page
├── arena.py            # Parallel streaming + Elo rating logic
├── ollama_client.py    # Streaming client for the Ollama HTTP API
├── storage.py          # SQLite: conversations, messages, images, battles
├── shared.py           # Cached store/client + helpers shared by pages
├── tests/              # pytest suite (Ollama is mocked)
└── docs/               # Architecture notes + screenshots
```

## 🧪 Tests

```bash
uv run pytest
```

16 tests cover streaming, errors, vision detection, image storage, database migration, parallel arena streaming and the Elo math. Ollama is mocked with `httpx.MockTransport`, so they run anywhere with no model or GPU. CI runs them on every push.

## 🗺️ Roadmap

- [ ] Tool calling (calculator, web search) through Ollama's tools API
- [ ] Smart memory: summarise old turns when a chat nears the context limit
- [ ] Image prompts in the arena
- [ ] Docker Compose bundle (app + Ollama)

## 📚 What I learned

- How Ollama's streaming API works (NDJSON chunks, final stats chunk) and how to measure time to first token
- Sending images to multimodal models and detecting capabilities at runtime
- Running two streams at once with threads and a queue, without freezing the UI
- How Elo ratings work and why they are order-dependent
- Managing state across Streamlit reruns, and migrating a live SQLite schema safely

## 🙏 Inspiration

Inspired by [Open WebUI](https://github.com/open-webui/open-webui) and [LMArena](https://lmarena.ai). This is my own from-scratch implementation for learning.

## 📄 License

[MIT](LICENSE) © 2026 Srikar Lakkimsetti
