"""Plays, defenses and shots, from games played with the intermediate or advanced engine."""
import math
from collections import defaultdict

from basketball_sim.analytics.dynasty import DETAIL, FIELDS
from basketball_sim.analytics.lab.basics import _Tally, _strength, _value, tracked, verdict
from basketball_sim.engine import floor


# ---------------------------
# Playbook (intermediate and advanced engines)
# ---------------------------

def detailed(seasons):
    """(season, game, possession, detail) for every possession with a play in it."""
    for s, g in tracked(seasons):
        for p in g["possessions"]:
            if len(p) > len(FIELDS) and p[-1]:
                yield s, g, p, dict(zip(DETAIL, p[-1]))


def playbook(seasons, key, ours=True, min_possessions=20):
    """Points per 100 possessions by "play", "defense" or "coverage", with the program on
    offense (ours) or on defense, against everything else the same side did. quality: points
    per shot an average player would get from those looks. shots: points per shot actually scored."""
    groups, total = defaultdict(lambda: [_Tally(), 0, 0.0, 0]), _Tally()
    for s, g, p, d in detailed(seasons):
        if p[0] != int(ours) or d.get(key) is None:
            continue
        x = p[2] + (1 if ours else -1) * _strength(s, g)
        row = groups[d[key]]
        row[0].add(x)
        total.add(x)
        for shot, spot in zip(p[8], d["spots"]):
            row[1] += 1
            row[2] += _value(shot) * spot[3]
            row[3] += shot[1]
    rows = []
    for name, (t, shots, quality, scored) in groups.items():
        rest = total.without(t)
        if t.n < min_possessions:
            continue
        diff, error = 100 * (t.mean - rest.mean), 100 * math.sqrt(t.error2 + rest.error2)
        if not rest.n:
            diff = error = 0.0
        rows.append({"name": name, "possessions": t.n, "share": t.n / total.n, "points": 100 * t.mean, "diff": diff,
                     "error": 2 * error, "verdict": verdict(diff if ours else -diff, error),
                     "quality": quality / shots if shots else 0.0, "scored": scored / shots if shots else 0.0})
    return sorted(rows, key=lambda r: -r["points"] if ours else r["points"])


def matchup_grid(seasons, ours=True, column="defense", min_possessions=20):
    """Points per 100 possessions for each play against each defense (or pick coverage)."""
    cells = defaultdict(_Tally)
    for s, g, p, d in detailed(seasons):
        if p[0] == int(ours) and d[column] is not None:
            cells[d["play"], d[column]].add(p[2] + (1 if ours else -1) * _strength(s, g))
    return {k: (100 * t.mean, t.n) for k, t in cells.items() if t.n >= min_possessions}


def shot_rows(seasons, ours=True):
    """One row per shot: where, how open, how good a look, and what came of it."""
    names, rows = {}, []
    for s, _, p, d in detailed(seasons):
        if p[0] != int(ours):
            continue
        if ours:
            names.update({pid: x["name"] for pid, x in s["players"].items() if pid not in names})
        for shot, (x, y, space, chance, action, *people) in zip(p[8], d["spots"]):
            rows.append({"x": x, "y": y, "feet": math.hypot(x, y), "space": space, "quality": _value(shot) * chance,
                         "points": shot[1], "zone": shot[0], "action": action, "play": d["play"],
                         "player": names.get(shot[2], shot[2]) if ours else None,
                         "defender": people[0] if people and not ours else None,
                         "passer": people[1] if people and ours else None})
    if ours:
        for r in rows:
            r["passer"] = names.get(r["passer"], r["passer"])
    else:
        everyone = {pid: x["name"] for s in seasons for pid, x in s["players"].items()}
        for r in rows:
            r["defender"] = everyone.get(r["defender"], r["defender"])
    return rows


def attacks(seasons, ours=True):
    """[(player id, x, y, points)]: every shot with the one of the program's players it belongs to. ours: who took it.
    Otherwise who was the nearest defender, None in games that didn't keep him."""
    return [(shot[2] if ours else people[0] if people else None, x, y, shot[1])
            for _, _, p, d in detailed(seasons) if p[0] == int(ours)
            for shot, (x, y, _, _, _, *people) in zip(p[8], d["spots"])]


def attack_areas(rows, everybody):
    """Where these attacks come from, most first: attacks, share (percent), points per attack, and the share of everybody's
    attacks that come from there."""
    def count(some):
        areas = defaultdict(lambda: [0, 0])
        for _, x, y, points in some:
            area = areas[floor.area(x, y)]
            area[0] += 1
            area[1] += points
        return areas

    mine, usual = count(rows), count(everybody)
    return sorted(({"area": a, "attacks": n, "share": 100 * n / len(rows), "points": points / n, "team": 100 * usual[a][0] / len(everybody)}
                   for a, (n, points) in mine.items()), key=lambda r: (-r["attacks"], r["area"]))


def defenders(rows, min_shots=15):
    """The program's players as the nearest defender: shots faced and points per shot allowed,
    against what an average shooter would score from those looks. Best first."""
    out = shooters([r for r in rows if r["defender"]], "defender", min_shots)
    return sorted(out, key=lambda r: r["points"] - r["quality"])


def assist_pairs(rows, top=12):
    """[(passer, shooter, baskets, points)], most points first."""
    pairs = defaultdict(lambda: [0, 0])
    for r in rows:
        if r["passer"]:
            pairs[r["passer"], r["player"]][0] += 1
            pairs[r["passer"], r["player"]][1] += r["points"]
    return sorted(((a, b, n, pts) for (a, b), (n, pts) in pairs.items()), key=lambda x: -x[3])[:top]


def shot_types(rows, player, min_shots=5):
    """How a player gets his shots."""
    return shooters([r for r in rows if r["player"] == player], "action", min_shots)


def shooters(rows, key="player", min_shots=10):
    """Shot quality against results. extra: points per shot beyond what an average player would
    have scored from the same looks (shot making)."""
    groups = defaultdict(list)
    for r in rows:
        groups[r[key]].append(r)
    out = []
    for name, shots in groups.items():
        n = len(shots)
        if n < min_shots:
            continue
        quality, points = sum(r["quality"] for r in shots) / n, sum(r["points"] for r in shots) / n
        out.append({"name": name, "shots": n, "feet": sum(r["feet"] for r in shots) / n,
                    "space": sum(r["space"] for r in shots) / n, "quality": quality, "points": points,
                    "extra": points - quality, "error": 2 * 1.2 / math.sqrt(n)})
    return sorted(out, key=lambda r: -r["shots"])


def splits(seasons, key, buckets, ours=True):
    """Points per possession by "passes" or "tired" / "def_tired". buckets: [(label, low, high)], high not included."""
    tallies = {label: _Tally() for label, _, _ in buckets}
    for s, g, p, d in detailed(seasons):
        if p[0] == int(ours):
            for label, low, high in buckets:
                if low <= d[key] < high:
                    tallies[label].add(p[2] + (1 if ours else -1) * _strength(s, g))
    return [{"bucket": label, "possessions": t.n, "points": 100 * t.mean, "error": 200 * math.sqrt(t.error2)}
            for label, t in tallies.items() if t.n]
