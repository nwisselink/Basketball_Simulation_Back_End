"""Counting stats during a game, and how players and shots are written out."""
import math
import random
from bisect import bisect
from collections import defaultdict
from itertools import accumulate

STAT_KEYS = ["PTS", "FGM", "FGA", "3PM", "3PA", "FTM", "FTA",
             "OREB", "DREB", "REB", "AST", "STL", "BLK", "TOV", "FOULS", "FLAGRANT", "MIN"]


def shot_text(value, distance):
    if value == 3:
        return f"a three from {distance:.0f} feet"
    feet = f"{distance:.0f}"
    return "a layup" if distance <= 4 else f"{'an' if feet in ('8', '11', '18') else 'a'} {feet}-foot jumper"


def likely_spot(value, distance, seed):
    """Somewhere this shot could have come from: x, y in feet from the rim, on the right side of the
    three-point line. The same seed gives the same spot. Doesn't touch the game's random numbers."""
    rng = random.Random(seed)
    if value == 3 and distance < 22.2:  # only a three from the corner
        x = max(21.8, distance - .1)
        return rng.choice((-1, 1)) * x, rng.choice((-1, 1)) * math.sqrt(max(0.0, distance ** 2 - x ** 2))
    low = math.degrees(math.acos(min(1.0, (24 if value == 3 else 21.5) / max(distance, .1)))) if distance > 21.5 else 4
    angle = math.radians(rng.uniform(low, 180 - low))
    return distance * math.cos(angle), distance * math.sin(angle)


def draw(rng, options, weights):
    """rng.choices(options, weights=weights)[0], without its overhead: the same random number and the same answer."""
    cum = list(accumulate(weights))
    return options[bisect(cum, rng.random() * (cum[-1] + 0.0), 0, len(cum) - 1)]


def _blank_line():
    return dict.fromkeys(STAT_KEYS, 0)


def display_name(player):
    """'Last, First' -> 'First Last'."""
    last, _, first = player.name.partition(", ")
    return f"{first} {last}".strip()


class DataManager:
    """Box score. Keyed by player object: generated names are not unique."""

    def __init__(self):
        self.player_stats = defaultdict(_blank_line)

    def log(self, player, stat, value=1):
        line = self.player_stats[player]
        line[stat] = line.get(stat, 0) + value  # a game saved before a stat existed lacks it
        if stat in ("OREB", "DREB"):
            line["REB"] += value

    def box_score(self):
        return {p: {**_blank_line(), **s} for p, s in self.player_stats.items()}


def shot_zone(value, distance):
    return "three" if value == 3 else "rim" if distance <= 4 else "mid"
