"""Stats tables."""
import pandas as pd
import streamlit as st

from app.common import hides_ratings, highlight_you, show_columns


def page_stats(c):
    st.title("Stats")
    played = c.games_played()
    st.caption(f"{c.season.season} · stats so far, updated after every game ({played} games played by you). "
               "The CSV tab holds finished seasons.")
    if not c.season.games:
        st.info("No games played yet this season.")
    mine_tab, players_tab, teams_tab, leaders_tab, csv_tab = st.tabs(
        ["My team", "All players", "Team stats", "Leaders", "Career CSVs"])

    players = pd.DataFrame(c.live_stats("players")) if c.season.games else pd.DataFrame()
    per_game = ["name", "class", "position", "ovr", "GP", "MPG", "PPG", "RPG", "APG", "SPG", "BPG", "TPG",
                "FG_PCT", "3P_PCT", "FT_PCT", "EFG_PCT", "TS_PCT"]
    totals = ["name", "GP", "MIN", "PTS", "FGM", "FGA", "3PM", "3PA", "FTM", "FTA", "OREB", "DREB", "REB",
              "AST", "STL", "BLK", "TOV", "FOULS", "FLAGRANT"]

    with mine_tab:
        if not players.empty:
            mine = players[players["team"] == c.team_id].sort_values(["MPG", "PPG"], ascending=False)
            st.subheader("Per game")
            st.dataframe(show_columns(c, mine, per_game), hide_index=True, width="stretch")
            st.subheader("Totals")
            st.dataframe(mine[totals], hide_index=True, width="stretch")

    with players_tab:
        if not players.empty:
            confs = c.season.conferences
            f = st.columns(4)
            conf = f[0].selectbox("Conference", ["All"] + sorted(c.season.membership),
                                  format_func=lambda x: x if x == "All" else confs[x]["short_name"])
            pos = f[1].multiselect("Position", ["PG", "SG", "SF", "PF", "C"])
            min_gp = f[2].number_input("Min games", 0, 60, max(1, round(0.6 * played)) if played else 0)
            sort = f[3].selectbox("Sort by", ["PPG", "RPG", "APG", "SPG", "BPG", "MPG", "TS_PCT", "3P_PCT"]
                                  + ([] if hides_ratings(c) else ["ovr"]))
            df = players[players["GP"] >= min_gp]
            if conf != "All":
                df = df[df["conference"] == conf]
            if pos:
                df = df[df["position"].isin(pos)]
            df = df.assign(team=df["team"].map(c.team_name)).sort_values(sort, ascending=False)
            st.caption(f"{len(df)} players")
            st.dataframe(show_columns(c, df, ["name", "team"] + per_game[1:]).head(300), hide_index=True, width="stretch", height=560)

    with teams_tab:
        if c.season.games:
            teams = pd.DataFrame(c.live_stats("teams"))
            cols = ["SRS_RANK", "name", "conference", "W", "L", "CONF_W", "CONF_L", "PPG", "OPP_PPG", "MARGIN",
                    "SRS", "PACE", "OFF_RTG", "DEF_RTG", "NET_RTG", "FG_PCT", "3P_PCT", "FT_PCT", "OPP_FG_PCT",
                    "TOV_RATE", "OREB_RATE"]
            teams["you"] = teams["team"] == c.team_id
            teams["conference"] = teams["conference"].map(lambda x: c.season.conferences[x]["short_name"])
            st.dataframe(highlight_you(teams[cols + ["you"]].reset_index(drop=True)), hide_index=True,
                         width="stretch", height=560)

    with leaders_tab:
        if c.season.games:
            stat = st.radio("Per game", ["PTS", "REB", "AST", "STL", "BLK", "3PM", "FTM"], horizontal=True)
            rows = c.leaders(stat, n=25)
            st.caption(f"Minimum {max(1, round(0.6 * played))} games played")
            if rows:
                st.dataframe(pd.DataFrame(rows).drop(columns=["player_id"]), hide_index=True, width="stretch")

    with csv_tab:
        name = st.selectbox("Table", ["player_seasons", "team_seasons", "player_careers", "team_all_time", "games"])
        rows = c.stats_table(name)
        if not rows:
            st.info("The CSVs get a season's rows when it finishes. Use the other tabs for this season so far.")
        else:
            named = show_columns(c, pd.DataFrame(c.with_names(rows))).rename(
                columns=lambda x: x.replace("NCAA_", f"{c.league_name}_"))
            data = named.to_csv(index=False).encode("utf-8-sig")
            only_mine = st.checkbox("Only my program", value=True)
            df = pd.DataFrame(rows)  # by id, which never changes
            if only_mine:
                if "team" in df.columns:
                    df = df[df["team"] == c.team_id]
                elif "teams" in df.columns:
                    df = df[df["teams"].str.contains(c.team_id, regex=False)]
                elif "home" in df.columns:
                    df = df[(df["home"] == c.team_id) | (df["away"] == c.team_id)]
            st.dataframe(named.loc[df.index], hide_index=True, width="stretch")
            st.download_button(f"Download {name}.csv", data,
                               file_name=f"{c.slug}_{name}.csv", mime="text/csv")
