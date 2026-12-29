"""Where everybody is: every touch of the advanced engine's games, for heat maps and passing networks."""
import math
from collections import defaultdict

import numpy as np

from basketball_sim.analytics.lab.plays import detailed
from basketball_sim.engine import floor

NOT_SET = "Fast break / not set"      # what a possession without a set defense is filed under
CELL = 2                              # feet, a square of the heat map
WIDE, DEEP = (-25, 25), (-5, 41)
SIZES = ("Smallest", "2nd smallest", "Middle", "2nd biggest", "Biggest")  # for the other team's players


class Movement:
    """Every touch with the program on offense (ours) or on defense, as arrays with one row per
    touch: kind, who (0-4, smallest to biggest), ball, offense, defense (feet from the rim), flip
    (-1 when the play was mirrored), thrown (a pass that went wrong) and trip. trips has the possession behind it: play, defense,
    five (the program's players, smallest to biggest), points, and the possession's number."""

    def __init__(self, seasons, ours=True):
        self.ours, self.names, self.trips = ours, {}, []
        kinds, who, ball, offense, defense, flips, trip, thrown = [], [], [], [], [], [], [], []
        number = 0
        for s, g, p, d in detailed(seasons):
            if p[0] != int(ours) or not d.get("paths"):
                continue
            number += 1
            five = g["lineups"][p[1]]
            for pid in five:
                if pid not in self.names:
                    self.names[pid] = s["players"].get(pid, {}).get("name", pid)
            for k, path in enumerate(d["paths"]):
                play, rules = ("Second chance", None) if k else (d["play"], d["defense"])
                self.trips.append({"play": play, "defense": rules or NOT_SET, "five": tuple(five), "points": p[2], "possession": number})
                for f in floor.frames(path, play, rules, None if k else d["coverage"]):
                    kinds.append(f.kind)
                    who.append(f.player)
                    ball.append(f.ball)
                    offense.append(f.offense + [(np.nan, np.nan)] * (5 - len(f.offense)))
                    defense.append(f.defense + [(np.nan, np.nan)] * (5 - len(f.defense)))
                    flips.append(-1 if path[0] == "l" else 1)
                    trip.append(len(self.trips) - 1)
                    thrown.append(f.thrown)
        self.kind, self.who, self.trip = np.array(kinds, dtype="U1"), np.array(who, dtype=int), np.array(trip, dtype=int)
        self.flip, self.thrown = np.array(flips, dtype="f4"), np.array(thrown, dtype=bool)
        self.ball = np.array(ball, dtype="f4").reshape(-1, 2)
        self.offense, self.defense = (np.array(x, dtype="f4").reshape(-1, 5, 2) for x in (offense, defense))
        self.five = np.array([t["five"] + (None,) * (5 - len(t["five"])) for t in self.trips], dtype=object).reshape(-1, 5)

    def __len__(self):
        return len(self.kind)

    def options(self, key):
        """[(value, possessions)] of "play", "defense" or "lineup" (as sorted ids), most used first."""
        count = defaultdict(set)
        for t in self.trips:
            count[tuple(sorted(t["five"])) if key == "lineup" else t[key]].add(t["possession"])
        return sorted(((k, len(v)) for k, v in count.items()), key=lambda x: (-x[1], str(x[0])))

    def players(self):
        """The program's players, most touches on the floor first."""
        count = defaultdict(int)
        for t in self.trips:
            for pid in t["five"]:
                count[pid] += 1
        return sorted(count, key=lambda p: -count[p])

    def select(self, play=None, defense=None, lineup=None):
        """Which touches to look at. None: any."""
        keep = np.array([(play is None or t["play"] == play) and (defense is None or t["defense"] == defense)
                         and (lineup is None or tuple(sorted(t["five"])) == tuple(lineup)) for t in self.trips], dtype=bool)
        return keep[self.trip] if len(self) else np.zeros(0, dtype=bool)

    def possessions(self, mask):
        return len({self.trips[t]["possession"] for t in np.unique(self.trip[mask])})


# ---------------------------
# Heat maps
# ---------------------------

def places(m, mask, what="ball", player=None):
    """Points on the floor. what: "ball", "offense" or "defense" (the five of that side). player: one
    of the program's; with the ball, his touches (on defense, the touches he is closest to)."""
    mine = "offense" if m.ours else "defense"
    if what == "ball":
        if player is not None:
            if m.ours:
                five, near = m.five[m.trip], m.who
            else:
                gaps = np.linalg.norm(m.defense - m.ball[:, None, :], axis=2) if len(m) else np.zeros((0, 5))
                five, near = m.five[m.trip], np.argmin(np.nan_to_num(gaps, nan=1e9), axis=1)
            mask = mask & (five[np.arange(len(m)), near] == player)
        points = m.ball[mask]
    else:
        side = getattr(m, what)
        if player is not None and what == mine:
            points = side[(m.five[m.trip] == player) & mask[:, None]]
        else:
            points = side[mask].reshape(-1, 2)
    return points[~np.isnan(points[:, 0])]


