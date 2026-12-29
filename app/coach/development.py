"""Training programs and how well every school develops players."""
import pandas as pd
import streamlit as st

from app.common import show_columns, flash, highlight_you, run_action, show_flash
from basketball_sim.simulation.career import RATING_KEYS
from basketball_sim.simulation.recruiting.development import INTENSITY, MAX_PRIORITY, PROGRAMS

LABELS = {k: k.replace("_", " ") for k in RATING_KEYS}
PLUS = st.column_config.NumberColumn(format="%+.1f")


def best_gains(gains, n=2):
    """'shooting +2.1, passing +1.0'"""
    top = sorted(((v, k) for k, v in gains.items() if v >= .05), reverse=True)[:n]
    return ", ".join(f"{LABELS[k]} {v:+.1f}" for v, k in top)


def page_development(c):
    st.title("Player Development")
    show_flash()
    schools = c.development_rows()
    mine = next(r for r in schools if r["you"])
    m = st.columns(3)
    m[0].metric("Development rating", f"{mine['rating']:.0f}", mine["grade"], delta_color="off", delta_arrow="off",
                help="How well your program develops players. 50 is average. It moves a little every year, and "
                     "players taken in the NBA Draft help it.")
    m[1].metric("National rank", f"#{mine['rank']}")
    m[2].metric("Growth compared with average", f"{mine['growth']:+.0f}%")

    team, report, league = st.tabs(["Your players", "Last summer", "Every program"])
    with team:
        your_players(c)
    with report:
        last_summer(c)
    with league:
        st.caption("The same recruit turns into a different player depending on where he goes. Ratings change a little every offseason.")
        st.dataframe(highlight_you(pd.DataFrame(schools).drop(columns=["team_id"])), hide_index=True, width="stretch", height=520,
                     column_config={"growth": st.column_config.NumberColumn("growth", format="%+.0f%%"), "rating": st.column_config.NumberColumn(format="%.0f"),
                                    "drafted": st.column_config.NumberColumn("NBA picks", help="In this career")})


def your_players(c):
    rows, plan = c.training_rows(), c.training_plan()
    if c.development == "simple":
        st.info("Players improve once a year, in the offseason. For weekly practice and training programs, turn on detailed "
                "player development in Settings.")
        st.dataframe(show_columns(c, pd.DataFrame(rows), ["name", "position", "class", "ovr", "potential", "ethic"]), hide_index=True, width="stretch")
        return
    editing = c.development == "manual" and c.phase != "recruiting"
    if c.phase == "recruiting":
        st.caption("The summer's work is done: see Last summer. Next season's plan can be set after signing day.")
    elif editing:
        st.caption(f"Pick what everybody works on and up to {MAX_PRIORITY} players who get extra time with the staff. Players improve every "
                   "week of the season, more if they play, and again over the summer with the plan you have when the offseason starts. "
                   "A program moves growth toward some ratings, it doesn't add any. Nobody grows past his potential.")
    else:
        st.caption("Your staff runs training. Set player development to manual in Settings to do it yourself.")
    intensity = plan["intensity"]
    if editing:
        intensity = st.radio("Practice during the season", list(INTENSITY), index=list(INTENSITY).index(intensity), horizontal=True,
                             key=f"intensity_{intensity}")
        now = INTENSITY[intensity]
        st.caption(f"{now['text']} Growth during the season x{now['growth']:g}, {now['points']:+.1f} points per game.")
    df = pd.DataFrame([{**r, "best": best_gains(r["gains"]), "trend": [x - r["trend"][0] for x in r["trend"]]} for r in rows])
    show = ["id", "name", "position", "class", "ovr", "potential", "ethic", "program", "priority", "gain", "best", "trend"]
    low, high = min(min(t) for t in df["trend"]), max(max(t) for t in df["trend"])
    config = {
        "id": None, "ethic": st.column_config.TextColumn("work ethic"), "gain": st.column_config.NumberColumn("this season", format="%+.1f"),
        "program": st.column_config.SelectboxColumn("training program", options=list(PROGRAMS), required=True, width="medium"),
        "priority": st.column_config.CheckboxColumn("extra time"), "best": st.column_config.TextColumn("improved most", width="medium"),
        "trend": st.column_config.LineChartColumn("gain by week", y_min=min(low, 0), y_max=max(high, .5))}
    if not editing:
        st.dataframe(show_columns(c, df, show), hide_index=True, width="stretch", column_config=config)
    else:
        key = f"training_{hash((c.season.season, c.week, tuple(sorted(plan['programs'].items())), tuple(plan['priority'])))}"
        edited = st.data_editor(show_columns(c, df, show), hide_index=True, width="stretch", key=key, column_config=config,
                                disabled=[x for x in show if x not in ("program", "priority")])
        b = st.columns(2)
        if b[0].button("Save training plan", type="primary"):
            run_action("Saving...", c.set_training, dict(zip(edited["id"], edited["program"])),
                       edited.loc[edited["priority"], "id"].tolist(), intensity)
            if "flash" not in st.session_state:
                flash("Training plan saved. It starts with the next week of practice.")
            st.rerun()
        if b[1].button("Ask the staff", help="Replaces your plan with theirs."):
            run_action("Saving...", c.set_training)
            if "flash" not in st.session_state:
                flash("Back to the staff's plan.")
            st.rerun()
    with st.expander("What the programs work on"):
        st.markdown("\n".join(f"- **{name}**: {p['text']} "
                              + (f"Extra: {', '.join(LABELS[k] for k in p['focus'])}." if p["focus"] else "") for name, p in PROGRAMS.items()))


def last_summer(c):
    rows = c.growth_report
    if not rows:
        st.info("After your first offseason, this shows how much everybody improved.")
        return
    df = pd.DataFrame([{**r, "total": r["season"] + r["summer"], "best": best_gains(r["gains"], 3)}
                       for r in sorted(rows, key=lambda r: -(r["season"] + r["summer"]))])
    st.caption("Everybody who had eligibility left and didn't go pro, including players who then transferred. Class is the year he had just finished.")
    levels = {"start", "now"} if c.hide_ratings else set()
    st.dataframe(df[[x for x in ("name", "position", "class", "program", "start", "season", "summer", "total", "now", "best")
                     if x not in levels]],
                 hide_index=True, width="stretch", column_config={
                     "season": PLUS, "summer": PLUS, "total": PLUS, "start": st.column_config.NumberColumn("a year ago"),
                     "now": st.column_config.NumberColumn("after"), "best": st.column_config.TextColumn("improved most", width="medium")})
