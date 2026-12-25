"""SQLite storage for conversations, messages (with images) and arena battles."""

from __future__ import annotations

import base64
import hashlib
import json
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    title      TEXT NOT NULL,
    model      TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL CHECK (role IN ('system', 'user', 'assistant')),
    content         TEXT NOT NULL,
    images          TEXT NOT NULL DEFAULT '[]',   -- JSON list of image file paths
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, id);
CREATE TABLE IF NOT EXISTS battles (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    prompt     TEXT NOT NULL,
    model_a    TEXT NOT NULL,
    model_b    TEXT NOT NULL,
    winner     TEXT NOT NULL CHECK (winner IN ('a', 'b', 'tie')),
    tps_a      REAL,
    tps_b      REAL,
    blind      INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ChatStore:
    def __init__(self, path: str | Path = "data/chats.db", image_dir: str | Path | None = None):
        if str(path) == ":memory:":
            self.image_dir = Path(image_dir or tempfile.mkdtemp(prefix="chat-images-"))
        else:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self.image_dir = Path(image_dir or Path(path).parent / "images")
        self.image_dir.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self._migrate()
        self.db.executescript(SCHEMA)

    def _migrate(self) -> None:
        """Add the images column to databases created before vision support."""
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(messages)")}
        if cols and "images" not in cols:
            self.db.execute("ALTER TABLE messages ADD COLUMN images TEXT NOT NULL DEFAULT '[]'")
            self.db.commit()

    # ---------- conversations ----------
    def create_conversation(self, model: str, title: str = "New chat") -> int:
        now = _now()
        cur = self.db.execute(
            "INSERT INTO conversations (title, model, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (title, model, now, now),
        )
        self.db.commit()
        return cur.lastrowid

    def list_conversations(self) -> list[dict]:
        rows = self.db.execute("SELECT * FROM conversations ORDER BY updated_at DESC, id DESC").fetchall()
        return [dict(r) for r in rows]

    def rename(self, conversation_id: int, title: str) -> None:
        self.db.execute("UPDATE conversations SET title = ? WHERE id = ?", (title, conversation_id))
        self.db.commit()

    def set_model(self, conversation_id: int, model: str) -> None:
        self.db.execute("UPDATE conversations SET model = ? WHERE id = ?", (model, conversation_id))
        self.db.commit()

    def delete(self, conversation_id: int) -> None:
        self.db.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        self.db.commit()

    # ---------- messages ----------
    def add_message(self, conversation_id: int, role: str, content: str, images: list[str] | None = None) -> None:
        now = _now()
        self.db.execute(
            "INSERT INTO messages (conversation_id, role, content, images, created_at) VALUES (?, ?, ?, ?, ?)",
            (conversation_id, role, content, json.dumps(images or []), now),
        )
        self.db.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))
        self.db.commit()

    def get_messages(self, conversation_id: int) -> list[dict]:
        """Messages as {"role", "content", "images": [paths]}."""
        rows = self.db.execute(
            "SELECT role, content, images FROM messages WHERE conversation_id = ? ORDER BY id", (conversation_id,)
        ).fetchall()
        return [{"role": r["role"], "content": r["content"], "images": json.loads(r["images"])} for r in rows]

    # ---------- images ----------
    def save_image(self, data: bytes, suffix: str = ".png") -> str:
        """Store image bytes once (content-addressed) and return the file path."""
        path = self.image_dir / f"{hashlib.sha256(data).hexdigest()[:16]}{suffix.lower()}"
        if not path.exists():
            path.write_bytes(data)
        return str(path)

    # ---------- arena ----------
    def add_battle(self, prompt: str, model_a: str, model_b: str, winner: str,
                   tps_a: float | None = None, tps_b: float | None = None, blind: bool = False) -> int:
        cur = self.db.execute(
            "INSERT INTO battles (prompt, model_a, model_b, winner, tps_a, tps_b, blind, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (prompt, model_a, model_b, winner, tps_a, tps_b, int(blind), _now()),
        )
        self.db.commit()
        return cur.lastrowid

    def list_battles(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM battles ORDER BY id")]

    def reset_battles(self) -> None:
        self.db.execute("DELETE FROM battles")
        self.db.commit()


def to_ollama_messages(messages: list[dict]) -> list[dict]:
    """Convert stored messages to Ollama's format, inlining images as base64."""
    out = []
    for m in messages:
        msg = {"role": m["role"], "content": m["content"]}
        imgs = [base64.b64encode(Path(p).read_bytes()).decode() for p in m.get("images", []) if Path(p).exists()]
        if imgs:
            msg["images"] = imgs
        out.append(msg)
    return out


def to_markdown(title: str, model: str, messages: list[dict]) -> str:
    """Render a conversation as a Markdown document for export."""
    names = {"user": "🧑 You", "assistant": "🤖 Assistant", "system": "⚙️ System"}
    parts = [f"# {title}", f"_Model: `{model}`_", ""]
    for m in messages:
        parts.append(f"### {names.get(m['role'], m['role'])}")
        if m.get("images"):
            parts.append(f"_[{len(m['images'])} image(s) attached]_")
        parts += [m["content"], ""]
    return "\n".join(parts)


def title_from(first_message: str, limit: int = 40) -> str:
    """Short title from the first user message."""
    text = " ".join(first_message.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"
