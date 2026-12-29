"""The Analytics Lab as a page of the dashboard."""
import streamlit as st

from app.coach.gameplan import gameplan_editor, scheme_text
from app.common import show_flash
from app.lab.page import show
from basketball_sim.analytics import dynasty


def page_lab(c):
    st.title("Analytics Lab")
    show_flash()
    dates = dict(c.upcoming_opponents())
    others = sorted((t for t in c.season.teams if t not in dates and t != c.team_id), key=c.team_name)
    advanced = c.engine_mode != "simple"
    show(
        own=(f"{c.slug}|{c.season.season}|{len(c.season.games)}", lambda: dynasty.open_career(c)),
        staff={"opponents": {t: c.team_name(t) + (f" · {dates[t]}" if t in dates else "") for t in [*dates, *others]},
               "scheme": c.scheme if advanced else None, "scheme_text": scheme_text, "report": c.scouting_report,
               "editor": (lambda opp: gameplan_editor(c, opp, "lab")) if advanced else None, "saved": c.gameplan,
               "suggest": lambda opp: c.suggest_gameplan(opp)[0], "test": c.test_gameplans})
