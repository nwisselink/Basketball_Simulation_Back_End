"""Defenses a coach draws himself: five places, a job for each man, and how the pick is guarded.

A design is plain data, kept with the coach's tendencies ("defenses"):

    name     what it is called on the call sheet
    spots    where the five stand with the ball at the top, as x, y in feet from the rim, smallest to biggest
    jobs     what each of them does, one of JOBS
    ball     how close the man on the ball plays, one of BALL
    pick     how a ball screen is guarded, one of PICKS. Zones don't use it
    press    picked up full court

build() turns it into the same kind of table as schemes.DEFENSES. For a zone the places count: how far it is to the
nearest man decides who is open outside (gap), and bodies near the rim close the lane. Whatever a design is good at it
pays for somewhere else: `edge` evens out the average, so what is left is the matchup, the legs, and how often they see it.
"""
import math

from basketball_sim.engine.designs import MAX_NAME, READ_NAMES, READS, _spot
from basketball_sim.engine.schemes import COUNTERS, COVERAGES, DEFENSES

MAX_DEFENSES, MAX_TRAPS = 12, 2
JOBS = {
    "man": "Stays with his man.",
    "deny": "Plays between his man and the ball. Fewer passes and more steals, but he can be beaten behind his back.",
    "help": "Drops off his man to clog the lane. Hard to drive on, and his man is open outside.",
    "zone": "Guards the area around his spot, whoever comes there.",
    "trap": "Leaves to double the ball. Forces turnovers and leaves somebody open.",
}
BALL = {
    "Normal": "A step away.",
    "Tight": "Into his chest: fewer pull-ups and more turnovers, but easier to drive by. A zone matches up with whoever is near.",
    "Loose": "Gives him room: hard to drive by, open for a jumper.",
}
PICKS = {**{k: v["text"] for k, v in COVERAGES.items()}, "Switch": "Switch every screen. Kills the roll, but leaves mismatches.",
         "Switch like sizes": "Switch when the two defenders are about the same height. The big drops otherwise."}
RULES = {"Switch": {"switching": "Everything"}, "Switch like sizes": {"switching": "Like size", "coverage": "Drop"},
         **{c: {"switching": "Never", "coverage": c} for c in COVERAGES}}
# What the best scorers face when a zone has a man or two left to chase them (a box and one)
CHASED = {"man": {"usage": .6, "starts": .7, "open": -.7, "others": .3},
          "deny": {"usage": .5, "starts": .5, "open": -.8, "cut": 1.2, "others": .4}}
CHASED["help"] = CHASED["man"]

PLACES = {"corners": ((-22, 1), (22, 1)), "wings": ((-19, 16), (19, 16)), "top": ((0, 25),)}
SHARES = {"corners": .3, "wings": .45, "top": .25}
USUAL_GAP, USUAL_LANE = 12.0, 1.79   # of a 2-3 zone
LOCAL = .09    # feet of space a shooter gains per foot the zone is further away from him than on average
PRESS_BACK = .6   # a zone press falls back to these places, as a share of the way to the rim
# For evening it out: what an average offense ends in, points and feet of space
MIX = {"drive": .23, "pullup": .15, "roll": .10, "pop": .08, "spot": .29, "cut": .09, "post": .06}


def clean(design):
    """The design without anything that doesn't belong. ValueError if it can't be played."""
    name = " ".join(str(design.get("name") or "").split())
    if not name or len(name) > MAX_NAME:
        raise ValueError(f"A defense needs a name of at most {MAX_NAME} characters.")
    if name.lower() in {d.lower() for d in (*DEFENSES, "Zone", "Press")}:
        raise ValueError(f"{name} is one of the standard defenses. Pick another name.")
    spots, jobs = design.get("spots") or [], list(design.get("jobs") or [])
    if len(spots) != 5 or len(jobs) != 5:
        raise ValueError("A defense needs five players, each with a job.")
    spots = [_spot(s, f"Defender {i + 1}") for i, s in enumerate(spots)]
    if any(not isinstance(j, str) or j not in JOBS for j in jobs):
        raise ValueError(f"Every defender's job is one of {', '.join(JOBS)}.")
    if jobs.count("trap") > MAX_TRAPS:
        raise ValueError(f"At most {MAX_TRAPS} defenders can trap.")
    ball, pick = design.get("ball") or "Normal", design.get("pick") or "Drop"
    for value, table, what in ((ball, BALL, "How the ball is guarded"), (pick, PICKS, "How the pick is guarded")):
        if value not in table:
            raise ValueError(f"{what} must be one of {', '.join(table)}.")
    return {"name": name, "spots": spots, "jobs": jobs, "ball": ball, "pick": pick, "press": bool(design.get("press"))}


