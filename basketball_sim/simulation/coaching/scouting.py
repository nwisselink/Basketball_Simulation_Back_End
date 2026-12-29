"""Scouting an opponent and building a gameplan for them (engines with plays).

A gameplan is a dict, every part optional:

    scheme   play, defense, switching, coverage, tempo, shots, go_to: this game only. Also calls, looks and
             covers: how often to call each play, defense and way of guarding the pick (designs.check_calls)
    players  {opposing player id: {"attention", "coverage", "defender"}}, see schemes.check_players
    attack   the opposing defender your offense goes at

suggest() is what the assistants would do: play what beats the opponent's scheme, load up on a
star, leave a non-shooter, put the best defender on the best scorer.
"""
import copy
import random
import statistics

from basketball_sim.engine import library, looks
from basketball_sim.engine.advanced import AdvancedGame
from basketball_sim.engine.boxscore import display_name
from basketball_sim.engine.designs import READS, build, check_calls
from basketball_sim.engine.intermediate import own_calls
from basketball_sim.engine.schemes import (
    CALLED, CHOICES, COUNTERS, COVERAGES, DEFENSES, MAX_DOUBLES, PLAYS, check_players, check_scheme, scoring, stopping,
    team_scheme,
)
from basketball_sim.engine.tactics import SHOTS, TEMPO
from basketball_sim.simulation.coaching import playcalling

# What tends to beat each defense, or each way of guarding the pick for teams that play man.
BEATS = {"2-3 zone": "Motion", "Matchup zone": "Triangle", "1-2-1-1 press": "Post up", "Everything": "Isolation",
         "Drop": "Spanish pick and roll", "Hedge": "Motion", "Blitz": "Motion", "Under": "Spanish pick and roll"}
STAR_GAP = 11       # how much better a scorer has to be than the rest of the rotation to load up on him
CANT_SHOOT = 55     # shooting rating
SHOOTER = 80


def rotation(team, size=8):
    return sorted(team.roster, key=lambda p: (-p.minutes, -p.ovr))[:size]


def tags(p, group):
    """The words a scout would use."""
    r, rest = p.ratings, [scoring(q) for q in group if q is not p]
    out = []
    if rest and scoring(p) - sum(rest) / len(rest) >= STAR_GAP:
        out.append("Star scorer")
    if r["shooting"] >= SHOOTER:
        out.append("Shooter")
    if r["shooting"] <= CANT_SHOOT:
        out.append("Can't shoot")
    if r["finishing"] >= 80:
        out.append("Finisher")
    if r["passing"] >= 80 and r["ball_handling"] >= 70:
        out.append("Playmaker")
    if r["ball_handling"] <= 52:
        out.append("Loose handle")
    if stopping(p) >= 78:
        out.append("Stopper")
    if stopping(p) <= 56:
        out.append("Weak defender")
    return out


def check_plan(plan, theirs, ours, plays=(), defenses=(), own=False):
    """plays, defenses: the names of the ones this coach drew. own: he calls nothing else (advanced play calling)."""
    if set(plan) - {"scheme", "players", "attack"}:
        raise ValueError("Unknown part of a gameplan.")
    scheme = dict(plan.get("scheme") or {})
    for key, table in (("tempo", TEMPO), ("shots", SHOTS)):
        if scheme.pop(key, next(iter(table))) not in table:
            raise ValueError(f"{key} must be one of {', '.join(table)}")
    if scheme.pop("go_to", None) not in {None, *ours}:
        raise ValueError("The go-to player must be on your roster.")
    sheet = {k: scheme.pop(k, None) for k in ("calls", "looks", "covers")}
    if own:  # what is left from simple play calling waits until he goes back to it
        sheet = {"calls": {k: w for k, w in (sheet["calls"] or {}).items() if k in plays or k not in CALLED} or None,
                 "looks": {k: w for k, w in (sheet["looks"] or {}).items() if k in defenses or k not in DEFENSES} or None}
    check_calls(sheet, plays, defenses, own)
    check_scheme(scheme)
    check_players(plan.get("players") or {}, theirs, ours)
    if plan.get("attack") not in {None, *theirs}:
        raise ValueError("The defender to attack must be on the other team.")


def _drawn(team, name):
    """A play this team's coach drew himself, or a computer team has from the library, ready to run, or None."""
    own = next((build(d) for d in team.coach.get("plays") or () if d["name"] == name), None)
    return own or (library.built(name) if team.staff_calls and name in library.NAMES else None)


