"""Plays, defenses and rules for the intermediate and advanced engines, as plain tables.

A team's scheme is four choices: a base offense, a base defense, a switching rule and how it
guards the pick. It lives in the coach's tendencies ("scheme"). A team without one gets a
fixed, sensible scheme from its roster (team_scheme).

open numbers are feet of space for the shooter. edge numbers are log-odds of a make, set by
calibration so that no choice is simply the best: what matters is the players and the matchup.
"""
import random

# Play: average passes, turnover multiplier, whether it runs through a ball screen, and what
# it ends in (weights of ACTIONS).
PLAYS = {
    "Motion": {"passes": 3.4, "turnover": 1.0, "screen": False, "edge": -0.05,
               "ends": {"drive": .20, "pullup": .12, "spot": .38, "cut": .18, "post": .06, "pop": .06}},
    "Triangle": {"passes": 3.8, "turnover": 1.02, "screen": False, "edge": 0.0,
                 "ends": {"drive": .08, "pullup": .16, "spot": .30, "cut": .20, "post": .26}},
    "High pick and roll": {"passes": 1.8, "turnover": 1.03, "screen": True, "edge": 0.03,
                           "ends": {"drive": .30, "pullup": .22, "roll": .19, "pop": .07, "spot": .22}},
    "Spanish pick and roll": {"passes": 2.3, "turnover": 1.05, "screen": True, "edge": 0.02,
                              "ends": {"drive": .25, "pullup": .14, "roll": .25, "pop": .12, "spot": .24}},
    "Horns": {"passes": 2.6, "turnover": 1.0, "screen": True, "edge": 0.0,
              "ends": {"drive": .21, "pullup": .16, "roll": .15, "pop": .16, "spot": .23, "cut": .05, "post": .04}},
    "Isolation": {"passes": 0.9, "turnover": 0.9, "screen": False, "edge": 0.0,
                  "ends": {"drive": .45, "pullup": .37, "spot": .18}},
    "Post up": {"passes": 2.0, "turnover": 1.0, "screen": False, "edge": 0.0,
                "ends": {"post": .52, "spot": .31, "cut": .12, "pop": .05}},
    # Not called by a coach: these happen
    "Transition": {"passes": 1.2, "turnover": 0.95, "screen": False, "edge": 0.10,
                   "ends": {"drive": .52, "spot": .30, "pullup": .10, "cut": .08}},
    "Second chance": {"passes": 0.5, "turnover": 0.75, "screen": False, "edge": 0.0,
                      "ends": {"putback": .45, "spot": .30, "drive": .17, "pullup": .08}},
}
CALLED = [p for p in PLAYS if p not in ("Transition", "Second chance")]
OFFENSES = ["Balanced"] + CALLED
FEATURED = 0.55  # share of set plays that are the base offense; the rest is a mix of everything

# What a play ends in: where the shot comes from (rim, short, mid, three), space, how often a
# make is assisted, and corner share of its threes.
ACTIONS = {
    "drive": {"zones": (.68, .26, .06, 0), "open": 3.0, "assist": .15, "corner": 0},
    "pullup": {"zones": (0, .20, .42, .38), "open": 3.4, "assist": .12, "corner": .04},
    "roll": {"zones": (.72, .26, .02, 0), "open": 3.6, "assist": .92, "corner": 0},
    "pop": {"zones": (0, .05, .27, .68), "open": 4.8, "assist": .92, "corner": .08},
    "spot": {"zones": (0, .04, .12, .84), "open": 4.8, "assist": .92, "corner": .34},
    "cut": {"zones": (.84, .16, 0, 0), "open": 3.8, "assist": .92, "corner": 0},
    "post": {"zones": (.42, .50, .08, 0), "open": 2.6, "assist": .45, "corner": 0},
    "putback": {"zones": (.88, .12, 0, 0), "open": 2.6, "assist": 0, "corner": 0},
}
ACTION_NAMES = {"drive": "Drive", "pullup": "Pull-up", "roll": "Roll man", "pop": "Pick and pop", "spot": "Spot-up",
                "cut": "Cut", "post": "Post move", "putback": "Putback"}

