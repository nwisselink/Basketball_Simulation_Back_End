"""The numbers behind the simple engine and what a coach can call, as plain tables."""

# Fallbacks for any key missing from sim_settings.json "engine".
DEFAULT_ENGINE = {
    "possessions_per_team": 68,
    "pace_std": 3.0,
    "base_turnover": 0.45,
    "def_reb_weight": 2.4,
    "home_court_make_prob_bonus": 0.03,
    "shooting_foul_on_miss_rate": 0.14,
    "non_shooting_foul_rate": 0.10,
    "assist_rate_on_makes": 0.55,
    "steal_share_of_live_turnovers": 0.8,
    "ft_base": 0.45,
    "ft_per_rating": 0.0045,
    "fatigue_per_possession": 0.01,
    "bench_recovery_per_possession": 0.02,
    "max_offensive_rebound_chain": 4,
    # Chance that an average defender blocks a shot that misses, when he is the one guarding it
    "block_rates": {"rim": 0.12, "short": 0.06, "mid": 0.025, "three": 0.01},
    "flagrant_share_of_fouls": 0.009,
    "flagrant_2_share": 0.08,  # of the flagrants: the player is out of the game right away
}
# Blocks. help: how much each defender off the ball counts next to the one guarding the shot.
# height: inches, and skill: points of interior defense over the shooter's finishing, that make a block
# 2.7 times as likely. most: the cap.
BLOCKS = {"help": {"rim": .35, "short": .12, "mid": .0, "three": .0}, "height": 5.5, "average_height": 79.0,
          "skill": 32.0, "most": .6}


# What a coach can call in a live game. Numbers multiply the engine's rates, except
# two / three, which are added to the chance of making that kind of shot.
TEMPO = {
    "Push": {"seconds": 0.80, "two": 0.015, "three": 0.005, "turnover": 1.03, "legs": 1.15},
    "Normal": {"seconds": 1.0},
    "Slow": {"seconds": 1.30, "two": -0.005, "three": -0.005, "legs": 0.9},
}
SHOTS = {
    "Balanced": {},
    "Attack the rim": {"three_rate": 0.55, "fouls": 1.25, "turnover": 1.08},
    "Shoot threes": {"three_rate": 1.6, "three": -0.01, "fouls": 0.85},
}
DEFENSE = {
    "Man": {"seconds": 1.0},
    "Zone": {"seconds": 1.05, "two": -0.035, "three": 0.02, "three_rate": 1.3, "fouls": 0.75, "def_reb": 0.85},
    "Press": {"seconds": 0.90, "two": 0.015, "three": 0.015, "turnover": 1.35, "fouls": 1.1, "def_legs": 1.3},
}
DEFAULT_TACTICS = {"tempo": "Normal", "shots": "Balanced", "defense": "Man", "foul": False, "go_to": None}
LIVE = {
    "fatigue_make_prob": 0.16,   # make chance lost by a fully tired five against a fresh one
    "momentum_run": 8,           # unanswered points before a team gets hot
    "momentum_make_prob": 0.02,
    "go_to_weight": 2.5,         # how much more often the go-to player shoots
    "go_to_make_prob": -0.03,    # and the extra attention that draws
}
EDGE_MAKE_PROB = 0.0042  # make chance per point of Game.edge, for one team and against the other
NEUTRAL = {"turnover": 1.0, "three_rate": 1.0, "fouls": 1.0, "def_reb": 1.0, "legs": 1.0, "def_legs": 1.0,
           "two": 0.0, "three": 0.0, "go_to": None}
