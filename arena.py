"""Model Arena logic: run two models at once, and rank models with Elo from votes."""

from __future__ import annotations

import queue
import threading
from collections import defaultdict
from collections.abc import Iterator

from ollama_client import OllamaClient, OllamaError

BASE_RATING = 1000.0
K_FACTOR = 32.0


def race(client: OllamaClient, model_a: str, model_b: str, messages: list[dict],
         temperature: float = 0.7) -> Iterator[tuple[str, str, object]]:
    """Stream two models in parallel threads.

    Yields events in arrival order:
      (side, "chunk", text)   side is "a" or "b"
      (side, "done", GenerationStats | None)
      (side, "error", message)
    and stops once both sides have finished.
    """
    events: queue.Queue = queue.Queue()

    def worker(side: str, model: str) -> None:
        stats_box: list = []
        try:
            for piece in client.chat_stream(model, messages, temperature, on_stats=stats_box.append):
                events.put((side, "chunk", piece))
            events.put((side, "done", stats_box[0] if stats_box else None))
        except OllamaError as e:
            events.put((side, "error", str(e)))
        except Exception as e:  # never leave the other side waiting forever
            events.put((side, "error", f"Unexpected error: {e}"))

    threads = [threading.Thread(target=worker, args=(s, m), daemon=True) for s, m in (("a", model_a), ("b", model_b))]
    for t in threads:
        t.start()
    finished = 0
    while finished < 2:
        event = events.get()
        if event[1] in ("done", "error"):
            finished += 1
        yield event


def expected_score(rating_a: float, rating_b: float) -> float:
    """Probability that A beats B under the Elo model."""
    return 1.0 / (1.0 + 10 ** ((rating_b - rating_a) / 400.0))


def elo_ratings(battles: list[dict], k: float = K_FACTOR) -> dict[str, float]:
    """Replay battles in order and return each model's Elo rating."""
    ratings: dict[str, float] = defaultdict(lambda: BASE_RATING)
    for b in battles:
        a, bb = b["model_a"], b["model_b"]
        score_a = {"a": 1.0, "b": 0.0, "tie": 0.5}[b["winner"]]
        exp_a = expected_score(ratings[a], ratings[bb])
        ratings[a] += k * (score_a - exp_a)
        ratings[bb] += k * ((1 - score_a) - (1 - exp_a))
    return dict(ratings)


def leaderboard(battles: list[dict]) -> list[dict]:
    """One row per model, sorted by Elo: rating, record, win rate and average speed."""
    ratings = elo_ratings(battles)
    rec = defaultdict(lambda: {"wins": 0, "losses": 0, "ties": 0, "tps": []})
    for b in battles:
        for side, model in (("a", b["model_a"]), ("b", b["model_b"])):
            r = rec[model]
            if b["winner"] == "tie":
                r["ties"] += 1
            elif b["winner"] == side:
                r["wins"] += 1
            else:
                r["losses"] += 1
            tps = b.get(f"tps_{side}")
            if tps:
                r["tps"].append(tps)
    rows = []
    for model, r in rec.items():
        games = r["wins"] + r["losses"] + r["ties"]
        rows.append({
            "model": model,
            "elo": round(ratings[model]),
            "battles": games,
            "wins": r["wins"],
            "losses": r["losses"],
            "ties": r["ties"],
            "win_rate": (r["wins"] + 0.5 * r["ties"]) / games if games else 0.0,
            "avg_tps": sum(r["tps"]) / len(r["tps"]) if r["tps"] else None,
        })
    rows.sort(key=lambda x: (-x["elo"], x["model"]))
    for i, row in enumerate(rows, 1):
        row["rank"] = i
    return rows
