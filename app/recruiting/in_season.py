"""Recruiting during the season."""
import pandas as pd
import streamlit as st

from app.common import DOLLARS, flash, hides_ratings, highlight_you, run_action
from basketball_sim.simulation.recruiting.nil import money


def show_news(news):
    result = {"signed": "You got him", "lost": "You lost him", "other": "", "decommit": "Backed out"}
    st.dataframe(pd.DataFrame([
        {"week": x["week"], "recruit": x["name"], "position": x["position"],
         "stars": x["stars"], "rank": x["rank"], "class": x.get("class"),
         "news": ("backed out of " if x["kind"] == "decommit" else "committed to ") + x["team"], "your class": result[x["kind"]]} for x in news]),
        hide_index=True, width="stretch")


def auto_toggle(c):
    on = st.toggle("Automatic recruiting", value=c.auto_recruiting, key=f"auto_{c.phase}_{c.auto_recruiting}",
                   help="Your assistants pick targets, spend the hours and make the offers, now and in the offseason.")
    if on != c.auto_recruiting:
        run_action("Updating...", c.set_auto_recruiting, on)
        st.rerun()


def show_positions(c, needs):
    """How many players next season's team has at each position so far."""
    minimums = c.settings["recruiting"]["position_minimums"]
    st.markdown("**Next season's roster so far** " + " · ".join(
        f"{p} {n}" + (f" :red[(needs {needs['missing'][p]} more)]" if p in needs["missing"] else "")
        for p, n in needs["positions"].items()))
    st.caption("Minimum: " + ", ".join(f"{minimums[p]} {p}" for p in needs["positions"]) + ". " + (
        "Your assistants hold scholarships for the positions below it." if c.auto_recruiting else
        "You can sign anyone, but walk-ons fill what's missing if you have scholarships left."))


def nil_toggle(c):
    """Who makes the NIL offers, right where they are made."""
    if c.auto_recruiting:
        st.caption("Your assistants make the NIL offers. Turn off **Automatic recruiting** to make them yourself.")
        return
    manual = c.nil_mode == "manual"
    mine = st.toggle("Make the NIL offers myself", value=manual, key=f"nil_mine_{c.phase}_{c.nil_mode}",
                     help="On: you set every offer, and the deals that keep your own players (NIL page). It starts "
                          "from what your staff has offered. Off: your staff spends the money.")
    if mine != manual:
        run_action("Updating...", lambda: c.set_options(nil="manual" if mine else "auto"))
        st.rerun()


def nil_offer_form(c, targets, offers):
    """Change one offer without looking for him in the table. targets: recruits you're after."""
    st.markdown("**Change an NIL offer**")
    if not targets:
        st.caption("Offer a recruit a scholarship first." if c.phase == "recruiting" else "Give a recruit weekly hours first.")
        return
    people = {r["id"]: r for r in targets}
    f = st.columns([3, 2, 1, 1], vertical_alignment="bottom")
    pid = f[0].selectbox("Recruit", list(people), key=f"nil_who_{c.phase}", format_func=lambda i: (
        f"{people[i]['first_name']} {people[i]['last_name']} ({people[i]['position']})"))
    market, now = c.nil.market(people[pid]), offers.get(pid, 0.0)
    amount = f[1].number_input("Offer ($K)", min_value=0.0, value=float(now), step=5.0, format="%.0f",
                               key=f"nil_amount_{c.phase}_{pid}_{now}")
    save = f[2].button("Set offer", type="primary", width="stretch")
    match = f[3].button("Pay market", width="stretch", help=f"Offer {money(market)}")
    st.caption((f"Offer now {money(now)} · market value {money(market)}" + (
        "" if c.manual_nil_offers else ". What you set stays; your staff spends the rest. Set 0 to give him back to them."
    )).replace("$", r"\$"))
    if save or match:
        save_nil_offers(c, {pid: market if match else amount}, people)
        st.rerun()