# ends multiplies the play's weights. guard: 1 = every man guards his own, 0 = the whole team
# guards the ball. break: chance that a beaten press turns into a fast break.
DEFENSES = {
    "Man": {"seconds": 1.0, "guard": 0.65, "edge": 0.0},
    "2-3 zone": {"seconds": 1.04, "guard": 0.15, "edge": 0.03, "turnover": 0.95, "fouls": 0.78, "def_reb": 0.87, "passes": 0.8,
                 "ends": {"drive": .62, "post": .62, "roll": .7, "cut": .8, "spot": 1.35, "pop": 1.2, "pullup": 1.1},
                 "open": {"spot": .5, "pop": .5, "drive": -.7, "post": -.7, "cut": -.4, "roll": -.5}},
    "Matchup zone": {"seconds": 1.03, "guard": 0.4, "edge": 0.0, "fouls": 0.9, "def_reb": 0.93, "passes": 0.4, "def_legs": 1.1,
                     "ends": {"drive": .8, "post": .85, "roll": .8, "spot": 1.15, "pop": 1.1},
                     "open": {"spot": .1, "pop": .3, "drive": -.3, "post": -.1, "cut": .3}},
    "1-2-1-1 press": {"seconds": 0.92, "guard": 0.6, "edge": 0.0, "turnover": 1.3, "fouls": 1.1, "def_legs": 1.3, "break": .28},
}
# How quickly the other team gets used to a defense, and to a way of guarding the pick (designs.Memory)
DEFENSE_WEAR = {"Man": .3, "Matchup zone": .65, "2-3 zone": .9, "1-2-1-1 press": 1.0}
COVER_WEAR = {"Drop": .5, "Switch": .6, "Under": .8, "Hedge": .8, "Blitz": 1.0}
SWITCHING = {
    "Never": "Everyone fights through the screen and stays with his man.",
    "Like size": "Switch when the two defenders are about the same height, otherwise stay home.",
    "Everything": "Switch every screen. Kills the roll and open threes, but leaves mismatches.",
}
LIKE_SIZE = 4  # inches
# How a team guards the pick when it doesn't switch.
COVERAGES = {
    "Drop": {"text": "The big stays back and protects the rim. Gives up pull-ups.", "edge": -0.02,
             "ends": {"drive": .9, "pullup": 1.45, "roll": .85},
             "open": {"pullup": .8, "roll": -.4, "drive": -.2}},
    "Hedge": {"text": "The big jumps out at the ball, then recovers. Opens the roll and the pop.", "edge": 0.0,
              "turnover": 1.1, "ends": {"drive": .75, "pullup": .8, "roll": 1.3, "pop": 1.3, "spot": 1.15},
              "open": {"roll": .4, "pop": .6, "pullup": -.5}},
    "Blitz": {"text": "Two on the ball. Forces turnovers and leaves four against three behind it.", "edge": 0.0,
              "turnover": 1.32, "ends": {"drive": .5, "pullup": .4, "roll": 1.5, "pop": 1.5, "spot": 1.5},
              "open": {"roll": .8, "pop": .8, "spot": .6, "pullup": -.8}},
    "Under": {"text": "The defender goes under the screen. No drives, but open threes off the dribble.", "edge": 0.03,
              "ends": {"drive": .65, "pullup": 1.6, "roll": .9}, "open": {"pullup": 1.0, "drive": -.5}},
}
SWITCHED = {"turnover": 0.95, "edge": 0.0, "ends": {"drive": 1.15, "roll": .65, "pop": .75, "spot": .85, "pullup": 1.1},
            "open": {"roll": -.4, "pop": -.8, "spot": -.4}}
MISMATCH = 0.05   # more feet of space for each inch / rating point the switched-on defender gives up

