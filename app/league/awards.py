"""Awards and races."""
import pandas as pd
import streamlit as st

from app.common import conference_select, highlight_you
from basketball_sim.simulation.media import awards


AWARD_COLUMNS = ["PPG", "RPG", "APG", "SPG", "BPG"]


def award_table(rows, first="award"):
    """Winners as a table: award, player or coach, team and the numbers behind it."""
    df = pd.DataFrame([{
        first: r[first], "name": r["name"], "team": r["team"], "class": r.get("class"), "position": r.get("position"),
        **{k: r.get(k) for k in AWARD_COLUMNS}, "record": r.get("record"), "last season": r.get("last_season"),
        "you": r["you"]} for r in rows]).reset_index(drop=True)
    df = df.dropna(axis=1, how="all")
    st.dataframe(highlight_you(df), hide_index=True, width="stretch", height=min(700, 38 + 35 * len(df)),
                 column_config={k: st.column_config.NumberColumn(format="%.1f") for k in AWARD_COLUMNS})


def page_awards(c):
    st.title("Awards")
    national_tab, conf_tab, race_tab, preseason_tab, mine_tab = st.tabs(
        ["National", "Conference", "The race", "Preseason", "My program"])
    with national_tab:
        rows = [r for r in c.award_rows() if r["scope"] != "conference"]
        if rows:
            award_table(rows)
        else:
            st.info("National awards are announced on Selection Sunday, and the Final Four's Most Outstanding Player "
                    "after the title game. See **The race** for who leads.")
    with conf_tab:
        conf = conference_select(c, "award_conf")
        rows = c.award_rows("conference", conf)
        if rows:
            award_table(rows)
        else:
            st.info("Conference awards are announced when the regular season ends.")
    with race_tab:
        if c.season.awards.get("national"):
            st.info("The votes are in. See **National**.")
        elif not c.season.games:
            st.info("The races start with the first games.")
        else:
            st.caption("Leaders if the season ended today.")
            labels = dict(awards.NATIONAL)
            race = c.award_race()
            pick = st.selectbox("Award", [k for k in labels if race.get(k)], format_func=labels.get)
            award_table([{**r, "rank": i} for i, r in enumerate(race[pick], start=1)], first="rank")
    with preseason_tab:
        pre = c.media.preseason_awards
        if not pre:
            st.info("Preseason awards come out before next season starts.")
        else:
            conf = st.selectbox("Teams", ["National"] + sorted(c.season.membership),
                                format_func=lambda x: x if x == "National" else c.season.conferences[x]["short_name"])
            chosen = {"national": pre["national"]} if conf == "National" else \
                {"conference": {conf: pre["conference"][conf]}}
            names = {k: v["short_name"] for k, v in c.season.conferences.items()}
            award_table([{**r, "award": f"Preseason {r['award']}", "team": c.team_name(r["team"]),
                          "you": r["team"] == c.team_id} for r in awards.rows(chosen, names)])
            st.caption("Predicted before the first game from talent, last season and the strength of the team.")
    with mine_tab:
        rows = c.award_rows(mine=True)
        st.subheader("This season")
        if rows:
            award_table(rows)
        else:
            st.caption("Nothing yet.")
        past = [r for r in c.award_history() if r["season"] != c.season.season]
        if past:
            st.subheader("Past seasons")
            st.dataframe(pd.DataFrame(past)[["season", "award", "name", "class", "PPG", "RPG", "APG", "record"]].iloc[::-1],
                         hide_index=True, width="stretch")
