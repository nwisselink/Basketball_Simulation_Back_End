"""Polls, picks, projected brackets and computer ratings."""
import pandas as pd
import streamlit as st

from app.common import conference_select, highlight_you
from basketball_sim.simulation.media import ratings
from basketball_sim.simulation.media.experts import EXPERTS


def page_media(c):
    st.title("Top 25 & Projected Brackets")
    media, season = c.media, c.season
    whole_numbers = {e["name"]: st.column_config.NumberColumn(format="%d") for e in EXPERTS}
    poll_tab, conf_tab, picks_tab, bracket_tab, bubble_tab, computer_tab = st.tabs(
        ["Media Top 25", "Conference polls", "Preseason & title picks", "Projected brackets", "Consensus & bubble",
         "Computer ratings"])

    with poll_tab:
        labels = [p["label"] for p in media.polls]
        i = st.selectbox("Poll", range(len(labels))[::-1], format_func=lambda k: labels[k])
        poll = media.polls[i]
        rows = []
        for r in poll["rows"]:
            move = "" if i == 0 else "NEW" if r["previous"] is None else \
                "–" if r["previous"] == r["rank"] else \
                f"Up {r['previous'] - r['rank']}" if r["previous"] > r["rank"] else f"Down {r['rank'] - r['previous']}"
            rows.append({"rank": r["rank"], "move": move, "team": c.team_name(r["team"]), "record": r["record"],
                         "points": r["points"], "1st place": r["first_place"],
                         **{e["name"]: r["ballots"].get(e["id"]) for e in EXPERTS}, "you": r["team"] == c.team_id})
        st.dataframe(highlight_you(pd.DataFrame(rows)), hide_index=True, width="stretch", height=920,
                     column_config=whole_numbers)
        if poll["others"]:
            st.caption("Others receiving votes: " + ", ".join(
                f"{c.team_name(o['team'])} {o['points']}" for o in poll["others"]))
        st.caption("A new poll comes out every week. Each expert's column is where they voted the team. Early ballots "
                   "lean on preseason expectations, which fade over the first two thirds of the season.")

    with conf_tab:
        conference_polls(c)
    with picks_tab:
        title_picks(c)

    with bracket_tab:
        if c.field_selected:
            st.info("The real field is out (see **Postseason**). These are the experts' final projections.")
            st.dataframe(pd.DataFrame(media.scorecard(season)).rename(columns={
                "teams_right": "teams right (of 68)", "exact_seed": "exact seed", "within_one": "within one seed"}),
                hide_index=True, width="stretch")
        expert = st.radio("Expert", EXPERTS, format_func=lambda e: e["name"], horizontal=True)
        st.markdown(f"**{expert['name']}**, *{expert['outlet']}* · {expert['style']}. {expert['bio']}")
        proj = media.projections[expert["id"]]
        st.caption(f"Projection as of {media.projections_date}")
        mine = proj["seeds"].get(c.team_id)
        st.markdown(f"Your team: **{mine} seed**" if mine else "Your team: **not in the field**")
        autos = set(proj["auto_bids"])

        def label(team):
            return c.team_name(team) + ("*" if team in autos else "")

        cols = st.columns(2)
        for k, (region, seeds) in enumerate(proj["bracket"].items()):
            with cols[k % 2]:
                st.markdown(f"**{region}**")
                st.dataframe(highlight_you(pd.DataFrame([
                    {"higher seed": f"({a}) " + " / ".join(label(t) for t in seeds[a]),
                     "lower seed": f"({b}) " + " / ".join(label(t) for t in seeds[b]),
                     "you": c.team_id in seeds[a] + seeds[b]}
                    for a, b in season.ncaa_cfg["first_round_matchups"]])), hide_index=True, width="stretch")
        st.caption("\\* projected conference champion (automatic bid). Two teams with a slash meet in the First Four.")
        for title, key in (("Last four in", "last_four_in"), ("First four out", "first_four_out"),
                           ("Next four out", "next_four_out")):
            st.markdown(f"**{title}:** " + ", ".join(c.team_name(t) for t in proj[key]))

    with bubble_tab:
        rows = media.consensus()
        you = next((r for r in rows if r["team"] == c.team_id), None)
        st.markdown(f"You're in **{you['brackets']} of {len(EXPERTS)}** brackets, average seed "
                    f"**{you['average_seed']}**." if you else "You aren't in any expert's bracket.")
        st.dataframe(highlight_you(pd.DataFrame([
            {"team": c.team_name(r["team"]), "conference": season.conferences[season.team_conf[r["team"]]]["short_name"],
             "record": f"{season.records[r['team']].w}-{season.records[r['team']].l}",
             "brackets": r["brackets"], "average seed": r["average_seed"],
             **{e["name"]: r["seeds"].get(e["id"]) for e in EXPERTS}, "you": r["team"] == c.team_id}
            for r in rows])), hide_index=True, width="stretch", height=640,
            column_config={**whole_numbers, "average seed": st.column_config.NumberColumn(format="%.1f")})

    with computer_tab:
        computer_ratings(c)


