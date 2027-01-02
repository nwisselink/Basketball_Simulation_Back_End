"""Generate, save and load college rosters (format: data/cbb/schema/roster.schema.json)."""
from pathlib import Path

from basketball_sim.entities.data_loader import _read, write_json
from basketball_sim.entities.player import Player, PlayerGenerator
from basketball_sim.entities.team import Team
from basketball_sim.simulation.helpers import POSITION_HEIGHTS, POSITIONS, mean_rating, missing_positions, pick_position, position_for_height
from basketball_sim.simulation.league.tiers import conference_tier, tier_value


def generate_roster(team, conference, season, gen, cfg, talent_bonus=0.0, minimums=None, mix=None):
    """One team's roster as a JSON-ready dict. talent_bonus: program tier edge (rating points).
    minimums: {position: fewest players}. mix: {position: share} for the rest of the roster."""
    rng = gen.rng
    talent = rng.gauss(conference["talent_mean"] + talent_bonus, cfg["team_talent_std"])

    classes = [c for c, n in cfg["class_mix"].items() for _ in range(n)]
    while len(classes) < cfg["roster_size"]:
        classes.append(rng.choice(list(cfg["class_mix"])))
    classes = classes[: cfg["roster_size"]]

    positions = [p for p, n in missing_positions({}, minimums).items() for _ in range(n)][: len(classes)]
    positions += [pick_position(rng, mix) for _ in range(len(classes) - len(positions))]
    rng.shuffle(positions)

    season_year = season.split("-")[0]
    used_numbers = set()
    players = []
    for i, cls in enumerate(classes, start=1):
        p = gen.create_college_player(talent, cls, spread=cfg["player_talent_std"], position=positions[i - 1])
        jersey = rng.choice([n for n in list(range(0, 6)) + list(range(10, 35)) if n not in used_numbers])
        used_numbers.add(jersey)
        last, first = [x.strip() for x in p.name.split(",")]
        height = round(p.measurables["height"])
        players.append({
            "id": f"{team['id']}_{season_year}_{i:02d}",
            "first_name": first,
            "last_name": last,
            "jersey": jersey,
            "position": position_for_height(height),
            "class": cls,
            "redshirt": False,
            "eligibility_remaining": p.eligibility_remaining,
            "measurables": {"height_in": height, "weight_lb": round(p.measurables["weight"])},
            "archetype": p.archetype,
            "ratings": p.ratings,
            "potential": p.potential,
            "recruiting": {"stars": None, "hometown": None, "transfer_from": None},
            "status": "active",
        })

    return {
        "schema": "cbb.roster/v1",
        "team_id": team["id"],
        "season": season,
        "program_talent": round(talent, 1),
        "coach": {
            "id": f"coach_{team['id']}",
            "name": f"{team['name']} Head Coach",
            "tendencies": {
                "pace": round(min(1.0, max(0.0, rng.gauss(0.5, 0.15))), 2),
                "three_point_emphasis": round(min(1.0, max(0.0, rng.gauss(0.5, 0.15))), 2),
                "recruiting": round(min(1.0, max(0.0, rng.gauss(0.5, 0.15))), 2),
            },
        },
        "players": players,
    }


def generate_all(teams, membership, conferences, season, cfg, seed=None, settings=None):
    """settings: full sim_settings, for the program-tier talent bonus."""
    gen = PlayerGenerator(seed=seed)
    team_conf = {t: c for c, members in membership.items() for t in members}
    rec_cfg = (settings or {}).get("recruiting", {})
    return {
        t["id"]: generate_roster(
            t, conferences[team_conf[t["id"]]], season, gen, cfg,
            talent_bonus=tier_value(settings, "roster_talent_bonus",
                                    conference_tier(team_conf[t["id"]], settings)),
            minimums=rec_cfg.get("position_minimums"), mix=rec_cfg.get("position_mix"))
        for t in teams
    }


def fill_positions(roster, minimums):
    """Bring a roster up to the position minimums by changing the height of players at positions
    with someone to spare, as few inches as possible. Returns how many players changed."""
    changed = 0
    while True:
        counts = {p: 0 for p in POSITIONS}
        for p in roster["players"]:
            counts[p["position"]] += 1
        missing = missing_positions(counts, minimums)
        spare = [p for p in roster["players"] if counts[p["position"]] > minimums.get(p["position"], 0)]
        if not missing or not spare:
            return changed

        def move(p, position):
            low, high = POSITION_HEIGHTS[position]
            return max(low, min(high, p["measurables"]["height_in"])) - p["measurables"]["height_in"]

        player, position = min(((p, pos) for p in spare for pos in missing),
                               key=lambda x: (abs(move(*x)), x[0]["id"], x[1]))
        inches, body = move(player, position), player["measurables"]
        body["height_in"] += inches
        body["weight_lb"] = max(170, min(300, round(body["weight_lb"] + 3.1 * inches)))
        player["position"] = position
        changed += 1


