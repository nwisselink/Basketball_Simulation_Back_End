"""Start a new career or load one."""
import streamlit as st

from app.coach.league_names import names_picker
from app.coach.settings import FOG_HELP, opponents_picker, options_picker
from app.common import flash, show_flash
from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.career import PRESETS, Career, list_careers
from basketball_sim.simulation.league.success import margins


def available_seasons():
    folder = dl.CBB_DIR / "seasons"
    return sorted(p.name for p in folder.iterdir()
                  if (p / "season.json").exists() and (p / "conferences.json").exists())


def start_screen():
    st.title("College Basketball Coach")
    st.caption("Take over any program in the country and run it season after season.")
    show_flash()
    new_tab, load_tab = st.tabs(["New career", "Load career"])

    with new_tab:
        names = names_picker("new")
        seasons = available_seasons()
        season = st.selectbox("Starting season", seasons, index=0)
        membership = dl.load_cbb_season_conferences(season)
        conferences = {i: {**x, **names["conferences"][i]} for i, x in dl.load_cbb_conferences().items()}
        teams = {t["id"]: {**t, **names["teams"][t["id"]]} for t in dl.load_cbb_teams()}
        team_conf = {t: c for c, m in membership.items() for t in m}

        conf_ids = sorted(membership, key=lambda c: (not conferences[c]["power_conference"],
                                                     conferences[c]["short_name"]))
        conf_choice = st.selectbox("Conference", ["All"] + conf_ids,
                                   format_func=lambda c: c if c == "All" else conferences[c]["short_name"])
        pool = sorted((t for t in team_conf if conf_choice == "All" or team_conf[t] == conf_choice),
                      key=lambda t: teams[t]["name"])
        team_id = st.selectbox(
            "Program", pool,
            format_func=lambda t: f"{teams[t]['name']} {teams[t]['mascot']} "
                                  f"({conferences[team_conf[t]]['short_name']})")
        st.caption(f"{teams[team_id]['location']['city']}, {teams[team_id]['location']['state']} · "
                   f"conference talent level {conferences[team_conf[team_id]]['talent_mean']}")

        name = st.text_input("Career name", value=f"{teams[team_id]['name']} career")
        c1, c2 = st.columns(2)
        seed = c1.number_input("Random seed (0 = random)", min_value=0, value=0, step=1)
        regenerate = c2.checkbox("Generate brand-new rosters for every team",
                                 help="Otherwise the saved rosters for this season are used.")
        real, tuning = dl.load_current_success(), dl.load_cbb_settings()["roster_generation"]["current_success"]
        usable = bool(real) and (regenerate or real["season"] == season)
        success = st.slider("Current success in the starting rosters", 0, 100, round(100 * tuning["weight"]), 5, format="%d%%",
                            disabled=not usable, help="How much each team's players follow how good the program really is "
                            "right now, whatever its prestige. 0%: only its conference and luck. 100%: only real results.")
        if usable:
            ranks = margins(real, tuning["season_weights"])
            if team_id in ranks:
                st.caption(f"{teams[team_id]['name']}'s real results rank "
                           f"#{sorted(ranks, key=lambda t: -ranks[t]).index(team_id) + 1} of {len(ranks)}, mostly by {real['season']}.")
        elif real:
            st.caption("Saved rosters of later seasons keep the strength they grew into.")
        st.markdown("**How much do you want to manage?** You can change this any time in Settings.")
        options = options_picker("new", PRESETS["Standard"])
        fog = st.checkbox("Hide ratings on every team", help=FOG_HELP + " You can change this any time in Settings.")
        st.markdown("**How good are the other teams?** Single teams and conferences can be set in Settings later.")
        cpu = opponents_picker("new")
        if options["engine"] == "simple":
            st.caption("Gameplans need the intermediate or advanced engine. With the simple one, the level sets the sliders and how well they adjust in games you coach live.")
        existing = {slug for slug, _ in list_careers()}
        overwrite = False
        try:
            from basketball_sim.simulation.career import slugify
            slug = slugify(name)
        except ValueError:
            slug = None
        if slug in existing:
            overwrite = st.checkbox(f"A career called '{slug}' exists. Overwrite it?")

        if st.button("Start career", type="primary", disabled=slug is None or (slug in existing and not overwrite)):
            with st.spinner("Setting up the league..."):
                st.session_state["career"] = Career(name, team_id, start_season=season,
                                                    seed=int(seed) or None, regenerate_rosters=regenerate,
                                                    overwrite=overwrite, level=cpu["level"], power=cpu["power"],
                                                    cpu_recruiting=cpu["recruiting"],
                                                    current_success=success / 100, hide_ratings=fog, names=names, **options)
            flash(f"Welcome to {teams[team_id]['name']}, coach.")
            st.rerun()

    with load_tab:
        saves = list_careers()
        if not saves:
            st.info("No saved careers yet.")
        else:
            slug = st.selectbox("Saved careers", [s for s, _ in saves])
            if st.button("Load", type="primary"):
                path = dict(saves)[slug]
                st.session_state["career"] = Career.load(path)
                flash(f"Loaded {slug}.")
                st.rerun()
