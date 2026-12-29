"""Schedule, team profiles and standings."""
import pandas as pd
import streamlit as st

from app.coach.gameplan import scheme_text
from app.coach.live_game import play_by_play
from app.common import show_columns, highlight_you, team_banner
from basketball_sim.simulation.career import RATING_KEYS


def page_schedule(c):
    st.title("Schedule")
    rows = c.schedule_rows()
    if not rows:
        st.info("No games scheduled.")
        return
    df = pd.DataFrame(rows)
    st.dataframe(df[["date", "type", "round", "opponent", "site", "result", "score"]], hide_index=True,
                 width="stretch", height=min(700, 38 + 35 * len(df)))

    played = [r for r in rows if r["game_index"] is not None]
    if played:
        st.subheader("Box score")
        pick = st.selectbox("Game", played[::-1],
                            format_func=lambda r: f"{r['date'] or r['round']} · {r['site']} {r['opponent']} · "
                                                  f"{r['result']} {r['score']}")
        box = c.box_score(pick["game_index"])
        if box:
            st.markdown(f"**{box['away']} {box['final']['away']} @ {box['home']} {box['final']['home']}**"
                        + (f" ({box['final']['overtimes']} OT)" if box["final"]["overtimes"] else ""))
            periods = pd.DataFrame(box["periods"]).set_index("period")[["away", "home"]].T
            periods.columns = [f"H{p}" if p <= 2 else f"OT{p - 2}" for p in periods.columns]
            periods["Final"] = [box["final"]["away"], box["final"]["home"]]
            periods.index = [box["away"], box["home"]]
            st.dataframe(periods, width="stretch")
            cols = ["name", "MIN", "PTS", "FGM", "FGA", "3PM", "3PA", "FTM", "FTA", "OREB", "DREB", "REB",
                    "AST", "STL", "BLK", "TOV", "FOULS", "FLAGRANT"]
            for side in ("away", "home"):
                st.caption(box[side])
                bdf = pd.DataFrame(box["box_score"][side]).sort_values("MIN", ascending=False)
                st.dataframe(bdf.reindex(columns=cols), hide_index=True, width="stretch")
            if box["plays"]:
                with st.expander("Play-by-play (you coached this one)"):
                    st.markdown(play_by_play(box["plays"], box["home"], box["away"]))


def page_teams(c):
    st.title("Teams")
    confs = c.season.conferences
    f = st.columns(2)
    conf_ids = sorted(c.season.membership, key=lambda x: confs[x]["short_name"])
    conf = f[0].selectbox("Conference", ["All"] + conf_ids, key="teams_conf",
                          format_func=lambda x: "All conferences" if x == "All" else confs[x]["short_name"])
    choices = sorted((t for t, x in c.season.team_conf.items() if conf in ("All", x)), key=c.team_name)
    team = f[1].selectbox("Team", choices, index=choices.index(c.team_id) if c.team_id in choices else 0,
                          format_func=c.team_name, key=f"teams_pick_{conf}")
    meta, p = c.season.teams_meta[team], c.team_profile(team)
    team_banner(c, team, f"{meta['location']['city']}, {meta['location']['state']} · {confs[p['conference']]['name']}")

    m = st.columns(6)
    m[0].metric("Record", p["record"])
    m[1].metric("Conference", p["conf_record"], f"{p['conf_place']} of {len(c.season.membership[p['conference']])}",
                delta_color="off", delta_arrow="off")
    m[2].metric("Media poll", f"#{p['poll_rank']}" if p["poll_rank"] else "Unranked")
    m[3].metric("Computer average", f"#{p['ratings']['rank']}")
    m[4].metric("Projected Power", f"{p['ratings']['power']:+.1f}", f"#{p['ratings']['power_rank']}", delta_color="off", delta_arrow="off")
    m[5].metric("Prestige", f"{p['prestige']:.0f}" if p["prestige"] is not None else "–")
    if c.engine_mode != "simple":
        st.caption(scheme_text(c.scheme(team)))
    if team != c.team_id:
        margin = c.projected_margin(team)
        who = "Even game" if abs(margin) < 0.5 else f"You by {margin:.0f}" if margin > 0 else \
            f"{meta['name']} by {-margin:.0f}"
        if boost_text(c, team):
            st.caption(boost_text(c, team))
        st.markdown(f"**If you played them on a neutral floor:** {who}")

    roster_tab, schedule_tab, stats_tab, program_tab = st.tabs(["Roster", "Schedule", "Team stats", "Program"])
    with roster_tab:
        df = pd.DataFrame(c.roster_rows(team))
        st.dataframe(show_columns(c, df, ["jersey", "name", "position", "class", "ovr", "potential", "starter", "GP", "MPG", "PPG", "RPG",
                         "APG", "stars", "transfer_from", "honors"] + RATING_KEYS),
                     hide_index=True, width="stretch", height=38 + 35 * len(df))
    with schedule_tab:
        rows = c.schedule_rows(team)
        if rows:
            st.dataframe(pd.DataFrame(rows)[["date", "type", "round", "opponent", "site", "result", "score"]],
                         hide_index=True, width="stretch", height=min(700, 38 + 35 * len(rows)))
        else:
            st.caption("No games scheduled.")
    with stats_tab:
        if p["stats"]:
            rows = [{"stat": s["stat"], "value": f"{s['value']:.1%}" if 0 < s["value"] < 1 else f"{s['value']:.1f}",
                     "national rank": s["rank"]} for s in p["stats"]]
            st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
            st.caption("Rank 1 is the best, except pace and share of threes, where it is simply the most.")
        else:
            st.caption("No games yet.")
    with program_tab:
        st.markdown("**Recruits committed for next season**")
        if p["commits"]:
            st.dataframe(pd.DataFrame([
                {"name": f"{r['first_name']} {r['last_name']}", "position": r["position"],
                 "stars": r["recruiting"]["stars"], "rank": r["recruiting"]["rank"],
                 "hometown": r["recruiting"]["hometown"]} for r in p["commits"]]), hide_index=True, width="stretch")
        else:
            st.caption("None yet.")
        st.markdown("**Awards this season**")
        won = [r for r in c.award_rows() if r["team_id"] == team]
        if won:
            st.dataframe(pd.DataFrame(won)[["award", "name"]], hide_index=True, width="stretch")
        else:
            st.caption("None yet.")
        if p["all_time"]:
            st.markdown("**All-time in this career**")
            st.dataframe(pd.DataFrame([p["all_time"]]).drop(columns=["team", "name", "conference"]), hide_index=True,
                         width="stretch")


def boost_text(c, team):
    """What the difficulty settings do for a team, or nothing."""
    power, recruiting = c.opponents.power(team), c.opponents.recruiting(team)
    parts = ([f"{power:+.1f} points a game"] if power else []) + ([f"{recruiting:+d}% recruiting"] if recruiting else [])
    return "Difficulty settings: " + ", ".join(parts) + ". The player ratings don't include this." if parts else ""


def page_standings(c):
    st.title("Standings")
    confs = c.season.conferences
    conf_ids = sorted(c.season.membership, key=lambda x: confs[x]["short_name"])
    pick = st.selectbox("Conference", conf_ids, index=conf_ids.index(c.conference),
                        format_func=lambda x: confs[x]["short_name"])
    df = pd.DataFrame(c.standings(pick)).drop(columns=["team_id"])
    st.dataframe(highlight_you(df), hide_index=True, width="stretch")
