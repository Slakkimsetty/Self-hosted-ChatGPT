# Architecture

## Pages

`app.py` uses `st.navigation` to run one of three pages from `views/`. Shared objects (`ChatStore`, `OllamaClient`) are created once per server process in `shared.py` with `@st.cache_resource`.

| Page | File | What it does |
|---|---|---|
| Chat | `views/chat.py` | Streaming chat, saved history, image attachments, export |
| Model Arena | `views/arena.py` | One prompt to two models in parallel, blind voting |
| Leaderboard | `views/leaderboard.py` | Elo ratings and records computed from votes |

## `ollama_client.py`: talking to the model

| Method | Endpoint | Returns |
|---|---|---|
| `list_models()` | `GET /api/tags` | Sorted list of locally pulled model names |
| `capabilities(model)` | `POST /api/show` | e.g. `('completion', 'vision')`, cached per model |
| `chat_stream(model, messages, temperature, on_stats)` | `POST /api/chat`, `stream: true` | Generator of text chunks |

Ollama streams newline-delimited JSON, one object per line:

```json
{"message": {"role": "assistant", "content": "Hel"}, "done": false}
```

The final line has `"done": true` plus `eval_count` (tokens) and `eval_duration` (nanoseconds). Those become a `GenerationStats` object together with **time to first token**, which the client measures itself with `time.perf_counter()`.

Stats are delivered two ways:

- `client.last_stats`, which is simple and fine for the single chat stream.
- the `on_stats` callback, needed in the arena where two streams run at once and a shared attribute would be a race condition.

All network failures and Ollama error payloads become `OllamaError`.

## Vision

1. The chat page asks `supports_vision(model)`. Only vision models get the file button (`st.chat_input(accept_file="multiple")`).
2. Uploaded images are saved content-addressed (`sha256` of the bytes) under `data/images/`, so the same image is stored once. Their paths go in `messages.images` as a JSON list.
3. `to_ollama_messages()` reads each path and inlines it as base64 in the message's `images` field, which is the format Ollama expects. History images are re-sent too, so follow-up questions about an earlier image still work.

## Model Arena

`arena.race()` starts one thread per model. Each thread runs `chat_stream` and pushes `(side, kind, value)` events into a `queue.Queue`:

```
("a", "chunk", "Hel")   ("b", "chunk", "Think")   ("a", "done", stats)   ("b", "error", "...")
```

The page thread reads the queue and updates two placeholders, so both answers grow live. Any exception in a worker becomes an `error` event, so a failing model can never leave the UI waiting forever. A test covers this.

**Blind mode** picks two models at random with `random.sample` and shows "Model A / Model B" until the vote. Revealing names only after the vote removes brand bias from the judgement.

## Elo ratings

Every vote is stored in `battles` (models, winner, speeds, blind flag). Ratings are not stored: they are recomputed by replaying all battles in order, so the history is the source of truth and the formula can change later.

For each battle:

```
expected_a = 1 / (1 + 10 ** ((R_b - R_a) / 400))
score_a    = 1 (A wins) | 0.5 (tie) | 0 (B wins)
R_a       += 32 * (score_a - expected_a)
R_b       += 32 * ((1 - score_a) - (1 - expected_a))
```

Every model starts at 1000. Elo is zero-sum, so the total of all ratings stays constant, and a test checks this. Beating a stronger model moves ratings more than beating a weaker one.

**Known limitation:** Elo depends on the order of battles. LMArena moved to a Bradley–Terry model fitted over all votes at once for this reason. With a personal number of votes, sequential Elo is simple and easy to explain.

## `storage.py`: SQLite schema

```
conversations(id, title, model, created_at, updated_at)
messages(id, conversation_id → conversations.id ON DELETE CASCADE, role, content, images JSON, created_at)
battles(id, prompt, model_a, model_b, winner a|b|tie, tps_a, tps_b, blind, created_at)
```

`_migrate()` adds the `images` column to databases created before vision support (`ALTER TABLE ... ADD COLUMN`), so an existing user's history keeps working after an upgrade.

## Design choices

- **httpx instead of the `ollama` SDK.** It keeps the wire protocol visible and makes everything testable with `MockTransport`.
- **Threads, not asyncio, for the arena.** Streamlit scripts are synchronous, and the work is I/O-bound waiting on Ollama, so two threads and a queue are the simplest correct option.
- **Images on disk, paths in SQLite.** This keeps the database small, and content-addressing de-duplicates repeated uploads.
- **The full history goes in every request.** This is simple and correct for normal chat lengths. Summarising old turns is on the roadmap.
