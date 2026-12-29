"""Matchups, and getting ready for one opponent."""
import math

import streamlit as st

from app.lab.common import SIGNED, _table
from basketball_sim.analytics import lab


PLAN_GAMES = 200  # simulated games per plan


def opponent_tab(d, seasons, staff):
    """Getting ready for one opponent. staff: what the dashboard knows about the career that is
    open (its schedule, rosters and playbooks), or None for an imported dynasty."""
    season = seasons[-1]
    if staff:
        names = staff["opponents"]
        opp = st.selectbox("Prepare for", list(names), format_func=names.get, key="lab_prep")
    else:
        names = {t: x["name"] for t, x in season["teams"].items() if t != d["team"]}
        opp = st.selectbox("Prepare for", sorted(names, key=names.get), format_func=names.get, key="lab_prep_file")
    name = names[opp].split(" · ")[0]
    scheme = staff["scheme"](opp) if staff and staff["scheme"] else None
    one = st.column_config.NumberColumn(format="%.1f")

    st.subheader("Who they are")
    if scheme:
        st.markdown(staff["scheme_text"](scheme))
    if opp in season["teams"]:
        rows = lab.habits(season, opp)
        notes = [r["note"] for r in rows if r["note"]]
        if notes:
            st.markdown("**What stands out:** " + ", ".join(n[0].lower() + n[1:] if i else n for i, n in enumerate(notes)) + ".")
        if rows:
            share = {"THREE_RATE", "TOV_RATE", "OREB_RATE", "3P_PCT", "OPP_3P_PCT"}
            _table([{"": r["stat"], "value": f"{100 * r['value']:.1f}%" if r["key"] in share and r["value"] <= 1 else f"{r['value']:.1f}",
                     "rank": f"{r['rank']} of {r['teams']}", "note": r["note"]} for r in rows])
            st.caption("Rank 1 is the highest number in the country, good or bad.")
    met = lab.meetings(seasons, opp)
    if met:
        st.markdown(f"**When you played {name}**")
        _table([{"date": m["date"], "site": m["site"], "result": f"{'W' if m['us'] > m['them'] else 'L'} {m['us']}-{m['them']}",
                 "your points per 100": m["offense"], "theirs": m["defense"]} for m in met],
               {"your points per 100": one, "theirs": one})
    seen = lab.seen(seasons, opp)
    if any(seen.values()):
        def usual(key):
            return ", ".join(f"{n} {100 * s:.0f}%" for n, s in seen[key][:4]) or "nothing yet"
        st.markdown(f"What they ran against you: {usual('play')}. On defense: {usual('defense')}. On the pick: {usual('coverage')}.")

    defense = scheme["defense"] if scheme else seen["defense"][0][0] if seen["defense"] else None
    play = scheme["play"] if scheme else seen["play"][0][0] if seen["play"] else None
    config = {"points per 100": one, "difference": SIGNED, "± error": one}

    def results(title, rows, what):
        st.subheader(title)
        if rows:
            alone = len(rows) == 1  # nothing to compare it with
            _table([{what: r["name"], "verdict": "" if alone else r["verdict"], "possessions": r["possessions"],
                     "points per 100": r["points"], "difference": None if alone else r["diff"],
                     "± error": None if alone else r["error"]} for r in rows], config)
        else:
            st.caption("Not enough possessions yet.")

    if defense:
        results(f"Your plays against {defense}", lab.versus(seasons, "play", defense=defense), "play")
    if play and play != "Balanced":
        results(f"Your defenses against {play}", lab.versus(seasons, "defense", False, play=play), "defense")
    if defense:
        st.caption("Against every team that did the same, adjusted for how good they were. Few possessions mean big errors.")

    if not staff:
        st.info("To build and test a gameplan, open the career in the dashboard and use the lab from there.")
        return
    if not staff["editor"]:
        st.info("Gameplans need the intermediate or advanced engine. Turn one on in Settings.")
        return
    draft = staff["editor"](opp)

    st.subheader("Test it before you play")
    plans = {"No plan": None, "The assistants' plan": staff["suggest"](opp)}
    if staff["saved"](opp):
        plans["Your saved plan"] = staff["saved"](opp)
    if any(draft.values()) and draft != staff["saved"](opp):
        plans["What's on the screen"] = draft
    if st.button(f"Play {name} {PLAN_GAMES} times with each plan", key="lab_test"):
        bar = st.progress(0.0, "Playing...")
        try:
            st.session_state["lab_tested"] = (opp, d["team"], staff["test"](opp, plans, PLAN_GAMES, lambda x: bar.progress(min(1.0, x), "Playing...")))
        except ValueError as e:
            st.error(str(e))
        bar.empty()
    tested = st.session_state.get("lab_tested")
    if tested and tested[:2] == (opp, d["team"]):
        base = tested[2]["No plan"]
        _table([{"plan": k, "expected margin": r["margin"],
                 "better than no plan": r["margin"] - base["margin"] if k != "No plan" else None,
                 "± error": math.hypot(r["error"], base["error"]) if k != "No plan" else None,
                 "you score": r["scored"], "they score": r["allowed"]} for k, r in tested[2].items()],
               {"expected margin": SIGNED, "better than no plan": SIGNED, "± error": one, "you score": one, "they score": one})
        st.caption("Neutral floor, and their coach prepares as he would for the real game. A good plan is worth about a point or two, "
                   "so a difference smaller than the error doesn't mean much.")


def matchups_tab(d, seasons):
    st.subheader("Results by opponent style")
    rows = lab.by_style(seasons, d["team"])
    if rows:
        _table([{"opponents": r["style"], "verdict": {"Works": "You match up well", "Doesn't work": "Trouble"}.get(
                 r["verdict"], r["verdict"]), "games": r["games"], "record": f"{r['wins']}-{r['games'] - r['wins']}",
                 "average margin": r["margin"], "better than expected": r["extra"], "± error": r["error"]} for r in rows],
               {"average margin": SIGNED, "better than expected": SIGNED,
                "± error": st.column_config.NumberColumn(format="%.1f")})
        st.caption("Top and bottom third of the country in each style. **Better than expected** takes out how good the "
                   "opponents were and where you played, so beating weak teams doesn't count as a good matchup. One game "
                   "swings by 14 points of luck, so it takes several seasons to be sure of anything here.")
    else:
        st.info("Not enough games yet.")

    season = seasons[-1]
    st.subheader(f"Who you'd beat ({season['season']})")
    mine = season["teams"][d["team"]]
    top = sorted(season["teams"], key=lambda t: -(season["teams"][t].get("POWER") or season["teams"][t]["SRS"] or 0))[:25]
    groups = {"My conference": [t for t, x in season["teams"].items() if x["conference"] == mine["conference"]],
              "Top 25 by rating": top,
              "Teams I played": sorted({g["opponent"] for g in season["games"]}), "Everyone": None}
    pick = st.radio("Opponents", list(groups), horizontal=True, key="lab_opponents")
    rows = lab.projections(season, d["team"], groups[pick])
    if rows:
        _table([{"team": r["name"], "record": r["record"], "chance to win": 100 * r["win"], "projected margin": r["margin"],
                 "this season": r["met"]} for r in rows],
               {"chance to win": st.column_config.NumberColumn(format="%.0f%%"), "projected margin": SIGNED},
               height=min(560, 38 + 35 * len(rows)))
        st.caption("Neutral floor, from both teams' ratings at the end of the season (or right now).")
