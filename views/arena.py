"""Model Arena: one prompt, two models side by side, you vote on the better answer."""

from __future__ import annotations

import random

import streamlit as st

from arena import race
from shared import get_client, get_store, require_models, stats_caption, stats_dict

store, client = get_store(), get_client()

st.markdown("### :material/swords: Model Arena")
st.caption("Ask once, get two answers side by side, then vote. Votes feed the Elo leaderboard.")

models = require_models(client, minimum=2)

c1, c2, c3 = st.columns([2, 2, 1.2])
blind = c3.toggle("Blind mode", value=True, help="Models are picked at random and hidden until you vote")
if blind:
    c1.text_input("Model A", "Hidden until you vote", disabled=True)
    c2.text_input("Model B", "Hidden until you vote", disabled=True)
    pick_a = pick_b = None
else:
    pick_a = c1.selectbox("Model A", models, index=0)
    pick_b = c2.selectbox("Model B", models, index=1)

battle = st.session_state.get("battle")


def answer_box(col, side: str, label: str, text: str, stats: dict | None, error: str | None):
    with col.container(border=True):
        st.markdown(f"**{label}**")
        if error:
            st.error(error)
        else:
            st.markdown(text or "…")
        if stats:
            st.caption(stats_caption({**stats, "model": None}))


if battle:
    revealed = battle["voted"] or not battle["blind"]
    label_a = battle["model_a"] if revealed else "Model A"
    label_b = battle["model_b"] if revealed else "Model B"
    st.markdown(f"**You asked:** {battle['prompt']}")
    left, right = st.columns(2)
    answer_box(left, "a", label_a, battle["text_a"], battle["stats_a"], battle.get("error_a"))
    answer_box(right, "b", label_b, battle["text_b"], battle["stats_b"], battle.get("error_b"))

    if not battle["voted"]:
        st.markdown("**Which answer is better?**")
        v1, v2, v3 = st.columns(3)
        vote = None
        if v1.button("A is better", icon=":material/arrow_back:", use_container_width=True):
            vote = "a"
        if v2.button("Tie", icon=":material/balance:", use_container_width=True):
            vote = "tie"
        if v3.button("B is better", icon=":material/arrow_forward:", use_container_width=True):
            vote = "b"
        if vote:
            tps = lambda s: s["tps"] if s else None  # noqa: E731
            store.add_battle(battle["prompt"], battle["model_a"], battle["model_b"], vote,
                             tps(battle["stats_a"]), tps(battle["stats_b"]), battle["blind"])
            battle["voted"] = vote
            st.rerun()
    else:
        winner = {"a": battle["model_a"], "b": battle["model_b"]}.get(battle["voted"])
        st.success(f"Vote saved: **{winner}** wins." if winner else "Vote saved: tie.", icon=":material/how_to_vote:")

prompt = st.chat_input("Ask both models…")
if prompt:
    if blind:
        model_a, model_b = random.sample(models, 2)
    else:
        if pick_a == pick_b:
            st.warning("Pick two different models.")
            st.stop()
        model_a, model_b = pick_a, pick_b

    battle = {"prompt": prompt, "model_a": model_a, "model_b": model_b, "blind": blind, "voted": None,
              "text_a": "", "text_b": "", "stats_a": None, "stats_b": None}
    st.session_state.battle = battle

    st.markdown(f"**You asked:** {prompt}")
    left, right = st.columns(2)
    boxes = {}
    for side, col, name in (("a", left, model_a), ("b", right, model_b)):
        with col.container(border=True):
            st.markdown(f"**{name if not blind else 'Model ' + side.upper()}**")
            boxes[side] = st.empty()

    for side, kind, value in race(client, model_a, model_b, [{"role": "user", "content": prompt}]):
        if kind == "chunk":
            battle[f"text_{side}"] += value
            boxes[side].markdown(battle[f"text_{side}"] + " ▌")
        elif kind == "done":
            battle[f"stats_{side}"] = stats_dict(value)
            boxes[side].markdown(battle[f"text_{side}"])
        else:
            battle[f"error_{side}"] = value
    st.rerun()
