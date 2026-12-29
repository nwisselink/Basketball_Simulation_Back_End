"""The assistants put a call sheet together from drawn plays and defenses (advanced play calling).

They start from what suits the roster (schemes.team_scheme): a team that runs Horns gets mostly Horns sets, plus a few
plays that start differently and something against a zone. What each player in a play has to do is held against how good
he is at it. For one opponent (gameplans) they also look at how he usually plays.
"""
import random

from basketball_sim.engine import designs, library, looks
from basketball_sim.engine.schemes import COUNTERS, PLAYS as STANDARD, remembered, team_key, team_scheme

PLAYS, DEFENSES = 6, 4        # how many they put on a sheet
WEIGHTS = (4, 3, 3, 2, 2, 1)
SAME_SET = 3                  # of them from the system the team runs
SKILL = {"drive": ("ball_handling", "finishing"), "pullup": ("shooting", "ball_handling"), "roll": ("finishing",), "pop": ("shooting",),
         "spot": ("shooting",), "cut": ("finishing", "speed"), "post": ("finishing", "strength")}
CLOSE = {"2-3 zone": "2-3 base", "Matchup zone": "2-3 matchup", "1-2-1-1 press": "Diamond press"}
MAN = {"Drop": "Man, big drops", "Hedge": "Man, hard hedge", "Blitz": "Blitz the ball", "Under": "Man, go under"}
WORTH_IT = .35   # feet of space that make them change something for one opponent


def _five(team):
    """The usual five as a play numbers them: the ball handler, then smallest to biggest."""
    five = sorted(sorted(team.roster, key=lambda p: (-p.minutes, -p.ovr))[:5], key=lambda p: p.measurables["height"])
    if len(five) < 5:
        return None
    ball = max(five[:4], key=lambda p: p.ratings["ball_handling"] + .5 * p.ratings["passing"])
    return [ball, *(p for p in five if p is not ball)]


def suits(report, five, worth=None):
    """How well a play (its designs.report) uses these five, in rating points above their average. worth: a dict to keep
    what each of them is worth at each action, when several plays are compared."""
    if not five:
        return 0.0
    worth = {} if worth is None else worth
    if not worth:
        level = {k: sum(p.ratings[k] for p in five) / 5 for keys in SKILL.values() for k in keys}
        worth.update({(action, i): (sum(p.ratings[k] - level[k] for k in keys), len(keys)) for action, keys in SKILL.items() for i, p in enumerate(five)})
    return sum([o["share"] * worth[o["action"], o["player"]][0] / worth[o["action"], o["player"]][1] for o in report["options"]])


def _against(drawn, scheme):
    """Feet of space a play gains against what they usually do on defense. drawn: designs.build. scheme: play, defense, switching, coverage."""
    if not scheme:
        return 0.0
    total = 0.0
    for (action, slot), o in drawn["plan"].items():
        if o["how"]:
            table = designs.READS[o["how"]]
            if scheme["defense"] != "Man" and "press" not in scheme["defense"]:
                feet = table.get(scheme["defense"], 0.0)
            elif o["how"] == "slip":
                switched = {"Never": 0.0, "Like size": .5, "Everything": 1.0}[scheme["switching"]]
                feet = switched * table["Switch"] + (1 - switched) * table.get(scheme["coverage"], 0.0)
            else:
                feet = table.get(scheme["switching"], 0.0)
            total += drawn["who"][action][slot] * feet
    return total


def pick_plays(team, own=(), against=None, only_own=False):
    """[(play, how often)] for this roster. own: plays he already has, which are used before a prefab of the same name.
    only_own: nothing from the library. against: the scheme of an opponent."""
    base, five = team_scheme(team)["play"], _five(team)
    mine = {p["name"]: p for p in own}
    pool = mine if only_own else {**{p["name"]: p for p in library.PLAYS}, **mine}
    report, build = (lambda n, own=own, prefab=prefab: own(mine[n]) if n in mine else prefab(n)
                     for own, prefab in ((designs.report, library.report), (designs.build, library.built)))
    zone = against and "zone" in against["defense"]
    worth = {}
    score = {n: suits(report(n), five, worth) / 4 + (1.5 * _against(build(n), against) if against else 0.0) + (.4 if zone and p.get("set") == "Against a zone" else 0.0)
             + (.6 if p.get("set") == base else 0.0) for n, p in pool.items()}
    ranked, chosen = sorted(pool, key=lambda n: (-score[n], n)), []

    def take(names, most):
        for n in names:
            if len(chosen) >= most:
                return
            if n not in chosen:
                chosen.append(n)

    take([n for n in ranked if pool[n].get("set") == base], SAME_SET)
    busters = [n for n in ranked if pool[n].get("set") == "Against a zone"]
    seen = {pool[n].get("set") for n in chosen}
    for n in ranked:  # the best of every other system: they start differently, so knowing one doesn't help against the next
        kind = pool[n].get("set")
        if len(chosen) < PLAYS - 1 and n not in chosen and (kind is None or kind not in seen) and kind != "Against a zone":
            chosen.append(n)
            seen.add(kind)
    take(busters[:1], PLAYS)
    take(ranked, PLAYS)
    if against:
        chosen.sort(key=lambda n: -score[n])
    return [(mine[n] if n in mine else library.play(n), w) for n, w in zip(chosen, WEIGHTS)]


