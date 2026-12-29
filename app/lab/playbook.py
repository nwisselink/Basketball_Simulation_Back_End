"""Plays, defenses and the shot chart."""
import math

import altair as alt
import pandas as pd
import streamlit as st

from app.lab.common import SIGNED, _table
from app.lab.court import LEGEND, X, Y, on_court
from basketball_sim.analytics import lab
from basketball_sim.engine.schemes import ACTION_NAMES


def shot_chart(rows):
    dark = st.context.theme.type == "dark"
    wide, tall = 2.7, 2.34  # hexagons
    cells = {}
    for r in rows:
        line = round(r["y"] / tall)
        shift = wide / 2 * (line % 2)
        key = round((r["x"] - shift) / wide) * wide + shift, line * tall
        cell = cells.setdefault(key, [0, 0, 0.0])
        cell[0] += 1
        cell[1] += r["points"]
        cell[2] += r["quality"]
    data = pd.DataFrame([{"x": x, "y": y, "shots": n, "points": round(p / n, 2), "quality": round(q / n, 2),
                          "feet": round(math.hypot(x, y))} for (x, y), (n, p, q) in cells.items()])
    most = max(3, sorted(data["shots"])[int(.97 * (len(data) - 1))])  # so the rim doesn't shrink everything else
    dots = alt.Chart(data).mark_point(
        shape="M0,-1L.866,-.5L.866,.5L0,1L-.866,.5L-.866,-.5Z", filled=True, opacity=1, stroke="#201d1a" if dark else "#faf6ef", strokeWidth=1).encode(
        x=X, y=Y, size=alt.Size("shots:Q", title="Shots", legend=None,
                                       scale=alt.Scale(domain=[0, most], range=[130, 1150], clamp=True)),
        color=alt.Color("points:Q", title="Points per shot", legend=alt.Legend(orient="top", gradientLength=220),
                        scale=alt.Scale(domain=[.4, 1.0, 1.6], clamp=True,
                                        range=["#338ced", "#4a4a4a", "#e76624"] if dark else ["#257de0", "#d9d9d9", "#f47230"])),
        tooltip=[alt.Tooltip("shots:Q", title="Shots"), alt.Tooltip("points:Q", title="Points per shot", format=".2f"),
                 alt.Tooltip("quality:Q", title="An average player's points per shot", format=".2f"),
                 alt.Tooltip("feet:Q", title="Feet from the rim")])
    st.altair_chart(on_court(dots, legend=LEGEND), width="content")


