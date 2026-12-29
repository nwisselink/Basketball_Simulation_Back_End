"""The plan for one opponent."""
import pandas as pd
import streamlit as st

from app.common import career, player_label, show_columns, flash, run_action, show_flash, team_banner
from basketball_sim.engine.boxscore import display_name
from basketball_sim.engine.schemes import ATTENTION, COVERAGES, MAX_DOUBLES, OFFENSES, PLAYER_COVERAGES, SWITCHING
from basketball_sim.engine.tactics import SHOTS, TEMPO

DEFENSE_NOTES = {
    "Man": "Everyone guards his own man. Matchups matter most.",
    "2-3 zone": "Protects the rim and hides weak defenders. Gives up threes and rebounds.",
    "Matchup zone": "A zone that guards the ball like man. In between, and hard work.",
    "1-2-1-1 press": "Full court. Forces turnovers, gives up fast breaks and wears your team out.",
}


def scheme_text(s):
    return (f"**Runs** {s['play'].replace('Balanced', 'a balanced offense')} · **Defends** with {s['defense']}"
            + ("" if "zone" in s["defense"] else f", switching: {s['switching'].lower()}, pick: {s['coverage'].lower()}"))


ATTENTION_HELP = " ".join(f"{k}: {v['text']}" for k, v in ATTENTION.items())


def player_plans(rows, ours, plans, key):
    """Edit how each opposing player is guarded. rows: scouting rows with an id; ours: my players.
    Returns the plans in the form the engine uses, keeping any for players not in rows."""
    shown = pd.DataFrame([{**r, "attention": plans.get(r["id"], {}).get("attention", "Normal"),
                           "coverage": plans.get(r["id"], {}).get("coverage", "Team rule"),
                           "defender": plans.get(r["id"], {}).get("defender")} for r in rows])
    shown["defender"] = shown["defender"].astype(object).where(shown["defender"].notna(), None)
    shown = show_columns(career(), shown)
    names = {p.id: player_label(career(), display_name(p), p.position, p.measurables["height"], f"{p.ovr:.0f}") for p in ours}
    editable = ["attention", "coverage", "defender"]
    first = ["id", "name", *editable] + ["scouting"] * ("scouting" in shown)
    edited = st.data_editor(
        shown[first + [c for c in shown.columns if c not in first]], hide_index=True, width="stretch",
        key=f"{key}_{abs(hash(str(sorted(plans.items()))))}", disabled=[c for c in shown.columns if c not in editable],
        column_config={
            "id": None,
            "scouting": st.column_config.TextColumn(width=190),
            "attention": st.column_config.SelectboxColumn("attention", options=list(ATTENTION), required=True,
                                                          help=ATTENTION_HELP),
            "coverage": st.column_config.SelectboxColumn(
                "his pick and roll", options=PLAYER_COVERAGES, required=True,
                help="How to guard the pick when he has the ball. " + " ".join(f"{k}: {v['text']}" for k, v in COVERAGES.items())),
            "defender": st.column_config.SelectboxColumn("guarded by", options=list(names), format_func=lambda i: names.get(i, "By size"),
                                                         help="Your player on him whenever both are on the floor. Empty: matched up by size."),
            **{k: st.column_config.NumberColumn(format="%.1f") for k in ("PPG", "APG", "3PA")},
            **{k: st.column_config.NumberColumn(format="%.0f") for k in ("3P%", "height", "weight_lb", "minutes", "ovr")},
        })
    return read_plans(edited.to_dict("records"), plans)


def read_plans(rows, before=None):
    """Table rows -> plans, leaving out everything that is just the usual."""
    out = {pid: p for pid, p in (before or {}).items() if pid not in {r["id"] for r in rows}}
    for r in rows:
        plan = {}
        if r["attention"] and r["attention"] != "Normal":
            plan["attention"] = r["attention"]
        if r["coverage"] and r["coverage"] != "Team rule":
            plan["coverage"] = r["coverage"]
        if isinstance(r["defender"], str) and r["defender"]:
            plan["defender"] = r["defender"]
        if plan:
            out[r["id"]] = plan
    return out


def page_gameplan(c):
    st.title("Gameplan")
    show_flash()
    dates = dict(c.upcoming_opponents())
    others = sorted((t for t in c.season.teams if t not in dates and t != c.team_id), key=c.team_name)
    plans = (c.season.gameplans or {}).get(c.team_id, {})
    opp = st.selectbox("Opponent", list(dates) + others, key="plan_opponent",
                       format_func=lambda t: c.team_name(t) + (f" · {dates[t]}" if t in dates else "") + (" · plan ready" if t in plans else ""))
    p = c.team_profile(opp)
    team_banner(c, opp, f"{p['record']} · {c.season.conferences[p['conference']]['name']}")
    st.markdown(scheme_text(c.scheme(opp)))
    gameplan_editor(c, opp, "plan")