INSIDE = ("interior_defense", "rebounding", "strength", "finishing")
OUTSIDE = ("ball_handling", "passing", "shooting", "perimeter_defense")


def _inside(p):
    """How much better he is near the rim than away from it: who should be the big man."""
    return sum(p["ratings"][k] for k in INSIDE) - sum(p["ratings"][k] for k in OUTSIDE)


def spread_sizes(roster, rules):
    """Give the best players a mix of sizes. Two players trade bodies (height, weight and position), so nobody's ratings change
    and the roster stays as tall as it was. Returns how many trades.
    rules: [{"best": n, "positions": [...], "at_least": k}]: k of the n best players play one of these positions."""
    players, trades = sorted(roster["players"], key=lambda p: -round(mean_rating(p["ratings"]), 1)), 0

    def short(rule):
        return rule["at_least"] - sum(p["position"] in rule["positions"] for p in players[:rule["best"]])

    def trade(a, b):
        for k in ("position", "measurables"):
            a[k], b[k] = b[k], a[k]

    def lost(a, b):
        """How much further from the rules, and how badly it fits, if these two trade."""
        before, taller = [max(0, short(r)) for r in rules], b["measurables"]["height_in"] > a["measurables"]["height_in"]
        trade(a, b)
        after = [max(0, short(r)) for r in rules]
        trade(a, b)
        fit = _inside(b) - _inside(a)
        return any(y > x for x, y in zip(before, after)), fit if taller else -fit, a["id"], b["id"]

    for rule in rules:
        while short(rule) > 0:
            pairs = [(a, b) for a in players[:rule["best"]] if a["position"] not in rule["positions"]
                     for b in players[rule["best"]:] if b["position"] in rule["positions"]]
            best = min(pairs, key=lambda pair: lost(*pair), default=None)
            if best is None or lost(*best)[0]:
                break
            trade(*best)
            trades += 1
    return trades


def set_sizes(rosters, membership, settings):
    """New teams: enough players at every position, and a mix of sizes among the best ones.
    Call it when the ratings are final. membership: {conference: [team ids]}."""
    rules, minimums = settings["roster_generation"].get("sizes") or {}, settings["recruiting"].get("position_minimums") or {}
    for conf, members in membership.items():
        tier = conference_tier(conf, settings)
        for t in members:
            if t in rosters:
                fill_positions(rosters[t], minimums)
                spread_sizes(rosters[t], rules.get(tier, rules.get("default", [])))


# ---------------------------
# Files: rosters/<conference>/<team>.json, or rosters/<team>.json in older saves
# ---------------------------

def roster_files(directory):
    """{team id: path} of the rosters on disk, in either layout."""
    return {p.stem: p for p in Path(directory).rglob("*.json")}


def save_rosters(rosters, directory, membership):
    """membership: {conference: [team ids]} of that season. A team that already has a file keeps
    its place, so there is never a second copy."""
    files = roster_files(directory)
    team_conf = {t: c for c, members in membership.items() for t in members}
    for team_id, roster in rosters.items():
        write_json(files.get(team_id) or Path(directory) / team_conf[team_id] / f"{team_id}.json", roster)


def load_existing(directory, team_ids):
    """Rosters that exist on disk, keyed by team id (missing teams are left out)."""
    files = roster_files(directory)
    return {t: _read(files[t]) for t in team_ids if t in files}


def player_from_dict(d):
    return Player(
        name=f"{d['last_name']}, {d['first_name']}",
        age=None,
        archetype=d.get("archetype"),
        measurables={"height": d["measurables"]["height_in"], "weight": d["measurables"]["weight_lb"]},
        ratings=dict(d["ratings"]),
        potential=d.get("potential"),
        class_year=d["class"],
        eligibility_remaining=d.get("eligibility_remaining"),
        player_id=d["id"],
        position=d.get("position"),
    )


def build_team(team_meta, roster, rules, cfg, tier=None):
    """cfg: settings["roster_generation"]. tier: the program's, see tiers.py."""
    players = [player_from_dict(p) for p in roster["players"] if p.get("status", "active") == "active"]
    team = Team(
        team_meta["name"],
        roster=players,
        total_minutes=rules["game"]["players_on_court"] * rules["game"]["periods"] * rules["game"]["period_length_minutes"],
        foul_limit=rules["fouls"]["personal_foul_limit"],
        minutes_template=cfg["rotation_minutes"],
        team_id=team_meta["id"],
        coach=roster.get("coach", {}).get("tendencies", {}),
        minutes_override=(roster.get("rotation") or {}).get("minutes"),
        starters=(roster.get("rotation") or {}).get("starters"),
        center_within=cfg.get("start_center_within", {}).get(tier),
    )
    team.abbreviation = team_meta["abbreviation"]
    return team
