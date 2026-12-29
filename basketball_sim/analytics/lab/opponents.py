"""Opponents: which styles suit the program, and getting ready for one team."""
import math
from collections import defaultdict

from basketball_sim.analytics.dynasty import DETAIL, FIELDS
from basketball_sim.analytics.lab.basics import GAME_SD, HOME_EDGE, _ratio, verdict
from basketball_sim.analytics.lab.plays import detailed, playbook


# ---------------------------
# Matchups
# ---------------------------

STYLES = [("PACE", "Fast teams", "Slow teams"), ("THREE_RATE", "Teams that live on threes", "Teams that rarely shoot threes"),
          ("OREB_RATE", "Teams that crash the offensive glass", "Teams that don't rebound their misses"),
          ("TOV_RATE", "Turnover-prone teams", "Teams that take care of the ball"),
          ("OFF_RTG", "Great offenses", "Weak offenses"), ("DEF_RTG", "Weak defenses", "Great defenses")]


def expected_margin(season, team, game):
    """Points the program should have won by, from both teams' SRS for the season and the site."""
    srs = {t: season["teams"].get(t, {}).get("SRS") or 0.0 for t in (team, game["opponent"])}
    return srs[team] - srs[game["opponent"]] + {"H": HOME_EDGE, "A": -HOME_EDGE}.get(game["site"], 0.0)


def by_style(seasons, team, min_games=4):
    """Results against the top and bottom third of the country in each style, compared with the
    margins expected from how good the teams were."""
    buckets = defaultdict(list)
    for s in seasons:
        cuts = {}
        for key, _, _ in STYLES:
            values = sorted(t[key] for t in s["teams"].values() if t.get(key) is not None)
            if values:
                cuts[key] = values[len(values) // 3], values[2 * len(values) // 3]
        for g in s["games"]:
            opp = s["teams"].get(g["opponent"], {})
            margin = g["us"] - g["them"]
            for key, high, low in STYLES:
                if key not in cuts or opp.get(key) is None:
                    continue
                label = high if opp[key] >= cuts[key][1] else low if opp[key] <= cuts[key][0] else None
                if label:
                    buckets[label].append((margin, margin - expected_margin(s, team, g)))
    rows = []
    for label, games in buckets.items():
        n = len(games)
        if n < min_games:
            continue
        extra = sum(x for _, x in games) / n
        error = GAME_SD / math.sqrt(n)
        rows.append({"style": label, "games": n, "wins": sum(m > 0 for m, _ in games),
                     "margin": sum(m for m, _ in games) / n, "extra": extra, "error": 2 * error,
                     "verdict": verdict(extra, error)})
    return sorted(rows, key=lambda r: -r["extra"] / r["error"])


def projections(season, team, opponents=None):
    """Next game against each opponent on a neutral floor, from Projected Power (SRS for
    seasons that don't have it). Easiest first."""
    teams = season["teams"]
    key = "POWER" if teams[team].get("POWER") is not None else "SRS"
    rows = []
    for t in opponents or teams:
        if t == team:
            continue
        margin = (teams[team][key] or 0.0) - (teams[t][key] or 0.0)
        met = [g for g in season["games"] if g["opponent"] == t]
        rows.append({"team": t, "name": teams[t]["name"], "record": f"{teams[t]['W']:.0f}-{teams[t]['L']:.0f}",
                     "margin": margin, "win": 0.5 * (1 + math.erf(margin / GAME_SD / math.sqrt(2))),
                     "met": ", ".join(f"{'W' if g['us'] > g['them'] else 'L'} {g['us']}-{g['them']}" for g in met)})
    return sorted(rows, key=lambda r: -r["margin"])


# ---------------------------
# Getting ready for one opponent
# ---------------------------
HABITS = [  # team line, label, what it means at the top and at the bottom of the country (None: say nothing)
    ("PACE", "Possessions per game", "Plays fast", "Plays slow"),
    ("OFF_RTG", "Points per 100 possessions", "Great offense", "Struggles to score"),
    ("DEF_RTG", "Points allowed per 100", "Easy to score on", "Great defense"),
    ("THREE_RATE", "Share of shots that are threes", "Lives on threes", "Rarely shoots threes"),
    ("3P_PCT", "Three-point %", "Shoots it well from outside", "Can't make threes"),
    ("OPP_3P_PCT", "Opponents' three-point %", "Leaves shooters open", "Takes the three away"),
    ("TOV_RATE", "Turnovers per possession", "Turns it over", "Takes care of the ball"),
    ("OREB_RATE", "Offensive rebound %", "Crashes the glass", "Doesn't chase rebounds"),
]


def habits(season, team):
    """What stands out about a team: [{"stat", "value", "rank" (1 = most), "teams", "note"}]."""
    out, line = [], season["teams"][team]
    for key, label, high, low in HABITS:
        values = [t[key] for t in season["teams"].values() if t.get(key) is not None]
        if line.get(key) is None or not line.get("W", 0) + line.get("L", 0):
            continue
        rank, n = 1 + sum(v > line[key] for v in values), len(values)
        out.append({"key": key, "stat": label, "value": line[key], "rank": rank, "teams": n,
                    "note": high if rank <= n / 6 else low if rank > n - n / 6 else ""})
    return out


def seen(seasons, team):
    """What a team ran in the games the program played against it: {"play", "defense", "coverage":
    [(name, share)]}, most used first."""
    counts = {"play": defaultdict(int), "defense": defaultdict(int), "coverage": defaultdict(int)}
    for _, g, p, d in detailed(seasons):
        if g["opponent"] == team:
            for key in ("defense", "coverage") if p[0] else ("play",):
                if d[key] is not None and d[key] not in ("Transition", "Second chance"):
                    counts[key][d[key]] += 1
    return {k: [(name, n / sum(c.values())) for name, n in sorted(c.items(), key=lambda x: -x[1])] for k, c in counts.items()}


def versus(seasons, key, ours=True, min_possessions=20, **match):
    """The program's results by "play" (ours) or "defense" / "coverage" (on defense), only on
    possessions where `match` holds, e.g. defense="2-3 zone" (or a list of them). Same rows as playbook()."""
    kept, match = [], {k: [v] if isinstance(v, str) else v for k, v in match.items()}
    for s in seasons:
        games = []
        for g in s["games"]:
            rows = [p for p in g["possessions"] if len(p) > len(FIELDS) and p[-1]
                    and all(p[-1][DETAIL.index(k)] in v for k, v in match.items())]
            if rows:
                games.append({**g, "possessions": rows})
        kept.append({**s, "games": games})
    return playbook(kept, key, ours, min_possessions)


def meetings(seasons, team):
    """Every game against one team, latest first, with points per 100 possessions for both."""
    out = []
    for s in seasons:
        for g in s["games"]:
            if g["opponent"] != team:
                continue
            n = {side: sum(p[0] == side for p in g["possessions"]) for side in (1, 0)}
            pts = {side: sum(p[2] for p in g["possessions"] if p[0] == side) for side in (1, 0)}
            out.append({"season": s["season"], "date": g["date"], "site": g["site"], "us": g["us"], "them": g["them"],
                        "offense": _ratio(pts[1], n[1]) if n[1] else None, "defense": _ratio(pts[0], n[0]) if n[0] else None})
    return out[::-1]
