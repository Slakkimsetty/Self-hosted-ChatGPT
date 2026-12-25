import base64
import json
import sqlite3
import sys
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from arena import elo_ratings, expected_score, leaderboard, race  # noqa: E402
from ollama_client import OllamaClient, OllamaError  # noqa: E402
from storage import ChatStore, title_from, to_markdown, to_ollama_messages  # noqa: E402


def stream_body(*pieces, tokens=40, ns=2_000_000_000):
    lines = [{"message": {"role": "assistant", "content": p}, "done": False} for p in pieces]
    lines.append({"message": {"role": "assistant", "content": ""}, "done": True,
                  "eval_count": tokens, "eval_duration": ns})
    return "\n".join(json.dumps(x) for x in lines).encode()


def fake_ollama(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/api/tags":
        return httpx.Response(200, json={"models": [{"name": "qwen2.5:3b"}, {"name": "llama3.2:latest"}]})
    if request.url.path == "/api/show":
        model = json.loads(request.content)["model"]
        caps = ["completion", "vision"] if model.startswith("gemma3") else ["completion"]
        return httpx.Response(200, json={"capabilities": caps})
    if request.url.path == "/api/chat":
        body = json.loads(request.content)
        assert body["stream"] is True
        if body["messages"][-1].get("images"):
            return httpx.Response(200, content=stream_body("I see ", "a chart."))
        if body["model"] == "slow":
            return httpx.Response(200, content=stream_body("B1", "B2", tokens=10, ns=1_000_000_000))
        return httpx.Response(200, content=stream_body("Hel", "lo!"))
    return httpx.Response(404)


@pytest.fixture
def client():
    return OllamaClient(transport=httpx.MockTransport(fake_ollama))


# ---------- client ----------
def test_list_models_sorted(client):
    assert client.list_models() == ["llama3.2:latest", "qwen2.5:3b"]


def test_chat_stream_yields_chunks_and_stats(client):
    seen = []
    chunks = list(client.chat_stream("llama3.2", [{"role": "user", "content": "hi"}], on_stats=seen.append))
    assert chunks == ["Hel", "lo!"]
    assert client.last_stats.tokens == 40
    assert client.last_stats.tokens_per_second == 20.0
    assert client.last_stats.ttft is not None and client.last_stats.ttft >= 0
    assert seen == [client.last_stats]


def test_stream_error_is_raised():
    client = OllamaClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b'{"error": "model not found"}')))
    with pytest.raises(OllamaError, match="model not found"):
        list(client.chat_stream("nope", []))


def test_unreachable_server():
    def down(request):
        raise httpx.ConnectError("refused")

    client = OllamaClient(transport=httpx.MockTransport(down))
    with pytest.raises(OllamaError, match="Is `ollama serve` running"):
        client.list_models()
    assert client.capabilities("anything") == ()


def test_vision_capability(client):
    assert client.supports_vision("gemma3:4b")
    assert not client.supports_vision("llama3.2:latest")


def test_images_are_sent(client):
    msgs = [{"role": "user", "content": "what is this?", "images": ["aGVsbG8="]}]
    assert "".join(client.chat_stream("gemma3:4b", msgs)) == "I see a chart."


# ---------- storage ----------
def test_store_roundtrip():
    store = ChatStore(":memory:")
    cid = store.create_conversation("llama3.2")
    store.add_message(cid, "user", "hi")
    store.add_message(cid, "assistant", "hello")
    assert store.get_messages(cid) == [
        {"role": "user", "content": "hi", "images": []},
        {"role": "assistant", "content": "hello", "images": []},
    ]
    store.rename(cid, "Greeting")
    assert store.list_conversations()[0]["title"] == "Greeting"
    store.delete(cid)
    assert store.list_conversations() == []
    assert store.get_messages(cid) == []


def test_images_saved_and_converted():
    store = ChatStore(":memory:")
    p1 = store.save_image(b"fake-png-bytes", ".PNG")
    assert p1 == store.save_image(b"fake-png-bytes", ".PNG")  # stored once
    assert p1.endswith(".png")
    cid = store.create_conversation("gemma3")
    store.add_message(cid, "user", "look", [p1])
    msgs = to_ollama_messages(store.get_messages(cid))
    assert msgs == [{"role": "user", "content": "look", "images": [base64.b64encode(b"fake-png-bytes").decode()]}]


