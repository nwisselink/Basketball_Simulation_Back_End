"""The courts: the half court every map in the lab is drawn on, in feet from the rim, and the live game's full court."""
import math

import altair as alt
import pandas as pd
import streamlit as st

X = alt.X("x:Q", scale=alt.Scale(domain=[-26, 26]), axis=None)
Y = alt.Y("y:Q", scale=alt.Scale(domain=[-6, 42]), axis=None)


LEGEND = 84  # pixels a color legend takes
BLUE, ORANGE = ("#257de0", "#338ced"), ("#f47230", "#e76624")  # you and them, light and dark


def _look():
    dark = st.context.theme.type == "dark"
    return {"floor": "#201d1a", "paint": "#2a2622", "lines": "#5d554b", "rim": "#e07a48"} if dark else \
        {"floor": "#faf6ef", "paint": "#f2e9db", "lines": "#cbbda6", "rim": "#d9632a"}


def court():
    """The lines."""
    def arc(radius, start, stop, name):
        steps = [start + (stop - start) * i / 40 for i in range(41)]
        return [(name, radius * math.cos(math.radians(a)), radius * math.sin(math.radians(a))) for a in steps]

    side = math.degrees(math.acos(21.65 / 22.15))
    lines = [("box", -25, -5.25), ("box", -25, 41.75), ("box", 25, 41.75), ("box", 25, -5.25), ("box", -25, -5.25),
             ("lane", -6, -5.25), ("lane", -6, 13.75), ("lane", 6, 13.75), ("lane", 6, -5.25),
             ("board", -3, -1.25), ("board", 3, -1.25), ("three", 21.65, -5.25), *arc(22.15, side, 180 - side, "three"),
             ("three", -21.65, -5.25), *arc(.75, 0, 360, "rim"),
             *[(n, x, y + 13.75) for n, x, y in arc(6, 0, 180, "free throw")], *arc(4, 0, 180, "restricted"),
             *[(n, x, y + 41.75) for n, x, y in arc(6, 180, 360, "center")]]
    return pd.DataFrame([{"line": n, "x": x, "y": y, "order": i} for i, (n, x, y) in enumerate(lines)])


def _drawn(lines, x, y, paint, look):
    """The floor under a drawing, and the lines."""
    under = alt.Chart(paint).mark_rect(color=look["paint"]).encode(x=x, x2="x2:Q", y=y, y2="y2:Q")
    over = alt.Chart(lines).mark_line(strokeWidth=1.75).encode(
        x=x, y=y, detail="line:N", order="order:Q",
        color=alt.condition("indexof(datum.line, 'rim') == 0", alt.value(look["rim"]), alt.value(look["lines"])))
    return under, over


def on_court(*marks, width=676, over=False, legend=0):
    """The marks with the court's lines under them, or over them. legend: pixels on top for one, so it
    doesn't squash the court."""
    look = _look()
    paint, lines = _drawn(court(), X, Y, pd.DataFrame([{"x": -6, "x2": 6, "y": -5.25, "y2": 13.75}]), look)
    layers = [*marks, lines] if over else [paint, lines, *marks]
    return alt.layer(*layers).properties(width=width, height=round(width * 48 / 52) + legend).configure_view(
        stroke=None, fill=look["floor"], cornerRadius=12)


def _full(x, y, right):
    """A spot in front of the left or the right rim, in feet from the top left corner of the full court."""
    return (88.75 - y, 25 - x) if right else (y + 5.25, 25 + x)


def shot_map(plays, user):
    """Every shot of a game. The visitors shoot at the left basket and the home team at the right one."""
    look, dark = _look(), st.context.theme.type == "dark"
    x = alt.X("x:Q", scale=alt.Scale(domain=[-1, 95], nice=False), axis=None)
    y = alt.Y("y:Q", scale=alt.Scale(domain=[51, -1], nice=False), axis=None)
    halves = []
    for right in (False, True):
        half = court()
        half["x"], half["y"] = zip(*(_full(a, b, right) for a, b in zip(half["x"], half["y"])))
        halves.append(half.assign(line=half["line"] + str(right)))
    paint = pd.DataFrame([{"x": a, "x2": a + 19, "y": 19, "y2": 31} for a in (0, 75)])
    layers = [*_drawn(pd.concat(halves), x, y, paint, look)]
    rows = []
    for p in plays:
        if "shot" in p:
            s = p["shot"]
            a, b = _full(s["x"], s["y"], p["side"] == "home")
            rows.append({"x": a, "y": b, "made": s["made"], "us": p["side"] == user, "shot": p["text"],
                         "time": f"{p['period_name']}, {p['clock'] // 60}:{p['clock'] % 60:02d}", "score": f"{p['away']}-{p['home']}"})
    if rows:
        shots = alt.Chart(pd.DataFrame(rows)).encode(
            x=x, y=y, color=alt.condition("datum.us", alt.value(BLUE[dark]), alt.value(ORANGE[dark])),
            tooltip=[alt.Tooltip("shot:N", title="Shot"), alt.Tooltip("time:N", title="Time"), alt.Tooltip("score:N", title="Score")])
        layers += [shots.transform_filter("!datum.made").mark_point(shape="M-.6,-.6L.6,.6M.6,-.6L-.6,.6", size=130, strokeWidth=2, filled=False, opacity=1),
                   shots.transform_filter("datum.made").mark_circle(size=75, opacity=1)]
        layers.append(alt.Chart(pd.DataFrame(rows[-1:])).mark_point(size=260, strokeWidth=1.5, opacity=1, color="#efefef" if dark else "#191919").encode(x=x, y=y))
    return alt.layer(*layers).properties(height=360).configure_view(stroke=None, fill=look["floor"], cornerRadius=12)
