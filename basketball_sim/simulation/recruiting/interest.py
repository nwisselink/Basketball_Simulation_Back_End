"""What a recruit looks for in a school, and which schools he considers.

Every recruit weighs the same things, but not the same way (priorities):

    history        the program's historical success: its prestige (0-100)
    location       how close the school is to home
    playing_time   he is better than the school's 9th man
    position_need  the school is thin at his position group, and twice that below its minimum

A center who would start also likes a big program without a starting center (recruiting.starting_center).

On top of that come the head coach's recruiting skill, the size of the program (tier_bonus:
facilities, TV) and taste: every recruit simply likes some schools more than others.
He only considers 10 to 20 schools (shortlist), and the others can't sign him.

Priorities, taste and list size follow from the recruit's id, so they never change.
Tuning: sim_settings.json -> recruiting.interest.
"""
import math
import random
import zlib
from functools import lru_cache

from basketball_sim.simulation.helpers import mean_rating

PRIORITIES = {"history": "Winning tradition", "location": "Close to home", "playing_time": "Playing time",
              "position_need": "Being needed"}

# Rough center of each state: latitude, longitude
STATE_CENTER = {
    "AL": (32.8, -86.8), "AK": (61.4, -152.3), "AZ": (34.0, -111.6), "AR": (34.9, -92.4), "CA": (36.1, -119.7),
    "CO": (39.1, -105.3), "CT": (41.6, -72.7), "DE": (39.3, -75.5), "DC": (38.9, -77.0), "FL": (27.8, -81.7),
    "GA": (33.0, -83.6), "HI": (21.1, -157.5), "ID": (44.2, -114.5), "IL": (40.3, -89.0), "IN": (39.8, -86.3),
    "IA": (42.0, -93.2), "KS": (38.5, -96.7), "KY": (37.7, -84.7), "LA": (31.2, -91.9), "ME": (44.7, -69.4),
    "MD": (39.1, -76.8), "MA": (42.2, -71.5), "MI": (43.3, -84.5), "MN": (45.7, -93.9), "MS": (32.7, -89.7),
    "MO": (38.5, -92.3), "MT": (46.9, -110.5), "NE": (41.1, -98.3), "NV": (38.3, -117.1), "NH": (43.5, -71.6),
    "NJ": (40.3, -74.5), "NM": (34.8, -106.2), "NY": (42.2, -74.9), "NC": (35.6, -79.8), "ND": (47.5, -99.8),
    "OH": (40.4, -82.8), "OK": (35.6, -96.9), "OR": (44.6, -122.1), "PA": (40.6, -77.2), "RI": (41.7, -71.5),
    "SC": (33.9, -80.9), "SD": (44.3, -99.4), "TN": (35.7, -86.7), "TX": (31.1, -97.6), "UT": (40.2, -111.9),
    "VT": (44.0, -72.7), "VA": (37.8, -78.2), "WA": (47.4, -121.5), "WV": (38.5, -81.0), "WI": (44.3, -89.6),
    "WY": (42.8, -107.3),
}


@lru_cache(maxsize=None)
def closeness(home, state):
    """1 in the recruit's home state, fading with distance (about 0.45 next door, 0.1 at 1000 miles)."""
    if home == state:
        return 1.0 if home else 0.0
    if home not in STATE_CENTER or state not in STATE_CENTER:
        return 0.0
    (a, b), (c, d) = ([math.radians(x) for x in STATE_CENTER[s]] for s in (home, state))
    h = math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2
    return 0.8 * math.exp(-2 * 3959 * math.asin(math.sqrt(h)) / 450)


def _noise(*key):
    """A bell-curve number (sd about 1) that is always the same for the same key."""
    u = (zlib.crc32("|".join(key).encode()) + 0.5) / 2 ** 32
    return 0.55 * math.log(u / (1 - u))


def priorities(prospect, cfg):
    """{what: how much more (above 1) or less he cares about it than the average recruit}."""
    rng = random.Random(f"{prospect['id']}|priorities")
    raw = {k: math.exp(rng.gauss(0, cfg["interest"]["priority_spread"])) for k in PRIORITIES}
    mean = sum(raw.values()) / len(raw)
    return {k: v / mean for k, v in raw.items()}


