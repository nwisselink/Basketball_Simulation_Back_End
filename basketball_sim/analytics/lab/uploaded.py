"""What only uploaded data needs: plain results and averages, and shots without a play behind them (analytics/uploads)."""
import math
from collections import defaultdict

from basketball_sim.analytics.lab.basics import _ratio
from basketball_sim.analytics.lab.players import boxed

STATS = ["PTS", "REB", "OREB", "DREB", "AST", "STL", "BLK", "TOV", "FOULS"]
SHOOTING = [("fg", "FGM", "FGA"), ("three", "3PM", "3PA"), ("ft", "FTM", "FTA")]


def lacking(seasons):
    """{"us", "them": the box score numbers that weren't in the files}. Empty for games of the simulator."""
    return {side: {k for s in seasons for k in s.get("missing", {}).get(side, [])} for side in ("us", "them")}


def results(seasons):
    """Every game, latest first."""
    return [{"season": s["season"], "date": g["date"], "site": g["site"], "opponent": s["teams"].get(g["opponent"], {}).get("name", g["opponent"]),
             "us": g["us"], "them": g["them"], "margin": g["us"] - g["them"]} for s in seasons for g in s["games"]][::-1]


def _line(total, games):
    out = {k: total[k] / games for k in STATS if k in total}
    out.update({f"{name}_pct": _ratio(total[made], total[tried]) if total[tried] else None for name, made, tried in SHOOTING if made in total and tried in total})
    return out


def averages(seasons):
    """(team lines, player lines), each per game. Numbers that weren't in the files are left out."""
    sides, count, people, names = {"us": defaultdict(float), "them": defaultdict(float)}, {"us": 0, "them": 0}, {}, {}
    missing = lacking(seasons)
    for s, g in boxed(seasons):
        names.update({pid: p["name"] for pid, p in s["players"].items()})
        for side in sides:
            count[side] += bool(g["box"][side])
            for k, v in g["box"][side].items():
                if k not in missing[side]:
                    sides[side][k] += v
        for r in g["box"]["players"]:
            x = people.setdefault(r["player_id"], defaultdict(float))
            x["GP"] += 1
            for k, v in r.items():
                if k != "player_id":
                    x[k] += v
    teams = [{"side": side, "games": count[side], **_line(sides[side], count[side])} for side in sides if count[side] and len(sides[side]) > 2]
    players = [{"id": pid, "name": names.get(pid, pid), "games": int(x["GP"]), **({"MIN": x["MIN"] / x["GP"]} if "MIN" in x else {}), **_line(x, x["GP"])}
               for pid, x in people.items()]
    return teams, sorted(players, key=lambda r: -(r.get("MIN", r.get("PTS", 0)) * r["games"]))


ZONES = [("At the rim", 2, 0, 4.5), ("Short (4.5-10 ft)", 2, 4.5, 10), ("Mid-range (10-16 ft)", 2, 10, 16), ("Long two", 2, 16, 99), ("Three-pointer", 3, 0, 99)]


def shot_spots(seasons, ours=True, player=None, min_shots=5):
    """Uploaded shots: {"shots", "zones", "shooters"}, or None. quality is what the average shot from the same kind of spot was worth
    in the whole file: it knows nothing about the defense."""
    names = {pid: p["name"] for s in seasons for pid, p in s["players"].items()}
    every = [x for s in seasons for x in s.get("shots", [])]
    if not every:
        return None
    side = [x for x in every if x[0] == int(ours)]
    rows = [x for x in side if not player or x[1] == player]
    zones = []
    for name, worth, low, high in ZONES:
        z = [x for x in rows if x[5] == worth and (worth == 3 or low <= (x[4] if x[4] is not None else -1) < high)]
        if z:
            zones.append({"name": name, "shots": len(z), "share": _ratio(len(z), len(rows)), "made": _ratio(sum(x[6] > 0 for x in z), len(z)),
                          "points": sum(x[6] for x in z) / len(z), "quality": sum(x[7] for x in z) / len(z)})
    people = defaultdict(list)
    for x in side if ours else ():
        if x[1]:
            people[x[1]].append(x)
    shooters = []
    for pid, z in people.items():
        n, feet = len(z), [x[4] for x in z if x[4] is not None]
        if n >= min_shots:
            quality, points = sum(x[7] for x in z) / n, sum(x[6] for x in z) / n
            shooters.append({"id": pid, "name": names.get(pid, pid), "shots": n, "feet": sum(feet) / len(feet) if feet else None, "quality": quality, "points": points,
                             "extra": points - quality, "error": 2 * 1.2 / math.sqrt(n)})
    return {"count": len(rows), "shots": [{"x": x[2], "y": x[3], "points": x[6], "quality": x[7]} for x in rows if x[2] is not None], "zones": zones,
            "shooters": sorted(shooters, key=lambda r: -r["shots"]), "players": sorted(([p, names.get(p, p)] for p in people), key=lambda x: x[1])}