def gap(area, x, y):
    """Feet from a place to the nearest man of a zone."""
    return min(math.dist(s, (x, y)) for s in area)


def _zoned(jobs):
    zone, trap = jobs.count("zone"), jobs.count("trap")
    return zone >= 3 or zone >= 2 and zone + trap >= 4


def build(design):
    """What the engines run."""
    jobs, spots = design["jobs"], design["spots"]
    count = {j: jobs.count(j) for j in JOBS}
    zoned, tight, loose, press = _zoned(jobs), design["ball"] == "Tight", design["ball"] == "Loose", design["press"]
    back = PRESS_BACK if press else 1.0
    area = [(x, back * y) for (x, y), j in zip(spots, jobs) if j in ("zone", "trap")] if zoned else []
    ends = dict.fromkeys(MIX, 1.0)
    space = dict.fromkeys(MIX, 0.0)
    t = {"seconds": 1.0, "guard": .65, "turnover": 1.0, "fouls": 1.0, "def_reb": 1.0, "passes": 0.0, "def_legs": 1.0, "break": 0.0}

    def more(table, **by):
        for k, v in by.items():
            table[k] += v

    average = 0.0
    if zoned:
        w = len(area) / 5
        average = sum(share * sum(gap(area, *p) for p in PLACES[k]) / len(PLACES[k]) for k, share in SHARES.items())
        out = max(-1.2, min(1.5, (average - USUAL_GAP) / 4))
        lane = max(-1.2, min(1.2, sum(math.exp(-((x * x + (y - 5) ** 2) / 100)) for x, y in area) - USUAL_LANE))
        k = w * (.5 if tight else 1.0)  # matched up it is half a man to man
        more(ends, spot=(.35 + .15 * out) * k, pop=(.2 + .1 * out) * k, pullup=(.1 + .05 * out) * k, drive=-(.38 + .22 * lane) * k,
             post=-(.38 + .22 * lane) * k, roll=-(.3 + .18 * lane) * k, cut=-(.2 + .14 * lane) * k)
        more(space, spot=(.5 + .5 * out) * k, pop=(.5 + .5 * out) * k, drive=-(.7 + .5 * lane) * k, post=-(.7 + .5 * lane) * k,
             cut=-(.4 + .35 * lane) * k, roll=-(.5 + .35 * lane) * k)
        more(t, seconds=.04 * w, guard=-.5 * k, turnover=-.05 * k, fouls=-.22 * k, def_reb=-(.13 - .04 * lane) * k, passes=.8 * k, def_legs=.1 * tight)
    helps = 0 if zoned else count["help"] + count["zone"]
    denies, traps = 0 if zoned else count["deny"], count["trap"]
    more(space, spot=.16 * helps, pop=.12 * helps, drive=-.2 * helps, post=-.15 * helps, cut=-.15 * helps, roll=-.15 * helps)
    more(ends, spot=.05 * helps, drive=-.06 * helps, post=-.03 * helps)
    more(t, turnover=-.015 * helps, def_reb=.01 * helps)
    more(space, cut=.25 * denies, drive=.1 * denies, spot=-.1 * denies)
    more(ends, cut=.1 * denies, spot=-.03 * denies)
    more(t, passes=-.12 * denies, turnover=.045 * denies, def_legs=.025 * denies, fouls=.02 * denies)
    more(space, spot=.3 * traps, pop=.3 * traps, roll=.25 * traps, cut=.2 * traps, pullup=-.25 * traps)
    more(ends, spot=.12 * traps, pop=.12 * traps, roll=.1 * traps, drive=-.14 * traps, pullup=-.14 * traps)
    more(t, turnover=.1 * traps, def_legs=.04 * traps, fouls=.04 * traps)
    if not zoned and (tight or loose):
        s = 1 if tight else -1
        more(space, pullup=-.5 * s, drive=.35 * s)
        more(ends, pullup=-.15 * s, drive=.1 * s)
        more(t, turnover=.055 * s, fouls=.05 * s, def_legs=.05 * s)
    if press:
        more(t, seconds=-.05, turnover=.12, def_legs=.2, fouls=.06)
        t["break"] = .12 + .08 * traps
    chase = [j for j in jobs if j not in ("zone", "trap")] if zoned else []
    t["def_legs"] += .03 * len(chase)
    home = "Matchup zone" if tight else "2-3 zone"
    like = {home: len(area) / 5, "Man": 1 - len(area) / 5} if zoned else {"Man": 1.0}
    if press:
        like = {"1-2-1-1 press": .6, **{k: .4 * v for k, v in like.items()}}
    wear = (.3 + .6 * len(area) / 5 - .25 * tight + .1 * len(chase) if zoned else .3 + .04 * helps + .05 * denies + .04 * (tight or loose)) + .1 * traps + .25 * press
    return {**t, "ends": ends, "open": space, "edge": _even(ends, space, t) + (.022 * w * (not tight) + .02 * press if zoned else 0.0), "man": not zoned, "area": area, "gap": average, "chase": chase,
            "like": {k: v for k, v in like.items() if v}, "family": max(like, key=like.get) if not press else "1-2-1-1 press",
            "wear": round(max(.3, min(1.0, wear)), 2), "rules": RULES[design["pick"]], "spots": [tuple(s) for s in spots], "jobs": jobs,
            "press": press, "pick": design["pick"], "design": True}


