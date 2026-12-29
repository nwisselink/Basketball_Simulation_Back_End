"""Analytics Lab: study a dynasty possession by possession.

    python -m streamlit run app/analytics_lab.py

Works on its own, and as a page of the dashboard. The numbers come from
basketball_sim/analytics; this file only draws them.
"""
import streamlit as st

from app.lab.advanced import advanced_tab
from app.lab.floor_maps import floor_tab
from app.lab.lineups import lineups_tab
from app.lab.opponents import matchups_tab, opponent_tab
from app.lab.playbook import playbook_tab
from app.lab.possessions import possessions_tab
from basketball_sim.analytics import dynasty, lab
from basketball_sim.entities import data_loader as dl


def pick_dynasty(own=None):
    """own: (key, function giving a dynasty.Source) for the career open in the dashboard.
    Returns (dynasty, key, is it the program's own?), or None. The key changes with the games and the team."""
    sources = (["This career"] if own else []) + ["Another saved career", "Dynasty file"]
    source = st.radio("Dynasty", sources, horizontal=True, key="lab_source")
    if source == "This career":
        key, build = own
    elif source == "Dynasty file":
        file = st.file_uploader("Dynasty file (.json, exported from this lab)", type="json", key="lab_file")
        if not file:
            return None
        key, build = f"file|{file.file_id}", lambda: dynasty.open_file(file.getvalue())
    else:
        folder = st.text_input("Careers folder", value=str(dl.CBB_DIR / "careers"), key="lab_folder",
                               help="Paste another folder to import careers from a different copy of the game. Only open "
                                    "careers you made yourself. The lab never changes them.")
        found = dynasty.find_careers(folder.strip().strip('"'))
        if not found:
            st.info("No saved careers in that folder.")
            return None
        path = st.selectbox("Career", found, format_func=lambda p: p.name, key="lab_career")
        key = f"{path}|{(path / 'career.pkl').stat().st_mtime_ns}"
        build = lambda: dynasty.open_folder(path)  # noqa: E731
    cached = st.session_state.get("lab_dynasty")
    if not cached or cached[0] != key:
        try:
            with st.spinner("Importing..."):
                cached = st.session_state["lab_dynasty"] = (key, build())
        except Exception as e:  # noqa: BLE001 - an old or damaged save can fail in any way
            st.error(f"That dynasty couldn't be imported: {e}")
            return None
    found = cached[1]
    team = found.own
    if len(found.teams) > 1:
        team = st.selectbox("Team", list(found.teams), index=list(found.teams).index(found.own), key=f"lab_team_{found.own}",
                            format_func=lambda t: found.teams[t] + (" (your team)" if t == found.own else ""),
                            help="Study any team in the country. Type to search.")
    d = found.dynasty(team)
    if team != found.own:
        st.info(f"You're studying {d['team_name']}. Everywhere below, \"you\" and \"your\" mean {d['team_name']}.")
    return d, f"{key}|{team}", team == found.own


def show(own=None, staff=None):
    """own: see pick_dynasty. staff: see opponent_tab."""
    picked = pick_dynasty(own)
    if not picked:
        return
    d, key, is_own = picked
    if st.session_state.get("lab_source") != "This career" or not is_own:
        staff = None
    if not d["seasons"]:
        st.info(f"{d['team_name']} hasn't played a game yet.")
        return
    names = [s["season"] for s in d["seasons"]]
    f = st.columns([3, 1], vertical_alignment="bottom")
    chosen = f[0].multiselect(f"{d['team_name']} seasons", names, default=names, key=f"lab_seasons_{d['team']}_{len(names)}")
    f[1].download_button("Export dynasty file", dynasty.export(d), file_name=f"{d['team']}_dynasty.json",
                         mime="application/json", width="stretch")
    seasons = [s for s in d["seasons"] if s["season"] in chosen]
    if not seasons:
        st.info("Pick at least one season.")
        return
    games = sum(len(s["games"]) for s in seasons)
    n = len(lab.tracked(seasons))
    if n < games:
        st.caption(f"{n} of {games} games have possession data. The rest were played before the lab kept them, so they "
                   "only count under Matchups.")
    possessions, maps, advanced, playbook, lineups, matchups, opponent = st.tabs(
        ["Possessions", "Floor maps", "Advanced stats", "Playbook", "Lineups", "Matchups", "Opponent prep"])
    with maps:
        floor_tab(seasons, f"{key}|{'|'.join(s['season'] for s in seasons)}", d["team"])
    with opponent:
        opponent_tab(d, seasons, staff)
    with advanced:
        advanced_tab(d, seasons)
    with possessions:
        if n:
            possessions_tab(seasons)
        else:
            st.info("No possession data yet. Play a game and come back.")
    with playbook:
        if any(True for _ in lab.detailed(seasons)):
            playbook_tab(seasons)
        else:
            st.info("The playbook needs games from the intermediate or advanced engine. Turn one on in the dashboard's Settings and play on.")
    with lineups:
        if n:
            lineups_tab(seasons)
        else:
            st.info("No possession data yet. Play a game and come back.")
    with matchups:
        matchups_tab(d, seasons)
