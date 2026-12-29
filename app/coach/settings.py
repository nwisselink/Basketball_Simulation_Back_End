"""How much to manage and how good the other teams are."""
import pandas as pd
import streamlit as st

from app.coach.league_names import names_picker
from app.common import flash, run_action, show_flash
from basketball_sim.simulation.career import PRESETS
from basketball_sim.simulation.coaching.difficulty import LEVELS, MAX_POWER, MAX_RECRUITING

PRESET_NOTES = {
    "Simple": "Your assistants recruit for you and there is no NIL. Players improve once a year. You coach the games.",
    "Standard": "You recruit next year's class yourself. Your staff handles the NIL money and training.",
    "Advanced": "You recruit three classes at once make every NIL deal and run training. Your games use the "
                "advanced engine: plays, coverages, every pass and floor maps.",
    "Custom": "Pick each part yourself.",
}

FOG_HELP = ("You see height, weight, class and stats instead of overall, potential and the other ratings, for your own "
            "players too. Judge them by how they play. Scouting a recruit or transfer tells you if he is above or "
            "below average for recruits with as many stars (transfers: for all transfers), not his rating.")

ENGINE_NOTES = {"simple": "Simple", "mid_mine": "Intermediate for my games", "mid_all": "Intermediate for every game",
                "mine": "Advanced for my games", "all": "Advanced for every game"}


def options_picker(key, current):
    """Choose a preset, or each option on its own, and how plays are called. Returns the options as a dict."""
    chosen = _managing(key, {k: v for k, v in current.items() if k != "play_calling"})
    calling = current.get("play_calling", "simple")
    if chosen["engine"] != "simple":
        calling = st.select_slider("Play calling", ["simple", "advanced"], value=calling, format_func=str.capitalize, key=f"calling_{key}",
                                   help="Simple: pick a base offense and defense, such as Horns and man to man. Advanced: you only call plays and defenses "
                                        "from your playbook. Your assistants fill it, and the React app has the page to draw and change them.")
    return {**chosen, "play_calling": calling}


def _managing(key, current):
    names = list(PRESETS) + ["Custom"]
    now = next((n for n, o in PRESETS.items() if o == current), "Custom")
    preset = st.radio("Complexity", names, index=names.index(now), horizontal=True, key=f"preset_{key}",
                      label_visibility="collapsed")
    st.caption(PRESET_NOTES[preset])
    if preset != "Custom":
        return dict(PRESETS[preset])
    f = st.columns(5)
    recruiting = f[0].selectbox("Recruiting", [False, True], index=int(current["auto_recruiting"]), key=f"rec_{key}",
                                format_func=lambda a: "Assistants do it" if a else "I do it")
    modes = {"off": "Off", "auto": "On, staff spends the money", "manual": "On, I make the deals"}
    nil = f[1].selectbox("NIL", list(modes), index=list(modes).index(current["nil"]), format_func=modes.get,
                         key=f"nil_{key}")
    ahead = {0: "Next year's class only", 1: "Up to 2 years ahead", 2: "Up to 3 years ahead"}
    future = f[2].selectbox("How far ahead you recruit", list(ahead), index=current["future_classes"],
                            format_func=ahead.get, key=f"future_{key}")
    engine = f[3].selectbox("Game engine", list(ENGINE_NOTES), index=list(ENGINE_NOTES).index(current["engine"]),
                            format_func=ENGINE_NOTES.get, key=f"engine_{key}")
    growth = {"simple": "Simple, once a year", "auto": "Detailed, staff runs training", "manual": "Detailed, I run training"}
    development = f[4].selectbox("Player development", list(growth), index=list(growth).index(current["development"]),
                                 format_func=growth.get, key=f"development_{key}")
    return {"auto_recruiting": recruiting, "nil": nil, "future_classes": future, "engine": engine, "development": development}


def opponents_picker(key, now=None):
    """How good the computer's teams are: a level and two sliders for all of them. now: the
    difficulty.Opponents of a career. Returns {"level", "power", "recruiting"}."""
    names = list(LEVELS)
    level = st.radio("CPU difficulty", names, index=names.index(now.level if now else "Medium"), horizontal=True, key=f"level_{key}")
    st.caption(LEVELS[level]["text"])
    start = now.base if now and level == now.level else LEVELS[level]  # a new level moves the sliders
    f = st.columns(2)
    power = f[0].slider("Team power, all CPU teams", -MAX_POWER, MAX_POWER, float(start["power"]), 0.5, format="%+.1f points",
                        key=f"power_{key}_{level}", help="Points per game better or worse than their players. Works in both engines.")
    recruiting = f[1].slider("Recruiting, all CPU teams", -MAX_RECRUITING, MAX_RECRUITING, int(start["recruiting"]), 5, format="%+d%%",
                             key=f"recruit_{key}_{level}", help="More or fewer hours on every recruit, and more or less pull. "
                             "At -100% they only live off their name. At +100% they work twice as hard.")
    return {"level": level, "power": power, "recruiting": recruiting}


