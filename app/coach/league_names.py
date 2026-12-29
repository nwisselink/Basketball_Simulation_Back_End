"""Pick what the schools and conferences are called, or upload a file with other names."""
import json

import streamlit as st

from app.common import flash
from basketball_sim.simulation.league import names as league_names

CURRENT = "_current"


def names_picker(key, current=None):
    """Choose a set of names. current: what a career uses now. Returns the names, None if there is a
    problem with the file."""
    packs = league_names.packs() or {league_names.DEFAULT: "Default names"}
    if current:
        packs = {CURRENT: f"Now: {current['title']}", **packs}
    uploaded = st.session_state.pop(f"names_uploaded_{key}", None)
    if uploaded in packs:
        st.session_state[f"names_{key}"] = uploaded
    if st.session_state.get(f"names_{key}") not in packs:
        st.session_state.pop(f"names_{key}", None)
    pick = st.selectbox("Team names", list(packs), format_func=packs.get, key=f"names_{key}",
                        help="Schools, conferences, the league and team colors. Every set has the same teams, "
                             "ratings and prestige.")
    try:
        names = current if pick == CURRENT else league_names.load(pick)
    except ValueError as e:
        st.error(str(e))
        names = None
    with st.expander("Upload other names"):
        st.caption("Download the default file, change the names and colors, and upload it. Keep the ids, such as "
                   "the one before each team. Teams you leave out keep their default names.")
        st.download_button("Download the default file", json.dumps(league_names.load(), indent=1, ensure_ascii=False),
                           file_name="league_names.json", mime="application/json", key=f"names_template_{key}")
        file = st.file_uploader("Names file", type="json", key=f"names_file_{key}")
        if st.button("Add this file", disabled=file is None, key=f"names_add_{key}"):
            try:
                new = league_names.save_upload(file.getvalue())
            except ValueError as e:
                st.error(str(e))
            else:
                st.session_state[f"names_uploaded_{key}"] = new
                flash(f"Added {league_names.packs()[new]}."
                      + (" Press Use these names to switch." if current else ""))
                st.rerun()
    return names if names or current else league_names.base()