def playbook_tab(seasons):
    """Everything the simple engine doesn't record."""
    ours = st.radio("Side", ["Your offense", "Your defense"], horizontal=True, key="lab_play_side",
                    label_visibility="collapsed") == "Your offense"
    pct, one, two = (st.column_config.NumberColumn(format=f) for f in ("%.0f%%", "%.1f", "%.2f"))
    config = {"share": pct, "points per 100": one, "difference": SIGNED, "± error": one, "look quality": two,
              "points per shot": two}

    def table(key, what):
        rows = lab.playbook(seasons, key, ours)
        if not rows:
            st.caption(f"Not enough possessions by {what} yet.")
            return
        _table([{what: r["name"], "verdict": r["verdict"], "possessions": r["possessions"], "share": 100 * r["share"],
                 "points per 100": r["points"], "difference": r["diff"], "± error": r["error"],
                 "look quality": r["quality"], "points per shot": r["scored"]} for r in rows], config)

    st.subheader("Your plays" if ours else "Plays run against you")
    table("play", "play")
    st.caption("Points per 100 possessions, adjusted for the opponent and home court. **Look quality** is the points per shot "
               "an average player would score from the same spots with the same space.")
    st.subheader("Against each defense" if ours else "Your defenses")
    table("defense", "defense")
    st.subheader("Against each way of guarding the pick" if ours else "How you guard the pick")
    table("coverage", "coverage")
    st.caption("Switch means the two defenders traded men, whatever the coverage would have been.")
    if not ours:
        st.subheader("Your gameplans")
        table("focus", "attention")
        st.caption("Possessions with someone on the floor you gave extra attention. When there were several, the one listed first "
                   "in Double, Deny, Tight, Sag off counts. You plan for good teams and stars, so compare with care.")

    column = st.radio("Plays against", ["defense", "coverage"], horizontal=True, key="lab_grid",
                      format_func={"defense": "Defenses", "coverage": "Pick coverages"}.get)
    grid = lab.matchup_grid(seasons, ours, column)
    if grid:
        columns = sorted({c for _, c in grid})
        _table([{"play": p, **{c: grid.get((p, c), (None,))[0] for c in columns}} for p in sorted({p for p, _ in grid})],
               {c: st.column_config.NumberColumn(format="%.0f") for c in columns})
        st.caption("Points per 100 possessions. None: fewer than 20 possessions. One cell is a small sample.")

    rows = lab.shot_rows(seasons, ours)
    st.subheader("Shot chart" if ours else "Shots you allow")
    shown = rows
    if ours:
        names = [r["name"] for r in lab.shooters(rows, min_shots=1)]
        who = st.selectbox("Player", ["Everyone"] + names, key="lab_shooter")
        shown = [r for r in rows if who in ("Everyone", r["player"])]
    if shown:
        shot_chart(shown)
        st.caption("Bigger hexagons: more shots. Orange: more than 1 point per shot. Blue: less.")

    def shooting(title, found, label):
        st.subheader(title)
        _table([{label: ACTION_NAMES.get(r["name"], r["name"]), "shots": r["shots"], "distance": r["feet"], "space": r["space"],
                 "look quality": r["quality"], "points per shot": r["points"], "shot making": r["extra"], "± error": r["error"]}
                for r in found],
               {"distance": st.column_config.NumberColumn(format="%.1f ft"), "space": st.column_config.NumberColumn(format="%.1f ft"),
                "look quality": two, "points per shot": two, "shot making": st.column_config.NumberColumn(format="%+.2f"),
                "± error": two})

    if ours:
        shooting("Shot quality and shot making", lab.shooters(rows), "player")
        if who != "Everyone":
            shooting(f"How {who} gets shots", lab.shot_types(rows, who), "shot")
    else:
        found = lab.defenders(rows)
        if found:
            st.subheader("Your defenders")
            _table([{"player": r["name"], "shots faced": r["shots"], "space given": r["space"], "look quality": r["quality"],
                     "points per shot": r["points"], "above average": r["extra"], "± error": r["error"]} for r in found],
                   {"space given": st.column_config.NumberColumn(format="%.1f ft"), "look quality": two, "points per shot": two,
                    "above average": st.column_config.NumberColumn(format="%+.2f"), "± error": two})
            st.caption("Shots taken with him as the nearest defender. **Above average** is points per shot beyond what an average "
                       "shooter would score from those looks, so minus is good. Small **space given** is good too.")
    shooting("By how the shot came about", lab.shooters(rows, "action"), "shot")
    st.caption("**Space** is the distance to the nearest defender. **Shot making** is points per shot beyond the look quality.")

    pairs = lab.assist_pairs(rows) if ours else []
    if pairs:
        st.subheader("Best connections")
        _table([{"passer": a, "scorer": b, "baskets": n, "points": pts} for a, b, n, pts in pairs])

    left, right = st.columns(2)
    shown = {"bucket": "", "points": "points per 100", "error": "± error"}
    config = {"points per 100": one, "± error": one}
    with left:
        st.subheader("Passes")
        _table([{shown.get(k, k): v for k, v in r.items()} for r in lab.splits(seasons, "passes", [
            ("0 or 1", 0, 2), ("2 or 3", 2, 4), ("4 or more", 4, 99)], ours)], config)
    with right:
        st.subheader("Tired legs (your five)")
        _table([{shown.get(k, k): v for k, v in r.items()} for r in lab.splits(
            seasons, "tired" if ours else "def_tired",
            [("Fresh (under 25%)", 0, .25), ("Working (25-50%)", .25, .5), ("Tired (over 50%)", .5, 9)], ours)], config)
