"""Which lineups work."""
import streamlit as st

from app.lab.common import SIGNED, _table
from basketball_sim.analytics import lab

GROUPS = {5: "Full lineups", 3: "Trios", 2: "Pairs", 1: "One player (on/off)"}


def lineups_tab(seasons):
    f = st.columns(2)
    size = f[0].selectbox("Group", list(GROUPS), format_func=GROUPS.get, key="lab_size")
    low = f[1].slider("Minimum possessions (offense + defense)", 20, 600, 100, 20, key="lab_min")
    rows = lab.lineups(seasons, size, low)
    if not rows:
        st.info("No group has played that many possessions together. Lower the minimum.")
        return
    clear = [r for r in rows if r["verdict"] == "Works"], [r for r in rows if r["verdict"] == "Doesn't work"]
    for title, found in zip(("Works", "Doesn't work"), clear):
        found = found[:3] if title == "Works" else found[::-1][:3]
        st.markdown(f"**{title}:** " + ("; ".join(f"{', '.join(r['players'])} ({r['estimate']:+.0f} best guess)" for r in found)
                                        if found else "nothing the sample can prove yet"))
    _table([{"players": ", ".join(r["players"]), "verdict": r["verdict"], "best guess": r["estimate"],
             "possessions": r["possessions"], "offense": r["offense"], "defense": r["defense"], "net": r["net"], "without them": r["without"],
             "difference": r["diff"], "± error": r["error"]} for r in rows],
           {"players": st.column_config.TextColumn(width=440),
            **{k: SIGNED for k in ("net", "without them", "difference", "best guess")},
            **{k: st.column_config.NumberColumn(format="%.1f") for k in ("offense", "defense", "± error")}},
           height=min(560, 38 + 35 * len(rows)))
    st.caption(
        "Per 100 possessions, adjusted for the opponent and home court. **Difference** compares the group with your team "
        "when they weren't all on the floor. A verdict needs the difference to clearly beat its margin of error; **best guess** "
        "shrinks small samples and sets the order. With many groups on the list, expect an odd one to look good or bad "
        "by luck.")
