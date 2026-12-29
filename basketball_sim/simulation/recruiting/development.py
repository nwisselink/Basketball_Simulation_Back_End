"""Detailed player development (coach mode): training programs, and programs that teach better.

A year of growth depends on the class, the room left to a player's potential (both as in the simple
version, offseason.develop), and here also on the program's development rating, his work ethic, his
training program and, during the season, his minutes. Part of it comes week by week during the season
and the rest over the summer. The numbers are in the "development" section of sim_settings.json.
"""
import random
import zlib

from basketball_sim.entities.player import RATING_KEYS
from basketball_sim.simulation.helpers import mean_rating

# focus: how many times the usual growth goes to these ratings. The others get less, so a program
# moves growth around without adding any.
PROGRAMS = {
    "Balanced": {"text": "A little of everything.", "focus": {}},
    "Shooting": {"text": "Threes, midrange and free throws.", "focus": {"shooting": 1.9}},
    "Finishing": {"text": "Scoring at the rim and through contact.", "focus": {"finishing": 2.0, "strength": 1.5}},
    "Playmaking": {"text": "Handle and passing.", "focus": {"ball_handling": 2.0, "passing": 2.0}},
    "Perimeter defense": {"text": "Staying in front of the ball.", "focus": {"perimeter_defense": 2.0, "speed": 1.5}},
    "Inside defense": {"text": "Protecting the rim and rebounding.", "focus": {"interior_defense": 2.0, "rebounding": 2.0}},
    "Conditioning": {"text": "Speed, strength and legs for 40 minutes.", "focus": {"speed": 1.6, "strength": 1.6, "stamina": 2.2}},
}
WEIGHTS = {}
for _name, _p in PROGRAMS.items():
    _rest = (len(RATING_KEYS) - sum(_p["focus"].values())) / (len(RATING_KEYS) - len(_p["focus"]))
    WEIGHTS[_name] = {k: _p["focus"].get(k, _rest) for k in RATING_KEYS}

# What the staff picks when nobody else does
BY_ARCHETYPE = {
    "Sharpshooter": "Shooting", "Slasher": "Finishing", "Rim Protector": "Inside defense", "Stretch Big": "Shooting",
    "Playmaker": "Playmaking", "Lockdown Defender": "Perimeter defense", "Post Scorer": "Finishing",
    "Athletic Finisher": "Finishing", "3&D Wing": "Perimeter defense", "Floor General": "Playmaking",
}
# Season practice. growth: times the usual. points: per game, from fresh or heavy legs.
INTENSITY = {
    "Light": {"text": "Fresher legs on game day, less growth.", "growth": .75, "points": .4},
    "Normal": {"text": "The usual.", "growth": 1.0, "points": 0.0},
    "Hard": {"text": "More growth, and heavier legs in games.", "growth": 1.25, "points": -.6},
}
MAX_PRIORITY = 3   # players who get extra time with the staff
GRADES = ((80, "Elite"), (65, "Great"), (55, "Good"), (45, "Average"), (30, "Below average"), (0, "Poor"))
ETHICS = ((1.12, "Gym rat"), (1.04, "Hard worker"), (.9, "Steady"), (0, "Needs pushing"))


def _label(value, table):
    return next(name for least, name in table if value >= least)


def grade(rating):
    return _label(rating, GRADES)


# ---------------------------
# Programs
# ---------------------------

def new_ratings(teams, tiers, cfg, seed):
    """{team: 0-100}: how well each program develops players. 50 is average. Bigger programs have a
    small edge, but most of it is the staff, so there are good ones at every level."""
    out = {}
    for t in teams:
        rng = random.Random(f"develop|{seed}|{t}")
        out[t] = round(max(5.0, min(95.0, 50 + cfg["tier_edge"].get(tiers.get(t), 0) + rng.gauss(0, cfg["spread"]))), 1)
    return out