def known_scheme(team, tactics=None):
    """What a team runs, in standard terms: a play or a defense the coach drew counts as the closest standard defense
    and by its own name. tactics: what is known beyond the usual scheme ("calls", "looks", ...)."""
    tactics = {**{k: v for k, v in (("calls", team.staff_calls), ("looks", team.staff_looks)) if v}, **(team.coach.get("sheet") or {}), **(tactics or {})}
    known = {**team_scheme(team), **{k: v for k, v in tactics.items() if k in CHOICES}}
    if tactics.get("calls"):
        known["play"] = max(tactics["calls"], key=tactics["calls"].get)
    if tactics.get("looks"):
        known["defense"] = max(tactics["looks"], key=tactics["looks"].get)
        drawn = next((looks.build(d) for d in team.coach.get("defenses") or () if d["name"] == known["defense"]), None)
        if not drawn and team.staff_looks and known["defense"] in library.GUARDS:
            drawn = library.guard(known["defense"])
        if drawn:
            known.update(drawn["rules"], defense=drawn["family"])
    return known


def best_defense(play, usual, drawn=None):
    """drawn: the play itself, if it is one a coach drew. (changes to the scheme `usual`, feet of space taken away) to defend this play. Nothing
    changes when the usual defense is as good."""
    def reads(scheme):
        """Feet of space the slips, cuts and off-ball screens of a drawn play gain."""
        zone, total = "zone" in scheme["defense"] or "press" in scheme["defense"], 0.0
        for (action, slot), o in drawn["plan"].items():
            if o["how"]:
                switched = {"Never": 0.0, "Like size": .5, "Everything": 1.0}[scheme["switching"]]
                found = READS[o["how"]]
                feet = (found.get(scheme["defense"], 0.0) if zone else
                        switched * found["Switch"] + (1 - switched) * found.get(scheme["coverage"], 0.0) if o["how"] == "slip"
                        else found.get(scheme["switching"], 0.0))
                total += drawn["who"][action][slot] * feet
        return total

    def space(scheme):
        if drawn:
            return reads(scheme)
        total = COUNTERS.get((play, scheme["defense"]), 0.0)
        if PLAYS.get(play, {}).get("screen") and "zone" not in scheme["defense"]:
            switched = {"Never": 0.0, "Like size": .5, "Everything": 1.0}[scheme["switching"]]
            total += (switched * COUNTERS.get((play, "Switch"), 0.0)
                      + (1 - switched) * COUNTERS.get((play, scheme["coverage"]), 0.0))
        return total

    options = [{}] + [{"defense": d} for d in DEFENSES]
    options += [{"defense": "Man", "switching": "Everything"}]
    options += [{"defense": "Man", "switching": "Never", "coverage": c} for c in COVERAGES]
    before = space(usual)
    best = min(options, key=lambda o: space({**usual, **o}))
    gain = before - space({**usual, **best})
    return ({k: v for k, v in best.items() if usual[k] != v}, gain) if gain > .2 else ({}, 0.0)


def _say(scheme):
    """A defense in words."""
    return (f"a {scheme['defense']}" if scheme["defense"] != "Man" else "man, switching everything" if scheme["switching"] == "Everything"
            else f"man with {scheme['coverage'].lower()} coverage")


