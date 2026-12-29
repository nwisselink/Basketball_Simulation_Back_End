"""Heat maps of the ball and the players, and who passes to whom."""
import math

import altair as alt
import numpy as np
import pandas as pd
import streamlit as st

from app.lab.common import _table
from app.lab.court import LEGEND, X, Y, on_court
from basketball_sim.analytics import lab

ANY = "Any"
WIDTH = 485


def _movement(seasons, ours, key):
    """Working out everybody's place takes a moment, so the last few results are kept."""
    kept = st.session_state.setdefault("lab_movement", {})
    if (key, ours) not in kept:
        for old in list(kept)[:-1]:  # keep one more, usually the other side of the ball
            del kept[old]
        with st.spinner("Drawing the floor..."):
            kept[key, ours] = lab.Movement(seasons, ours)
    return kept[key, ours]


def _colors(ours):
    """Yours are blue and theirs orange, as in the rest of the lab."""
    dark = st.context.theme.type == "dark"
    if ours:
        return ["#201d1a", "#0f4a96", "#2370cd", "#6aabf1", "#cce3fd"] if dark else ["#faf6ef", "#cce3fd", "#84b9f3", "#257de0", "#0e3d7e"]
    return ["#201d1a", "#5a2a0e", "#ae4c17", "#f08a4f", "#fde0cf"] if dark else ["#faf6ef", "#fcdcc9", "#f8ab80", "#f47230", "#8a3508"]


def _finer(data, parts=4):
    """The same squares cut into smaller ones, with a smooth way from one to the next. share stays what the
    whole square around it would have."""
    grid = data.pivot(index="y", columns="x", values="share").sort_index()

    def side(values):
        n, size = len(values), values[1] - values[0]
        at = (np.arange(n * parts) + .5) / parts - .5
        w = np.exp(-(at[:, None] - np.arange(n)) ** 2 / (2 * .75 ** 2))
        return values[0] + np.arange(n * parts) * size / parts, w / w.sum(axis=1, keepdims=True), size / parts

    (ys, down, step), (xs, across, _) = side(grid.index.to_numpy()), side(grid.columns.to_numpy())
    fine = down @ grid.to_numpy() @ across.T
    x, y = np.meshgrid(xs, ys)
    reach = 1.3 * step  # under the next one, or thin gaps show
    return pd.DataFrame({"x": x.ravel(), "x2": x.ravel() + reach, "y": y.ravel(), "y2": y.ravel() + reach, "share": fine.ravel().round(3)})


def heat_map(points, ours):
    rows = lab.heat(points)
    if not rows:
        st.info("Nothing to draw for this choice.")
        return
    data = pd.DataFrame(rows)
    busy = sorted(data["share"])
    top = max(.01, busy[int(.99 * (len(busy) - 1))])  # so the busiest squares don't wash out the rest
    data = _finer(data)
    data = data[data["share"] > .01 * top]
    squares = alt.Chart(data).mark_rect().encode(
        x=X, x2="x2:Q", y=Y, y2="y2:Q",
        color=alt.Color("share:Q", scale=alt.Scale(domain=[top * i / 4 for i in range(5)], range=_colors(ours), clamp=True, interpolate="rgb"),
                        legend=alt.Legend(title="Share of touches (%)", orient="top", format=".1f", gradientLength=220)),
        tooltip=[alt.Tooltip("share:Q", title="Share of touches (%)", format=".2f")])
    st.altair_chart(on_court(squares, width=WIDTH, over=True, legend=LEGEND), width="content")


