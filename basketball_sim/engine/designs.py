"""Plays a coach draws himself, and what repeating yourself costs.

A design is plain data, kept with the coach's tendencies ("plays"):

    name     what it is called on the call sheet
    spots    where the five start, as x, y in feet from the rim. The first one has the ball, the others go by
             size: the second is the smallest of the rest, the fifth the biggest
    steps    what happens, in order, at most MAX_STEPS. Players are 0 to 4, the places in spots:
             {"do": "pass", "to"}                         the man with the ball passes
             {"do": "handoff", "to"}                      he hands it off, and is the screen himself
             {"do": "pick", "by", "then"}                 a ball screen. then: one of THEN
             {"do": "screen", "by", "for", "at", "then"}  an off-ball screen; the man it is for goes to `at`
             {"do": "cut", "by", "at"}                    to the rim, or to another spot
             {"do": "post", "by"}                         he posts up
             {"do": "drive"}                              the man with the ball goes one on one. A pass after it is a kick-out
    first    the step whose shot they look for first, or None
    set      the system it belongs to, one of SETS, if any. Only for finding it and for the assistants

build() turns a design into the same kind of table as the plays in schemes.PLAYS. A design gets no better or
worse a shot than those just by what it ends in (WORTH evens that out). What does count: players who suit it,
floor spacing, how the defense guards it (READS), and how often they have seen it (Memory).
"""
import math

from basketball_sim.engine.schemes import CALLED, COVERAGES, DEFENSES, DEFENSE_WEAR, COVER_WEAR

MAX_PLAYS, MAX_STEPS, MAX_NAME = 24, 8, 32
MAX_CALLS, MAX_LOOKS = 10, 6
CALL_SHARE = .85   # share of set plays that come from the call sheet; the rest is broken plays and improvising
DO = ("pass", "handoff", "pick", "screen", "cut", "post", "drive")
SETS = (*CALLED, "Against a zone")
THEN = {
    "roll": "Rolls to the rim after the screen.",
    "pop": "Steps out for a jumper after the screen.",
    "slip": "Leaves before the screen is set. Beats a switch, a blitz or a hedge; easy to see for a big who stays back.",
    "read": "Reads the coverage and picks one of the three. A good passer with the ball gets it right more often.",
    "stay": "Holds the screen. More room for the man who uses it, no shot for the screener.",
}
OFF_BALL_THEN = {"stay": THEN["stay"], "slip": "Slips to the rim before the screen is set. Beats teams that switch.",
                 "pop": THEN["pop"]}

# Points per set play with each ending for an average team against average defenses (measured), and one log-odd's worth
WORTH = {"drive": 1.07, "pullup": .865, "cut": 1.176, "spot": 1.065, "post": .97, "roll": 1.11, "pop": .98}
AVERAGE, POINTS_PER_LOG_ODD = 1.054, .53

# Feet of space a kind of action gains against a defense or a way of guarding the pick. "Everything", "Never":
# man to man that switches every screen, or none.
READS = {
    "slip": {"Switch": 2.0, "Blitz": 1.8, "Hedge": 1.3, "Drop": -2.0, "Under": -1.2, "2-3 zone": -.6, "Matchup zone": -.2},
    "off-ball slip": {"Everything": 1.5, "Never": -.9, "Like size": .1, "2-3 zone": -.6, "Matchup zone": -.2},
    "off a screen": {"Never": .5, "Like size": .2, "Everything": -.9, "2-3 zone": -.4, "Matchup zone": .1, "1-2-1-1 press": .3},
    "backdoor": {"Like size": .1, "Never": .1, "Everything": .2, "2-3 zone": -1.8, "Matchup zone": -.8, "1-2-1-1 press": 1.0},
    "relocate": {"2-3 zone": .5, "Matchup zone": .2, "Like size": -.2, "Never": -.2, "Everything": -.2},
}
READ_NAMES = {"slip": "Slipping the pick", "off-ball slip": "Slipping the off-ball screen", "off a screen": "Coming off a screen",
              "backdoor": "The backdoor cut", "relocate": "Moving to an open spot"}
BEST_READ = {"Switch": "slip", "Blitz": "slip", "Hedge": "pop", "Drop": "pop", "Under": "roll"}  # anything else: pop
ARC, CORNER = 22.15, 21.65


def beyond(x, y):
    return math.hypot(x, y) >= ARC or abs(x) >= CORNER


# ---------------------------
# Checking
# ---------------------------

def _spot(at, what):
    if not (isinstance(at, (list, tuple)) and len(at) == 2 and all(isinstance(v, (int, float)) and math.isfinite(v) for v in at)):
        raise ValueError(f"{what} needs a place on the floor.")
    return [round(max(-24.0, min(24.0, float(at[0]))), 1), round(max(-3.0, min(36.0, float(at[1]))), 1)]