def suggest(mine, theirs, depth="full", known=None):
    """The assistants' gameplan for `mine` against `theirs` (Team objects), and why.
    depth: "stars" only plans for their best players, "deep" (what the user's assistants do) also
    picks a defense for their offense. known: the scheme they will run, if it isn't their usual one."""
    group, five = rotation(theirs), rotation(mine, 5)
    their, scheme, players, why = known or team_scheme(theirs), {}, {}, []

    if known is None and (own_calls(theirs) or theirs.staff_calls):
        their = known_scheme(theirs)
    zone = "zone" in their["defense"]
    key = (their["defense"] if their["defense"] != "Man" else "Everything" if their["switching"] == "Everything"
           else their["coverage"])
    own = own_calls(mine)
    if own:
        star = max(group[:6], key=scoring)
        scheme, why = playcalling.for_opponent(mine, their, _drawn(theirs, their["play"]),
                                               display_name(star) if "Star scorer" in tags(star, group) else None)
    elif depth != "stars" and mine.staff_calls:
        scheme["calls"] = playcalling.staff_calls(mine, their)
        why.append(playcalling.fits(next(iter(scheme["calls"])), their))
    elif depth != "stars":
        scheme["play"] = BEATS[key]
    seen = {"Everything": "switching everything"}.get(key, key if zone or "press" in key else f"{key.lower()} coverage")
    if "play" in scheme:
        why.append(f"Run {scheme['play']}: it's a good answer to their {seen}.")
    if depth == "deep" and mine.staff_looks:
        star = max(group[:6], key=scoring)
        scheme["looks"], more = playcalling.change_looks(mine.staff_looks, {n: library.guard(n) for n in sorted(library.GUARDS)}, their,
                                                         _drawn(theirs, their["play"]), display_name(star) if "Star scorer" in tags(star, group) else None)
        why += more
    elif depth == "deep" and not own:
        changes, _ = best_defense(their["play"], team_scheme(mine), _drawn(theirs, their["play"]))
        scheme.update(changes)
        if changes:
            why.append(f"Defend their {their['play']} with {_say({**team_scheme(mine), **changes})}.")

    star = max(group[:6], key=scoring)
    if "Star scorer" in tags(star, group):
        players[star.id] = {"attention": "Double"}
        why.append(f"Double {star.name.partition(', ')[2]} {star.name.partition(', ')[0]}: nobody else there scores like that.")
    for p in group[:6]:
        if p.id not in players and p.ratings["shooting"] <= CANT_SHOOT:
            players[p.id] = {"attention": "Sag off"}
            why.append(f"Leave {p.name.partition(', ')[2]} {p.name.partition(', ')[0]} open outside.")

    best, scorer = max(five, key=stopping), max(group[:5], key=scoring)
    if abs(best.measurables["height"] - scorer.measurables["height"]) <= 4:
        players.setdefault(scorer.id, {})["defender"] = best.id
        why.append(f"{best.name.partition(', ')[2]} {best.name.partition(', ')[0]} guards "
                   f"{scorer.name.partition(', ')[2]} {scorer.name.partition(', ')[0]}.")

    attack = None
    weak = min(group[:5], key=stopping)
    others = [stopping(p) for p in group[:5] if p is not weak]
    if depth != "stars" and not zone and others and sum(others) / len(others) - stopping(weak) >= 9:
        attack = weak.id
        why.append(f"Go at {weak.name.partition(', ')[2]} {weak.name.partition(', ')[0]}, their weakest defender.")
    return {"scheme": scheme, "players": players, "attack": attack}, why


# ---------------------------
# Trying plans out
# ---------------------------

def test_plans(mine, theirs, plans, answers, rules, engine, games=120, edge=0.0, progress=None, game_class=AdvancedGame):
    """What each plan is worth against this team, on a neutral floor. game_class: the engine.
    plans / answers: {name: our plan} and {name: the plan they bring against it}. Shots count for
    their real chance of going in, which takes much of the luck out. progress: called with the
    share done. Returns {name: {"margin", "error" (two standard errors), "scored", "allowed"}}."""
    mine, theirs = copy.deepcopy(mine), copy.deepcopy(theirs)
    margins, totals = {name: [] for name in plans}, {name: [0.0, 0.0] for name in plans}
    rng, done = random.Random(f"plans|{mine.id}|{theirs.id}"), 0
    for _ in range(games):
        for name, plan in plans.items():
            game = game_class(mine, theirs, rules=rules, engine=engine, neutral_site=True, rng=random.Random(rng.random()))
            game.track, game.edge = True, edge
            for side, p in (("home", plan), ("away", answers.get(name))):
                if p:
                    game.apply_gameplan(side, p)
            points = {"home": 0.0, "away": 0.0}
            for p in game.run()["possession_log"]:
                points[p["offense"]] += p["points"] + sum(
                    (3 if shot[0] == "three" else 2) * spot[7] - shot[1]
                    for shot, spot in zip(p["shots"], (p.get("detail") or {}).get("shots", ())))
            margins[name].append(points["home"] - points["away"])
            totals[name][0] += points["home"]
            totals[name][1] += points["away"]
            done += 1
        if progress:
            progress(done / (games * len(plans)))
    return {name: {"margin": statistics.fmean(m), "error": 2 * statistics.stdev(m) / len(m) ** .5,
                   "scored": totals[name][0] / games, "allowed": totals[name][1] / games} for name, m in margins.items()}


