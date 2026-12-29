"""Analytics Lab: the data. Turns a career into one plain "dynasty" the lab can study.

A dynasty holds, for every season with games: each game the program played, every possession
in it (who was on the floor and how it ended) and a stat line for every team in the country.

    from_career(career)     a career in memory, including the season in progress. team: any other
                            team in the country instead of the program (league_log.py has its games)
    load_folder(folder)     a saved career's folder (reads career.pkl, never writes)
    open_career, open_folder, open_file
                            the same as a Source, which can switch teams
    export(d) / parse(raw)  a .json file to keep or share

Finished seasons are written to <career>/analytics/<season>.json by Career. Seasons played
before that existed are rebuilt from the stats CSVs: games and opponents, but no possessions.
"""
import json
from pathlib import Path

from basketball_sim.analytics import league_log
from basketball_sim.simulation.league import stats_export

SCHEMA = "cbb.dynasty/v1"
# A possession, as a list in this order. offense: 1 when the program has the ball.
# lineup: index into the game's "lineups". player: who finished it, for the program only.
FIELDS = ["offense", "lineup", "points", "end", "player", "orebs", "period", "seconds", "shots"]
# Games from the intermediate and advanced engines add one more item to each possession, a list in this order.
# tired: how worn down each five was, 0-1. spots: for each shot, x and y in feet from the rim, feet
# of space, the chance an average player makes it, the action it came from, the defender (when the
# program defends) who assisted (when it has the ball), and the shot's real
# chance with this shooter and defender. focus: the kind of extra attention in the
# defense's gameplan for someone on the floor (schemes.ATTENTION). paths: the ball's way, one text
# for each trip (engine/floor.py), advanced engine only; its player numbers follow "lineups". The item is None
# for a possession without a play (free throws in the bonus).
DETAIL = ["play", "defense", "coverage", "passes", "tired", "def_tired", "spots", "focus", "paths"]
TEAM_FIELDS = ["name", "conference", "W", "L", "SRS", "POWER", "PACE", "OFF_RTG", "DEF_RTG", "FGA", "3PA",
               "3P_PCT", "TOV_RATE", "OREB_RATE", "OPP_FG_PCT", "OPP_3P_PCT"]