def clean(design):
    """The design without anything that doesn't belong. ValueError if it can't be run."""
    name = " ".join(str(design.get("name") or "").split())
    if not name or len(name) > MAX_NAME:
        raise ValueError(f"A play needs a name of at most {MAX_NAME} characters.")
    if name.lower() in {p.lower() for p in (*CALLED, "Balanced", "Transition", "Second chance")}:
        raise ValueError(f"{name} is one of the standard plays. Pick another name.")
    spots = design.get("spots") or []
    if len(spots) != 5:
        raise ValueError("A play needs five players.")
    spots = [_spot(s, f"Player {i + 1}") for i, s in enumerate(spots)]
    steps, holder = [], 0
    given = list(design.get("steps") or [])
    if not given:
        raise ValueError("Add at least one step.")
    if len(given) > MAX_STEPS:
        raise ValueError(f"A play has at most {MAX_STEPS} steps.")
    for n, s in enumerate(given, 1):
        do = s.get("do")
        if do not in DO:
            raise ValueError(f"Step {n}: pick one of {', '.join(DO)}.")

        def player(key, s=s, n=n):
            if s.get(key) not in range(5) or isinstance(s.get(key), bool):
                raise ValueError(f"Step {n}: pick a player.")
            return s[key]

        if do in ("pass", "handoff"):
            to = player("to")
            if to == holder:
                raise ValueError(f"Step {n}: player {to + 1} already has the ball.")
            steps.append({"do": do, "to": to})
            holder = to
            continue
        if do == "drive":
            steps.append({"do": do})
            continue
        by = player("by")
        if by == holder and do != "post":
            raise ValueError(f"Step {n}: player {by + 1} has the ball. He has to pass it first.")
        step = {"do": do, "by": by}
        if do == "screen":
            step["for"] = player("for")
            if step["for"] in (by, holder):
                raise ValueError(f"Step {n}: an off-ball screen is for a teammate without the ball. Use a pick for the ball handler.")
        if do in ("screen", "cut"):
            step["at"] = _spot(s.get("at"), f"Step {n}")
        if do in ("pick", "screen"):
            step["then"] = s.get("then") or "stay"
            if step["then"] not in (THEN if do == "pick" else OFF_BALL_THEN):
                raise ValueError(f"Step {n}: the screener can't do that.")
        steps.append(step)
    first = design.get("first")
    if first is not None and first not in range(len(steps)):
        first = None
    return {"name": name, "spots": spots, "steps": steps, "first": first, **({"set": design["set"]} if design.get("set") in SETS else {})}


def check_calls(sheet, plays, defenses=(), own=False):
    """sheet: {"calls", "looks", "covers"}, any of them left out. plays, defenses: the names of the ones the coach drew.
    own: he calls nothing else (advanced play calling)."""
    for key, names in (("calls", (*plays, *(() if own else CALLED))), ("looks", (*defenses, *(() if own else DEFENSES))),
                       ("covers", () if own else (*COVERAGES, "Switch"))):
        if own and key != "covers" and sheet.get(key) == {}:
            raise ValueError(f"Call at least one {'play' if key == 'calls' else 'defense'}.")
        for name, weight in (sheet.get(key) or {}).items():
            if name not in names:
                raise ValueError(f"{name} isn't a play you have." if key == "calls" else f"{name} isn't a defense you have.")
            if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not 0 < weight <= 10:
                raise ValueError("How often you call something goes from 1 to 10.")
    if len(sheet.get("calls") or {}) > MAX_CALLS:
        raise ValueError(f"A call sheet has at most {MAX_CALLS} plays. Nobody can practice more.")
    if len(sheet.get("looks") or {}) > MAX_LOOKS:
        raise ValueError(f"A call sheet has at most {MAX_LOOKS} defenses. Nobody can practice more.")


# ---------------------------
# Building
# ---------------------------

