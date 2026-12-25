"""Tiny client for the Ollama HTTP API (https://github.com/ollama/ollama/blob/main/docs/api.md)."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import lru_cache

import httpx

DEFAULT_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")


class OllamaError(RuntimeError):
    pass


@dataclass
class GenerationStats:
    """Speed numbers for one reply. Tokens and generation time come from Ollama's final chunk."""

    tokens: int
    seconds: float
    ttft: float | None = None  # time to first token, measured on our side

    @property
    def tokens_per_second(self) -> float:
        return self.tokens / self.seconds if self.seconds else 0.0

    @classmethod
    def from_chunk(cls, chunk: dict, ttft: float | None = None) -> GenerationStats | None:
        if "eval_count" not in chunk:
            return None
        return cls(tokens=chunk["eval_count"], seconds=chunk.get("eval_duration", 0) / 1e9, ttft=ttft)


class OllamaClient:
    def __init__(self, host: str = DEFAULT_HOST, transport: httpx.BaseTransport | None = None):
        self.http = httpx.Client(base_url=host, timeout=httpx.Timeout(10.0, read=300.0), transport=transport)
        self.last_stats: GenerationStats | None = None
        # Cache capability lookups per client instance.
        self.capabilities = lru_cache(maxsize=64)(self._capabilities)

    def list_models(self) -> list[str]:
        """Names of the models pulled locally, e.g. ['llama3.2:latest']."""
        try:
            r = self.http.get("/api/tags")
            r.raise_for_status()
        except httpx.HTTPError as e:
            raise OllamaError(f"Can't reach Ollama at {self.http.base_url}. Is `ollama serve` running?") from e
        return sorted(m["name"] for m in r.json().get("models", []))

    def _capabilities(self, model: str) -> tuple[str, ...]:
        """What a model can do, e.g. ('completion', 'vision', 'tools'). Empty if unknown."""
        try:
            r = self.http.post("/api/show", json={"model": model})
            r.raise_for_status()
        except httpx.HTTPError:
            return ()
        return tuple(r.json().get("capabilities", []))

    def supports_vision(self, model: str) -> bool:
        return "vision" in self.capabilities(model)

    def chat_stream(
        self,
        model: str,
        messages: list[dict],
        temperature: float = 0.7,
        on_stats: Callable[[GenerationStats | None], None] | None = None,
    ) -> Iterator[str]:
        """Yield the reply chunk by chunk.

        `messages` is a list of {"role", "content", "images"?} where images are base64 strings.
        When the reply finishes, its stats go to `self.last_stats` and to `on_stats` if given
        (use the callback when several streams run at once, e.g. in the arena).
        """
        self.last_stats = None
        payload = {"model": model, "messages": messages, "stream": True, "options": {"temperature": temperature}}
        start, ttft = time.perf_counter(), None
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
                        if ttft is None:
                            ttft = time.perf_counter() - start
                        yield piece
                    if chunk.get("done"):
                        stats = GenerationStats.from_chunk(chunk, ttft)
                        self.last_stats = stats
                        if on_stats:
                            on_stats(stats)
                        break
        except httpx.HTTPError as e:
            raise OllamaError(f"Connection to Ollama failed: {e}") from e
