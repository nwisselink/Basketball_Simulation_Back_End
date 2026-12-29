"""Analytics Lab: the math. Works on the seasons of a dynasty (dynasty.py).

Lineups are judged by net rating: points scored minus points allowed per 100 possessions,
adjusted for how good each opponent was and for home court. A lineup is compared with the same
team's possessions without it. Small samples are mostly luck, so every number comes with a
margin of error, a verdict that takes it into account, and a cautious estimate pulled toward
"no difference" (used to rank).
"""

ENDS = [("rim", "At the rim"), ("mid", "Mid-range"), ("three", "Three-pointer"),
        ("free_throws", "Free throws"), ("turnover", "Turnover")]
ZONES = ENDS[:3]
HOME_EDGE = 3.0          # points
POSSESSIONS = 68         # per team and game
TYPICAL_SPREAD = 6.0     # net rating: how much real differences between lineups vary
GAME_SD = 14.0           # points: luck in one game
CLEAR, LEANING = 2.5, 1.2  # standard errors needed for a verdict (strict: many groups get compared at once)


def verdict(diff, error):
    """error: one standard error."""
    size = abs(diff) / error if error else 0.0
    if size >= CLEAR:
        return "Works" if diff > 0 else "Doesn't work"
    if size >= LEANING:
        return "Leaning good" if diff > 0 else "Leaning bad"
    return "Too close to call"


def tracked(seasons):
    """(season, game) for the games with possession data."""
    return [(s, g) for s in seasons for g in s["games"] if g["possessions"]]


def _strength(season, game):
    """Opponent and site, as points per possession on each side of the ball."""
    srs = season["teams"].get(game["opponent"], {}).get("SRS") or 0.0
    site = {"H": -HOME_EDGE, "A": HOME_EDGE}.get(game["site"], 0.0)
    return (srs + site) / 2 / POSSESSIONS


def _value(shot):
    return 3 if shot[0] == "three" else 2


def _ratio(a, b, scale=100):
    return scale * a / b if b else 0.0


# ---------------------------
# Lineups
# ---------------------------

class _Tally:
    """Adjusted points on one side of the ball."""
    __slots__ = ("n", "s", "ss")

    def __init__(self, n=0, s=0.0, ss=0.0):
        self.n, self.s, self.ss = n, s, ss

    def add(self, x):
        self.n += 1
        self.s += x
        self.ss += x * x

    def without(self, other):
        return _Tally(self.n - other.n, self.s - other.s, self.ss - other.ss)

    @property
    def mean(self):
        return self.s / self.n if self.n else 0.0

    @property
    def error2(self):
        """Squared standard error of the mean."""
        return max(0.0, self.ss / self.n - self.mean ** 2) / self.n if self.n else 0.0