def _options(design, read):
    """Every shot in it, and where everybody ends up. [{"action", "slot", "weight", "step", "how", "at"}]."""
    at, holder, options, start = [tuple(s) for s in design["spots"]], 0, [], None
    screened = 0

    def add(action, slot, weight, step, how=None, place=None):
        options.append({"action": action, "slot": slot, "weight": weight, "step": step, "how": how, "at": place})

    last = len(design["steps"]) - 1
    for n, s in enumerate(design["steps"]):
        do = s["do"]
        if do in ("pass", "handoff"):
            to = s["to"]
            if do == "handoff":
                start = start or {"screener": holder, "ball": to}
                screened += 1
                add("drive", to, .13, n)
                add("roll", holder, .08, n)
                at[to] = (at[holder][0] * .9, at[holder][1] + 1)
                at[holder] = (at[holder][0] * .4, max(4.0, at[holder][1] * .5))
            elif n and design["steps"][n - 1]["do"] == "drive" and beyond(*at[to]):
                add("spot", to, .22, n, None, at[to])
            holder = to
        elif do == "pick":
            by, then = s["by"], s["then"] if s["then"] != "read" else read
            start = start or {"screener": by, "ball": holder}
            screened += 1
            if then == "roll":
                add("roll", by, .24, n)
            elif then == "slip":
                add("roll", by, .24, n, "slip")
            elif then == "pop":
                add("pop", by, .24, n)
            side = 1 if at[by][0] >= at[holder][0] else -1
            x, y = at[holder]
            at[by] = {"pop": (x + 9 * side, max(17.0, y - 3)), "stay": (x + 3 * side, y - 1)}.get(then, (2.0 * side, 4.0))
            add("drive", holder, .13 if then != "stay" else .18, n)
            add("pullup", holder, .10 if then != "stay" else .13, n)
        elif do == "drive":
            add("drive", holder, .36, n)
            add("pullup", holder, .24, n)
            at[holder] = (at[holder][0] * .5, 14.0)
        elif do == "screen":
            by, who, to = s["by"], s["for"], tuple(s["at"])
            inside = math.hypot(*to) <= 9
            add("cut" if inside else "spot", who, .26, n, "off a screen", to)
            screen_at = at[who]
            at[who] = to
            if s["then"] == "slip":
                add("cut", by, .16, n, "off-ball slip", (0.0, 1.5))
                at[by] = (2.0, 4.0)
            elif s["then"] == "pop":
                add("pop", by, .14, n)
                at[by] = (screen_at[0], max(17.0, screen_at[1]))
            else:
                at[by] = screen_at
        elif do == "cut":
            by, to = s["by"], tuple(s["at"])
            if math.hypot(*to) <= 9:
                add("cut", by, .20, n, "backdoor", to)
            else:
                add("spot", by, .17, n, "relocate", to)
            at[by] = to
        else:
            at[s["by"]] = (7.5 if at[s["by"]][0] >= 0 else -7.5, 3.5)
            add("post", s["by"], .30, n)
    # What is always there: the man who ends up with it, and whoever waits outside
    add("drive", holder, .09, last)
    add("pullup", holder, .07, last)
    for i, (x, y) in enumerate(at):
        if i != holder and beyond(x, y) and not any(o["slot"] == i and o["action"] in ("spot", "pop") for o in options):
            add("spot", i, .06, last, None, (x, y))
    if design["first"] is not None:
        for o in options:
            if o["step"] == design["first"]:
                o["weight"] *= 2.2
    return options, at, holder, start, screened


def _spacing(at, holder):
    """Feet of space from how the floor is spread, and what is wrong with it."""
    crowded = [(i, j) for i in range(5) for j in range(i) if math.dist(at[i], at[j]) < 9]
    inside = [i for i, (x, y) in enumerate(at) if i != holder and abs(x) <= 9 and y <= 13]
    outside = sum(beyond(x, y) for x, y in at)
    notes = [f"Players {j + 1} and {i + 1} end up on top of each other." for i, j in crowded]
    if len(inside) > 1:
        notes.append(f"{len(inside)} players crowd the lane, so nobody has room to drive.")
    if outside < 2:
        notes.append("Hardly anybody is outside, so the defense can pack the lane.")
    space = .2 - .4 * len(crowded) - .35 * max(0, len(inside) - 1) - .3 * max(0, 2 - outside)
    return max(-1.4, space), notes


def _variant(design, read):
    options, at, holder, start, screened = _options(design, read)
    total = sum(o["weight"] for o in options)
    ends, who, plan = {}, {}, {}
    for o in options:
        o["share"] = o["weight"] / total
        ends[o["action"]] = ends.get(o["action"], 0.0) + o["share"]
        who.setdefault(o["action"], [0.0] * 5)[o["slot"]] += o["share"]
        best = plan.get((o["action"], o["slot"]))
        if best is None or o["weight"] > best["weight"]:
            plan[o["action"], o["slot"]] = o
    worth = sum(WORTH[a] * w for a, w in ends.items())
    space, notes = _spacing(at, holder)
    moves, passes = len(design["steps"]), sum(s["do"] in ("pass", "handoff") for s in design["steps"])
    return {"passes": passes + .9, "turnover": 1.16 + .03 * max(0, moves - 4), "screen": start is not None,
            "edge": .9 * (AVERAGE - worth) / POINTS_PER_LOG_ODD, "ends": ends, "who": who, "plan": plan, "space": space,
            "notes": notes, "start": start or {"screener": None, "ball": 0}, "form": [tuple(s) for s in design["spots"]],
            "steps": design["steps"], "wear": _wear(ends, who, screened), "design": True}