def drift(ratings, picks, cfg, rng):
    """Staffs change a little every year, and players in the draft are the best advertising.
    picks: rows of draft.run."""
    credit = {}
    for p in picks:
        credit[p["team"]] = min(cfg["draft_credit_max"], credit.get(p["team"], 0.0) + cfg["draft_credit"][str(p["round"])])
    new = {t: v + (50 - v) * cfg["fade"] + rng.gauss(0, cfg["drift"]) + credit.get(t, 0.0) for t, v in ratings.items()}
    shift = sum(ratings.values()) / len(ratings) - sum(new.values()) / len(new)  # the average stays put
    return {t: round(max(5.0, min(95.0, v + shift)), 1) for t, v in new.items()}


def multiplier(rating, cfg):
    """Growth at a program, 1 being average."""
    return 1 + cfg["program_effect"] * (rating - 50) / 50


# ---------------------------
# Players
# ---------------------------

def ethic(player_id):
    """How hard he works, .8 to 1.2. Always the same for a player."""
    return .8 + .4 * zlib.crc32(f"ethic|{player_id}".encode()) / 2**32


def ethic_label(player_id):
    return _label(ethic(player_id), ETHICS)


def staff_program(player):
    return BY_ARCHETYPE.get(player.get("archetype"), "Balanced")


def yearly(player, rating, settings):
    """Points of overall he should gain in a full year with this program."""
    off, cfg = settings["offseason"], settings["development"]
    ovr = mean_rating(player["ratings"])
    room = max(0.0, min(1.25, ((player.get("potential") or ovr) - ovr) / off["development_potential_scale"]))
    return cfg["growth"] * off["class_progression"].get(player["class"], .5) * room * multiplier(rating, cfg) * ethic(player["id"])


def train(player, gain, program, rng, noise=0.0):
    """Add `gain` points of overall, spread out by the training program. What he is already far better
    at than the rest of his game improves more slowly."""
    ratings, ovr = player["ratings"], mean_rating(player["ratings"])
    for k, w in WEIGHTS[program].items():
        v = ratings[k]
        ahead = v - ovr - 8
        new = v + gain * w * (max(.35, 1 - ahead / 25) if ahead > 0 else 1.0)
        if noise:
            new += rng.gauss(0, noise)
        # Ratings have one decimal. Rounding by chance keeps small weekly gains from vanishing.
        ratings[k] = min(99.0, max(1.0, int(new * 10 + rng.random()) / 10))


def attention(players, priority, bonus):
    """{player id: growth multiplier}: time with the staff is limited, so the others get a bit less."""
    extra = [p["id"] for p in players if p["id"] in priority]
    others = len(players) - len(extra)
    less = 1 - bonus * len(extra) / others if others else 1.0
    return {p["id"]: 1 + bonus if p["id"] in extra else less for p in players}


def staff_priority(players, rating, settings):
    """The players with the most to gain."""
    back = [p for p in players if p.get("eligibility_remaining", 1) > 1]
    return [p["id"] for p in sorted(back, key=lambda p: -yearly(p, rating, settings))[:MAX_PRIORITY]]


def week(roster, rating, settings, share, rng, minutes, programs=None, priority=(), intensity="Normal"):
    """One week of season practice for a team. share: of a year's growth. minutes: {player id: per game}."""
    players, cfg = roster["players"], settings["development"]
    time = attention(players, priority, cfg["priority_bonus"]) if priority else {}
    for p in players:
        gain = (yearly(p, rating, settings) * share * INTENSITY[intensity]["growth"] * time.get(p["id"], 1.0)
                * (.8 + .4 * min(1.0, minutes.get(p["id"], 0.0) / 25)))
        train(p, gain * rng.uniform(.4, 1.6), (programs or {}).get(p["id"]) or staff_program(p), rng)


def summer(player, rating, settings, share, rng, program=None, time=1.0):
    """The rest of the year's growth. Ceilings move too: some players surprise, others stall, and
    good programs find a little more in everybody."""
    cfg = settings["development"]
    gain = min(cfg["most"], yearly(player, rating, settings) * time * rng.uniform(.6, 1.4)) * share
    train(player, gain, program or staff_program(player), rng, settings["offseason"]["development_noise"])
    shift = rng.gauss(0, cfg["potential_noise"]) + cfg["program_potential"] * (rating - 50) / 50
    ovr = mean_rating(player["ratings"])
    player["potential"] = round(min(99.0, max(ovr, (player.get("potential") or ovr) + shift)), 1)
