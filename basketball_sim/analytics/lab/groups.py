"""Which groups of players work together."""
import math
from itertools import combinations

from basketball_sim.analytics.lab.basics import TYPICAL_SPREAD, _Tally, _strength, tracked, verdict


def lineups(seasons, size=5, min_possessions=50):
    """Every group of `size` players that was on the floor together (1 = on/off for a player).
    Best cautious estimate first."""
    names, team, groups = {}, {1: _Tally(), 0: _Tally()}, {}
    for s, g in tracked(seasons):
        names.update({pid: p["name"] for pid, p in s["players"].items()})
        strength = _strength(s, g)
        combos = [list(combinations(sorted(ids), size)) for ids in g["lineups"]]
        for off, i, pts, *_ in g["possessions"]:
            x = pts + strength if off else pts - strength
            team[off].add(x)
            for c in combos[i]:
                if c not in groups:
                    groups[c] = {1: _Tally(), 0: _Tally()}
                groups[c][off].add(x)
    rows = []
    for ids, t in groups.items():
        n = t[1].n + t[0].n
        rest = {k: team[k].without(t[k]) for k in (0, 1)}
        if n < min_possessions or min(t[1].n, t[0].n, rest[1].n, rest[0].n) < 10:
            continue
        net = 100 * (t[1].mean - t[0].mean)
        other = 100 * (rest[1].mean - rest[0].mean)
        error = 100 * math.sqrt(t[1].error2 + t[0].error2 + rest[1].error2 + rest[0].error2)
        diff = net - other
        rows.append({
            "players": [names.get(p, p) for p in ids], "ids": list(ids), "possessions": n,
            "offense": 100 * t[1].mean, "defense": 100 * t[0].mean, "net": net, "without": other,
            "diff": diff, "error": 2 * error, "verdict": verdict(diff, error),
            "estimate": diff * TYPICAL_SPREAD ** 2 / (TYPICAL_SPREAD ** 2 + error ** 2)})
    return sorted(rows, key=lambda r: -r["estimate"])