def _wear(ends, who, screened):
    """How quickly a defense learns it: the fewer real options, the quicker. About .65 to 1.2."""
    shares = [w for slots in who.values() for w in slots if w]
    real = 1 / sum(w * w for w in shares)  # how many equally likely options it amounts to
    return round(max(.65, min(1.2, 1.42 - .1 * real - .03 * min(3, screened))), 2)


def build(design):
    """What the engines run. With a pick that is read there is a version for every way it can go."""
    if any(s.get("then") == "read" and s["do"] == "pick" for s in design["steps"]):
        versions = {read: _variant(design, read) for read in ("roll", "pop", "slip")}
        play = {**versions["roll"], "versions": versions, "wear": round(.85 * versions["roll"]["wear"], 2)}
        for v in versions.values():
            v["turnover"] += .04  # thinking takes time
            v["wear"] = play["wear"]
        return play
    return _variant(design, "roll")


def pick_version(rng, play, coverage, passing):
    """The version of a play with a read against this coverage. passing: the rating of the man with the ball."""
    if "versions" not in play:
        return play
    right = BEST_READ.get(coverage, "pop")
    if rng.random() >= max(.25, min(.9, .55 + (passing - 60) / 70)):
        right = rng.choice(("roll", "pop", "slip"))
    return play["versions"][right]


def report(design):
    """What the designer shows about a play."""
    play = build(design)
    versions = list(play.get("versions", {"": play}).values())
    options = {}
    for v in versions:
        for (action, slot), o in v["plan"].items():
            row = options.setdefault((action, slot), {"action": action, "player": slot, "share": 0.0, "step": o["step"], "how": o["how"]})
            row["share"] += v["who"][action][slot] / len(versions)
    against = {}
    for v in versions:
        for o in v["plan"].values():
            if o["how"]:
                for name, feet in READS[o["how"]].items():
                    against[o["how"], name] = feet
    return {"options": sorted(options.values(), key=lambda r: -r["share"]), "notes": play["notes"], "space": round(play["space"], 2),
            "wear": play["wear"], "turnover": play["turnover"],
            "reads": [{"how": READ_NAMES[h], "defense": d, "space": f} for (h, d), f in sorted(against.items(), key=lambda x: -abs(x[1]))]}


# ---------------------------
# Seeing the same thing again
# ---------------------------
class Memory:
    """What a team has seen from the other one in this game. A thing counts by its share of the last dozen or so times,
    so variety, not rest, is what makes a play work again. Kept for each side and kind: "play", "look", "cover", and
    "family", the standard defense a look comes closest to: a new zone after five others is no surprise."""
    FADE = 1 / 11
    # known() by share x wear. Standard plays are whole systems with many options: that wears off slower.
    START, FULL = {"play": .30, "look": .0, "cover": .0, "family": .0}, {"play": .80, "look": 1.0, "cover": 1.0, "family": 1.0}
    PLAYS = .5

    def __init__(self):
        self.seen = {}
        self.told = set()   # what the play-by-play has said they figured out

    def note(self, side, kind, name):
        seen = self.seen.setdefault((side, kind), {})
        kept = 1 - self.FADE
        for k in seen:
            seen[k] *= kept
        seen[name] = seen.get(name, 0.0) + self.FADE

    def known(self, side, kind, name, wear):
        """0: a surprise. 1: they know exactly what is coming."""
        share = self.seen.get((side, kind), {}).get(name, 0.0) * wear
        start = self.START[kind]
        known = (share - start) / (self.FULL[kind] - start)
        return 0.0 if known <= 0.0 else 1.0 if known > 1.0 else known


# What it costs when the other team knows it. odds: log-odds of a make. turnover: more of them.
KNOWN_PLAY = {"odds": .32, "turnover": .30}
KNOWN_LOOK, KNOWN_COVER = .22, .28
KNOWN_BLITZ = .3   # turnovers a blitz stops forcing
SURPRISE = .16   # a play that starts like one they have learned, and then goes elsewhere


def wear(kind, name, design=None):
    """design: the built play or defense, if the coach drew it."""
    if design and "wear" in design:
        return design["wear"]
    if kind == "play":
        return Memory.PLAYS
    return (DEFENSE_WEAR if kind == "look" else COVER_WEAR).get(name, .5)


def alike(a, b):
    """Do two designs start the same way? Then knowing one doesn't help against the other."""
    def key(s):
        return s["do"], s.get("by"), s.get("to"), s.get("for")

    return (max(math.dist(p, q) for p, q in zip(a["form"], b["form"])) <= 4 and key(a["steps"][0]) == key(b["steps"][0])
            and (a["steps"] != b["steps"]))


def twin(a, b):
    """The same play under another name? Then knowing one is knowing the other."""
    return a["steps"] == b["steps"] and max(math.dist(p, q) for p, q in zip(a["form"], b["form"])) <= 4
