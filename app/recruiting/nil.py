"""NIL deals."""
import pandas as pd
import streamlit as st

from app.common import DOLLARS, flash, run_action, show_columns, show_flash
from basketball_sim.simulation.recruiting.nil import money


def page_nil(c):
    st.title("NIL")
    show_flash()
    n = c.nil_summary()
    m = st.columns(5)
    for col, label, value in zip(m, ("Budget", "Keeping players", "Signed recruits", "Offers out", "Left"),
                                 (n["budget"], n["retention"], n["signed"], n["offers"], n["left"])):
        col.metric(label, money(value))
    st.caption("The budget pays for next season's roster and grows with your program's prestige. Unspent money doesn't "
               "carry over. Offers out counts the most you could owe if your open scholarships go to the biggest offers. "
               "Make offers to recruits and transfers on the **Recruiting** page.")
    if c.phase == "recruiting":
        st.subheader("Players you kept")
        players = {p["id"]: p for p in c.offseason_state["rosters_next"][c.team_id]["players"]}
        kept = [{"name": f"{players[i]['first_name']} {players[i]['last_name']}", "deal": a}
                for i, a in c.retention.items() if i in players]
        if kept:
            st.dataframe(pd.DataFrame(kept), hide_index=True, width="stretch", column_config={"deal": DOLLARS})
        else:
            st.caption("No deals.")
    else:
        st.subheader("Keep your players")
        manual = c.nil_mode == "manual"
        st.caption("Who could come back next season. Meeting a player's asking price makes him far less likely to enter "
                   "the portal or leave for the pros. Partial deals help some. Prices go up with ratings and awards. "
                   + ("If he leaves anyway, the deal costs nothing." if manual else "Your staff is making these deals. "
                      "Switch NIL to manual in **Settings** to make them yourself."))
        rows = c.retention_rows()
        if rows:
            df = show_columns(c, pd.DataFrame(rows))
            edited = st.data_editor(
                df, hide_index=True, width="stretch", height=38 + 35 * len(df),
                key=f"keep_{hash((c.season.season, c.games_played(), manual, tuple(df['id']), tuple(df['deal'])))}",
                disabled=[x for x in df.columns if x != "deal"] if manual else True,
                column_config={"id": None, "market": st.column_config.NumberColumn("market value", format="$%dK"),
                               "ask": st.column_config.NumberColumn("asking price", format="$%dK"),
                               "deal": st.column_config.NumberColumn("your deal", format="$%dK", min_value=0, step=5),
                               "leave_risk": st.column_config.NumberColumn("chance to leave", format="%d%%")})
            if manual:
                b = st.columns(3)
                if b[0].button("Save deals", type="primary"):
                    run_action("Saving...", c.set_retention, dict(zip(edited["id"], edited["deal"])))
                    if "flash" not in st.session_state:
                        flash("Deals saved.")
                    st.rerun()
                if b[1].button("Clear deals"):
                    run_action("Clearing...", c.set_retention, {})
                    st.rerun()
        else:
            st.caption("Everyone on the roster is out of eligibility after this season.")
    paid = [r for r in c.roster_rows() if r.get("nil")]
    if paid:
        st.subheader("This season's payroll")
        st.dataframe(show_columns(c, pd.DataFrame(paid), ["name", "class", "position", "ovr", "nil"]).sort_values("nil", ascending=False),
                     hide_index=True, width="stretch", column_config={"nil": DOLLARS})
