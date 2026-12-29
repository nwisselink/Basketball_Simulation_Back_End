"""How good the computer's programs are (coach mode): the Opponents object of a career.

level        how much their coaches prepare for a game (LEVELS). It picks:
    plan     none, "stars" (only their best players), "full" (also a play for your defense) or
             "deep" (also a defense for what you run, knowing the gameplan you saved for them)
    adjust   when a coach changes his plan during a game you coach live: never, at the half, or at
             every media timeout too
power        points per game a team plays above its roster. Applied to every shot in both engines.
planning     how much a team prepares for the user, a step of PLANNING. A level brings its own, and games between
             computer teams always use the level's.
recruiting   -100 to 100 and up: extra pull with recruits, and more or fewer hours spent on them

Power, planning and recruiting are a number for every computer team plus optional extras for a conference or
a single team, all added up. The user's team is always 0, so what counts is the difference. A new
level suggests all of them (LEVELS), but they can be set to anything. The React app has no power: it sends 0.
"""
from basketball_sim.simulation.coaching import scouting

LEVELS = {
    "Easy": {"plan": None, "adjust": (), "power": 0.0, "recruiting": 0,
             "text": "Other coaches play their usual game, whoever they face."},
    "Medium": {"plan": "stars", "adjust": (), "power": 0.0, "recruiting": 0,
               "text": "They plan a little: something for your best players, nothing for your system."},
    "Hard": {"plan": "full", "adjust": ("half",), "power": 2.0, "recruiting": 25,
             "text": "A full gameplan for every opponent, and changes at halftime. Better teams and recruiters."},
    "Extremely hard": {"plan": "deep", "adjust": ("half", "media"), "power": 5.0, "recruiting": 60,
                       "text": "They know your gameplan, pick the defense that hurts it, and adjust at every media "
                               "timeout. Much better teams and recruiters."},
}
# How much they prepare for the user, step by step. plan, adjust: as in LEVELS
PLANNING = [
    {"name": "None", "plan": None, "adjust": (), "text": "They play their usual game, whatever you do."},
    {"name": "Your best players", "plan": "stars", "adjust": (), "text": "They have something for your best players, but nothing for your system."},
    {"name": "Full gameplan", "plan": "full", "adjust": (), "text": "They also pick plays against your defense and go at your weakest defender."},
    {"name": "Full, with halftime changes", "plan": "full", "adjust": ("half",), "text": "A full gameplan, and changes at halftime of the games you coach."},
    {"name": "They know your plan", "plan": "deep", "adjust": ("half",),
     "text": "They know the gameplan you saved for them, pick a defense for what you run, and make changes at halftime of the games you coach."},
    {"name": "Everything", "plan": "deep", "adjust": ("half", "media"),
     "text": "They know the gameplan you saved for them, pick a defense for what you run, and make changes at every media timeout of the games you coach."},
]
LEVEL_PLANNING = {name: next(i for i, step in enumerate(PLANNING) if (step["plan"], step["adjust"]) == (level["plan"], level["adjust"]))
                  for name, level in LEVELS.items()}
MAX_PLANNING = len(PLANNING) - 1
MAX_POWER, MAX_RECRUITING = 15.0, 100   # of each slider
MAX_SWING = 20.0   # points a team's night swings (one standard deviation) at a Cinderella volatility of 100
# Chance of an upset in percent, from 88,000 games on a neutral floor (reports/5_upsets_by_matchup.csv). great: the 25 most talented
# teams, good: 26 to 90, mediocre: 151 to 250, bad: 276 to 365. Shown next to the slider.
UPSETS = {"at": [0, 25, 50, 75, 100], "chances": [
    ["A bad team beats a great one", [1.6, 2.1, 3.7, 6.4, 9.8]],
    ["A mediocre team beats a great one", [5.7, 6.7, 9.4, 13.2, 17.2]],
    ["A mediocre team beats a good one", [18.4, 19.6, 22.6, 26.0, 29.2]],
    ["A good team beats a great one", [26.0, 27.0, 29.3, 32.0, 34.5]],
    ["A 15 seed beats a 2 seed", [3.2, 4.0, 6.2, 9.6, 13.5]],
    ["A 13 seed beats a 4 seed", [14.0, 15.2, 18.2, 21.8, 25.3]],
    ["A 12 seed beats a 5 seed", [22.3, 23.5, 26.5, 29.8, 32.7]],
]}
RECRUITING_POINTS = 1.5   # added to a program's score with every recruit at 100 (recruiting.school_score)


