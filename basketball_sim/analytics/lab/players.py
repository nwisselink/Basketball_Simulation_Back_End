"""Advanced box score stats: rates, impact, clutch play and luck."""
import math
from collections import defaultdict

import numpy as np

from basketball_sim.analytics.dynasty import DETAIL, FIELDS
from basketball_sim.analytics.lab.basics import _ratio, _strength, _value, tracked


# ---------------------------
# Advanced box score stats
# ---------------------------

def boxed(seasons):
    """(season, game) for the games with a full box score."""
    return [(s, g) for s in seasons for g in s["games"] if g.get("box")]


def four_factors(seasons):
    """What wins games: shooting, turnovers, offensive rebounds, free throws. (us, them)"""
    t = {"us": defaultdict(float), "them": defaultdict(float)}
    for _, g in boxed(seasons):
        for side in t:
            for k, v in g["box"][side].items():
                t[side][k] += v
    out = []
    for side, other in (("us", "them"), ("them", "us")):
        x, y = t[side], t[other]
        out.append({"efg": _ratio(x["FGM"] + .5 * x["3PM"], x["FGA"]),
                    "tov": _ratio(x["TOV"], x["FGA"] + .44 * x["FTA"] + x["TOV"]),
                    "orb": _ratio(x["OREB"], x["OREB"] + y["DREB"]), "ftr": _ratio(x["FTM"], x["FGA"]),
                    "ts": _ratio(x["PTS"], 2 * (x["FGA"] + .44 * x["FTA"])), "ast": _ratio(x["AST"], x["FGM"]),
                    "three": _ratio(x["3PA"], x["FGA"])})
    return out


def player_stats(seasons, min_minutes=50):
    """Rate stats for every player, most minutes first. Percentages of what was there to get
    while he was on the floor."""
    names, mine, team, foes = {}, {}, {}, {}
    for s, g in boxed(seasons):
        names.update({pid: p["name"] for pid, p in s["players"].items()})
        for r in g["box"]["players"]:
            if not r.get("MIN"):
                continue
            pid = r["player_id"]
            for store, line in ((mine, r), (team, g["box"]["us"]), (foes, g["box"]["them"])):
                total = store.setdefault(pid, defaultdict(float))
                for k, v in line.items():
                    if k != "player_id":
                        total[k] += v
            mine[pid]["GP"] += 1
    rows = []
    for pid, x in mine.items():
        if x["MIN"] < min_minutes:
            continue
        t, o = team[pid], foes[pid]
        share = x["MIN"] / (t["MIN"] / 5)  # of the minutes in his games
        used, team_used = x["FGA"] + .44 * x["FTA"] + x["TOV"], t["FGA"] + .44 * t["FTA"] + t["TOV"]
        possessions = o["FGA"] + .44 * o["FTA"] - o["OREB"] + o["TOV"]
        score = (x["PTS"] + .4 * x["FGM"] - .7 * x["FGA"] - .4 * (x["FTA"] - x["FTM"]) + .7 * x["OREB"] + .3 * x["DREB"]
                 + x["STL"] + .7 * x["BLK"] + .7 * x["AST"] - .4 * x["FOULS"] - x["TOV"])
        rows.append({
            "id": pid, "name": names.get(pid, pid), "games": int(x["GP"]), "minutes": x["MIN"] / x["GP"],
            "usage": _ratio(used, share * team_used), "ts": _ratio(x["PTS"], 2 * (x["FGA"] + .44 * x["FTA"])),
            "efg": _ratio(x["FGM"] + .5 * x["3PM"], x["FGA"]), "assist": _ratio(x["AST"], share * t["FGM"] - x["FGM"]),
            "turnover": _ratio(x["TOV"], used), "oreb": _ratio(x["OREB"], share * (t["OREB"] + o["DREB"])),
            "dreb": _ratio(x["DREB"], share * (t["DREB"] + o["OREB"])), "steal": _ratio(x["STL"], share * possessions),
            "block": _ratio(x["BLK"], share * (o["FGA"] - o["3PA"])),
            "ftr": _ratio(x["FTA"], x["FGA"]), "three": _ratio(x["3PA"], x["FGA"]),
            "per40": x["PTS"] / x["MIN"] * 40, "game_score": score / x["GP"]})
    return sorted(rows, key=lambda r: -r["minutes"] * r["games"])


PLAYER_SD = 2.5  # how much players' true impact varies, points per 100 possessions


