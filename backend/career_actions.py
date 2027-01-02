"""What the user can do in a career, and what to say about it afterwards.

Every function takes the career, and returns {"kind", "text"} or None. What isn't allowed raises
ValueError or RuntimeError with the reason (from Career itself).
"""
from backend import career_views
from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.career import Career, list_careers, slugify
from basketball_sim.simulation.career.scheduling import WHERE
from basketball_sim.simulation.league import names as league_names
from basketball_sim.storage import EVERYBODY
from basketball_sim.simulation.league.success import margins
from basketball_sim.simulation.recruiting.nil import money

TEST_GAMES = 200  # simulated games per gameplan
PRACTICE_GAMES = 30  # and per defense when a play is tried out


def say(text, kind="success", **extra):
    return {"kind": kind, "text": text, **extra}


# ---------------------------
# New careers
# ---------------------------

def new_career_choices(season=None, names=None, owner=EVERYBODY):
    folder = dl.CBB_DIR / "seasons"
    seasons = sorted(p.name for p in folder.iterdir() if (p / "season.json").exists() and (p / "conferences.json").exists())
    season = season or seasons[0]
    if season not in seasons:
        raise ValueError(f"There is no season {season!r} to start with.")
    names, membership = league_names.load(names or league_names.DEFAULT, owner), dl.load_cbb_season_conferences(season)
    conferences, teams = dl.load_cbb_conferences(), {t["id"]: t for t in dl.load_cbb_teams()}
    real, tuning = dl.load_current_success(), dl.load_cbb_settings()["roster_generation"]["current_success"]
    level = margins(real, tuning["season_weights"]) if real else {}
    rank = {t: i for i, t in enumerate(sorted(level, key=lambda t: -level[t]), start=1)}
    return {
        **career_views.choices(), "season": season, "seasons": seasons, "names": league_names.packs(owner),
        "success": {"season": real["season"], "weight": tuning["weight"], "teams": len(rank)} if real else None,
        "conferences": [{"id": i, **names["conferences"][i], "talent": conferences[i]["talent_mean"]} for i in sorted(
            membership, key=lambda i: (not conferences[i]["power_conference"], names["conferences"][i]["short_name"]))],
        "teams": sorted(({"id": t, **names["teams"][t], "conference": conf, "city": teams[t]["location"]["city"],
                          "state": teams[t]["location"]["state"], "success": rank.get(t)}
                         for conf, members in membership.items() for t in members), key=lambda t: t["name"])}


def create(body, owner=EVERYBODY):
    """body: schemas.NewCareer. Returns what the page needs to open it."""
    names = league_names.load(body.names, owner)
    c = Career(body.name, body.team, start_season=body.season, seed=body.seed or None, regenerate_rosters=body.new_rosters,
               overwrite=body.overwrite, level=body.level, power=body.power, planning=body.planning, cpu_recruiting=body.cpu_recruiting,
               current_success=body.success, hide_ratings=body.hide_ratings, names=names, volatility=body.volatility, owner=owner, **body.options.model_dump())
    return say(f"Welcome to {c.team_meta['name']}, coach.", slug=c.slug)


def check_new(body, owner=EVERYBODY):
    """Say what is wrong before the slow part starts. Returns the career's folder name."""
    slug = slugify(body.name)
    if slug in dict(list_careers(owner)) and not body.overwrite:
        raise FileExistsError(f"There already is a career called {slug!r}.")
    teams = {t for members in dl.load_cbb_season_conferences(body.season).values() for t in members} if body.season in \
        new_career_choices()["seasons"] else set()
    if body.team not in teams:
        raise ValueError("Pick a season and one of its teams.")
    return slug


# ---------------------------
# Playing
# ---------------------------

def _news(c, seen):
    """What recruits decided in the days just played."""
    lines = []
    for x in c.recruits.news[seen:] if c.recruits and seen is not None else ():
        who = f"{x['name']} ({x['stars']}-star {x['position']})"
        if x["kind"] == "signed":
            lines.append(f"{who} committed to you!")
        elif x["kind"] == "lost":
            lines.append(f"{who} chose {c.team_name(x['team'])}.")
    return lines


