import random

from basketball_sim.entities.data_loader import load_cbb_names
from basketball_sim.simulation.helpers import POSITION_HEIGHTS

RATING_KEYS = [
    "shooting", "finishing", "ball_handling", "passing",
    "perimeter_defense", "interior_defense", "rebounding",
    "speed", "strength", "stamina",
]


# ===============================
# PLAYER GENERATOR
# ===============================

class PlayerGenerator:

    ARCHETYPES = {
        "Sharpshooter": {"shooting": 1.5},
        "Slasher": {"finishing": 1.2, "speed": 0.5},
        "Rim Protector": {"interior_defense": 1.5, "rebounding": 1.0},
        "Stretch Big": {"shooting": 1.2, "interior_defense": 0.5},
        "Playmaker": {"passing": 1.5, "ball_handling": 1.0},
        "Lockdown Defender": {"perimeter_defense": 1.5},
        "Post Scorer": {"finishing": 1.2, "strength": 1.0},
        "Athletic Finisher": {"finishing": 1.2, "speed": 1.0},
        "3&D Wing": {"shooting": 1.0, "perimeter_defense": 1.0},
        "Floor General": {"passing": 1.5, "stamina": 1.0}
    }

    # Class year shifts age and rating level.
    COLLEGE_CLASSES = {
        #       ages      rating bump  eligibility left
        "FR": ((18, 19), -3.0, 4),
        "SO": ((19, 20), -1.0, 3),
        "JR": ((20, 21), 1.0, 2),
        "SR": ((21, 22), 2.5, 1),
        "GR": ((22, 24), 3.5, 1),
    }

    def __init__(self, seed=None):
        self.rng = random.Random(seed)

    # ---------------------------
    # PUBLIC
    # ---------------------------

    def create_college_player(self, talent_mean, class_year, spread=7.0, position=None):
        """talent_mean: the program's average rating level (about 45-75). position: gives him a
        height for it; None for any height."""
        age_range, bump, eligibility = self.COLLEGE_CLASSES[class_year]
        archetype = self.rng.choice(list(self.ARCHETYPES.keys()))
        measurables = self.generate_measurables(position)
        ratings = self.generate_ratings(talent_mean + bump, archetype, spread=spread)
        ovr = sum(ratings.values()) / len(ratings)
        potential = min(99.0, ovr + self._truncated_normal(8, 4, 0, 25))
        return Player(
            name=self.generate_name(),
            age=self.rng.randint(*age_range),
            archetype=archetype,
            measurables=measurables,
            ratings=ratings,
            potential=round(potential, 1),
            class_year=class_year,
            eligibility_remaining=eligibility,
        )

    # ---------------------------
    # IDENTITY
    # ---------------------------

    def generate_name(self):
        names = load_cbb_names()
        return f"{self.rng.choice(names['last_names'])}, {self.rng.choice(names['first_names'])}"

    # ---------------------------
    # MEASURABLES
    # ---------------------------

    def generate_measurables(self, position=None):
        low, high = POSITION_HEIGHTS[position] if position else (72, 87)
        if position:  # any height that rounds to one in the range
            low, high = max(72, low - 0.4), min(87, high + 0.4)
        height = self._truncated_normal(79, 3.5, low, high)
        weight_mean = 3.1 * height - 100
        weight = self._truncated_normal(weight_mean, 18, 170, 300)

        return {"height": round(height, 1), "weight": round(weight, 1)}

    # ---------------------------
    # RATINGS
    # ---------------------------

    def generate_ratings(self, base_mean, archetype, spread=7.0, low=25, high=95, clamp=(1, 99)):
        base = self._truncated_normal(base_mean, spread, low, high)
        ratings = {}

        for attr in RATING_KEYS:
            modifier = self.ARCHETYPES[archetype].get(attr, 0)
            noise = self.rng.gauss(0, 5)
            value = base + modifier * 10 + noise
            ratings[attr] = round(max(clamp[0], min(clamp[1], value)), 1)

        return ratings

    # ---------------------------
    # UTILITY
    # ---------------------------

    def _truncated_normal(self, mean, std, low, high, max_tries=100):
        """Normal draw kept inside [low, high]. The mean is clamped into the range
        and retries are capped, so an out-of-range mean cannot loop forever."""
        mean = max(low, min(high, mean))
        for _ in range(max_tries):
            val = self.rng.gauss(mean, std)
            if low <= val <= high:
                return val
        return mean


class Player:
    # In the current game
    flagrants = 0
    ejected = False

    def __init__(self, name, age, archetype, measurables, ratings, potential,
                 class_year=None, eligibility_remaining=None, player_id=None, position=None):
        self.id = player_id
        self.name = name
        self.age = age
        self.archetype = archetype
        self.measurables = measurables
        self.ratings = ratings
        self.potential = potential
        self.class_year = class_year
        self.eligibility_remaining = eligibility_remaining
        self.position = position
        self.ovr = self.calculate_ovr()

    # ---------------------------
    # OVR
    # ---------------------------

    def calculate_ovr(self):
        return round(sum(self.ratings.values()) / len(self.ratings), 1)

    # ---------------------------
    # DISPLAY
    # ---------------------------

    def __str__(self):
        header = (f"{self.name} | {self.class_year} {self.position or ''} | {self.archetype} | "
                  f"OVR {self.ovr} | POT {self.potential}")
        lines = [header, "-" * len(header)]

        for k, v in sorted(self.ratings.items()):
            lines.append(f"{k.replace('_', ' ').title():<22}: {v}")

        return "\n".join(lines)


if __name__ == '__main__':
    print(PlayerGenerator(seed=42).create_college_player(65, "FR"))
