"""Conference tournaments and the NCAA bracket."""
import pandas as pd
import streamlit as st

from app.coach.play_controls import postseason_controls
from app.common import ROUND_LABELS, highlight_you, show_flash


def postseason_rows(c, games):
    """Table rows for postseason games, played or not."""
    seeds = c.season.ncaa.get("seeds", {})

    def label(team, stage):
        if team is None:
            return "TBD"
        return f"({seeds[team]['seed']}) {c.team_name(team)}" if stage == "ncaa" else c.team_name(team)

    scores = {(g["date"], frozenset((g["home"], g["away"]))): {g["home"]: g["home_score"], g["away"]: g["away_score"]}
              for g in c.season.games if g["type"] in ("ncaa", "conference_tournament")}
    rows = []
    for g in games:
        a, b = g["teams"]
        score = scores.get((g["date"], frozenset(g["teams"]))) if g["winner"] else None
        rows.append({
            "date": g["date"],
            "event": g["region"] if g["stage"] == "ncaa" else c.season.conferences[g["conference"]]["short_name"],
            "round": ROUND_LABELS.get(g["round"], g["round"]), "team 1": label(a, g["stage"]),
            "score": f"{score[a]}-{score[b]}" if score else "", "team 2": label(b, g["stage"]),
            "winner": c.team_name(g["winner"]) if g["winner"] else "", "you": c.team_id in g["teams"]})
    return rows


def page_postseason(c):
    st.title("Postseason")
    show_flash()
    season = c.season
    if not season.conf_tourney:
        st.info("The postseason hasn't started yet. See **Top 25 & Brackets** for projections.")
        return
    if c.phase == "postseason":
        postseason_controls(c)
    if not season.postseason_games:  # season finished before games were kept by date
        st.caption("No day-by-day record for this postseason.")
        return
    day_tab, conf_tab, ncaa_tab = st.tabs(["By day", "Conference tournaments", f"{c.league_name} Tournament"])

    def table(games, drop=()):
        st.dataframe(highlight_you(pd.DataFrame(postseason_rows(c, games)).drop(columns=list(drop))),
                     hide_index=True, width="stretch")

    with day_tab:
        days = sorted({g["date"] for g in season.postseason_games})
        played = [d for d in days if all(g["winner"] for g in season.postseason_games if g["date"] == d)]
        current = len(played) - 1 if played else 0
        day = st.selectbox("Date", days, index=current, key=f"day_{season.season}_{len(played)}",
                           format_func=lambda d: d + ("" if d in played else " (upcoming)"))
        table([g for g in season.postseason_games if g["date"] == day], ["date"])

    with conf_tab:
        ids = sorted(season.conf_tourney, key=lambda k: season.conferences[k]["short_name"])
        pick = st.selectbox("Conference", ids, index=ids.index(c.conference),
                            format_func=lambda k: season.conferences[k]["short_name"])
        champ = season.conf_tourney[pick]["champion"]
        if champ:
            st.markdown(f"**Champion:** {c.team_name(champ)}")
        table([g for g in season.postseason_games if g["conference"] == pick], ["event"])
        st.dataframe(pd.DataFrame([
            {"conference": season.conferences[k]["short_name"],
             "champion": c.team_name(v["champion"]) if v["champion"] else "in progress",
             "regular season": c.team_name(v["regular_season_champion"]), "field": len(v["field"])}
            for k, v in season.conf_tourney.items()]), hide_index=True, width="stretch")

    with ncaa_tab:
        n = season.ncaa
        if not c.field_selected:
            st.info("The field is announced when every conference tournament has finished.")
            return
        if n.get("champion"):
            st.subheader(f"National champion: {c.team_name(n['champion'])}")
        seed = n["seeds"].get(c.team_id)
        st.markdown(f"You are the **{seed['seed']} seed** in the {seed['region']}." if seed
                    else f"You missed the {c.league_name} Tournament.")
        for tab, region in zip(st.tabs(season.ncaa_cfg["regions"] + ["Final Four"]),
                               season.ncaa_cfg["regions"] + ["Final Four"]):
            with tab:
                table([g for g in season.postseason_games if g["region"] == region], ["event"])
