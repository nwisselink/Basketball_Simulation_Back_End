"""The home page."""
import pandas as pd
import streamlit as st

from app.coach.play_controls import coach_button, play_action, postseason_controls
from app.common import PHASE_LABELS, ROUND_LABELS, flash, go_to, run_action, show_flash, team_banner
from app.league.news import show_column
from app.recruiting.in_season import show_news
from app.recruiting.offseason import show_signing


def page_home(c):
    s = c.summary()
    team_banner(c, c.team_id,
                f"{c.season.season} · {c.season.conferences[c.conference]['name']} · {PHASE_LABELS[c.phase]}")
    show_flash()

    m = st.columns(6)
    m[0].metric("Record", s["record"])
    m[1].metric("Conference", s["conf_record"], f"{s['conf_place']} of {s['conf_size']}", delta_color="off", delta_arrow="off")
    m[2].metric("Media poll", f"#{s['poll_rank']}" if s["poll_rank"] else "Unranked")
    m[3].metric("National rank (SRS)", f"#{s['srs_rank']}" if s["srs_rank"] else "–")
    m[4].metric("Rating (SRS)", f"{s['srs']:+.1f}")
    m[5].metric("Program prestige", f"{s['prestige']:.0f}" if s["prestige"] is not None else "–")

    st.divider()
    if c.live:
        g = c.live.game
        st.info(f"You're coaching a game: {g.away.name} {g.score['away']}, {g.home.name} {g.score['home']}.")
        if st.button("Back to the game", type="primary"):
            go_to("Live Game")
            st.rerun()
    elif c.phase == "regular_season":
        st.progress(s["rounds_played"] / max(1, s["rounds_total"]),
                    text=f"Regular season: {s['rounds_played']} of {s['rounds_total']} dates played")
        b = st.columns(4)
        coach_button(c, b[0])
        if b[1].button("Play next game", width="stretch"):
            play_action(c, "Playing...", c.play_until_next_game)
        if b[2].button("Play next date (all teams)", width="stretch"):
            play_action(c, "Playing...", c.play_next_round, "You didn't play on this date.")
        if b[3].button("Sim rest of regular season", width="stretch"):
            play_action(c, "Simulating the regular season...", c.sim_regular_season, "Regular season complete.")
        recruiting_reminder(c)
    elif c.phase == "postseason":
        postseason_controls(c)
        recruiting_reminder(c)
    elif c.phase == "season_complete":
        champ = c.season.ncaa["champion"]
        result = c.history[-1].get("user_ncaa") if c.history else None
        st.success(f"National champion: **{c.team_name(champ)}**. Your season: {s['record']}, "
                   f"{ROUND_LABELS.get(result, f'missed the {c.league_name} Tournament')}.")
        won = [r for r in c.award_rows(mine=True) if r["id"]]
        if won:
            st.markdown("**Awards:** " + " · ".join(f"**{r['name']}**: {r['award']}" for r in won[:6])
                        + (f" · and {len(won) - 6} more on the Awards page" if len(won) > 6 else ""))
        if c.nil_mode == "manual":
            open_deals = [r for r in c.retention_rows() if r["deal"] < r["ask"]]
            if open_deals:
                st.warning(f"{len(open_deals)} returning players have less than they asked for in NIL money. "
                           "This is your last chance to make deals on the **NIL** page before they decide.")
        if st.button("Start the offseason", type="primary"):
            run_action("Graduations, the NBA Draft, development and the transfer portal...", c.begin_offseason)
            gone = sum(p["team"] == c.team_id for p in c.drafts[-1]["picks"]) if c.phase == "recruiting" else 0
            flash("Offseason started. " + (f"{gone} of your players {'was' if gone == 1 else 'were'} picked in the NBA Draft. " if gone else "")
                  + "Head to Recruiting to make offers.")
            st.rerun()
    elif c.phase == "recruiting":
        st.info(f"Offseason. You have {c.open_spots} open scholarships. "
                + ("Your assistants have made offers; review them" if c.auto_recruiting else "Make offers")
                + " on the **Recruiting** page, then sign your class.")

    if c.last_reports and c.last_reports["season"] == c.season.season and c.phase == "regular_season" \
            and s["rounds_played"] == 0:
        with st.expander("Signing day results", expanded=True):
            show_signing(c, c.last_reports)

    if c.media.columns:
        column = c.media.columns[-1]
        with st.container(border=True):
            st.subheader(f"Around the league: {column['title']}")
            show_column(c, column, 4)
            if st.button("All the news"):
                go_to("League News")
                st.rerun()

    left, right = st.columns(2)
    rows = c.schedule_rows()
    played = [r for r in rows if r["result"]]
    upcoming = [r for r in rows if not r["result"]]
    with left:
        st.subheader("Recent results")
        if played:
            st.dataframe(pd.DataFrame(played[-6:][::-1])[["date", "opponent", "site", "result", "score", "type"]],
                         hide_index=True, width="stretch")
        else:
            st.caption("No games yet.")
    with right:
        st.subheader("Up next")
        if upcoming:
            st.dataframe(pd.DataFrame(upcoming[:6])[["date", "opponent", "site", "type"]],
                         hide_index=True, width="stretch")
        else:
            st.caption("Nothing scheduled.")

    news = c.recruiting_news(8)
    if news:
        st.subheader("Recruiting news")
        show_news(news)


def recruiting_reminder(c):
    """One line on the state of recruiting, with a warning when hours are going to waste."""
    rec = c.recruits
    if not rec:
        return
    used, total = sum(sum(r.plan.values()) for r in c.classes), rec.ic["weekly_hours"]
    status = f"Recruiting: {len(rec.user_commits())} of {rec.total_spots} scholarships filled"
    if c.auto_recruiting:
        st.caption(f"{status} · assistants are recruiting for you")
    elif rec.spots and used < total * 0.6:
        st.warning(f"{status}, and only {used:.0f} of your {total} weekly hours are in use. "
                   "Set targets on the **Recruiting** page or turn on automatic recruiting.")
    else:
        st.caption(f"{status} · {used:.0f} of {total} weekly hours in use on {sum(len(r.plan) for r in c.classes)} targets")
