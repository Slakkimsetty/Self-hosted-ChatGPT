import json
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ollama_client import OllamaClient, OllamaError  # noqa: E402
from storage import ChatStore, title_from, to_markdown  # noqa: E402


def fake_ollama(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/api/tags":
        return httpx.Response(200, json={"models": [{"name": "qwen2.5:3b"}, {"name": "llama3.2:latest"}]})
    if request.url.path == "/api/chat":
        body = json.loads(request.content)
        assert body["stream"] is True
        lines = [
            {"message": {"role": "assistant", "content": "Hel"}, "done": False},
            {"message": {"role": "assistant", "content": "lo!"}, "done": False},
            {"message": {"role": "assistant", "content": ""}, "done": True, "eval_count": 40, "eval_duration": 2_000_000_000},
        ]
        return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines).encode())
    return httpx.Response(404)


def test_list_models_sorted():
    client = OllamaClient(transport=httpx.MockTransport(fake_ollama))
    assert client.list_models() == ["llama3.2:latest", "qwen2.5:3b"]


def test_chat_stream_yields_chunks():
    client = OllamaClient(transport=httpx.MockTransport(fake_ollama))
    chunks = list(client.chat_stream("llama3.2", [{"role": "user", "content": "hi"}]))
    assert chunks == ["Hel", "lo!"]
    assert client.last_stats.tokens == 40
    assert client.last_stats.tokens_per_second == 20.0


def test_stream_error_is_raised():
    def broken(request):
        return httpx.Response(200, content=b'{"error": "model not found"}')

    client = OllamaClient(transport=httpx.MockTransport(broken))
    with pytest.raises(OllamaError, match="model not found"):
        list(client.chat_stream("nope", []))


def test_unreachable_server():
    def down(request):
        raise httpx.ConnectError("refused")

    client = OllamaClient(transport=httpx.MockTransport(down))
    with pytest.raises(OllamaError, match="Is `ollama serve` running"):
        client.list_models()


def test_store_roundtrip():
    store = ChatStore(":memory:")
    cid = store.create_conversation("llama3.2")
    store.add_message(cid, "user", "hi")
    store.add_message(cid, "assistant", "hello")
    assert store.get_messages(cid) == [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}]
    store.rename(cid, "Greeting")
    assert store.list_conversations()[0]["title"] == "Greeting"
    store.delete(cid)
    assert store.list_conversations() == []
    assert store.get_messages(cid) == []


def test_title_from():
    assert title_from("  short   one ") == "short one"
    long = title_from("x" * 100)
    assert len(long) == 40 and long.endswith("…")


def test_to_markdown():
    md = to_markdown("Greeting", "llama3.2", [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}])
    assert md.startswith("# Greeting")
    assert "`llama3.2`" in md
    assert md.index("hi") < md.index("hello")