def _played(c, games, seen, nothing=None):
    if c.phase == "season_complete":
        champion = c.season.ncaa["champion"]
        return say(f"National champion: {c.team_name(champion)}", "title" if champion == c.team_id else "success")
    lines, kind = [], "success"
    mine = c.user_games(games or [])
    if mine:
        g = mine[-1]
        home = g["home"] == c.team_id
        us, them = (g["home_score"], g["away_score"]) if home else (g["away_score"], g["home_score"])
        lines, kind = [f"{'W' if us > them else 'L'} {us}-{them} vs {c.team_name(g['away'] if home else g['home'])}"], \
            "success" if us > them else "warning"
    elif nothing:
        lines, kind = [nothing], "info"
    lines += _news(c, seen)
    return say("\n".join(lines), kind) if lines else None


def _seen(c):
    return len(c.recruits.news) if c.recruits else None


PLAY = {  # what: (label, method, what to say when the user didn't play)
    "next_game": ("Playing to your next game", "play_until_next_game", None),
    "next_date": ("Playing the next date", "play_next_round", "You didn't play on this date."),
    "regular_season": ("Playing the regular season", "sim_regular_season", "Regular season complete."),
    "postseason_day": ("Playing the next day", "play_next_postseason_day", "The day's games are in."),
    "postseason_game": ("Playing to your next game", "play_until_next_postseason_game", "The {league} field is set."),
    "selection_sunday": ("Playing the conference tournaments", "sim_to_selection_sunday", "The {league} field is set."),
    "postseason": ("Playing the rest of the postseason", "play_postseason", None),
}


def play(c, what):
    _, method, nothing = PLAY[what]
    seen = _seen(c)
    games = getattr(c, method)()
    return _played(c, games, seen, nothing and nothing.format(league=c.league_name))


def progress(c):
    """How far the regular season is, 0 to 1. Safe to ask while it is being played."""
    return c.season.next_round / max(1, len(c.season.round_ids)) if c.phase == "regular_season" else None


def tip_off(c):
    seen = _seen(c)
    game = c.start_live_game()
    out = _played(c, [], seen, None if game else "No game to coach before this part of the season ended.")
    return {**(out or {"kind": None, "text": None}), "live": bool(game)}


def finish_live(c):
    seen = _seen(c)
    return _played(c, c.finish_live_game(), seen)


def begin_offseason(c):
    c.begin_offseason()
    gone = sum(p["team"] == c.team_id for p in c.drafts[-1]["picks"])
    drafted = f"{gone} of your players {'was' if gone == 1 else 'were'} picked in the Pro Basketball Draft. " if gone else ""
    return say(f"Offseason started. {drafted}Head to Recruiting to make offers.")


def finish_offseason(c):
    report = c.finish_offseason()
    late = sum(x["when"] == "offseason" for x in report["signed"])
    return say(f"{len(report['signed']) - late} recruits signed in season, {late} of {late + len(report['missed'])} offseason offers. "
               f"Welcome to {report['season']}.")


# ---------------------------
# Next season's schedule
# ---------------------------

def ask_for_game(c, team, site):
    yes, name = c.ask_for_game(team, site), c.team_name_or_id(team)
    if not yes:
        return say(f"{name} said no. They won't answer again before next season.", "warning")
    pay = c.next_games[team]["pay"]
    return say(f"{name} said yes! You play them {WHERE[site]} next season." + (f" That adds {money(pay)} to next season's NIL budget." if pay else ""))


def answer_invitation(c, event, yes):
    c.answer_invitation(event, yes)
    row = next(e for e in c.next_schedule()["events"] if e["id"] == event)
    return say(f"You're in the {row['name']} next season." if yes else f"You turned the {row['name']} down.")


def call_off_game(c, team):
    c.call_off_game(team)
    return say(f"The game with {c.team_name_or_id(team)} is off.")