def heat(points):
    """[{"x", "y", "x2", "y2", "share"}]: the floor in squares, share in percent of all points,
    lightly smoothed so that small samples don't look like noise."""
    if not len(points):
        return []
    xs, ys = (np.arange(a, b + CELL, CELL) for a, b in (WIDE, DEEP))
    grid, _, _ = np.histogram2d(np.clip(points[:, 0], WIDE[0], xs[-1] - .01), np.clip(points[:, 1], DEEP[0], ys[-1] - .01), bins=(xs, ys))
    kernel = np.array([.25, .5, .25])
    padded = np.pad(grid, 1, mode="edge")
    smooth = sum(kernel[i] * kernel[j] * padded[i:i + grid.shape[0], j:j + grid.shape[1]] for i in range(3) for j in range(3))
    smooth *= 100 / smooth.sum()
    return [{"x": float(xs[i]), "x2": float(xs[i] + CELL), "y": float(ys[j]), "y2": float(ys[j] + CELL), "share": round(float(smooth[i, j]), 3)}
            for i in range(grid.shape[0]) for j in range(grid.shape[1])]


# ---------------------------
# Passing
# ---------------------------

def _worth(m, trips):
    """Points per 100 possessions, over the possessions behind these trips."""
    points = {m.trips[t]["possession"]: m.trips[t]["points"] for t in trips}
    return 100 * sum(points.values()) / len(points) if points else 0.0


def passes(m, mask):
    """Every completed pass: [(touch it left from, touch it reached)]."""
    reached = np.flatnonzero(mask & (m.kind == "p"))
    return np.stack([reached - 1, reached], axis=1)


def network(m, mask, most=8, apart=10.0):
    """Who passes to whom. Returns (nodes, edges).
    nodes: name, touches, x, y (about where he has it, with every play turned to the same side and
    the players spread out to be readable), given, received, lost (passes thrown away). edges: passer and receiver (names), passes, share (percent),
    points per 100 possessions with that pass, shots (percent of these passes shot right away)."""
    def name(i):
        return m.names[m.trips[m.trip[i]]["five"][m.who[i]]] if m.ours else SIZES[m.who[i]]

    nodes = defaultdict(lambda: {"touches": 0, "x": 0.0, "y": 0.0, "given": 0, "received": 0, "lost": 0})
    for i in np.flatnonzero(mask & (m.kind != "t") & (m.kind != "x")):
        node = nodes[name(i)]
        node["touches"] += 1
        node["x"] += float(m.ball[i, 0] * m.flip[i])
        node["y"] += float(m.ball[i, 1])
    pairs = defaultdict(lambda: [0, 0, set()])
    for a, b in passes(m, mask):
        giver, getter = name(a), name(b)
        nodes[giver]["given"] += 1
        nodes[getter]["received"] += 1
        pair = pairs[giver, getter]
        pair[0] += 1
        pair[1] += b + 1 < len(m) and m.trip[b + 1] == m.trip[b] and m.kind[b + 1] == "x"
        pair[2].add(m.trip[b])
    for i in np.flatnonzero(mask & m.thrown):
        nodes[name(i)]["lost"] += 1
    rows = [{"name": k, **v, "x": v["x"] / v["touches"], "y": v["y"] / v["touches"]} for k, v in nodes.items() if v["touches"]]
    rows = sorted(rows, key=lambda r: -r["touches"])[:most]
    _spread(rows, apart)
    total, shown = sum(p[0] for p in pairs.values()), {r["name"] for r in rows}
    edges = [{"passer": a, "receiver": b, "passes": n, "share": 100 * n / total, "points": _worth(m, trips), "shots": 100 * shots / n}
             for (a, b), (n, shots, trips) in pairs.items() if a in shown and b in shown]
    return rows, sorted(edges, key=lambda r: -r["passes"])


def _spread(rows, apart):
    """Push players whose usual spots overlap away from each other, so the map can be read."""
    if rows:  # averages of many plays crowd the middle
        cx, cy = (sum(r[k] for r in rows) / len(rows) for k in "xy")
        for r in rows:
            r["x"], r["y"] = cx + 1.5 * (r["x"] - cx), cy + 1.5 * (r["y"] - cy)
    for _ in range(300):
        moved = False
        for i, a in enumerate(rows):
            for b in rows[:i]:
                dx, dy = a["x"] - b["x"], a["y"] - b["y"]
                far = math.hypot(dx, dy) or .01
                if far < apart:
                    push = (apart - far) / 2 / far
                    dx, dy, moved = (dx or .01) * push, dy * push, True
                    a["x"], a["y"], b["x"], b["y"] = a["x"] + dx, a["y"] + dy, b["x"] - dx, b["y"] - dy
        for r in rows:
            r["x"], r["y"] = max(-22.0, min(22.0, r["x"])), max(0.0, min(36.0, r["y"]))
        if not moved:
            break


def pass_areas(m, mask):
    """Where passes are caught: passes, share, points per 100 possessions, and how many are shot right away."""
    areas = defaultdict(lambda: [0, 0, set()])
    for _, b in passes(m, mask):
        row = areas[floor.area(*m.ball[b])]
        row[0] += 1
        row[1] += b + 1 < len(m) and m.trip[b + 1] == m.trip[b] and m.kind[b + 1] == "x"
        row[2].add(m.trip[b])
    total = sum(r[0] for r in areas.values())
    return [{"area": a, "passes": areas[a][0], "share": 100 * areas[a][0] / total, "points": _worth(m, areas[a][2]),
             "shots": 100 * areas[a][1] / areas[a][0]} for a in floor.AREAS if a in areas]