def swing(volatility):
    """Cinderella volatility (0 to 100): how far one game can stray from what the players say, in points. Drawn once per
    game, for either team, on top of the luck of the shots. On average nobody gets better or worse from it."""
    return MAX_SWING * volatility / 100


class Opponents:
    def __init__(self, user_team, level="Easy", power=None, recruiting=None, planning=None):
        self.user_team = user_team
        self.team_conf = {}     # {team: conference} this season
        self.level = "Easy"
        self.base = {"power": 0.0, "recruiting": 0, "planning": 0}
        self.extra = {}         # {team or conference id: {"power", "recruiting", and "planning" if it has any}}
        self.set(level, power, recruiting, planning)

    def __setstate__(self, state):
        self.__dict__.update(state)
        self.base = {"planning": LEVEL_PLANNING[self.level], **self.base}  # saves from before it was a setting

    @staticmethod
    def _check(power, recruiting, planning=0, least=0):
        if abs(power) > MAX_POWER:
            raise ValueError(f"Team power must be between {-MAX_POWER:.0f} and {MAX_POWER:.0f}.")
        if abs(recruiting) > MAX_RECRUITING:
            raise ValueError(f"Recruiting must be between {-MAX_RECRUITING} and {MAX_RECRUITING}.")
        if not least <= planning <= MAX_PLANNING:
            raise ValueError(f"Gameplanning must be between {least} and {MAX_PLANNING}.")

    def set(self, level=None, power=None, recruiting=None, planning=None):
        """A new level brings its own power, recruiting and planning, unless they are given."""
        if level is not None and level not in LEVELS:
            raise ValueError(f"The level must be one of {', '.join(LEVELS)}.")
        start = self.base if level in (None, self.level) else {**LEVELS[level], "planning": LEVEL_PLANNING[level]}
        base = {"power": float(start["power"] if power is None else power),
                "recruiting": int(start["recruiting"] if recruiting is None else recruiting),
                "planning": int(start["planning"] if planning is None else planning)}
        self._check(**base)
        self.level, self.base = level or self.level, base

    def set_extra(self, who, power=0.0, recruiting=0, planning=0):
        """who: a team or conference id. All 0 removes it."""
        self._check(power, recruiting, planning, -MAX_PLANNING)
        if who == self.user_team:
            raise ValueError("This is for the other teams, not yours.")
        if who not in self.team_conf and who not in set(self.team_conf.values()):
            raise ValueError("Pick a team or a conference.")
        self.extra.pop(who, None)
        if power or recruiting or planning:
            self.extra[who] = {"power": float(power), "recruiting": int(recruiting), **({"planning": int(planning)} if planning else {})}

    def _value(self, team, key):
        if team == self.user_team:
            return 0.0
        return self.base[key] + sum(self.extra.get(who, {}).get(key, 0) for who in (team, self.team_conf.get(team)))

    def power(self, team):
        return self._value(team, "power")

    def recruiting(self, team):
        return self._value(team, "recruiting")

    def planning(self, team):
        """How much this team prepares for the user, a step of PLANNING."""
        return max(0, min(MAX_PLANNING, self._value(team, "planning")))

    def recruiting_values(self, teams):
        """{team: value} for the teams that aren't at 0."""
        return {t: v for t, v in ((t, self.recruiting(t)) for t in teams) if v}

    # -----------------------
    # Gameplans
    # -----------------------
    def adjusts(self, team):
        """When this team changes its plan in a game the user coaches."""
        return PLANNING[self.planning(team)]["adjust"]

    def plan(self, mine, theirs, their_plan=None):
        """A computer team's gameplan (scouting.py), or None. their_plan: what the other team has
        saved for this game, which only the best coaches find out."""
        depth = PLANNING[self.planning(mine.id)]["plan"] if theirs.id == self.user_team else LEVELS[self.level]["plan"]
        if not depth:
            return None
        known = None
        if depth == "deep":
            known = scouting.known_scheme(theirs, (their_plan or {}).get("scheme"))
        return scouting.suggest(mine, theirs, depth, known)[0]


def recruiting_points(value):
    return RECRUITING_POINTS * value / 100


def recruiting_effort(value):
    """Multiplies the hours a program spends on recruits."""
    return max(0.0, 1 + value / 100)
