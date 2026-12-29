"""Coach mode dashboard.

    streamlit run app/dashboard.py

Take over a Division I program: set the rotation and strategy, play the season a
game at a time through the national title, recruit all year (or let your assistants do
it), follow the polls and projected brackets, and keep going for as
many seasons as you like. Careers are saved in data/cbb/careers/.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from app.coach.development import page_development  # noqa: E402
from app.coach.gameplan import page_gameplan  # noqa: E402
from app.coach.home import page_home  # noqa: E402
from app.coach.live_game import page_live  # noqa: E402
from app.coach.roster import page_roster  # noqa: E402
from app.coach.settings import page_settings  # noqa: E402
from app.coach.start import start_screen  # noqa: E402
from app.common import PHASE_LABELS, career  # noqa: E402
from app.lab.in_career import page_lab  # noqa: E402
from app.league.awards import page_awards  # noqa: E402
from app.league.draft import page_draft  # noqa: E402
from app.league.history import page_history  # noqa: E402
from app.league.news import page_news  # noqa: E402
from app.league.polls import page_media  # noqa: E402
from app.league.postseason import page_postseason  # noqa: E402
from app.league.stats import page_stats  # noqa: E402
from app.league.teams import page_schedule, page_standings, page_teams  # noqa: E402
from app.recruiting.nil import page_nil  # noqa: E402
from app.recruiting.offseason import page_recruiting  # noqa: E402

st.set_page_config(page_title="CBB Coach", layout="wide")
PAGES = ["Home", "League News", "Live Game", "Roster & Strategy", "Player Development", "Gameplan", "Schedule", "Teams", "Standings", "Top 25 & Brackets", "Postseason", "Stats",
         "Awards", "NBA Draft", "Recruiting", "NIL", "Analytics Lab", "History", "Settings"]


def main():
    c = career()
    if c is None:
        start_screen()
        return

    with st.sidebar:
        st.markdown(f"### {c.team_meta['name']}")
        s = c.summary()
        st.caption(f"{c.season.season} · {PHASE_LABELS[c.phase]} · {s['record']}")
        if "next_page" in st.session_state:
            st.session_state["page"] = st.session_state.pop("next_page")
        pages = [p for p in PAGES if (p != "NIL" or c.nil) and (p != "Gameplan" or c.engine_mode != "simple")]
        if st.session_state.get("page") not in pages:
            st.session_state["page"] = "Home"
        page = st.radio("Go to", pages, label_visibility="collapsed", key="page")
        st.divider()
        st.caption(f"Saved automatically to\n`{c.save_path}`")
        if st.button("Close career"):
            st.session_state.pop("career")
            st.rerun()

    if st.session_state.get("flash", ("",))[0] == "balloons":
        st.balloons()
        st.session_state["flash"] = ("success", st.session_state["flash"][1])

    {"Home": page_home, "League News": page_news, "Live Game": page_live, "Roster & Strategy": page_roster, "Schedule": page_schedule,
     "Player Development": page_development, "NBA Draft": page_draft, "Teams": page_teams, "Gameplan": page_gameplan, "Analytics Lab": page_lab,
     "Standings": page_standings, "Top 25 & Brackets": page_media, "Postseason": page_postseason, "Stats": page_stats,
     "Awards": page_awards, "Recruiting": page_recruiting, "NIL": page_nil, "History": page_history,
     "Settings": page_settings}[page](c)


main()