def gameplan_editor(c, opp, prefix):
    """Change and save the gameplan for one opponent. Returns the plan as it is on the screen."""
    plan = (c.season.gameplans or {}).get(c.team_id, {}).get(opp) or {}
    now, usual = plan.get("scheme") or {}, c.scheme()
    key = f"{prefix}_{opp}_{abs(hash(str(plan)))}"
    if c.live:
        st.info("You're coaching a game. Make changes on the Live Game page; plans can be edited again after it.")

    st.subheader("For this opponent")
    own = c.play_calling == "advanced"  # then there is no base offense and defense to pick
    scheme, cols = {k: now[k] for k in ("calls", "looks", "covers") if now.get(k)}, st.columns(4)
    if own:
        st.caption("You call the plays and defenses of your playbook. A call sheet for one opponent can be set in the React app.")
    for col, part, label, options in (
            (cols[0], "play", "Offense", OFFENSES), (cols[1], "defense", "Defense", list(DEFENSE_NOTES)),
            (cols[2], "switching", "Switching on screens", list(SWITCHING)), (cols[3], "coverage", "Guarding the pick", list(COVERAGES))) * (not own):
        value = col.selectbox(label, [None] + options, index=([None] + options).index(now.get(part)), key=f"{key}_{part}",
                              format_func=lambda x, part=part: f"As usual ({usual[part]})" if x is None else x)
        if value:
            scheme[part] = value
    cols = st.columns(4)
    for col, part, label, table in ((cols[0], "tempo", "Tempo", TEMPO), (cols[1], "shots", "Shots", SHOTS)):
        value = col.selectbox(label, list(table), index=list(table).index(now.get(part, {"tempo": "Normal", "shots": "Balanced"}[part])),
                              key=f"{key}_{part}")
        if value not in ("Normal", "Balanced"):
            scheme[part] = value
    mine = {x.id: player_label(c, display_name(x), x.position, x.measurables["height"], f"{x.ovr:.0f}") for x in sorted(c.team.roster, key=lambda x: -x.minutes)}
    go_to = cols[2].selectbox("Go-to player", [None, *mine], index=[None, *mine].index(now.get("go_to") if now.get("go_to") in mine else None),
                              format_func=lambda i: "Nobody in particular" if i is None else mine[i], key=f"{key}_go")
    if go_to:
        scheme["go_to"] = go_to
    report = c.scouting_report(opp)
    theirs = {r["id"]: player_label(c, r["name"], r["position"], r["height"],
                                    f"defense {r['perimeter_defense']:.0f}/{r['interior_defense']:.0f}") for r in report}
    attack = cols[3].selectbox("Attack a defender", [None, *theirs], index=[None, *theirs].index(plan.get("attack") if plan.get("attack") in theirs else None),
                               format_func=lambda i: "Nobody in particular" if i is None else theirs[i], key=f"{key}_attack",
                               help="Your offense goes at whoever he guards and puts him in ball screens. " + (
                                   "" if c.hide_ratings else "The numbers are his perimeter and interior defense. ")
                               + "Doesn't work against zones.")

    st.subheader("Their players")
    players = player_plans(report, sorted(c.team.roster, key=lambda x: -x.minutes), plan.get("players") or {}, key)
    st.caption("Click a cell to change it. " + " ".join(f"**{k}:** {v['text']}" for k, v in ATTENTION.items() if k != "Normal")
               + f" You can double up to {MAX_DOUBLES} players. Assigned defenders and pick coverages need a man or press defense. "
               "A good defender on their best scorer counts most, as long as he isn't much shorter.")

    b = st.columns(3)
    new = {"scheme": scheme, "players": players, "attack": attack}

    def save(plan, done):
        run_action("Saving the gameplan...", c.set_gameplan, opp, plan)
        if "flash" not in st.session_state:
            flash(done)
        st.rerun()

    if b[0].button("Save gameplan", type="primary", disabled=bool(c.live)):
        save(new, f"Gameplan saved. It's used in every game against {c.team_name(opp)} this season.")
    if b[1].button("Ask the assistants", disabled=bool(c.live), help="Replaces this plan with theirs."):
        plan, why = c.suggest_gameplan(opp)
        save(plan, "The assistants' plan is saved. " + " ".join(why))
    if b[2].button("Clear", disabled=bool(c.live) or not plan):
        save(None, "Back to your usual playbook.")
    return new
