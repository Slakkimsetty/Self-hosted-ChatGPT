# Architecture

## Components

### `ollama_client.py` — talking to the model
A thin wrapper over two Ollama endpoints:

| Method | Endpoint | Returns |
|---|---|---|
| `list_models()` | `GET /api/tags` | Sorted list of locally pulled model names |
| `chat_stream(model, messages, temperature)` | `POST /api/chat` with `stream: true` | Generator of text chunks |

Ollama streams **newline-delimited JSON**. Each line looks like:

```json
{"message": {"role": "assistant", "content": "Hel"}, "done": false}
```

The last line has `"done": true` plus timing fields. The client turns `eval_count` (tokens) and `eval_duration` (nanoseconds) into a `GenerationStats` object (`last_stats`), which the UI shows as tokens/sec.

All network failures and Ollama error payloads become a single `OllamaError` with a readable message (for example "Is `ollama serve` running?"), so the UI has one place to handle problems.

### `storage.py` — remembering conversations
SQLite, two tables:

```
conversations(id, title, model, created_at, updated_at)
messages(id, conversation_id → conversations.id ON DELETE CASCADE, role, content, created_at)
```

- The title is taken from the first user message (`title_from`, max 40 characters).
- `updated_at` is bumped on every message, so the sidebar lists the most recent chats first.
- Deleting a conversation cascades to its messages.
- `to_markdown()` renders a conversation for the Export button.

### `app.py` — the UI
Streamlit reruns the whole script on every interaction, so state lives in two places:

- `st.session_state.conv_id`: which conversation is open (per browser tab)
- SQLite: the messages themselves

Flow for one turn:

1. Create a conversation if none is open (title = first message).
2. Save the user message.
3. Build the prompt: optional system prompt + saved history + new message.
4. Stream the reply with `st.write_stream(client.chat_stream(...))`.
5. Save the full reply, store the speed stats, then `st.rerun()` to redraw from the database.

`ChatStore` and `OllamaClient` are created once with `@st.cache_resource` and reused across reruns.

## Design choices

- **httpx instead of the `ollama` SDK.** It keeps the wire protocol visible (that's the point of the project) and makes the client easy to test with `MockTransport`.
- **SQLite instead of JSON files.** It gives safe concurrent writes, ordering and cascade deletes for free.
- **The full history goes in every request.** That's simple and correct for normal chat lengths. Very long chats would need trimming or summarisation to fit the model's context window, which is a natural next step.