# ---------------------------
# Coaching
# ---------------------------

def _game(c):
    if not c.live:
        raise RuntimeError("You aren't coaching a game.")
    return c.live


def live(c, method, *args, **kwargs):
    getattr(_game(c), method)(*args, **kwargs)
    return career_views.live(c)


def rotation(c, minutes, starters):
    c.set_rotation(minutes, starters)
    return say("Rotation saved. It applies from the next game." if minutes or starters else
               "Back to the automatic rotation. The best players play the most.")


def scheme(c, parts):
    c.set_scheme(**parts)
    return say("Playbook saved. It applies from the next game." if parts else "The staff picked what suits the roster.")


def save_play(c, design, replaces):
    play = c.save_play(design, replaces)
    return say(f"{play['name']} is in your playbook." + ("" if play["name"] in c.call_sheet()["calls"] else " Put it on the call sheet to run it."))


def delete_play(c, name):
    c.delete_play(name)
    return say(f"{name} is gone.")


def save_defense(c, design, replaces):
    saved = c.save_defense(design, replaces)
    return say(f"{saved['name']} is in your playbook." + ("" if saved["name"] in c.call_sheet()["looks"] else " Put it on the call sheet to play it."))


def delete_defense(c, name):
    c.delete_defense(name)
    return say(f"{name} is gone.")


def staff_call_sheet(c):
    sheet = c.staff_call_sheet()
    return say(f"The assistants picked {len(sheet['calls'])} plays and {len(sheet['looks'])} defenses for your roster. Change whatever you like.")


def call_sheet(c, body):
    c.set_call_sheet(body.calls, body.looks, body.covers)
    return say("Call sheet saved. It applies from the next game.")


def practice_play(c, design, job):
    def progress(share):
        job.progress = min(1.0, share)

    return {"rows": c.practice_play(design, PRACTICE_GAMES, progress)}


def practice_defense(c, design, job):
    def progress(share):
        job.progress = min(1.0, share)

    return {"rows": c.practice_defense(design, PRACTICE_GAMES, progress)}


def training(c, body):
    c.set_training(body.programs, body.priority, body.intensity)
    staff = body.programs is None and body.priority is None and body.intensity is None
    return say("Back to the staff's plan." if staff else "Training plan saved. It starts with the next week of practice.")


def gameplan(c, opponent, plan):
    career_views.check_team(c, opponent)
    c.set_gameplan(opponent, plan)
    return say(f"Gameplan saved. It's used in every game against {c.team_name(opponent)} this season." if plan and any(plan.values())
               else "Back to your usual playbook.")


def staff_gameplan(c, opponent):
    career_views.check_team(c, opponent)
    plan, why = c.suggest_gameplan(opponent)
    c.set_gameplan(opponent, plan)
    return say("The assistants' plan is saved. " + " ".join(why))


def test_gameplans(c, opponent, draft, job):
    career_views.check_team(c, opponent)
    saved = c.gameplan(opponent)
    plans = {"No plan": None, "The assistants' plan": c.suggest_gameplan(opponent)[0]}
    if saved:
        plans["Your saved plan"] = saved
    if draft and any(draft.values()) and draft != saved:
        plans["What's on the screen"] = draft

    def progress(share):
        job.progress = min(1.0, share)

    found = c.test_gameplans(opponent, plans, TEST_GAMES, progress)
    base = found["No plan"]
    return {"games": TEST_GAMES, "rows": [
        {"plan": k, "margin": r["margin"], "scored": r["scored"], "allowed": r["allowed"],
         "better": r["margin"] - base["margin"] if k != "No plan" else None,
         "error": (r["error"] ** 2 + base["error"] ** 2) ** .5 if k != "No plan" else None} for k, r in found.items()]}


# ---------------------------
# Recruiting and NIL
# ---------------------------

def _names(people, ids):
    return ", ".join(f"{people[i]['first_name']} {people[i]['last_name']}" for i in ids)


