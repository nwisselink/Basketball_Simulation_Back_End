"""Rotation, strategy and playbook."""
import pandas as pd
import streamlit as st

from app.coach.gameplan import DEFENSE_NOTES
from app.common import flash, hides_ratings, run_action, show_columns, show_flash
from basketball_sim.engine.schemes import COVERAGES, OFFENSES, SWITCHING
from basketball_sim.simulation.career import RATING_KEYS


def page_roster(c):
    st.title("Roster & Strategy")
    show_flash()
    rows = c.roster_rows()
    df = pd.DataFrame(rows)

    st.subheader("Rotation")
    st.caption("Set minutes (they are scaled to 200 per game) and tick up to 5 starters. "
               "Players with 0 minutes only play if others foul out or tire.")
    editor_df = show_columns(c, df, ["id", "jersey", "name", "position", "class", "ovr", "potential", "minutes_target", "starter",
                    "GP", "MPG", "PPG", "RPG", "APG"]).rename(columns={"minutes_target": "minutes"})
    edited = st.data_editor(
        editor_df, hide_index=True, width="stretch", key=f"rotation_{c.season.season}",
        disabled=[col for col in editor_df.columns if col not in ("minutes", "starter")],
        column_config={
            "id": None,
            "minutes": st.column_config.NumberColumn("minutes", min_value=0, max_value=40, step=1),
            "starter": st.column_config.CheckboxColumn("starter"),
        })
    total = float(edited["minutes"].sum())
    starters = edited.loc[edited["starter"], "id"].tolist()
    st.caption(f"Total minutes entered: {total:.0f} (scaled to 200) · starters picked: {len(starters)}")
    b = st.columns(2)
    if b[0].button("Apply rotation", type="primary"):
        st.session_state.pop(f"rotation_{c.season.season}", None)
        minutes = dict(zip(edited["id"], edited["minutes"]))
        if run_action("Saving rotation...", c.set_rotation, minutes, starters) is None and "flash" not in st.session_state:
            flash("Rotation saved. It applies from the next game.")
        st.rerun()
    if b[1].button("Reset to automatic rotation"):
        st.session_state.pop(f"rotation_{c.season.season}", None)
        run_action("Resetting...", c.set_rotation, None, None)
        flash("Back to the automatic rotation (best players play the most).")
        st.rerun()

    st.subheader("Strategy")
    tendencies = c.team.coach
    s1, s2 = st.columns(2)
    pace = s1.slider("Pace", 0.0, 1.0, float(tendencies.get("pace", 0.5)), 0.05,
                     help="Higher = more possessions per game. Faster games favor the more talented team less.")
    threes = s2.slider("Three-point emphasis", 0.0, 1.0, float(tendencies.get("three_point_emphasis", 0.5)), 0.05,
                       help="0.5 is average. 1.0 takes about 40% more threes, 0.0 about 40% fewer.")
    if st.button("Apply strategy"):
        run_action("Saving strategy...", c.set_strategy, pace, threes)
        flash("Strategy saved.")
        st.rerun()

    st.subheader("Playbook")
    if c.engine_mode == "simple":
        st.caption("Plays, defenses and pick rules come with the intermediate and advanced game engines. Turn one on in Settings.")
    elif c.play_calling == "advanced":
        sheet = c.call_sheet()
        st.caption("Play calling is set to advanced: you call the plays and defenses of your playbook. Draw and change them on the Playbook "
                   "page of the React app, or switch back to simple in Settings.")
        st.markdown(f"**Plays:** {', '.join(sheet['calls'])}  \n**Defenses:** {', '.join(sheet['looks'])}")
    else:
        scheme_controls(c)

    st.subheader("Players" if hides_ratings(c) else "Ratings")
    st.dataframe(show_columns(c, df, ["jersey", "name", "position", "class", "ovr", "potential", "stars", "transfer_from", "honors"] + RATING_KEYS),
                 hide_index=True, width="stretch")


def scheme_controls(c):
    """The base plan for the engines with plays. Live games start from it."""
    now = c.scheme()
    key = "_".join(now.values())
    s = st.columns(4)
    parts = {}
    for col, part, label, options, tip in (
            (s[0], "play", "Offense", OFFENSES, "Your base offense is about half of your set plays. The rest is a mix."),
            (s[1], "defense", "Defense", list(DEFENSE_NOTES), None),
            (s[2], "switching", "Switching on screens", list(SWITCHING), None),
            (s[3], "coverage", "Guarding the pick", list(COVERAGES), "When you don't switch.")):
        parts[part] = col.selectbox(label, options, index=options.index(now[part]), key=f"scheme_{part}_{key}", help=tip)
    st.caption(f"**{parts['defense']}:** {DEFENSE_NOTES[parts['defense']]} **{parts['switching']}:** "
               f"{SWITCHING[parts['switching']]} **{parts['coverage']}:** {COVERAGES[parts['coverage']]['text']} "
               "Zones don't use the switching and pick rules.")
    b = st.columns(2)
    for col, label, change, done in ((b[0], "Apply playbook", parts, "Playbook saved. It applies from the next game."),
                                     (b[1], "Let the staff pick", {}, "The staff picked what suits the roster.")):
        if col.button(label):
            run_action("Saving playbook...", lambda change=change: c.set_scheme(**change))
            if "flash" not in st.session_state:
                flash(done)
            st.rerun()