def _even(ends, space, t):
    """Log-odds that make a design worth as much as man to man against an average offense. The factors are measured."""
    total = sum(MIX[a] * ends[a] for a in MIX)
    worth = {"drive": .03, "pullup": -.17, "roll": .06, "pop": -.07, "spot": .02, "cut": .12, "post": -.04}  # points above average
    points = sum(MIX[a] * ends[a] / total * (worth[a] + .058 * space[a]) for a in MIX) - sum(MIX[a] * worth[a] for a in MIX)
    points -= .16 * (t["turnover"] - 1) - .10 * t["break"] - .07 * (1 - t["def_reb"]) - .06 * (t["fouls"] - 1)
    return -points / .5


def blend(design, look, play=None):
    """Sum of what `look` ({standard defense: share}) means in one of the tables. For COUNTERS and READS."""
    return sum(share * design.get((play, d) if play else d, 0.0) for d, share in look.items())


def twin(a, b):
    """The same defense under another name?"""
    return (all(a[k] == b[k] for k in ("jobs", "rules", "press")) and max(math.dist(p, q) for p, q in zip(a["spots"], b["spots"])) <= 4
            and abs(a["open"]["pullup"] - b["open"]["pullup"]) < .1 and a["wear"] == b["wear"])


def shape(table):
    """Fifteen letters and one more for the ball's path, so a logged game can be drawn without the playbook (floor.frames)."""
    return "".join(chr(round(v) + base) for x, y in table["spots"] for v, base in ((x, 96), (y, 70))) + "".join(j[0] for j in table["jobs"]) + "-f"[table["press"]]


def report(design):
    """What the designer shows about a defense."""
    t, jobs, spots = build(design), design["jobs"], design["spots"]
    notes = []
    if not t["man"]:
        for what, places in (("the left corner", [PLACES["corners"][0]]), ("the right corner", [PLACES["corners"][1]]), ("the left wing", [PLACES["wings"][0]]),
                             ("the right wing", [PLACES["wings"][1]]), ("the top", PLACES["top"])):
            far = gap(t["area"], *places[0])
            if far >= 13.5:
                notes.append(f"Nobody is near {what}: {far:.0f} feet to the closest defender.")
        if min(math.dist(s, (0, 3)) for s in t["area"]) > 9:
            notes.append("Nobody protects the rim.")
        if t["chase"]:
            one = len(t["chase"]) == 1
            notes.append(f"{'One man chases their best scorer' if one else 'Two men chase their best scorers'}, the other {len(t['area'])} play zone.")
    elif "zone" in jobs:
        notes.append("Fewer than three men in a zone: they help inside, and everyone else plays man.")
    if t["def_legs"] >= 1.15:
        notes.append("Hard work. Your players tire quicker.")
    reads = []
    for how, table in READS.items():
        feet = 0.0
        if how == "slip":
            feet = table.get(design["pick"], 0.0) if t["man"] else blend(table, t["like"])
        else:
            for d, share in t["like"].items():
                feet += share * table.get(t["rules"]["switching"] if d == "Man" else d, 0.0)
        if abs(feet) >= .4:
            reads.append({"how": READ_NAMES[how], "space": round(feet, 1)})
    plays = {}
    for (play, against), feet in COUNTERS.items():
        x = t["like"].get(against, 0.0) + (t["man"] and against == design["pick"])
        if x:
            plays[play] = plays.get(play, 0.0) + x * feet
    return {"shots": [{"action": a, "often": round(t["ends"][a], 2), "space": round(t["open"][a], 1)} for a in MIX],
            "notes": notes, "turnover": round(t["turnover"], 2), "legs": round(t["def_legs"], 2), "rebounds": round(t["def_reb"], 2),
            "break": round(t["break"], 2), "wear": t["wear"], "zone": not t["man"], "reads": reads,
            "plays": sorted(({"play": p, "space": round(f, 1)} for p, f in plays.items() if abs(f) >= .35), key=lambda r: r["space"])}
