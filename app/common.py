"""What every page of the dashboard uses."""
from html import escape

import streamlit as st

from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.career import RATING_KEYS


PHASE_LABELS = {
    "regular_season": "Regular season",
    "postseason": "Postseason",
    "season_complete": "Season complete",
    "recruiting": "Offseason: recruiting",
}
ROUND_LABELS = {"first_four": "First Four", "r64": "Round of 64", "r32": "Round of 32", "s16": "Sweet 16",
                "e8": "Elite Eight", "f4": "Final Four", "final": "Championship", "champion": "National champion",
                "round_1": "First round", "round_2": "Second round", "quarterfinal": "Quarterfinal",
                "semifinal": "Semifinal"}
DOLLARS = st.column_config.NumberColumn(format="$%dK")


# Everything that gives a player's quality away while the career hides ratings
HIDDEN = {"ovr", "potential", "OVR", "POT", "peak_ovr", "archetype", "scouting", *RATING_KEYS}


def hides_ratings(c):
    return bool(c and c.hide_ratings)


def show_columns(c, df, columns=None):
    """These columns of a table of players (default all). While ratings are hidden they are left out,
    and height and weight take their place. Every table with ratings has to go through here."""
    columns = list(df.columns) if columns is None else list(columns)
    if not hides_ratings(c):
        return df[columns]
    size = [x for x in ("height_in", "weight_lb") if x in df.columns and x not in columns]
    out = []
    for x in columns:
        if x in HIDDEN:
            out += size
            size = []
        else:
            out.append(x)
    return df[out]


def player_label(c, name, position, height, rating):
    """A name for a dropdown: with his rating, or his height while ratings are hidden."""
    inches = round(height)
    return f"{name} ({position}, {inches // 12}'{inches % 12}\")" if hides_ratings(c) else f"{name} ({position}, {rating})"


def career():
    return st.session_state.get("career")


def team_banner(c, team, line=""):
    """A team's name on its own colors."""
    primary, secondary = c.season.teams_meta[team].get("colors") or dl.load_cbb_colors().get(team, ("#444444", "#FFFFFF"))
    meta = c.season.teams_meta[team]
    channels = [int(primary[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in channels]
    light = 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2] > 0.18  # black text reads better
    st.markdown(
        f'<div style="background:{primary};color:{"#000" if light else "#fff"};border:1px solid rgba(128,128,128,.35);'
        f'border-bottom:8px solid {secondary};border-radius:8px;padding:18px 24px;margin-bottom:16px">'
        f'<div style="font-size:2rem;font-weight:700;line-height:1.2">{escape(meta["name"])} {escape(meta["mascot"])}</div>'
        f'<div>{escape(line)}</div></div>', unsafe_allow_html=True)


def flash(msg, kind="success"):
    st.session_state["flash"] = (kind, msg)


def show_flash():
    if "flash" in st.session_state:
        kind, msg = st.session_state.pop("flash")
        getattr(st, kind)(msg)


def highlight_you(df, col="you"):
    """Bold/tint the user's row and drop the marker column."""
    if col not in df.columns:
        return df
    mask = df[col].tolist()
    shown = df.drop(columns=[col])

    def style(row):
        return ["background-color: rgba(255, 196, 0, 0.25); font-weight: 600" if mask[row.name] else ""] * len(row)

    return shown.style.apply(style, axis=1)


def run_action(label, fn, *args):
    try:
        with st.spinner(label):
            return fn(*args)
    except (ValueError, RuntimeError) as e:
        flash(str(e), "error")
        return None


def go_to(page):
    """Open a page on the next run (the page picker can't be changed once it is drawn)."""
    st.session_state["next_page"] = page


def conference_select(c, key):
    confs = c.season.conferences
    ids = sorted(c.season.membership, key=lambda x: confs[x]["short_name"])
    return st.selectbox("Conference", ids, index=ids.index(c.conference), key=key,
                        format_func=lambda x: confs[x]["short_name"])
