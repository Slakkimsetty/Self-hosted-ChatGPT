"""Tiny client for the Ollama HTTP API (https://github.com/ollama/ollama/blob/main/docs/api.md)."""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from dataclasses import dataclass

import httpx

DEFAULT_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")


class OllamaError(RuntimeError):
    pass


@dataclass
class GenerationStats:
    """Speed numbers Ollama reports in the final streamed chunk."""

    tokens: int
    seconds: float

    @property
    def tokens_per_second(self) -> float:
        return self.tokens / self.seconds if self.seconds else 0.0

    @classmethod
    def from_chunk(cls, chunk: dict) -> GenerationStats | None:
        if "eval_count" not in chunk:
            return None
        return cls(tokens=chunk["eval_count"], seconds=chunk.get("eval_duration", 0) / 1e9)


class OllamaClient:
    def __init__(self, host: str = DEFAULT_HOST, transport: httpx.BaseTransport | None = None):
        self.http = httpx.Client(base_url=host, timeout=httpx.Timeout(10.0, read=300.0), transport=transport)
        self.last_stats: GenerationStats | None = None

    def list_models(self) -> list[str]:
        """Names of the models pulled locally, e.g. ['llama3.2:latest']."""
        try:
            r = self.http.get("/api/tags")
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise OllamaError(f"Can't reach Ollama at {self.http.base_url}. Is `ollama serve` running?") from e
        return sorted(m["name"] for m in r.json().get("models", []))

    def chat_stream(self, model: str, messages: list[dict], temperature: float = 0.7) -> Iterator[str]:
        """Yield the reply token-chunk by token-chunk.

        `messages` is a list of {"role": "system"|"user"|"assistant", "content": str}.
        """
        self.last_stats = None
        payload = {"model": model, "messages": messages, "stream": True, "options": {"temperature": temperature}}
        try:
            with self.http.stream("POST", "/api/chat", json=payload) as r:
                if r.status_code != 200:
                    r.read()
                    raise OllamaError(f"Ollama returned {r.status_code}: {r.text}")
                for line in r.iter_lines():
                    if not line:
                        continue
                    chunk = json.loads(line)
                    if "error" in chunk:
                        raise OllamaError(chunk["error"])
                    piece = chunk.get("message", {}).get("content", "")
                    if piece:
                        yield piece
                    if chunk.get("done"):
                        self.last_stats = GenerationStats.from_chunk(chunk)
                        break
        except httpx.HTTPError as e:
            raise OllamaError(f"Connection to Ollama failed: {e}") from e
