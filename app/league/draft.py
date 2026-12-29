"""The NBA Draft: projections and results."""
import pandas as pd
import streamlit as st

from app.common import highlight_you, show_columns, show_flash

CHANCE = st.column_config.ProgressColumn("chance to be in it", min_value=0, max_value=100, format="%d%%")
ONE = {k: st.column_config.NumberColumn(format="%.1f") for k in ("ovr", "potential", "ppg", "rpg", "apg")}


def page_draft(c):
    st.title("NBA Draft")
    show_flash()
    waiting = c.phase != "recruiting"
    tabs = st.tabs((["Projected draft"] if waiting else []) + ["Results", "By program"])
    if waiting:
        with tabs[0]:
            projections(c)
    with tabs[-2]:
        results(c)
    with tabs[-1]:
        table = c.draft_table()
        if table:
            st.dataframe(highlight_you(pd.DataFrame(table).drop(columns=["team_id"])), hide_index=True, width="stretch", height=480,
                         column_config={"first_round": st.column_config.NumberColumn("first round"),
                                        "best_pick": st.column_config.NumberColumn("best pick")})
        else:
            st.info("Picks by program show up here after the first draft of your career.")


def projections(c):
    st.caption("If the draft were today. Scouts look at talent, upside, youth, size, scoring and national awards. The higher an underclassman "
               "is projected, the likelier he leaves after the season; players out of eligibility are always available. "
               + ("NIL deals keep your players around longer. " if c.nil else "") + "Projections change every week.")
    rows = c.draft_board(100)
    show = ["projected", "name", "school", "class", "position", "height_in", "ovr", "potential", "ppg", "rpg", "apg", "chance", "you"]
    config = {**ONE, "projected": st.column_config.NumberColumn("projected pick", help="Players can share a number, because not everybody "
              "ahead of them will leave."), "height_in": st.column_config.NumberColumn("height (in)"), "chance": CHANCE}
    df = pd.DataFrame([{**r, "chance": 100 * r["chance"]} for r in rows])
    mine = df[df["you"] & (df["projected"] <= 90)]
    st.subheader("Your prospects")
    if mine.empty:
        st.caption("Nobody on your team is on the scouts' lists.")
    else:
        st.dataframe(show_columns(c, mine, show[:-1]), hide_index=True, width="stretch", column_config=config)
    st.subheader("Top prospects")
    st.dataframe(highlight_you(show_columns(c, df[df["projected"] <= 60].reset_index(drop=True), show)), hide_index=True, width="stretch", height=560, column_config=config)


def results(c):
    if not c.drafts:
        st.info("The draft is held when you start the offseason.")
        return
    years = {d["year"]: d for d in c.drafts}
    year = st.selectbox("Year", sorted(years, reverse=True), key=f"draft_year_{len(years)}")
    df = pd.DataFrame([{**p, "school": c.team_name(p["team"]), "you": p["team"] == c.team_id} for p in years[year]["picks"]])
    only = st.toggle("Only my program", key="draft_mine")
    if only:
        df = df[df["you"]].reset_index(drop=True)
        if df.empty:
            st.caption(f"Nobody from your program was picked in {year}.")
            return
    show = ["pick", "round", "nba_team", "name", "school", "class", "position", "height_in", "ovr", "potential", "ppg", "projected", "you"]
    st.dataframe(highlight_you(show_columns(c, df, show)), hide_index=True, width="stretch", height=560 if len(df) > 14 else "auto",
                 column_config={**ONE, "nba_team": st.column_config.TextColumn("team"), "height_in": st.column_config.NumberColumn("height (in)"),
                                "projected": st.column_config.NumberColumn("was projected")})