def recruiting_plan(c, body):
    """Only what changed: {recruit id: hours} and, with NIL, {recruit id: offer}."""
    rec, ahead = c.recruiting_class(body.years_out), body.years_out
    typed = body.nil if rec.nil else {}
    if c.auto_recruiting and not body.hours:
        for pid, amount in typed.items():
            c.set_nil_offer(pid, amount)
        return say("NIL offers saved.")
    plan = {pid: h for pid, h in {**rec.plan, **body.hours}.items() if h > 0}
    offers = {**rec.nil_offers, **typed} if rec.nil and c.manual_nil_offers else None
    c.set_recruiting_plan(plan, ahead, offers)
    idle = [pid for pid, amount in typed.items() if amount and pid not in plan]
    if offers is None:  # typed in while the staff handles the rest of the money
        for pid, amount in typed.items():
            if pid in rec.plan:
                c.set_nil_offer(pid, amount)
    text = f"{len(plan)} targets, {sum(plan.values()):.0f} hours a week."
    return say(text + (f" No NIL offer to {_names(rec.by_id, idle)}: give them weekly hours too." if idle else ""),
               "warning" if idle else "success")


def offers(c, body):
    """Only what changed: {prospect id: offered or not} and, with NIL, {prospect id: offer}."""
    c._require("recruiting")
    typed = body.nil if c.nil else {}
    chosen = {pid for pid in c.offers | set(body.offers) if body.offers.get(pid, True)}
    chosen |= {pid for pid, amount in typed.items() if amount and body.offers.get(pid) is not False}  # an amount is an offer
    amounts = {**c.nil_offers, **typed} if c.nil and c.manual_nil_offers else None
    c.set_offers(chosen, amounts)
    if amounts is None:
        for pid, amount in typed.items():
            if pid in c.offers:
                c.set_nil_offer(pid, amount)
    return say(f"{len(c.offers)} offers out.")


def clear_offers(c):
    c.set_offers(set())
    return say("All offers are taken back.")


def nil_offer(c, pid, amount):
    c.set_nil_offer(pid, amount)
    return say(f"NIL offer: {money(amount)}.")


def scout(c, body):
    spent = c.scout(body.ovr, body.potential, body.years_out)
    return say(f"Your scouts spent {spent} points. {c.scouts.points} left.")


def staff_scouting(c, years_out):
    before = c.scouts.points
    c.ask_scouts(years_out)
    return say(f"Your assistants spent {before - c.scouts.points} points.")


def staff_plan(c, years_out):
    c.suggest_recruiting_plan(years_out)
    return say("The assistants filled in the plan.")


def drop_verbal(c, pid, years_out):
    c.drop_verbal(pid, years_out)
    return say("The scholarship is open again.")


def auto_recruiting(c, on):
    c.set_auto_recruiting(on)
    return say("Your assistants do the recruiting now." if on else "Recruiting is yours now.")


def retention(c, deals):
    c.set_retention(deals)
    return say("Deals saved." if deals else "Deals cleared.")


# ---------------------------
# Settings
# ---------------------------

def options(c, changes):
    c.set_options(**changes)
    return say("Settings updated.")


def names(c, key):
    chosen = league_names.load(key, c.store.owner)
    c.set_names(chosen)
    return say(f"The league now uses: {chosen['title']}.")


def hide_ratings(c, on):
    c.set_hide_ratings(on)
    return say("Ratings are hidden." if on else "Ratings are back.")


def volatility(c, value):
    c.set_volatility(value)
    return say("Cinderella volatility updated.")


def opponents(c, body):
    c.set_opponents(body.level, body.power, body.recruiting, body.planning)
    return say("Difficulty updated.")


def opponent_extra(c, who, body):
    c.set_opponent_extra(who, body.power, body.recruiting, body.planning)
    return say("Difficulty updated.")


def clear_extras(c):
    for who in list(c.opponents.extra):
        c.set_opponent_extra(who)
    return say("Difficulty updated.")
