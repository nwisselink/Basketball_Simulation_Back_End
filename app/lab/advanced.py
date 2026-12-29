"""Advanced box score stats."""
import streamlit as st

from app.lab.common import SIGNED, _table
from basketball_sim.analytics import lab


def advanced_tab(d, seasons):
    pct, one = st.column_config.NumberColumn(format="%.1f%%"), st.column_config.NumberColumn(format="%.1f")
    if not lab.boxed(seasons):
        st.info("No box scores for these seasons.")
        return
    us, them = lab.four_factors(seasons)
    st.subheader("Four factors")
    _table([{"factor": label, "you": us[k], "opponents": them[k], "edge": (us[k] - them[k]) * sign}
            for k, label, sign in (("efg", "Shooting (effective FG%)", 1), ("tov", "Turnovers (per 100 plays)", -1),
                                   ("orb", "Offensive rebounds (% of misses)", 1), ("ftr", "Free throws made (per 100 shots)", 1),
                                   ("ts", "True shooting %", 1))],
           {"you": one, "opponents": one, "edge": SIGNED})
    st.caption("The four things that decide games, most important first, plus true shooting. A plus edge is good for you.")

    st.subheader("Players")
    labels = {"usage": "usage", "ts": "true shooting", "assist": "assist", "turnover": "turnover",
              "oreb": "off. rebound", "dreb": "def. rebound", "steal": "steal", "block": "block", "three": "threes"}
    _table([{"player": r["name"], "games": r["games"], "minutes": r["minutes"], **{v: r[k] for k, v in labels.items()},
             "FT rate": r["ftr"], "points per 40": r["per40"], "game score": r["game_score"]}
            for r in lab.player_stats(seasons)],
           {**{v: pct for v in labels.values()}, **{k: one for k in ("minutes", "FT rate", "points per 40", "game score")}})
    st.caption("**Usage:** share of your plays he ends while on the floor. **Assist**, **rebound** and **steal** rates: share "
               "of the chances while on the floor. **Block** rate: share of opponents' two-point shots. **Threes:** share of his shots. **FT rate:** free throws per 100 shots. "
               "**Game score** sums up a box score; 10 is a solid game.")

    rows = lab.impact(seasons)
    if rows:
        st.subheader("Player impact (adjusted plus-minus)")
        _table([{"player": r["name"], "total": r["total"], "± error": r["error"], "offense": r["offense"],
                 "defense": r["defense"], "possessions": r["possessions"]} for r in rows],
               {**{k: SIGNED for k in ("total", "offense", "defense")}, "± error": one})
        st.caption("Points per 100 possessions compared with your average player, after taking out who he played with and against. "
                   "Plus is good on both ends. It sees things a box score can't, but needs a lot of possessions and lineups "
                   "that change: one season rarely beats the margin of error.")

    st.subheader("Clutch and luck")
    c, k = lab.clutch(seasons), lab.luck(seasons)
    m = st.columns(4)
    m[0].metric("Clutch net rating", f"{c['offense'] - c['defense']:+.0f}" if c["possessions"] else "–",
                f"{c['possessions']} possessions, {c['wins']}-{c['games'] - c['wins']}", delta_color="off", delta_arrow="off",
                help="Per 100 possessions in the last 5 minutes and overtime with the score within 5.")
    m[1].metric("Games within 5 points", f"{k['close_wins']}-{k['close'] - k['close_wins']}")
    m[2].metric("Expected wins", f"{k['expected']:.1f}", f"you have {k['wins']}", delta_color="off", delta_arrow="off",
                help="From points scored and allowed (Pythagorean record).")
    m[3].metric("Luck", f"{k['luck']:+.1f} wins")

    games = lab.deserved(seasons)
    if games:
        st.subheader("Deserved scores")
        rows = [{"date": g["date"], "opponent": g["opponent"], "score": f"{g['us']}-{g['them']}", "margin": g["us"] - g["them"],
                 "deserved margin": g["deserved_us"] - g["deserved_them"],
                 "shot luck": g["us"] - g["them"] - g["deserved_us"] + g["deserved_them"]} for g in games]
        _table(rows[::-1], {"margin": st.column_config.NumberColumn(format="%+d"), "deserved margin": SIGNED, "shot luck": SIGNED},
               height=min(420, 38 + 35 * len(rows)))
        stolen = sum(r["margin"] > 0 > r["deserved margin"] for r in rows)
        lost = sum(r["margin"] < 0 < r["deserved margin"] for r in rows)
        st.caption(f"The margin if every shot had counted for its real chance of going in, given the shooter, the defender and the space. The rest is luck. You won {stolen} "
                   f"you'd deserved to lose and lost {lost} you'd deserved to win. Intermediate and advanced engine games only.")