def network_map(nodes, edges, ours, most=16):
    dark = st.context.theme.type == "dark"
    ink, surface = "#efefef" if dark else "#191919", "#201d1a" if dark else "#faf6ef"
    color = ("#338ced" if dark else "#257de0") if ours else ("#e76624" if dark else "#f47230")
    place = {n["name"]: (n["x"], n["y"]) for n in nodes}
    lines = []
    for e in edges[:most]:
        (x1, y1), (x2, y2) = place[e["passer"]], place[e["receiver"]]
        far = math.hypot(x2 - x1, y2 - y1) or 1.0
        ux, uy = (x2 - x1) / far, (y2 - y1) / far
        side, gap = .55, min(2.6, far / 3)  # the two directions run next to each other and stop at the dots
        lines.append({"x": x1 + ux * gap - uy * side, "y": y1 + uy * gap + ux * side, "x2": x2 - ux * gap - uy * side,
                      "y2": y2 - uy * gap + ux * side, "angle": math.degrees(math.atan2(ux, uy)), "pass": f"{e['passer']} to {e['receiver']}",
                      "passes": e["passes"], "points": e["points"], "shots": e["shots"]})
    dots = pd.DataFrame([{**n, "label": n["name"].split()[-1] if ours else n["name"]} for n in nodes])
    marks = []
    if lines:
        data = pd.DataFrame(lines)
        most_passes = float(data["passes"].max())
        tips = [alt.Tooltip("pass:N", title="Pass"), alt.Tooltip("passes:Q", title="Passes"),
                alt.Tooltip("shots:Q", title="Shot right away (%)", format=".0f"),
                alt.Tooltip("points:Q", title="Points per 100 possessions with it", format=".0f")]
        width = alt.StrokeWidth("passes:Q", scale=alt.Scale(domain=[0, most_passes], range=[.5, 8]), legend=None)
        shade = alt.Opacity("passes:Q", scale=alt.Scale(domain=[0, most_passes], range=[.25, .9]), legend=None)
        marks.append(alt.Chart(data).mark_rule(color=color).encode(x=X, y=Y, x2="x2:Q", y2="y2:Q", strokeWidth=width, opacity=shade, tooltip=tips))
        marks.append(alt.Chart(data.assign(x=data["x2"], y=data["y2"])).mark_point(shape="triangle", filled=True, color=color, opacity=1, size=70).encode(
            x=X, y=Y, angle=alt.Angle("angle:Q", scale=alt.Scale(domain=[0, 360], range=[0, 360])), tooltip=tips))
    base = alt.Chart(dots).encode(x=X, y=Y)
    marks.append(base.mark_circle(color=color, opacity=1, stroke=surface, strokeWidth=2).encode(
        size=alt.Size("touches:Q", scale=alt.Scale(domain=[0, float(dots["touches"].max())], range=[120, 1100]), legend=None),
        tooltip=[alt.Tooltip("name:N", title="Player"), alt.Tooltip("touches:Q", title="Touches"),
                 alt.Tooltip("given:Q", title="Passes made"), alt.Tooltip("received:Q", title="Passes caught"),
                 alt.Tooltip("lost:Q", title="Passes thrown away")]))
    halo = {"fontSize": 13, "fontWeight": 600, "dy": 26}
    marks.append(base.mark_text(stroke=surface, strokeWidth=4, strokeJoin="round", **halo).encode(text="label:N"))
    marks.append(base.mark_text(color=ink, **halo).encode(text="label:N"))
    st.altair_chart(on_court(*marks, width=WIDTH), width="content")


def _choice(column, label, options, key, name=str):
    counts = dict(options)
    return column.selectbox(label, [ANY, *counts], key=key,
                            format_func=lambda v: ANY if v == ANY else f"{name(v)} ({counts[v]})")


