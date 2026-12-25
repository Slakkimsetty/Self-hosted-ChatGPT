"""Leaderboard: Elo ratings from your arena votes."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from arena import leaderboard
from shared import get_store

store = get_store()
battles = store.list_battles()

st.markdown("### :material/leaderboard: Leaderboard")
st.caption("Elo ratings from your own arena votes: every model starts at 1000, "
           "and beating a higher-rated model earns more points.")

if not battles:
    st.info("No votes yet. Run a few battles in **Model Arena** and come back.", icon=":material/info:")
    st.stop()

rows = leaderboard(battles)
m1, m2, m3 = st.columns(3)
m1.metric("Battles", len(battles))
m2.metric("Models ranked", len(rows))
m3.metric("Top model", rows[0]["model"])

df = pd.DataFrame(rows)
df["win_rate"] = df["win_rate"] * 100
df = df[["rank", "model", "elo", "battles", "wins", "losses", "ties", "win_rate", "avg_tps"]]
st.dataframe(
    df,
    hide_index=True,
    use_container_width=True,
    column_config={
        "rank": st.column_config.NumberColumn("#", width="small"),
        "model": "Model",
        "elo": st.column_config.ProgressColumn("Elo", format="%d", min_value=800, max_value=1200),
        "battles": "Battles",
        "wins": "W",
        "losses": "L",
        "ties": "T",
        "win_rate": st.column_config.NumberColumn("Win rate", format="%.0f%%"),
        "avg_tps": st.column_config.NumberColumn("Avg tok/s", format="%.1f"),
    },
)

with st.expander("Recent battles"):
    recent = pd.DataFrame(battles[::-1][:20])[["created_at", "model_a", "model_b", "winner", "prompt"]]
    st.dataframe(recent, hide_index=True, use_container_width=True)

with st.popover("Reset leaderboard", icon=":material/restart_alt:"):
    st.write("This deletes every saved vote. It can't be undone.")
    if st.button("Delete all votes", type="primary"):
        store.reset_battles()
        st.rerun()