def opponent_extras(c):
    """Sliders for one conference or one team, on top of the ones for everybody."""
    cpu, season = c.opponents, c.season
    conferences = sorted(season.membership, key=lambda x: season.conferences[x]["short_name"])
    teams = sorted((t for t in season.teams if t != c.team_id), key=c.team_name)

    def name(who):
        return f"{season.conferences[who]['short_name']} (conference)" if who in season.membership else c.team_name(who)

    who = st.selectbox("Conference or team", conferences + teams, format_func=name, key="extra_who")
    now = cpu.extra.get(who, {"power": 0.0, "recruiting": 0})
    key = f"{who}_{now['power']}_{now['recruiting']}"
    f = st.columns(2)
    power = f[0].slider("Extra team power", -MAX_POWER, MAX_POWER, now["power"], 0.5, format="%+.1f points", key=f"extra_power_{key}")
    recruiting = f[1].slider("Extra recruiting", -MAX_RECRUITING, MAX_RECRUITING, now["recruiting"], 5, format="%+d%%",
                             key=f"extra_recruit_{key}")
    b = st.columns(3)
    if b[0].button("Set for " + name(who), type="primary", width="stretch",
                   disabled={"power": power, "recruiting": recruiting} == now):
        run_action("Updating...", c.set_opponent_extra, who, power, recruiting)
        st.rerun()
    if b[1].button("Remove", disabled=who not in cpu.extra, width="stretch"):
        run_action("Updating...", c.set_opponent_extra, who)
        st.rerun()
    if b[2].button("Remove all", disabled=not cpu.extra, width="stretch"):
        for x in list(cpu.extra):
            c.set_opponent_extra(x)
        st.rerun()
    if cpu.extra:
        st.dataframe(pd.DataFrame([{"for": name(x), "team power": v["power"], "recruiting": v["recruiting"]}
                                   for x, v in sorted(cpu.extra.items(), key=lambda x: name(x[0]))]),
                     hide_index=True, width="stretch",
                     column_config={"team power": st.column_config.NumberColumn(format="%+.1f"),
                                    "recruiting": st.column_config.NumberColumn(format="%+d%%")})


def page_settings(c):
    st.title("Settings")
    show_flash()
    st.subheader("How much do you want to manage?")
    chosen = options_picker(f"set_{'_'.join(str(v) for v in c.options.values())}", c.options)
    if st.button("Apply", type="primary", disabled=chosen == c.options):
        run_action("Updating...", lambda: c.set_options(**chosen))
        if "flash" not in st.session_state:
            flash("Settings updated.")
        st.rerun()
    st.markdown(
        "- **Recruiting**: spend weekly hours on recruits and make offers yourself, or leave it to your assistants.\n"
        "- **NIL**: pay to sign recruits and transfers and to keep your own players. Rival programs pay too.\n"
        "- **Recruiting ahead**: work next year's class plus the one or two after it. In the offseason, new classes "
        "open when the next season starts.\n"
        "- **Player development**: simple means everybody improves in the offseason. Detailed adds weekly practice, training programs, extra "
        "time for a few players and how hard you practice. Either way some programs develop players better than others.\n"
        "- **Game engine**: the simple one is quick and light. The intermediate one plays out every possession: the play, the "
        "screen, the switch, how many passes, shot spot, space and tired legs. It adds a playbook to Roster & Strategy and to "
        "live games, a Gameplan page for each opponent, and a Playbook to the Analytics Lab. The advanced one does all that and "
        "follows the ball from player to player, which adds Floor maps to the lab. Turned on for every game, you can study "
        "every other team that way too, but each day takes longer to play, most of all with the advanced engine. Games already played keep the data they had.")
    st.caption("Turning NIL off tears up the current deals. Turning later classes off drops the work you put into them.")
    st.divider()
    st.subheader("What is everyone called?")
    names = names_picker("settings", c.names)
    if st.button("Use these names", disabled=names is None or names == c.names):
        run_action("Updating...", c.set_names, names)
        if "flash" not in st.session_state:
            flash(f"The league now uses: {names['title']}.")
        st.rerun()
    st.caption("Only names and colors change. Ratings, prestige and results stay. News written before keeps the old names.")
    st.divider()
    st.subheader("What can you see?")
    hidden = st.toggle("Hide ratings on every team", value=c.hide_ratings, key=f"hide_ratings_{c.hide_ratings}", help=FOG_HELP)
    if hidden != c.hide_ratings:
        run_action("Updating...", c.set_hide_ratings, hidden)
        flash("Ratings are hidden." if hidden else "Ratings are back.")
        st.rerun()
    st.caption(FOG_HELP)
    st.divider()
    st.subheader("How good are the other teams?")
    cpu = c.opponents
    new = opponents_picker(f"set_{cpu.level}_{cpu.base['power']}_{cpu.base['recruiting']}", cpu)
    if st.button("Apply difficulty", type="primary", disabled=new == {"level": cpu.level, **cpu.base}):
        run_action("Updating...", lambda: c.set_opponents(**new))
        if "flash" not in st.session_state:
            flash("Difficulty updated.")
        st.rerun()
    st.caption("Choosing a level moves both sliders to what goes with it; you can move them again. It counts from the next game and "
               "the next week of recruiting. " + ("Gameplans need the intermediate or advanced engine: with the simple one, the level only changes how "
               "they adjust in games you coach live." if c.engine_mode == "simple" else ""))
    with st.expander("One conference or team", expanded=bool(cpu.extra)):
        st.caption("Added to the sliders for all CPU teams. A team gets its own number plus its conference's.")
        opponent_extras(c)