def floor_tab(seasons, key, team):
    """key: changes with the games and the team."""
    ours = st.radio("Side of the ball", ["Your offense", "Your defense"], horizontal=True, key="lab_floor_side",
                    label_visibility="collapsed") == "Your offense"
    m = _movement(seasons, ours, key)
    if not len(m):
        st.info("Floor maps need games played pass by pass with the advanced engine. Turn it on in the dashboard's Settings (for "
                "every team's games if you want to study other teams) and play on. Games from before this was added don't have them.")
        return

    def last_names(ids):
        return ", ".join(m.names[p].split()[-1] for p in ids)

    team = f"{team}|{ours}"  # new widgets for a new team or side
    f = st.columns([2, 1, 1])
    lineup = _choice(f[0], "Lineup", m.options("lineup")[:25], f"lab_floor_lineup|{team}", last_names)
    if ours:
        play = _choice(f[1], "Your offensive set", m.options("play"), f"lab_floor_play|{team}")
        rules = _choice(f[2], "Their defense", m.options("defense"), f"lab_floor_def|{team}")
    else:
        rules = _choice(f[1], "Your defense", m.options("defense"), f"lab_floor_def|{team}")
        play = _choice(f[2], "Their offensive set", m.options("play"), f"lab_floor_play|{team}")
    mask = m.select(*(None if v == ANY else v for v in (play, rules, lineup)))
    n = m.possessions(mask)
    if not n:
        st.info("No possessions fit all of these choices. Set one of them back to Any.")
        return
    st.caption(f"{n:,} possessions and {int(mask.sum()):,} touches. The numbers in the lists are possessions."
               + (" That's a small sample." if n < 40 else ""))

    left, right = st.columns(2)
    with left:
        st.subheader("Heat map" if ours else "Defensive heat map")
        layers = ({"The ball": "ball", "Your players": "offense", "Their defenders": "defense"} if ours
                  else {"Your defenders": "defense", "The ball": "ball", "Their players": "offense"})
        g = st.columns(2)
        layer = g[0].selectbox("Show", list(layers), key=f"lab_floor_show_{ours}")
        who, mine = ANY, not layer.startswith("Their")
        if mine:
            on = [p for p in m.players() if lineup == ANY or p in lineup]
            who = g[1].selectbox("Player", [ANY, *on], key=f"lab_floor_who|{team}|{lineup}",
                                 format_func=lambda p: "Everyone" if p == ANY else m.names[p])
        heat_map(lab.places(m, mask, layers[layer], None if who == ANY else who), mine if layer != "The ball" else ours)
        notes = {"The ball": "Every catch, start and shot." if ours else "Where they have it. With a player chosen: when he is the closest defender.",
                 "Your players": "All five at every touch, with or without the ball.", "Your defenders": "All five at every touch.",
                 "Their defenders": "All five at every touch.", "Their players": "All five at every touch."}
        st.caption(notes[layer] + " The rim is at the bottom.")
    nodes, edges = lab.network(m, mask)
    with right:
        st.subheader("Passing network" if ours else "Their passing network")
        st.caption("Bigger dots: more touches. Thicker lines: more passes, toward the arrow. Everyone is roughly where he usually has it "
                   "(mirrored plays turned to the same side, then spread out so you can read it)." + ("" if ours else " Their players go by size, because every opponent is in here."))
        network_map(nodes, edges, ours)

    one, whole = st.column_config.NumberColumn(format="%.1f%%"), st.column_config.NumberColumn(format="%.0f")
    left, right = st.columns(2)
    with left:
        st.subheader("Passes from player to player")
        _table([{"from": e["passer"], "to": e["receiver"], "passes": e["passes"], "share": e["share"], "quick shot": e["shots"],
                 "points per 100": e["points"]} for e in edges[:40]],
               {"share": one, "quick shot": one, "points per 100": whole}, height=320)
    with right:
        st.subheader("Where passes are caught")
        _table([{"place": r["area"], "passes": r["passes"], "share": r["share"], "quick shot": r["shots"], "points per 100": r["points"]}
                for r in lab.pass_areas(m, mask)], {"share": one, "quick shot": one, "points per 100": whole})
    st.caption("**Quick shot**: shot right after the catch. **Points per 100** counts the possessions that had such a pass. A completed pass means no turnover yet, so all of these "
               "run higher than the team's average: compare them with each other.")
    st.subheader("Who handles it")
    _table([{"player": r["name"], "touches": r["touches"], "passes made": r["given"], "passes caught": r["received"], "thrown away": r["lost"],
             "thrown away %": 100 * r["lost"] / max(1, r["given"] + r["lost"])} for r in nodes], {"thrown away %": one})