def save_nil_offers(c, changed, people):
    """changed: {recruit id: new offer}. Stops at the first one that can't be made."""
    for pid, amount in changed.items():
        run_action("Saving...", c.set_nil_offer, pid, amount)
        if "flash" in st.session_state:
            return
    if changed:
        flash("NIL offers: " + ", ".join(f"{people[i]['first_name']} {people[i]['last_name']} {money(a)}"
                                         for i, a in changed.items()) + ".")


def changed_offers(edited, offers):
    """{recruit id: NIL offer} for the cells of the table the user changed."""
    amounts = {pid: a if a and a == a else 0.0 for pid, a in zip(edited["id"], edited["nil_offer"])}
    return {pid: a for pid, a in amounts.items() if a != offers.get(pid, 0.0)}


# Tick boxes next to the two ratings; both are plain columns of the board
SCOUT_COLUMNS = {"scout_ovr": "ovr", "scout_pot": "potential"}


def add_scouting(df, words=False):
    """Put a tick box next to each hidden rating: ticked is known. words: Above/Below instead of numbers."""
    for box, what in SCOUT_COLUMNS.items():
        df.insert(df.columns.get_loc(what), box, df[what].notna())
        df[what] = df[what].astype("string" if words else float)
    return df


def scouting_config(words=False):
    versus = "Above or below the average of the recruits in his class with as many stars. Transfers: of all transfers."
    return {
        "scout_ovr": st.column_config.CheckboxColumn("scout OVR", help="Tick to look into his overall, then press Scout."),
        "ovr": st.column_config.TextColumn("OVR vs same stars", help=versus) if words else st.column_config.NumberColumn("OVR", format="%.1f"),
        "scout_pot": st.column_config.CheckboxColumn("scout POT", help="Tick to look into his potential, then press Scout."),
        "potential": st.column_config.TextColumn("POT vs same stars", help=versus) if words else st.column_config.NumberColumn("POT", format="%.1f"),
        "cares_about": st.column_config.TextColumn("cares about"),
        "schools": st.column_config.NumberColumn("schools", help="How many schools he is considering, yours included.")}


def rating_names(c):
    return ("OVR vs same stars", "POT vs same stars") if hides_ratings(c) else ("OVR", "POT")


def show_scouts(c):
    s = c.scouts
    st.markdown(f"**Scouting points {s.points}** · {s.weekly} more every week")
    if hides_ratings(c):
        st.caption("Scouting tells you if a recruit's overall or potential is above or below average for his class and star level.")
    st.caption(f"Ratings are hidden until you scout them. Overall costs {s.cost('ovr')} points, potential "
               f"{s.cost('potential')}. Bigger programs get more points. Points you don't spend are kept until the season is over.")


def scout_buttons(c, edited, ahead=0):
    """Scout what is ticked in the table, or leave it to the assistants."""
    b = st.columns(3)
    ticked = {what: [pid for pid, on, known in zip(edited["id"], edited[box], edited[what].notna()) if on and not known]
              for box, what in SCOUT_COLUMNS.items()}
    if b[0].button("Scout ticked ratings"):
        if any(ticked.values()):
            spent = run_action("Scouting...", c.scout, ticked["ovr"], ticked["potential"], ahead)
            if spent is not None:
                flash(f"Your scouts spent {spent} points. {c.scouts.points} left.")
        else:
            flash("Tick the ratings you want to uncover first.", "warning")
        st.rerun()
    if b[1].button("Let the assistants scout"):
        before = c.scouts.points
        run_action("Scouting...", c.ask_scouts, ahead)
        if "flash" not in st.session_state:
            flash(f"Your assistants spent {before - c.scouts.points} points.")
        st.rerun()


def class_picker(c):
    """Which class to look at: 0 is next year's, 1 and 2 the ones after."""
    if not c.future:
        return 0
    grades = {0: "seniors", 1: "juniors", 2: "sophomores"}
    return st.radio("Class", [0, *sorted(c.future)], horizontal=True, key="recruit_class",
                    format_func=lambda k: f"{c.recruiting_class(k).class_year} ({grades[k]})")