def staff_calls(team, against=None):
    """{play from the library: how often} for a computer team, the most used first. See Team.staff_calls."""
    key = "calls", team_key(team), against and tuple(against[k] for k in ("defense", "switching", "coverage"))
    return dict(remembered(key, lambda: {p["name"]: w for p, w in pick_plays(team, against=against)}))


def fits(play, their):
    """Why this is the play to call most against them. their: their scheme."""
    guard = their["defense"].lower() if their["defense"] != "Man" else "switching" if their["switching"] == "Everything" else f"{their['coverage'].lower()} coverage"
    return f"Call {play} the most: it fits your players and their {guard}."


def pick_defenses(team, own=(), only_own=False, taste=None):
    """[(defense, how often)]: the usual one first, then changes of pace. taste: a random.Random to pick them with, among
    the ones that suit the roster, so that teams differ."""
    usual = team_scheme(team)
    pool = {d["name"]: d for d in own}
    if not only_own:
        pool = {**{d["name"]: library.defense(d["name"]) for d in library.DEFENSES}, **pool}
    man = "Switch everything" if usual["switching"] == "Everything" else MAN[usual["coverage"]]
    top = sorted(team.roster, key=lambda p: (-p.minutes, -p.ovr))[:8]
    n = max(1, len(top))
    quick, big = (sum(p.ratings[k] for p in top) / n for k in ("speed", "interior_defense"))
    level = sum(p.ovr for p in top) / n
    first = CLOSE.get(usual["defense"], man)
    zones = ("2-3 base", "2-3 matchup", "2-1-2") if big >= level else ("3-2", "1-3-1 trap", "2-3 matchup")
    mans = ("Deny the wings", "Run and jump", "Blitz the ball") if quick > level + (.3 if taste else 2) else ("Pack line", "Man, go under")
    others = ("Full-court man", "2-2-1 press", "Diamond press") if quick > level + (1.5 if taste else 6) else ("Box and one", "Triangle and two")
    order = [first, man, *(taste.choice([d for d in some if d not in (first, man)]) if taste else some[0] for some in (zones, mans, others))]
    names = [x for x in dict.fromkeys((*order, *pool)) if x in pool][:DEFENSES]
    return [(pool[x], w) for x, w in zip(names, (5, 2, 2, 1))]


def staff_looks(team):
    """{defense from the library: how often} for a computer team, the most used first. See Team.staff_looks."""
    return dict(remembered(("looks", team_key(team)), lambda: {
        d["name"]: w for d, w in pick_defenses(team, taste=random.Random(f"defenses|{team.id}"))}))


def answer(play, drawn, own):
    """own: {name: built defense}. How well each of them does against a play: {name: feet of space taken away}. play: a standard one,
    unless drawn (the built play) is given."""
    out = {}
    for name, t in own.items():
        feet = 0.0
        if drawn:
            for (action, slot), o in drawn["plan"].items():
                if o["how"]:
                    table = designs.READS[o["how"]]
                    feet += drawn["who"][action][slot] * (
                        table.get(t["pick"], 0.0) if o["how"] == "slip" and t["man"] else
                        looks.blend(table, {t["rules"]["switching"] if k == "Man" and o["how"] != "slip" else k: w for k, w in t["like"].items()}))
        else:
            feet = looks.blend(COUNTERS, t["like"], play)
            if t["man"] and STANDARD.get(play, {}).get("screen"):
                feet += COUNTERS.get((play, t["pick"]), 0.0)
        out[name] = -feet
    return out


def change_looks(usual, own, their, their_play=None, their_scorer=None):
    """(the defenses for one opponent, [why]). usual: {name: how often}. own: {name: built defense}, what there is to
    choose from. The rest as in for_opponent."""
    usual, why, gains = dict(usual), [], answer(their["play"], their_play, own)
    most, best = max(usual, key=usual.get), max(gains, key=gains.get)
    if gains[best] - gains[most] > WORTH_IT and best != most:
        usual[best] = 5
        usual[most] = min(usual[most], 3)
        why.append(f"Defend their {their['play']} with {best}.")
    chasers = [n for n, t in own.items() if len(t["chase"]) == 1]
    if their_scorer and chasers and usual.get(chasers[0], 0) < 3 and len(usual) < designs.MAX_LOOKS + (chasers[0] in usual):
        usual[chasers[0]] = 3
        why.append(f"More {chasers[0]}: one man on {their_scorer} all night.")
    return usual, why


def for_opponent(team, their, their_play=None, their_scorer=None):
    """({"calls", "looks"}, [why]) for one opponent, only from what is in the playbook. their: his scheme. their_play:
    the built play he runs most, if he drew it himself. their_scorer: his best scorer, if he stands out."""
    coach, why = team.coach, []
    plays = pick_plays(team, coach.get("plays") or (), their, only_own=True)
    scheme = {"calls": {p["name"]: w for p, w in plays}}
    if plays:
        why.append(fits(plays[0][0]["name"], their))
    own = coach.get("defenses") or ()
    usual = dict((coach.get("sheet") or {}).get("looks") or {})
    usual = {k: w for k, w in usual.items() if k in {d["name"] for d in own}} or {d["name"]: w for d, w in pick_defenses(team, own, only_own=True)}
    if own:
        scheme["looks"], more = change_looks(usual, {d["name"]: looks.build(d) for d in own}, their, their_play, their_scorer)
        why += more
    return scheme, why