def cares_about(prospect, cfg):
    """His one or two biggest priorities, in words."""
    likes = priorities(prospect, cfg)
    top = sorted(likes, key=lambda k: -likes[k])[:2]
    return ", ".join(PRIORITIES[k] for k in top if k == top[0] or likes[k] > 1.1)


def scorer(prospect, cfg, transfer_pt_multiplier=1.0):
    """A function: school -> how much this prospect likes it (no luck, no offer bonus)."""
    w, likes = cfg["interest"], priorities(prospect, cfg)
    pid, position, ovr = prospect["id"], prospect["position"], mean_rating(prospect["ratings"])
    group = {"PG": "G", "SG": "G", "C": "C"}.get(position, "F")
    home = prospect["recruiting"]["hometown"]
    history, location, need_weight = (w[k] * likes[k] for k in ("history", "location", "position_need"))
    center = cfg.get("starting_center") if position == "C" else None
    playing_time = w["playing_time"] * likes["playing_time"] * (transfer_pt_multiplier if prospect.get("portal") else 1.0)

    def score(school):
        need = school["needs"]
        out = history * school["prestige"] / 100 + location * closeness(home, school["state"])
        out += playing_time * max(-1.0, min(1.0, (ovr - need["ninth_man"]) / 10))
        out += need_weight * (need["short"][group] + (position in (need.get("missing") or ())))
        if center and need.get("center_level") is not None:  # all of it at the level of the starters, nothing `close` points below
            out += center["weight"] * max(0.0, min(1.0, 1 + (ovr - need["center_level"]) / center["close"]))
        out += w["coach_recruiting"] * (school["coach_recruiting"] - 0.5)
        out += w["program_size"] * school.get("tier_bonus", 0.0)
        return out + (w["taste"] * _noise(pid, school["id"]) if "id" in school else 0.0)

    return score


FACTORS = {**PRIORITIES, "coach": "Coach as a recruiter", "program": "Size of the program", "feeling": "Personal feeling"}


def parts(prospect, school, cfg, transfer_pt_multiplier=1.0):
    """What scorer() adds up, by FACTORS, to explain it."""
    w, likes, need = cfg["interest"], priorities(prospect, cfg), school["needs"]
    position, ovr = prospect["position"], mean_rating(prospect["ratings"])
    group = {"PG": "G", "SG": "G", "C": "C"}.get(position, "F")
    wanted = w["position_need"] * likes["position_need"] * (need["short"][group] + (position in (need.get("missing") or ())))
    center = cfg.get("starting_center") if position == "C" else None
    if center and need.get("center_level") is not None:
        wanted += center["weight"] * max(0.0, min(1.0, 1 + (ovr - need["center_level"]) / center["close"]))
    minutes = w["playing_time"] * likes["playing_time"] * (transfer_pt_multiplier if prospect.get("portal") else 1.0)
    return {
        "history": w["history"] * likes["history"] * school["prestige"] / 100,
        "location": w["location"] * likes["location"] * closeness(prospect["recruiting"]["hometown"], school["state"]),
        "playing_time": minutes * max(-1.0, min(1.0, (ovr - need["ninth_man"]) / 10)),
        "position_need": wanted,
        "coach": w["coach_recruiting"] * (school["coach_recruiting"] - 0.5),
        "program": w["program_size"] * school.get("tier_bonus", 0.0),
        "feeling": w["taste"] * _noise(prospect["id"], school["id"]) if "id" in school else 0.0,
    }


def shortlist(prospect, scores, cfg, keep=()):
    """The 10 to 20 schools he considers, out of scores {team id: score}. Mostly the ones he likes
    best, with some surprises. keep: teams that are on it anyway."""
    w, pid = cfg["interest"], prospect["id"]
    low, high = w["list_size"]
    n = low + zlib.crc32(f"{pid}|list".encode()) % (high - low + 1)
    kept = [t for t in keep if t in scores][:high]
    rest = sorted((t for t in scores if t not in kept), key=lambda t: -(scores[t] + w["list_noise"] * _noise(pid, t, "list")))
    return kept + rest[:max(0, n - len(kept))]
