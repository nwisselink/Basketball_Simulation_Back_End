"""The buttons that play games."""
import streamlit as st

from app.common import flash, go_to, run_action


def flash_games(c, games, nothing):
    """Flash the user's last result plus any recruiting news from the days just played."""
    parts, kind = [], "success"
    if games:
        g = games[-1]
        home = g["home"] == c.team_id
        us, them = (g["home_score"], g["away_score"]) if home else (g["away_score"], g["home_score"])
        parts.append(f"{'W' if us > them else 'L'} {us}-{them} vs {c.team_name(g['away'] if home else g['home'])}")
        kind = "success" if us > them else "warning"
    elif nothing:
        parts.append(nothing)
        kind = "info"
    seen = st.session_state.pop("news_seen", None)
    if seen is not None and c.recruits:
        for x in c.recruits.news[seen:]:
            if x["kind"] == "signed":
                parts.append(f"{x['name']} ({x['stars']}-star {x['position']}) committed to you!")
            elif x["kind"] == "lost":
                parts.append(f"{x['name']} ({x['stars']}-star {x['position']}) chose {c.team_name(x['team'])}.")
    if parts and "flash" not in st.session_state:
        flash("  \n".join(parts), kind)


def play_action(c, label, fn, nothing=None):
    """Run something that plays games, flash what happened, and redraw. fn returns the games played."""
    st.session_state["news_seen"] = len(c.recruits.news) if c.recruits else None
    games = run_action(label, fn)
    if c.phase == "season_complete":
        champ = c.season.ncaa["champion"]
        st.session_state.pop("news_seen", None)
        flash(f"National champion: {c.team_name(champ)}", "balloons" if champ == c.team_id else "success")
    else:
        flash_games(c, c.user_games(games or []), nothing)
    st.rerun()


def postseason_controls(c):
    day = c.season.next_postseason_date
    stage = f"{c.league_name} Tournament" if c.field_selected else "Conference tournaments"
    seed = c.season.ncaa.get("seeds", {}).get(c.team_id)
    if c.still_alive:
        where = f" as a **{seed['seed']} seed** in the {seed['region']}" if seed else ""
        st.info(f"{stage}. Next games: **{day}**. You're still alive{where}.")
    elif c.field_selected:
        st.info(f"{stage}. Next games: **{day}**. " + ("You've been eliminated." if seed else
                                                      "You didn't make the field."))
    else:
        st.info(f"{stage}. Next games: **{day}**. Your conference tournament is over; "
                f"the {c.league_name} field is announced when they all finish.")
    if c.live:
        st.info("Finish the game you're coaching on the **Live Game** page first.")
        return
    b = st.columns(5 if not c.field_selected else 4)
    if c.still_alive:
        coach_button(c, b[-1])
    if b[0].button("Play next day", width="stretch"):
        play_action(c, "Playing...", c.play_next_postseason_day, f"Games of {day} are in.")
    if b[1].button("Play to my next game", width="stretch", disabled=not c.still_alive):
        play_action(c, "Playing...", c.play_until_next_postseason_game, f"The {c.league_name} field is set.")
    if not c.field_selected and b[2].button("Sim to Selection Sunday", width="stretch"):
        play_action(c, "Playing conference tournaments...", c.sim_to_selection_sunday, f"The {c.league_name} field is set.")
    if b[-2].button("Sim rest of postseason", width="stretch"):
        play_action(c, "Playing the rest of the postseason...", c.play_postseason)


def coach_button(c, column):
    if column.button("Coach next game", type="primary", width="stretch",
                     help="Play up to your next game and coach it live."):
        st.session_state["news_seen"] = len(c.recruits.news) if c.recruits else None
        st.session_state["live_auto"] = False
        live = run_action("Getting to game day...", c.start_live_game)
        flash_games(c, [], None if live else "No game to coach before this part of the season ended.")
        if live:
            go_to("Live Game")
        st.rerun()
