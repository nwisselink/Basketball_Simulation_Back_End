"""Small things every part of the simulation uses."""


def mean_rating(ratings):
    """Overall rating of a player's ratings dict."""
    return sum(ratings.values()) / len(ratings)


POSITIONS = ("PG", "SG", "SF", "PF", "C")
# Listed heights (whole inches) of each position, the same limits as position_for_height
POSITION_HEIGHTS = {"PG": (72, 75), "SG": (76, 77), "SF": (78, 79), "PF": (80, 81), "C": (82, 87)}


def pick_position(rng, mix):
    """A random position. mix: {position: share}, or None to leave it to the player's height."""
    return rng.choices(POSITIONS, [mix.get(p, 0.0) for p in POSITIONS])[0] if mix else None


def missing_positions(counts, minimums):
    """{position: players short of the minimum}, only for the ones that are short."""
    return {p: minimums[p] - counts.get(p, 0) for p in POSITIONS if counts.get(p, 0) < (minimums or {}).get(p, 0)}


def position_for_height(height_in):
    if height_in >= 82:
        return "C"
    if height_in >= 80:
        return "PF"
    if height_in >= 78:
        return "SF"
    if height_in >= 76:
        return "SG"
    return "PG"