def test_migrates_old_database(tmp_path):
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE conversations (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, model TEXT,
                                    created_at TEXT, updated_at TEXT);
        CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id INTEGER,
                               role TEXT, content TEXT, created_at TEXT);
        INSERT INTO conversations VALUES (1, 't', 'm', 'x', 'x');
        INSERT INTO messages VALUES (1, 1, 'user', 'old message', 'x');
    """)
    con.commit()
    con.close()
    store = ChatStore(db)
    assert store.get_messages(1) == [{"role": "user", "content": "old message", "images": []}]


def test_to_markdown():
    md = to_markdown("Greeting", "llama3.2", [{"role": "user", "content": "hi", "images": ["x.png"]},
                                              {"role": "assistant", "content": "hello"}])
    assert md.startswith("# Greeting")
    assert "`llama3.2`" in md and "1 image(s) attached" in md
    assert md.index("hi") < md.index("hello")


def test_title_from():
    assert title_from("  short   one ") == "short one"
    long = title_from("x" * 100)
    assert len(long) == 40 and long.endswith("…")


# ---------- arena ----------
def test_race_streams_both_models(client):
    events = list(race(client, "llama3.2", "slow", [{"role": "user", "content": "hi"}]))
    text = {"a": "", "b": ""}
    done = {}
    for side, kind, value in events:
        if kind == "chunk":
            text[side] += value
        elif kind == "done":
            done[side] = value
    assert text == {"a": "Hello!", "b": "B1B2"}
    assert done["a"].tokens_per_second == 20.0
    assert done["b"].tokens_per_second == 10.0


def test_race_reports_errors():
    def handler(request):
        if request.url.path == "/api/chat" and json.loads(request.content)["model"] == "broken":
            return httpx.Response(200, content=b'{"error": "boom"}')
        return fake_ollama(request)

    client = OllamaClient(transport=httpx.MockTransport(handler))
    events = list(race(client, "llama3.2", "broken", [{"role": "user", "content": "hi"}]))
    assert ("b", "error", "boom") in events
    assert any(e[0] == "a" and e[1] == "done" for e in events)


def test_expected_score_symmetry():
    assert expected_score(1000, 1000) == 0.5
    assert expected_score(1200, 1000) == pytest.approx(1 - expected_score(1000, 1200))
    assert expected_score(1400, 1000) == pytest.approx(10 / 11)


def test_elo_and_leaderboard():
    battles = [
        {"model_a": "x", "model_b": "y", "winner": "a", "tps_a": 30.0, "tps_b": 20.0},
        {"model_a": "y", "model_b": "x", "winner": "b", "tps_a": 22.0, "tps_b": 28.0},
        {"model_a": "x", "model_b": "z", "winner": "tie", "tps_a": 31.0, "tps_b": None},
    ]
    ratings = elo_ratings(battles)
    assert ratings["x"] > 1000 > ratings["y"]
    assert sum(ratings.values()) == pytest.approx(3000)  # Elo is zero-sum
    rows = leaderboard(battles)
    assert [r["model"] for r in rows][0] == "x"
    x = rows[0]
    assert (x["wins"], x["losses"], x["ties"], x["battles"]) == (2, 0, 1, 3)
    assert x["win_rate"] == pytest.approx(2.5 / 3)
    assert x["avg_tps"] == pytest.approx((30 + 28 + 31) / 3)
    z = next(r for r in rows if r["model"] == "z")
    assert z["avg_tps"] is None


def test_race_never_hangs_on_unexpected_errors():
    def handler(request):
        if request.url.path == "/api/chat" and json.loads(request.content)["model"] == "crash":
            raise ValueError("bad transport")
        return fake_ollama(request)

    client = OllamaClient(transport=httpx.MockTransport(handler))
    events = list(race(client, "llama3.2", "crash", [{"role": "user", "content": "hi"}]))
    assert any(e[0] == "b" and e[1] == "error" and "bad transport" in e[2] for e in events)