# Feet of space a play gains against a defense or a way of guarding the pick. Everything else is 0.
COUNTERS = {
    ("Motion", "2-3 zone"): .77, ("Motion", "Man"): -.11, ("Horns", "2-3 zone"): .66, ("Horns", "Hedge"): .77,
    ("Triangle", "Matchup zone"): .77, ("Triangle", "1-2-1-1 press"): .44, ("Triangle", "2-3 zone"): -.66,
    ("Spanish pick and roll", "Drop"): .99, ("Spanish pick and roll", "Switch"): -1.10,
    ("High pick and roll", "Under"): -.66, ("High pick and roll", "Hedge"): -.44, ("High pick and roll", "Matchup zone"): .55,
    ("Horns", "Switch"): .44, ("Horns", "Drop"): -.44, ("Isolation", "2-3 zone"): -1.32, ("Isolation", "Matchup zone"): -.66,
    ("Isolation", "Man"): .22, ("Post up", "2-3 zone"): -.88, ("Post up", "Man"): .11, ("Post up", "1-2-1-1 press"): .66,
}

# Extra attention for one opponent. usage: how often he still finishes (and, for Deny, starts) a
# play. open / outside / inside: feet of space on his own shots. others: feet of space for his
# teammates. legs: extra work for the defense.
ATTENTION = {
    "Normal": {"text": "Guard him like anyone else."},
    "Double": {"text": "Send a second man when he goes to score. Takes the ball out of his hands, leaves someone open.",
               "usage": .35, "open": -1.9, "turnover": 1.3, "others": .95, "legs": 1.06},
    "Deny": {"text": "Keep him from catching it. He sees the ball less, but can cut behind you, and it's tiring.",
             "usage": .45, "starts": .4, "open": -.5, "cut": 1.5, "others": .3, "legs": 1.06},
    "Tight": {"text": "Run him off the three-point line. Gives him room to drive.",
              "usage": 1.0, "outside": -1.7, "inside": 1.7, "three": .5},
    "Sag off": {"text": "Leave him open outside and clog the lane. For players who can't shoot.",
                "usage": 1.6, "outside": 3.0, "inside": -.8, "three": 1.6, "others": -.6},
}
MAX_DOUBLES = 2
PLAYER_COVERAGES = ["Team rule"] + ["Switch"] + list(COVERAGES)
# Assigning a defender: what every point he stops better (or worse) than the man who would have had
# him by size does to the scorer. usage: how much less often he gets to finish. open: feet of space.
# inch: points of stopping lost per inch the scorer is taller, beyond `reach`. most: the cap.
# threat: rating points above his lineup's average scorer that double the feet of space, because the
# matchup on a star decides more than the one on his fifth option (nothing at as many below).
ASSIGNED = {"usage": .03, "open": .09, "inch": 3.0, "reach": 3.0, "most": 20.0, "threat": 5.0}
ATTACK = {"usage": 2.2, "screens": 3.0, "edge": -.03}  # going at one defender: everybody sees it coming

CHOICES = {"play": OFFENSES, "defense": list(DEFENSES), "switching": list(SWITCHING), "coverage": list(COVERAGES)}
DEFAULT_SCHEME = {"play": "Balanced", "defense": "Man", "switching": "Like size", "coverage": "Drop"}


def scoring(p):
    return (p.ratings["shooting"] + p.ratings["finishing"]) / 2


def stopping(p):
    """How good a defender he is, against anyone."""
    return .6 * p.ratings["perimeter_defense"] + .4 * p.ratings["interior_defense"]


def holds(defender, scorer):
    """How good he is on this scorer: a taller man shoots over him."""
    short = scorer.measurables["height"] - defender.measurables["height"] - ASSIGNED["reach"]
    return stopping(defender) - ASSIGNED["inch"] * max(0.0, short)


def check_scheme(scheme):
    for key, value in scheme.items():
        if key not in CHOICES:
            raise ValueError(f"Unknown part of a scheme: {key}")
        if value not in CHOICES[key]:
            raise ValueError(f"{key} must be one of {', '.join(CHOICES[key])}")


