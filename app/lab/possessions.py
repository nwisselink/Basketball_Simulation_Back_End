"""How possessions end."""
import altair as alt
import pandas as pd
import streamlit as st

from app.lab.common import _table
from basketball_sim.analytics import lab


def ends_chart(b):
    """Points per attempt for each kind of shot and trips to the line, the program next to its opponents."""
    dark = st.context.theme.type == "dark"
    colors = ["#338ced", "#e76624"] if dark else ["#257de0", "#f47230"]
    sides = [("us", "You"), ("them", "Opponents")]
    rows = pd.DataFrame([{"end": label, "side": name, "points": round(b[side]["chances"][k]["points"], 2),
                          "attempts": b[side]["chances"][k]["count"]}
                         for k, label in lab.ENDS if k != "turnover" for side, name in sides])
    order = [label for k, label in lab.ENDS if k != "turnover"]
    base = alt.Chart(rows).encode(
        y=alt.Y("end:N", sort=order, title=None, axis=alt.Axis(labelLimit=200, ticks=False, domain=False),
                scale=alt.Scale(paddingInner=0.35)),
        yOffset=alt.YOffset("side:N", sort=["You", "Opponents"], scale=alt.Scale(paddingInner=0.12)),
        x=alt.X("points:Q", title="Points per attempt", axis=alt.Axis(tickCount=5)),
        tooltip=[alt.Tooltip("side:N", title="Team"), alt.Tooltip("end:N", title="Attempt"),
                 alt.Tooltip("points:Q", title="Points per attempt", format=".2f"),
                 alt.Tooltip("attempts:Q", title="Attempts", format=",")])
    bars = base.mark_bar(cornerRadiusEnd=4).encode(color=alt.Color(
        "side:N", title=None, scale=alt.Scale(domain=["You", "Opponents"], range=colors), legend=alt.Legend(orient="top")))
    text = base.mark_text(align="left", dx=5, color="#efefef" if dark else "#191919").encode(
        text=alt.Text("points:Q", format=".2f"))
    st.altair_chart((bars + text).properties(height=260), width="stretch")


def possessions_tab(seasons):
    b = lab.breakdown(seasons)
    us, them = b["us"], b["them"]
    m = st.columns(4)
    m[0].metric("Points per 100 possessions", f"{100 * us['points']:.1f}")
    m[1].metric("Allowed per 100", f"{100 * them['points']:.1f}")
    m[2].metric("Net", f"{100 * (us['points'] - them['points']):+.1f}")
    m[3].metric("Possessions studied", f"{us['possessions'] + them['possessions']:,}")

    st.subheader("What each kind of attempt is worth")
    ends_chart(b)
    st.caption("Every shot counts, also misses your team rebounded. Free throws after a made basket count with the basket, so a "
               "bar can be a little above the points per shot below. Free throws: per trip to the line.")
    st.subheader("How possessions end")
    _table([{"ends with": label, "you": 100 * us["ends"][k]["share"], "opponents": 100 * them["ends"][k]["share"]}
            for k, label in lab.ENDS]
           + [{"ends with": "(any) after an offensive rebound", "you": 100 * us["second_chance"],
               "opponents": 100 * them["second_chance"]}],
           {k: st.column_config.NumberColumn(format="%.1f%%") for k in ("you", "opponents")})
    st.caption("By the last thing that happened. A miss your team rebounds doesn't end the possession.")
    st.subheader("Shooting by distance")
    pct = st.column_config.NumberColumn(format="%.1f%%")
    _table([{"shot": label, "your share": 100 * us["zones"][k]["share"], "your FG%": 100 * us["zones"][k]["made"],
             "your points per shot": us["zones"][k]["points"], "opponent share": 100 * them["zones"][k]["share"],
             "opponent FG%": 100 * them["zones"][k]["made"], "opponent points per shot": them["zones"][k]["points"]}
            for k, label in lab.ZONES],
           {**{k: pct for k in ("your share", "your FG%", "opponent share", "opponent FG%")},
            **{k: st.column_config.NumberColumn(format="%.2f") for k in ("your points per shot",
                                                                         "opponent points per shot")}})
    st.subheader("Who finishes your possessions")
    _table([{"player": r["player"], "possessions": r["possessions"], "share": 100 * r["share"], "points each": r["points"],
             "turnover": 100 * r["turnovers"], "rim": 100 * r["rim"], "mid-range": 100 * r["mid"],
             "three": 100 * r["three"]} for r in lab.finishers(seasons)],
           {"points each": st.column_config.NumberColumn(format="%.2f"),
            **{k: pct for k in ("share", "turnover", "rim", "mid-range", "three")}})
    st.caption("**Points each** is for possessions he ended. His misses that your team rebounded aren't in it, so it "
               "runs higher than his points per shot.")
