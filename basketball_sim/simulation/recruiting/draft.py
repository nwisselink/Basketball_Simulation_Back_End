"""The Pro Basketball Draft (coach mode): who scouts like, who leaves for it, and 60 picks.

Every player in Division I has a stock: talent, upside, youth, size and numbers. Going down that list,
a player's projected pick is the number of better prospects expected to be there, and the higher it is
the likelier an underclassman leaves. Players out of eligibility are always in the draft. Pro basketball
isn't simulated, so the draft order is drawn at random each year. The numbers are in the "draft"
section of sim_settings.json.
"""
import random

from basketball_sim.simulation.helpers import mean_rating

PRO_TEAMS = [
    "Atlanta Firebirds", "Boston Lanterns", "Brooklyn Bridges", "Charlotte Crowns", "Chicago Gales",
    "Cleveland Forge", "Dallas Wranglers", "Denver Summits", "Detroit Engines", "Bay Area Breakers",
    "Houston Derricks", "Indianapolis Racers", "Los Angeles Palms", "Hollywood Waves", "Memphis Bluesmen",
    "Miami Tides", "Milwaukee Brewmen", "Minneapolis Northmen", "New Orleans Brass", "New York Empires",
    "Oklahoma City Twisters", "Orlando Herons", "Philadelphia Liberties", "Phoenix Scorpions", "Portland Pioneers",
    "Sacramento Miners", "San Antonio Lamplighters", "Toronto Snowhawks", "Salt Lake Peaks", "Washington Monuments",
]
PICKS = 2 * len(PRO_TEAMS)


def stock(player, points, year, cfg):
    """How much scouts like him, on the scale of ratings. points: per game."""
    ovr = mean_rating(player["ratings"])
    honors = sum(cfg["honors"] for h in player.get("honors") or [] if h["season"] == year and h["award"].startswith(
        ("All-America", "National")))
    taste = random.Random(f"scouts|{year}|{player['id']}").gauss(0, cfg["scout_noise"])
    return (.55 * ovr + .45 * (player.get("potential") or ovr) + cfg["youth"].get(player["class"], 0.0)
            + cfg["size"] * (player["measurables"]["height_in"] - 78) + cfg["points"] * points + min(2 * cfg["honors"], honors) + taste)


def leave_chance(pick, cls, cfg):
    """Chance that an underclassman projected at this pick leaves school."""
    base = next((p for last, p in cfg["leave"] if pick <= last), 0.0)
    return min(1.0, base * cfg["class_pull"].get(cls, 1.0))


def board(season, settings, limit=None):
    """Every prospect, best first: stock, projected pick and chance to be in the draft."""
    cfg, rows = settings["draft"], []
    for t, roster in season.rosters.items():
        for p in roster["players"]:
            s = season.player_totals.get(p["id"], {})
            gp = s.get("GP", 0)
            per = {k: round(s.get(x, 0) / gp, 1) if gp else 0.0 for k, x in (("ppg", "PTS"), ("rpg", "REB"), ("apg", "AST"))}
            rows.append({
                "id": p["id"], "name": f"{p['first_name']} {p['last_name']}", "team": t, "class": p["class"],
                "position": p["position"], "height_in": p["measurables"]["height_in"], "weight_lb": p["measurables"]["weight_lb"], "ovr": round(mean_rating(p["ratings"]), 1),
                "potential": p.get("potential"), **per, "stock": round(stock(p, per["ppg"], season.season, cfg), 2),
                "last_year": p.get("eligibility_remaining", 1) <= 1})
    rows.sort(key=lambda r: (-r["stock"], r["id"]))
    ahead = 0.0
    for r in rows:
        r["projected"] = 1 + int(ahead)
        r["chance"] = 1.0 if r["last_year"] else leave_chance(r["projected"], r["class"], cfg)
        ahead += r["chance"]
    return rows[:limit]


def run(rows, leaving, settings, rng):
    """Draft night. rows: from board. leaving: ids of the players in the draft. Returns the picks."""
    cfg = settings["draft"]
    pool = sorted((r for r in rows if r["id"] in leaving), key=lambda r: -(r["stock"] + rng.gauss(0, cfg["night_noise"])))
    order = rng.sample(PRO_TEAMS, len(PRO_TEAMS))
    return [{"pick": i + 1, "round": i // len(order) + 1, "pro_team": order[i % len(order)],
             **{k: v for k, v in r.items() if k not in ("stock", "last_year", "chance")}} for i, r in enumerate(pool[:PICKS])]
