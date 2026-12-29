"""The media's daily column."""
from html import escape

import streamlit as st

from basketball_sim.simulation.media.experts import EXPERTS


def show_column(c, column, limit=None):
    """One day of media commentary."""
    voices = {e["id"]: e for e in EXPERTS}
    for item in column["items"][:limit]:
        st.markdown(f"**{escape(item['headline'])}**  \n{escape(item['text'])}")
    for q in column["quotes"]:
        e = voices[q["expert"]]
        st.markdown(f"> *\u201c{escape(q['text'])}\u201d*  \n> **{e['name']}**, {e['outlet']}")


def page_news(c):
    st.title("League News")
    columns = c.media.columns or []
    if not columns:
        st.info("The media writes something after every day of games. Play a day and come back.")
        return
    f = st.columns([3, 1], vertical_alignment="bottom")
    i = f[0].selectbox("Day", range(len(columns))[::-1], format_func=lambda k: columns[k]["title"], key=f"news_{c.season.season}_{len(columns)}")
    mine = f[1].toggle("Only my team", key="news_mine")
    if mine:
        found = [(x["title"], item) for x in columns[::-1] for item in x["items"] if c.team_id in item["teams"]]
        if not found:
            st.info("Nobody has written about you yet.")
        for title, item in found[:60]:
            st.markdown(f"**{escape(item['headline'])}** · {title}  \n{escape(item['text'])}")
        return
    st.subheader(columns[i]["title"])
    show_column(c, columns[i])