def conference_polls(c):
    polls = [p for p in c.media.polls if p.get("conferences")]
    if not polls:
        st.info("Conference polls start with the next poll.")
        return
    f = st.columns(2)
    with f[0]:
        conf = conference_select(c, "conf_poll")
    i = f[1].selectbox("Poll", range(len(polls))[::-1], format_func=lambda k: polls[k]["label"], key="conf_poll_week")
    place = {r["team_id"]: r for r in c.standings(conf)}
    preseason = {r["team"]: r["rank"] for r in polls[0]["conferences"][conf]}
    rows = [{"rank": r["rank"], "team": c.team_name(r["team"]), "points": r["points"], "1st place": r["first_place"],
             "preseason": preseason[r["team"]], "standings now": place[r["team"]]["place"],
             "conference record": place[r["team"]]["conf"], "you": r["team"] == c.team_id}
            for r in polls[i]["conferences"][conf]]
    df = pd.DataFrame(rows)
    st.dataframe(highlight_you(df if c.season.games else df.drop(columns=["standings now"])), hide_index=True,
                 width="stretch", height=min(660, 38 + 35 * len(df)))
    st.caption("The preseason poll predicts the regular season order of finish.")


def title_picks(c):
    """Who the experts said would win, next to who did."""
    media, season = c.media, c.season
    if not media.picks:
        st.info("The experts make their preseason picks before next season starts.")
        return

    def mark(team, winner):
        return c.team_name(team) + (" (correct)" if winner and team == winner else "")

    st.subheader("National title")
    final_four = set((season.ncaa.get("region_champions") or {}).values())
    labels = {"preseason": "Preseason picks", "bracket": "Selection Sunday picks"}
    for when, picks in media.picks["national"].items():
        st.markdown(f"**{labels[when]}**")
        st.dataframe(pd.DataFrame([
            {"expert": e["name"], "champion": mark(picks[e["id"]]["champion"], season.ncaa.get("champion")),
             "Final Four": ", ".join(c.team_name(t) + (" (correct)" if t in final_four else "")
                                     for t in picks[e["id"]]["final_four"])} for e in EXPERTS]),
            hide_index=True, width="stretch")

    st.subheader("Conference titles")
    conf = conference_select(c, "title_conf")
    picks, tourney = media.picks["conference"][conf], season.conf_tourney.get(conf, {})
    rows = []
    for e in EXPERTS:
        row = {"expert": e["name"],
               "regular season": mark(picks["preseason"]["regular"][e["id"]], tourney.get("regular_season_champion")),
               "tournament (preseason)": mark(picks["preseason"]["tournament"][e["id"]], tourney.get("champion"))}
        if "bracket" in picks:
            row["tournament (bracket out)"] = mark(picks["bracket"]["tournament"][e["id"]], tourney.get("champion"))
        rows.append(row)
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("**(correct)** marks picks that came true. Everyone picks both tournaments again when the real brackets come out.")


def computer_ratings(c):
    for s in ratings.SYSTEMS:
        st.markdown(f"**{s['name']}.** {s['about']}")
    f = st.columns(2)
    names = {s["id"]: s["name"] for s in ratings.SYSTEMS}
    sort = f[0].selectbox("Sort by", ["average"] + list(names), format_func=lambda x: names.get(x, "Average rank"))
    confs = c.season.conferences
    only = f[1].selectbox("Teams", ["All"] + sorted(c.season.membership, key=lambda x: confs[x]["short_name"]),
                          format_func=lambda x: "All conferences" if x == "All" else confs[x]["short_name"])
    rows = c.computer_rating_rows(None if only == "All" else only)
    if sort != "average":
        rows = sorted(rows, key=lambda r: r[f"{sort}_rank"])
    df = pd.DataFrame(rows).drop(columns=["team_id"])
    config = {"average": st.column_config.NumberColumn("avg rank", format="%.1f"),
              "sos_rank": st.column_config.NumberColumn("schedule rank", help="1 = hardest opponents so far"),
              **{f"{k}_rank": st.column_config.NumberColumn(f"{n} #") for k, n in names.items()},
              **{k: st.column_config.NumberColumn(n, format="%.1f") for k, n in names.items()}}
    st.dataframe(highlight_you(df), hide_index=True, width="stretch", height=640, column_config=config)
    if not c.season.games:
        st.caption("Before the first game only Projected Power tells teams apart. The other two need results.")
    st.caption(f"The selection committee still seeds the {c.league_name} field by SRS (margin adjusted for schedule), "
               "shown in Standings and on Home.")