def _number(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return v or None


def _team_lines(rows):
    out = {}
    for r in rows:
        line = {k: _number(r.get(k)) for k in TEAM_FIELDS}
        line["THREE_RATE"] = line["3PA"] / line["FGA"] if line["FGA"] else 0.0
        out[r["team"]] = line
    return out


def _game(row, team):
    home = row["home"] == team
    neutral = bool(int(row["neutral_site"]))
    us, them = int(row["home_score"]), int(row["away_score"])
    if not home:
        us, them = them, us
    return {"date": row.get("date"), "type": row["type"], "opponent": row["away"] if home else row["home"],
            "site": "N" if neutral else "H" if home else "A", "us": us, "them": them,
            "lineups": [], "possessions": []}


def _spots(shots, ours):
    """Only the program's own players are kept."""
    return [[*s[:5], None if ours else s[5], s[6] if ours else None, s[7]] if len(s) > 5 else s for s in shots]


def _box(result, side):
    """The program's box score and both teams' totals."""
    other = "away" if side == "home" else "home"
    rows = [{k: round(v, 1) if k == "MIN" else v for k, v in r.items() if k != "name"} for r in result["box_score"][side]]
    return {"players": rows, "us": result["team_stats"][side], "them": result["team_stats"][other]}


def _add_possessions(game, log, side):
    """The engine's possession log from the program's point of view."""
    index = {}
    advanced = any("detail" in p for p in log)
    for p in log:
        lineup = tuple(p[side] if advanced else sorted(p[side]))  # advanced: smallest to biggest
        i = index.setdefault(lineup, len(index))
        ours = p["offense"] == side
        shots = [s if ours else s[:2] for s in p["shots"]]
        row = [int(ours), i, p["points"], p["end"], p["player"] if ours else None,
               p["orebs"], p["period"], p["seconds"], shots]
        if advanced:
            d = p.get("detail")
            row.append([_spots(d["shots"], ours) if k == "spots" else d.get(k) for k in DETAIL] if d else None)
        game["possessions"].append(row)
    game["lineups"] = [list(x) for x in index]


def _players(roster):
    return {p["id"]: {"name": f"{p['first_name']} {p['last_name']}", "position": p["position"], "class": p["class"],
                      "ovr": round(sum(p["ratings"].values()) / len(p["ratings"]), 1)} for p in roster["players"]}


def _entry(season_id, rows, results, teams, players, team):
    """One season. rows: every game of the league (CBBSeason.games). results: {index: full result}."""
    games = []
    for i, g in enumerate(rows):
        if team not in (g["home"], g["away"]):
            continue
        game = _game(g, team)
        side = "home" if g["home"] == team else "away"
        result = results.get(i)
        if result:
            game["box"] = _box(result, side)
        log = (result or {}).get("possession_log")
        if log:
            _add_possessions(game, log, side)
        games.append(game)
    return {"season": season_id, "games": games, "teams": teams, "players": players}


def _season_teams(season, prestige):
    if not season.srs:
        season.compute_srs()
    return _team_lines(stats_export.team_season_rows(season, prestige))


def season_entry(season, team, prestige=None, root=None):
    """One season of a dynasty from a CBBSeason (finished or not). root: the career's folder, needed
    for teams other than the program."""
    results = season.box_scores
    if team not in season.tracked_teams:
        results = {**results, **(league_log.team_games(root, season.season, team) if root else {})}
        results.update({i: league_log.unpack(blob) for i, home, away, blob in season.day_logs or [] if team in (home, away)})
    return _entry(season.season, season.games, results, _season_teams(season, prestige), _players(season.rosters[team]), team)


def write_season(season, team, root, prestige=None):
    """Keep a finished season: the program's in a file of its own, the league's in league.db."""
    folder = Path(root) / "analytics"
    folder.mkdir(parents=True, exist_ok=True)
    entry = season_entry(season, team, prestige)
    (folder / f"{season.season}.json").write_text(json.dumps(entry, separators=(",", ":")), encoding="utf-8")
    league_log.write(root, season.season, summary={
        "teams": entry["teams"], "players": {t: _players(r) for t, r in season.rosters.items()},
        "games": [{k: v for k, v in g.items() if k != "team_stats"} for g in season.games]})


def _from_csvs(root, team, skip):
    """Seasons only the stats CSVs remember."""
    stats = Path(root) / "stats"
    games, teams = {}, {}
    for r in stats_export.read_csv(stats / "games.csv"):
        if r["season"] not in skip and team in (r["home"], r["away"]):
            games.setdefault(r["season"], []).append(_game(r, team))
    for r in stats_export.read_csv(stats / "team_seasons.csv"):
        if r["season"] in games:
            teams.setdefault(r["season"], []).append(r)
    return [{"season": s, "games": g, "teams": _team_lines(teams.get(s, [])), "players": {}}
            for s, g in games.items() if s in teams]


def from_career(career, root=None, team=None):
    """root: the career's folder, if it isn't where the career thinks it is. team: any team of the
    league, the program unless given."""
    root, team = Path(root or career.root), team or career.team_id
    seasons = {}
    if career.season.games:
        entry = season_entry(career.season, team, career.prestige, root)
        seasons[entry["season"]] = entry
    if team == career.team_id:
        for path in sorted((root / "analytics").glob("*.json")):
            if path.stem not in seasons:
                seasons[path.stem] = json.loads(path.read_text(encoding="utf-8"))
    else:
        for s, kept in league_log.summaries(root).items():
            if s not in seasons and team in kept["players"]:
                seasons[s] = _entry(s, kept["games"], league_log.team_games(root, s, team), kept["teams"],
                                    kept["players"][team], team)
    for entry in _from_csvs(root, team, set(seasons)):
        seasons[entry["season"]] = entry
    return {"schema": SCHEMA, "name": career.name, "team": team, "team_name": career.team_name(team),
            "seasons": [seasons[s] for s in sorted(seasons)]}


def _load(folder):
    from basketball_sim.simulation.career import Career

    path = Path(folder) / "career.pkl"
    if not path.exists():
        raise ValueError(f"There is no career.pkl in {folder}.")
    return Career.load(path)


def load_folder(folder):
    """A saved career. Loading a pickle can run code, so only open careers you made yourself."""
    return from_career(_load(folder), folder)


class Source:
    """Somewhere dynasties come from. own: the program. teams: {id: name} to choose from."""

    def __init__(self, own, teams, read):
        self.own, self.teams, self._read, self._kept = own, teams, read, {}

    def dynasty(self, team=None):
        team = team or self.own
        if team not in self._kept:
            others = [t for t in self._kept if t != self.own]
            for t in others[:-1]:  # keep the program and the last two others
                del self._kept[t]
            self._kept[team] = self._read(team)
        return self._kept[team]


def open_career(career, root=None):
    names = {t: career.team_name(t) for t in career.season.teams}
    return Source(career.team_id, dict(sorted(names.items(), key=lambda x: x[1])), lambda t: from_career(career, root, t))


def open_folder(folder):
    return open_career(_load(folder), folder)


def open_file(raw):
    d = parse(raw)
    return Source(d["team"], {d["team"]: d["team_name"]}, lambda t: d)


def find_careers(folder):
    """Career folders inside `folder` (or `folder` itself), newest first."""
    folder = Path(folder)
    if (folder / "career.pkl").exists():
        return [folder]
    if not folder.is_dir():
        return []
    return [p.parent for p in sorted(folder.glob("*/career.pkl"), key=lambda p: -p.stat().st_mtime)]


def export(dynasty):
    return json.dumps(dynasty, separators=(",", ":")).encode("utf-8")


def parse(raw):
    """A dynasty from an exported .json file."""
    try:
        d = json.loads(raw)
        ok = d["schema"] == SCHEMA and d["team"] and d["team_name"] and all(
            isinstance(s["teams"], dict) and isinstance(s["players"], dict) and s["season"]
            and all(len(p) in (len(FIELDS), len(FIELDS) + 1) for g in s["games"] for p in g["possessions"]) for s in d["seasons"])
    except (ValueError, KeyError, TypeError) as e:
        raise ValueError("That isn't a dynasty file exported from the Analytics Lab.") from e
    if not ok:
        raise ValueError("That isn't a dynasty file exported from the Analytics Lab.")
    return d
