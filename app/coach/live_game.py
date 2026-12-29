"""Coaching a game live."""
import time
from html import escape

import altair as alt
import pandas as pd
import streamlit as st

from app.coach.gameplan import DEFENSE_NOTES, player_plans
from app.coach.play_controls import play_action
from app.common import career, player_label, show_columns, ROUND_LABELS, go_to, show_flash
from app.lab.court import shot_map
from basketball_sim.engine.boxscore import display_name
from basketball_sim.engine.intermediate import own_calls
from basketball_sim.engine.schemes import COVERAGES, SWITCHING


def clock_text(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def score_flow_chart(live):
    """The user's lead over the course of the game."""
    g = live.game
    half, ot = g.period_seconds / 60, g.ot_seconds / 60
    regulation = half * g.periods
    rows = pd.DataFrame(live.margins, columns=["minute", "lead"])
    rows["state"] = [f"Up {m}" if m > 0 else f"Down {-m}" if m < 0 else "Tied" for m in rows["lead"]]
    rows["time"] = [f"{clock_text(60 * m)} played" for m in rows["minute"]]
    blue = "#338ced" if st.context.theme.type == "dark" else "#257de0"
    reach = max(10, rows["lead"].abs().max() + 2)
    base = alt.Chart(rows).encode(
        x=alt.X("minute:Q", title="Minutes played",
                scale=alt.Scale(domain=[0, regulation + ot * g.overtimes], nice=False),
                axis=alt.Axis(grid=False, values=[*range(0, int(regulation) + 1, 10)])),
        y=alt.Y("lead:Q", title="Your lead", scale=alt.Scale(domain=[-reach, reach]),
                axis=alt.Axis(tickCount=5, labelExpr="datum.value == 0 ? 'Tied' : format(datum.value, '+d')")))
    area = base.mark_area(interpolate="step-after", color=blue, opacity=0.1)
    line = base.mark_line(interpolate="step-after", color=blue, strokeWidth=2)
    zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#888", strokeWidth=1).encode(y="y:Q")
    near = alt.selection_point(nearest=True, on="pointerover", fields=["minute"], empty=False, clear="pointerout")
    crosshair = base.mark_rule(color="#888").encode(
        y=alt.value(0), y2=alt.value("height"), opacity=alt.condition(near, alt.value(0.6), alt.value(0)),
        tooltip=[alt.Tooltip("state:N", title="Score"), alt.Tooltip("time:N", title="Time")]).add_params(near)
    dot = base.mark_point(color=blue, filled=True, size=70).encode(
        opacity=alt.condition(near, alt.value(1), alt.value(0)))
    return (zero + area + line + crosshair + dot).properties(height=220)


def scoreboard(c, live):
    g = live.game

    def side(which):
        team = getattr(g, which)
        fouls = g.team_fouls["away" if which == "home" else "home"]
        bonus = " · double bonus" if g.double_bonus_at and fouls >= g.double_bonus_at else \
            " · bonus" if g._in_bonus(fouls) else ""
        ball = " · ball" if not live.finished and g.offense is team else ""
        rank = c.media.rank(team.id)
        name = escape((f"#{rank} " if rank else "") + team.name)
        return (f"<div style='flex:1;text-align:center;min-width:0'><div style='font-size:1.1rem;font-weight:600'>"
                f"{name}{ball}</div><div style='font-size:3.2rem;font-weight:700;line-height:1.1'>{g.score[which]}</div>"
                f"<div style='opacity:.7;font-size:.85rem'>Fouls {g.team_fouls[which]}{bonus} · "
                f"Timeouts {live.timeouts[which]}</div></div>")

    middle = "Final" + (f" ({g.period_name()})" if g.overtimes else "") if live.finished else \
        f"{g.period_name()}<br><span style='font-size:1.6rem;font-weight:700'>{clock_text(g.clock)}</span>"
    where = "Neutral site" if live.info["neutral"] else ""
    st.markdown(f"<div style='display:flex;align-items:center;gap:1rem'>{side('away')}"
                f"<div style='text-align:center'>{middle}<div style='opacity:.7;font-size:.8rem'>{where}</div></div>"
                f"{side('home')}</div>", unsafe_allow_html=True)


def page_live(c):
    live = c.live
    if not live:
        st.title("Live Game")
        show_flash()
        st.info("No game in progress. Press **Coach next game** on Home.")
        return
    auto = st.session_state.get("live_auto") and not live.finished
    speed = st.session_state.get("live_speed", 1.5)
    st.fragment(live_view, run_every=speed if auto else None)(c, live, auto, speed)


def live_view(c, live, auto, speed):
    """The whole gamecast. While auto-play is on this reruns every `speed` seconds."""
    if c.live is not live:
        return
    if auto and time.time() - st.session_state.get("live_tick", 0) >= speed * 0.8:
        st.session_state["live_tick"] = time.time()
        live.advance("possession")
        if live.stop_reason or live.finished:  # hand control back at every stoppage
            st.session_state["live_auto"] = False
            c.save()
            st.rerun()

    event = f"{career().league_name} Tournament" if live.info["type"] == "ncaa" else live.info["type"].replace("_", " ").capitalize()
    st.caption(f"{live.info['date']} · {event}"
               + (f" · {ROUND_LABELS.get(live.info['round'], '')}" if live.info["round"] else ""))
    scoreboard(c, live)
    st.progress(live.win_probability(), text=f"Your chance to win: {100 * live.win_probability():.0f}%")
    show_flash()
    live_error = st.session_state.pop("live_error", None)
    if live_error:
        st.error(live_error)

    def act(fn, *args, **kwargs):
        try:
            fn(*args, **kwargs)
        except (ValueError, RuntimeError) as e:
            st.session_state["live_error"] = str(e)
        c.save()
        st.rerun()

    if live.finished:
        st.success("Final. Recording the result also plays the rest of today's games.")
        if st.button("Record the result", type="primary"):
            go_to("Home")
            play_action(c, "Finishing the day's games...", c.finish_live_game)
    else:
        if live.stop_reason:
            st.info(f"**{live.stop_reason}.** Make your adjustments, then play on.")
        b = st.columns(6)
        if b[0].button("Pause" if auto else "Auto-play", type="primary", width="stretch"):
            st.session_state["live_auto"] = not auto
            st.session_state["live_tick"] = time.time()
            act(lambda: None)
        for col, label, until in ((b[1], "Next possession", "possession"), (b[2], "Next stoppage", "stoppage"),
                                  (b[3], "End of period", "period"), (b[4], "Sim to end", "end")):
            if col.button(label, width="stretch"):
                st.session_state["live_auto"] = False
                act(live.advance, until)
        if b[5].button(f"Timeout ({live.timeouts[live.user]})", width="stretch",
                       disabled=not live.timeouts[live.user],
                       help="Rests your five and ends the other team's scoring run."):
            act(live.call_timeout)

    left, right = st.columns([3, 2])
    with left:
        st.markdown("**Shots**")
        st.altair_chart(shot_map(live.game.plays, live.user), width="stretch")
        st.caption(f"● made, × missed, circled: the latest. Blue is you. {live.game.away.name} shoots on the left, {live.game.home.name} on the right."
                   + (" The simple engine only knows how far away a shot was, so the angle is a guess." if live.game.model == "simple" else ""))
        if not live.finished:
            live_controls(live, act)
        mine, theirs, compare = st.tabs(["My team", live.other.name, "Team stats"])
        columns = ["on", "name", "pos", "ovr", "energy", "PF", "MIN", "PTS", "FG", "3PT", "FT", "REB", "AST", "STL",
                   "BLK", "TOV"]
        config = {"on": st.column_config.CheckboxColumn("floor"),
                  "energy": st.column_config.ProgressColumn("energy", width="small", min_value=0, max_value=100, format="%d")}
        for tab, which in ((mine, live.user), (theirs, live.opp)):
            with tab:
                st.dataframe(show_columns(career(), pd.DataFrame(live.player_rows(which)), columns), hide_index=True, width="stretch",
                             height=492, column_config=config)
        with compare:
            st.dataframe(pd.DataFrame(live.team_rows()), hide_index=True, width="stretch")
    with right:
        st.markdown("**Score flow**")
        st.altair_chart(score_flow_chart(live), width="stretch")
        st.markdown("**Play-by-play**")
        with st.container(height=520):
            st.markdown(play_by_play(live.game.plays[-80:], live.other.name if live.opp == "home" else live.team.name,
                                     live.other.name if live.opp == "away" else live.team.name))


def live_controls(live, act):
    """Tactics and substitutions. Changes count from the next possession."""
    key = f"{live.info['date']}_{live.info['home']}"
    t, choices = live.tactics, live.game.tactic_choices()
    advanced = live.game.model != "simple"
    own = advanced and own_calls(live.team)  # he calls the plays and defenses of his playbook
    cols = st.columns(3)
    calls = {}
    for col, name, label, tip in (
            (cols[0], "tempo", "Tempo", "Push: more possessions, more tired legs. Slow: fewer possessions, "
                                               "good for protecting a lead or an upset."),
            (cols[1], "shots", "Shots" if advanced else "Offense", "Attack the rim: draws fouls, a few more turnovers. "
                                                 "Shoot threes: more threes, slightly worse looks."),
            (cols[2], "defense", "Defense", " ".join(f"{k}: {v}" for k, v in DEFENSE_NOTES.items())
             if advanced else "Zone: protects the rim and avoids fouls, gives up threes and "
                                                     "rebounds. Press: forces turnovers, gives up better shots and "
                                                     "tires you out.")):
        if own and name == "defense":
            col.caption("You call the defenses of your playbook: " + ", ".join(t["looks"]))
            continue
        options = choices[name]
        calls[name] = col.radio(label, options, index=options.index(t[name]), key=f"live_{name}_{key}", help=tip)
    if advanced:
        cols = st.columns(3)
        for col, name, label, tip in (
                (cols[0], "play", "Run", "About half of your set plays. The rest is a mix."),
                (cols[1], "switching", "Switching on screens", " ".join(f"{k}: {v}" for k, v in SWITCHING.items())),
                (cols[2], "coverage", "Guarding the pick", " ".join(f"{k}: {v['text']}" for k, v in COVERAGES.items()))):
            if own:
                break
            options = choices[name]
            calls[name] = col.selectbox(label, options, index=options.index(t[name]), key=f"live_{name}_{key}", help=tip)
        their = live.game.tactics[live.opp]
        guard = their["defense"] if "zone" in their["defense"] else (
            f"{their['defense']}, switching: {their['switching'].lower()}, pick: {their['coverage'].lower()}")
        st.caption(f"**{live.other.name}** runs {their['play'].replace('Balanced', 'a balanced offense')} · defense: {guard}")
    rows = live.player_rows(live.user)
    names = {r["id"]: player_label(career(), r["name"], r["pos"], r["height_in"], f"{r['ovr']:.0f}") for r in rows}
    d = st.columns([2, 1], vertical_alignment="bottom")
    options = [None] + [r["id"] for r in rows]
    calls["go_to"] = d[0].selectbox("Go-to player", options, index=options.index(t["go_to"]), key=f"live_go_{key}",
                                    format_func=lambda i: "Nobody in particular" if i is None else names[i],
                                    help="Shoots far more often when on the floor, but draws extra attention.")
    calls["foul"] = d[1].checkbox("Foul on purpose", value=t["foul"], key=f"live_foul_{key}",
                                  help="Foul as soon as they get the ball: stops the clock, gives up free throws.")
    if advanced:
        foes = sorted(live.other.roster, key=lambda p: (-p.minutes, -p.ovr))
        stoppers = {p.id: player_label(career(), display_name(p), p.position, p.measurables["height"],
                                       f"defense {p.ratings['perimeter_defense']:.0f}/{p.ratings['interior_defense']:.0f}")
                    for p in foes}
        with st.expander("Their players: double, deny, sag off, pick coverage, matchups", expanded=bool(t.get("players"))):
            calls["attack"] = st.selectbox(
                "Attack a defender", [None, *stoppers], index=[None, *stoppers].index(t.get("attack")), key=f"live_attack_{key}",
                format_func=lambda i: "Nobody in particular" if i is None else stoppers[i])
            box = {r["id"]: r for r in live.player_rows(live.opp)}
            calls["players"] = player_plans(
                [{"id": p.id, "name": display_name(p), "position": p.position, "height": p.measurables["height"],
                  "weight_lb": p.measurables["weight"], "ovr": p.ovr, "shooting": p.ratings["shooting"],
                  "finishing": p.ratings["finishing"]} for p in foes if p.minutes > 0 or box[p.id]["on"]],
                live.team.roster, t.get("players") or {}, f"live_players_{key}")
    if calls != {k: v for k, v in t.items() if k in calls}:
        act(live.set_tactics, **calls)

    floor = [r["id"] for r in rows if r["on"]]
    st.markdown("**On the floor** (tick five, then Sub)")
    able = {r["id"] for r in rows if not r["out"]}
    lineup_key = hash(tuple(sorted(floor)))
    five, grid = [], st.columns(3)
    # Roster order, so the boxes don't move around as minutes add up
    for i, p in enumerate(p for p in live.team.roster if p.id in able):
        if grid[i % 3].checkbox(names[p.id], value=p.id in floor, key=f"live_five_{key}_{lineup_key}_{p.id}"):
            five.append(p.id)
    d = st.columns([1, 2], vertical_alignment="center")
    if d[0].button("Sub" if len(five) == 5 else f"Sub ({len(five)} of 5 picked)", width="stretch",
                   disabled=len(five) != 5 or set(five) == set(floor)):
        act(live.set_lineup, five)
    subs = d[1].toggle("Automatic subs", value=not live.team.manual_subs, key=f"live_subs_{key}_{live.team.manual_subs}",
                       help="On: your rotation minutes decide. Making a sub yourself turns this off.")
    if subs == live.team.manual_subs:
        act(live.auto_subs, subs)


def play_by_play(plays, home, away):
    """Newest first."""
    lines = []
    for p in plays[::-1]:
        who = {"home": home, "away": away}.get(p["side"])
        text = f"{p['clock'] // 60}:{p['clock'] % 60:02d} "
        text += f"**{who}** " if who and p["kind"] not in ("timeout", "adjust", "known") else ""
        text += p["text"]
        if p["kind"] in ("score", "free_throw", "period"):
            text += f" **{p['away']}-{p['home']}**"
        lines.append(text)
    return "  \n".join(lines) or "Tip-off is next."