def impact(seasons, min_possessions=200):
    """Adjusted plus-minus: each player's own effect per 100 possessions on offense and defense,
    with teammates, opponents and site taken out (ridge regression on every possession). Plus is
    good for both. Players who always share the floor can't be told apart, which the errors show."""
    cells, names = defaultdict(lambda: [0, 0.0]), {}
    total, squares = 0, 0.0
    for s, g in tracked(seasons):
        names.update({pid: p["name"] for pid, p in s["players"].items()})
        strength = _strength(s, g)
        for off, i, pts, *_ in g["possessions"]:
            x = pts + strength if off else pts - strength
            cell = cells[off, tuple(sorted(g["lineups"][i]))]
            cell[0] += 1
            cell[1] += x
            total, squares = total + 1, squares + x * x
    ids = sorted({p for _, five in cells for p in five})
    if not ids or total < 2:
        return []
    where, n = {p: i for i, p in enumerate(ids)}, len(ids)
    a, b, seen = np.zeros((2 * n + 2, 2 * n + 2)), np.zeros(2 * n + 2), defaultdict(int)
    for (off, five), (count, points) in cells.items():
        row = np.zeros(2 * n + 2)
        row[2 * n + (0 if off else 1)] = 1
        for p in five:
            row[where[p] + (0 if off else n)] = 1
            seen[p] += count
        a += count * np.outer(row, row)
        b += points * row
    mean = sum(c[1] for c in cells.values()) / total
    noise = squares / total - mean ** 2
    a[np.arange(2 * n), np.arange(2 * n)] += noise / (PLAYER_SD / 100) ** 2
    a[np.arange(2 * n, 2 * n + 2), np.arange(2 * n, 2 * n + 2)] += 1e-6
    cov = np.linalg.inv(a)
    fit = 100 * cov @ b
    average = {0: np.mean(fit[:n]), n: np.mean(fit[n:2 * n])}
    rows = []
    for p in ids:
        if seen[p] < min_possessions:
            continue
        i = where[p]
        error = 100 * math.sqrt(noise * (cov[i, i] + cov[i + n, i + n]))
        off, dfn = fit[i] - average[0], average[n] - fit[i + n]
        rows.append({"id": p, "name": names.get(p, p), "possessions": seen[p], "offense": float(off), "defense": float(dfn),
                     "total": float(off + dfn), "error": 2 * error})
    return sorted(rows, key=lambda r: -r["total"])


CLUTCH_SECONDS, CLUTCH_MARGIN = 300, 5


def clutch(seasons):
    """Last 5 minutes of regulation and all of overtime, while the score is within 5."""
    sides, games, wins = {1: [0, 0], 0: [0, 0]}, 0, 0
    for s, g in tracked(seasons):
        if not any(p[7] for p in g["possessions"]):
            continue  # uploaded without a clock
        left = defaultdict(float)
        for p in g["possessions"]:
            left[p[6]] += p[7]
        margin, was = 0, False
        for off, _, pts, _, _, _, period, seconds, *_ in g["possessions"]:
            if period >= s.get("periods", 2) and left[period] <= CLUTCH_SECONDS + .01 and abs(margin) <= CLUTCH_MARGIN:
                was = True
                sides[off][0] += 1
                sides[off][1] += pts
            left[period] -= seconds
            margin += pts if off else -pts
        games += was
        wins += was and g["us"] > g["them"]
    return {"games": games, "wins": wins, "possessions": sides[1][0] + sides[0][0],
            "offense": _ratio(sides[1][1], sides[1][0]), "defense": _ratio(sides[0][1], sides[0][0])}


def luck(seasons):
    """How the record compares with the scoring: Pythagorean wins and close games."""
    games = [g for s in seasons for g in s["games"]]
    us, them = sum(g["us"] for g in games), sum(g["them"] for g in games)
    close = [g for g in games if abs(g["us"] - g["them"]) <= 5]
    wins = sum(g["us"] > g["them"] for g in games)
    expected = len(games) / (1 + (them / us) ** 11.5) if us else 0.0
    return {"games": len(games), "wins": wins, "expected": expected, "luck": wins - expected,
            "close": len(close), "close_wins": sum(g["us"] > g["them"] for g in close)}


def deserved(seasons):
    """Intermediate and advanced engine games: the score if every shot had counted for its real chance of going in,
    given the shooter, the defender and the space. What's left is the luck of the bounce.
    Turnovers, free throws and rebounds stay as they were. Newest last."""
    out = []
    for s, g in tracked(seasons):
        change, found = {1: 0.0, 0: 0.0}, False
        for p in g["possessions"]:
            if len(p) > len(FIELDS) and p[-1]:
                for shot, spot in zip(p[8], p[-1][DETAIL.index("spots")]):
                    if len(spot) > 7:
                        found = True
                        change[p[0]] += _value(shot) * spot[7] - shot[1]
        if found:
            out.append({"date": g["date"], "opponent": s["teams"].get(g["opponent"], {}).get("name", g["opponent"]),
                        "us": g["us"], "them": g["them"], "deserved_us": g["us"] + change[1],
                        "deserved_them": g["them"] + change[0]})
    return out