def check_players(players, theirs, ours):
    """players: {opposing player id: {"attention", "coverage", "defender"}}, any of them left out.
    theirs / ours: the ids on each roster."""
    for pid, plan in players.items():
        if pid not in theirs:
            raise ValueError("The gameplan names a player who isn't on the other team.")
        if set(plan) - {"attention", "coverage", "defender"}:
            raise ValueError(f"Unknown instructions: {sorted(set(plan) - {'attention', 'coverage', 'defender'})}")
        if plan.get("attention", "Normal") not in ATTENTION:
            raise ValueError(f"attention must be one of {', '.join(ATTENTION)}")
        if plan.get("coverage", "Team rule") not in PLAYER_COVERAGES:
            raise ValueError(f"coverage must be one of {', '.join(PLAYER_COVERAGES)}")
        if plan.get("defender") is not None and plan["defender"] not in ours:
            raise ValueError("The assigned defender must be on your roster.")
    if sum(p.get("attention") == "Double" for p in players.values()) > MAX_DOUBLES:
        raise ValueError(f"You can double at most {MAX_DOUBLES} players.")
    defenders = [p["defender"] for p in players.values() if p.get("defender") is not None]
    if len(defenders) != len(set(defenders)):
        raise ValueError("One defender can't be assigned to two players.")


def team_key(team):
    """Everything about a team that its assistants' choices depend on, to remember those by (remembered)."""
    return team.id, repr(team.coach.get("scheme")), tuple([
        (p.id, p.minutes, p.ovr, p.measurables["height"], *p.ratings.values()) for p in team.roster])


_REMEMBERED = {}


def remembered(key, make):
    """make(), or what it gave the last time for this key. Shared, so copy it before changing it."""
    found = _REMEMBERED.get(key)
    if found is None:
        if len(_REMEMBERED) > 5000:  # rosters change all the time, so old ones pile up
            _REMEMBERED.clear()
        found = _REMEMBERED[key] = make()
    return found


def team_scheme(team):
    """What the team runs: the coach's own scheme, or one that suits the roster. The same
    team and roster always give the same answer, without touching the game's random numbers."""
    return dict(remembered(("scheme", team_key(team)), lambda: _team_scheme(team)))


def _team_scheme(team):
    top = sorted(team.roster, key=lambda p: -p.ovr)[:8]
    made = dict(DEFAULT_SCHEME)
    if top:
        rng = random.Random(f"scheme|{team.id}")

        def avg(players, key):
            return sum(p.ratings[key] for p in players) / len(players)

        def pick(weights):
            return rng.choices(list(weights), weights=[max(.05, w) for w in weights.values()])[0]

        level = sum(p.ovr for p in top) / len(top)
        by_height = sorted(top, key=lambda p: p.measurables["height"])
        guards, bigs = by_height[:4], by_height[-4:]
        star = max(p.ratings["shooting"] + p.ratings["finishing"] for p in top) / 2 - level
        made["play"] = pick({
            "Balanced": 1.0, "Motion": 1.2 + (avg(top, "passing") + avg(top, "shooting") - 2 * level) / 10,
            "Triangle": .5 + (avg(bigs, "passing") - level) / 10, "High pick and roll": 1.3 + (avg(guards, "ball_handling") - level) / 10,
            "Spanish pick and roll": .7 + (avg(guards, "shooting") - level) / 12, "Horns": .9 + (avg(bigs, "shooting") - level) / 12,
            "Isolation": .3 + (star - 6) / 12, "Post up": .5 + (avg(bigs, "finishing") - level) / 10})
        quick = (avg(top, "speed") - level) / 12
        made["defense"] = pick({"Man": 7.0, "2-3 zone": 1.2 - 2 * quick, "Matchup zone": .9, "1-2-1-1 press": .8 + 2 * quick})
        made["switching"] = pick({"Never": .3, "Like size": .45, "Everything": .25 + quick / 2})
        made["coverage"] = pick({"Drop": .45, "Hedge": .25, "Blitz": .12 + quick / 3, "Under": .18})
    own = team.coach.get("scheme") or {}
    made.update({k: v for k, v in own.items() if v in CHOICES.get(k, ())})
    return made