def page_season_recruiting(c):
    auto_toggle(c)
    ahead = class_picker(c)
    rec = c.recruiting_class(ahead)
    nil_here = bool(rec.nil)
    nil_edit = nil_here and c.manual_nil_offers
    used = sum(rec.plan.values()) + rec.hours_elsewhere
    m = st.columns(4)
    m[0].metric("Scholarships to fill", rec.spots, f"{len(rec.user_commits())} committed", delta_color="off", delta_arrow="off")
    m[1].metric("Weekly hours used", f"{used:.0f} / {rec.ic['weekly_hours']}")
    m[2].metric("Targets", f"{len(rec.plan)} / {rec.max_targets}")
    m[3].metric("Week", f"{rec.week} / {rec.total_weeks}")
    st.caption(
        "Each recruit considers 10 to 20 schools, and you see the ones considering yours. "
        "Give them weekly hours: that offers a scholarship and wins them over a bit more each week. The plan repeats every week until you change it. Rival programs are working them too, and recruits "
        "commit all season long, the best ones mostly early. You must be giving a recruit hours when they decide. "
        "Whoever is left, plus transfers, can be signed in the offseason."
        if not ahead else
        f"This class arrives in {rec.class_year}. Few recruits commit this early, but most of the interest you build "
        "carries over, and one you work hard may give you an early verbal. The risks: ratings and rankings change every "
        "offseason as players grow or stall, and verbals can back out. Scholarships here belong to "
        "players whose eligibility ends that spring. All classes share your weekly hours.")
    if not ahead:
        show_positions(c, rec.schools[c.team_id]["needs"])
    if nil_here:
        nil_toggle(c)
        n = c.nil_summary()
        st.markdown(f"**NIL budget** {money(n['budget'])} · keeping players {money(n['retention'])} · signed recruits "
                    f"{money(n['signed'])} · offers out {money(n['offers'])} · **left {money(n['left'])}**")
        st.caption(("Type an offer next to a recruit's market value. An offer needs weekly hours too." if nil_edit else
                    "Your staff makes the NIL offers, but you can change any of them here or in the table.") + " Interest from money tops out at 125% of market value.")
        if rec.nil:
            nil_offer_form(c, [rec.by_id[pid] for pid in rec.plan], rec.nil_offers)
    show_scouts(c)
    board_tab, class_tab, news_tab, rank_tab = st.tabs(["Board", "My class", "News", "Class rankings"])
    with board_tab:
        f = st.columns(5)
        stars = f[0].multiselect("Stars", [5, 4, 3, 2])
        positions = f[1].multiselect("Position", ["PG", "SG", "SF", "PF", "C"])
        interest = f[2].multiselect("Interest", ["Favorite", "Strong", "In the mix", "Long shot"])
        limit = f[3].slider("Show top", 25, 600, 150, 25)
        only = f[4].checkbox("Only my targets")
        rows = c.season_recruit_rows(limit=limit, stars=stars or None, positions=positions or None,
                                     interest=interest or None, targets_only=only, years_out=ahead)
        if not rows:
            st.info("No recruits match.")
        else:
            df = add_scouting(pd.DataFrame(rows), hides_ratings(c))
            if nil_here:  # money next to the hours
                df = df[["id", "hours", "nil_offer", "nil_market"]
                        + [x for x in df.columns if x not in ("id", "hours", "nil_offer", "nil_market")]]
            # A new key whenever the rows or the plan change, so edits never land on the wrong recruit
            key = f"plan_{hash((c.season.season, ahead, rec.week, tuple(df['id']), tuple(sorted(rec.plan.items())), tuple(sorted(rec.nil_offers.items())), nil_edit, tuple(df['scout_ovr']), tuple(df['scout_pot'])))}"
            edited = st.data_editor(
                df, hide_index=True, width="stretch", height=520, key=key,
                disabled=[col for col in df.columns if col not in ("nil_offer", *SCOUT_COLUMNS)
                          and (col != "hours" or c.auto_recruiting)],
                column_config={
                    "id": None,
                    "hours": st.column_config.NumberColumn("hours / week", min_value=0, step=1,
                                                           max_value=rec.ic["max_hours_per_recruit"]),
                    **scouting_config(hides_ratings(c)),
                    "invested": st.column_config.NumberColumn("hours so far"),
                    "nil_offer": st.column_config.NumberColumn("NIL offer", format="$%dK", min_value=0, step=5),
                    "nil_market": st.column_config.NumberColumn("market value", format="$%dK"),
                    "rivals": st.column_config.TextColumn("top rivals")})
            scout_buttons(c, edited, ahead)
            if c.auto_recruiting:
                if nil_here and st.button("Save NIL offers", type="primary"):
                    save_nil_offers(c, changed_offers(edited, rec.nil_offers), rec.by_id)
                    st.rerun()
            else:
                b = st.columns(3)
                if b[0].button("Save plan", type="primary"):
                    shown = set(df["id"])
                    plan = {pid: h for pid, h in rec.plan.items() if pid not in shown}
                    plan.update({pid: h for pid, h in zip(edited["id"], edited["hours"]) if h and h > 0})
                    offers, typed = None, changed_offers(edited, rec.nil_offers) if nil_here and not nil_edit else {}
                    if nil_edit:
                        offers = {pid: a for pid, a in rec.nil_offers.items() if pid not in shown}
                        offers.update(zip(edited["id"], edited["nil_offer"]))
                    run_action("Saving plan...", c.set_recruiting_plan, plan, ahead, offers)
                    save_failed = "flash" in st.session_state
                    if not save_failed:  # offers typed in while the staff handles the rest
                        for pid, a in typed.items():
                            if pid in rec.plan:
                                run_action("Saving...", c.set_nil_offer, pid, a)
                    if "flash" not in st.session_state:
                        idle = [r["name"] for r in rows if (offers or typed).get(r["id"]) and r["id"] not in plan]
                        flash(f"{len(plan)} targets, {sum(plan.values()):.0f} hours a week."
                              + (f" No NIL offer to {', '.join(idle)}: give them weekly hours too." if idle else ""),
                              "warning" if idle else "success")
                    st.rerun()
                if b[1].button("Ask the assistants for a plan"):
                    run_action("Planning...", c.suggest_recruiting_plan, ahead)
                    st.rerun()
                if b[2].button("Clear plan"):
                    run_action("Clearing...", c.set_recruiting_plan, {}, ahead)
                    st.rerun()
    with class_tab:
        mine = rec.user_commits()
        if mine:
            ratings = c.recruit_ratings(ahead)
            st.dataframe(pd.DataFrame([
                {"name": f"{p['first_name']} {p['last_name']}", "position": p["position"],
                 "stars": p["recruiting"]["stars"], "rank": p["recruiting"]["rank"],
                 **dict(zip(rating_names(c), ratings(p))),
                 "week": rec.commit_week[p["id"]] or "last season",
                 **({"NIL": rec.nil_deals.get(p["id"], 0.0)} if nil_here else {})} for p in mine]).astype({"week": str}),
                hide_index=True, width="stretch", column_config={"NIL": DOLLARS})
            if ahead:
                st.caption("Verbals aren't binding. If one stops improving, you can take the scholarship back.")
                d = st.columns([2, 1], vertical_alignment="bottom")
                pick = d[0].selectbox("Verbal commitment", [p["id"] for p in mine],
                                      format_func=lambda i: f"{rec.by_id[i]['first_name']} {rec.by_id[i]['last_name']}")
                if d[1].button("Take back the offer"):
                    run_action("Updating...", c.drop_verbal, pick, ahead)
                    st.rerun()
        else:
            st.caption("No commitments yet.")
    with news_tab:
        mine_only = st.checkbox("Only recruits I was after")
        news = c.recruiting_news(60, mine_only)
        if news:
            show_news(news)
        else:
            st.caption("No commitments yet.")
    with rank_tab:
        ranks = rec.class_rankings()
        if ranks:
            st.dataframe(highlight_you(pd.DataFrame([
                {"rank": x["rank"], "team": c.team_name(x["team"]), "commits": len(x["commits"]), "points": x["points"],
                 "best": min(y["rank"] for y in x["commits"]), "you": x["team"] == c.team_id}
                for x in ranks if x["rank"] <= 25 or x["team"] == c.team_id])), hide_index=True, width="stretch")
        else:
            st.caption("No commitments yet.")