# ---------------------------
# Changes during a game (the other bench in a live game)
# ---------------------------
HOT_POINTS, HOT_SHARE = 12, .3   # a scorer worth a second man


def adjust(game, side, plan):
    """(new plan, [what changed]) for the coach of `side`, from what the other team is running
    right now and who is hot. Works in both engines."""
    other = "away" if side == "home" else "home"
    mine, theirs, now = getattr(game, side), getattr(game, other), game.tactics[other]
    plan = {"scheme": dict(plan.get("scheme") or {}), "players": {k: dict(v) for k, v in (plan.get("players") or {}).items()},
            "attack": plan.get("attack")}
    scheme, old, news = plan["scheme"], dict(plan["scheme"]), []
    stats = game.data.player_stats
    line = {p: stats[p] if p in stats else {} for p in theirs.roster}

    if game.model != "simple":
        seen = game.memory.seen.get((other, "play"), {})
        most = max(seen, key=seen.get, default=now["play"])
        if own_calls(theirs) or theirs.staff_calls:
            now = known_scheme(theirs, now)
        fresh = suggest(mine, theirs, "deep", {**{k: now[k] for k in ("defense", "switching", "coverage")},
                                               "play": most if seen.get(most, 0) >= .3 else now["play"]})[0]
        for key in ("play", "defense", "switching", "coverage", *(("calls",) if mine.staff_calls else ()), *(("looks",) if mine.staff_looks else ())):
            scheme.pop(key, None)
        scheme.update(fresh["scheme"])
        plan["attack"] = fresh["attack"]
        total = game.score[other]
        for p in sorted(theirs.roster, key=lambda p: -line[p].get("PTS", 0)):
            points, watched = line[p].get("PTS", 0), plan["players"].get(p.id, {}).get("attention")
            doubled = [i for i, x in plan["players"].items() if x.get("attention") == "Double"]
            if (points < HOT_POINTS or points < HOT_SHARE * total or watched == "Double"
                    or theirs.is_out(p) or len(doubled) >= MAX_DOUBLES):
                continue
            plan["players"].setdefault(p.id, {})["attention"] = "Double"
            news.append(f"start doubling {display_name(p)}")
        usual = team_scheme(mine)
        for key, staff, text in (("calls", mine.staff_calls, "call {} more on offense"), ("looks", mine.staff_looks, "play more {} on defense")):
            if staff:
                first, before = (max(x, key=x.get) for x in (scheme.get(key) or staff, old.get(key) or staff))
                if first != before:
                    news.append(text.format(first))
        if scheme.get("play", usual["play"]) != old.get("play", usual["play"]):
            news.append(f"go to {scheme.get('play', usual['play'])} on offense")
        if any(scheme.get(k, usual[k]) != old.get(k, usual[k]) for k in ("defense", "switching", "coverage")):
            news.append(f"switch to {_say({**usual, **scheme})}")
        look = scheme.get("defense", usual["defense"])
        if not scheme.get("looks") and any(h["kind"] == "look" and h["name"] == look and h["known"] >= .5 for h in game.habits(side)):
            scheme["looks"] = {look: 3, "Man" if look != "Man" else "2-3 zone": 2}  # they have figured us out
            news.append("start mixing defenses")
        return plan, news

    # The simple engine: answer the shots they take and the defense they play
    made, tried = (sum(x.get(k, 0) for x in line.values()) for k in ("3PM", "3PA"))
    if now["shots"] == "Shoot threes" or (tried >= 8 and made >= .4 * tried):
        scheme["defense"] = "Man"
    elif now["shots"] == "Attack the rim" or (tried >= 8 and made <= .25 * tried):
        scheme["defense"] = "Zone"
    scheme["shots"] = {"Zone": "Shoot threes", "Press": "Attack the rim"}.get(now["defense"], "Balanced")
    if scheme.get("defense", "Man") != old.get("defense", "Man"):
        news.append(f"switch to {scheme['defense'].lower()} defense")
    if scheme["shots"] != old.get("shots", "Balanced"):
        news.append({"Shoot threes": "start hunting threes", "Attack the rim": "attack the rim",
                     "Balanced": "go back to their usual shots"}[scheme["shots"]])
    return plan, news
