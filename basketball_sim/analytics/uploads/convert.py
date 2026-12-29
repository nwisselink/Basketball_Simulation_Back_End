"""The files of a dataset as dynasties (analytics/dynasty.py), one for each team, so every page of the lab can study them.

Games are recognized across files by their id, or by the date and the two teams. What a file doesn't have stays empty: "missing"
in a season lists the box score numbers nobody gave, so the lab doesn't show them as zero.
"""
import math
import re
from collections import Counter, defaultdict

import numpy as np
import pandas as pd

from basketball_sim.analytics import dynasty
from basketball_sim.analytics.lab.basics import HOME_EDGE
from basketball_sim.analytics.uploads import events, formats
from basketball_sim.analytics.uploads.reading import to_number

RIM = 5.25                    # feet from the baseline to the middle of the rim
SRS_PULL = 1.0                # games' worth of "average team" in every rating, so one game doesn't make a champion
BANDS = [(4.5, "At the rim"), (10, "Short (4.5-10 ft)"), (16, "Mid-range (10-16 ft)"), (99, "Long two")]
CORNER = 8.75                 # a three from closer to the baseline than this is from the corner
CHECKED = 12                  # games of play-by-play that are checked against the score
ENDS = {"rim": "rim layup dunk tip atrim", "mid": "mid midrange two 2 2pt jumper fg2 long2 short", "three": "three 3 3pt threepointer 3pointer fg3 corner3",
        "free_throws": "freethrows freethrow ft fts foul fouled", "turnover": "turnover tov to steal"}
_ENDS = {w: k for k, names in ENDS.items() for w in names.split()}


def name_key(text):
    """The same for "St. John's" and "st johns"."""
    text = re.sub(r"\.0$", "", str(text).strip())
    return re.sub(r"[^\w]+", " ", re.sub(r"['’.]", "", text.lower())).strip()


def _text(v):
    return v if isinstance(v, str) and v.strip() else None


def _worth(text):
    found = re.search(r"\d", text) if _text(text) else None
    return int(found[0]) if found else None


def _minutes(text):
    """34, "34:12" or "PT34M12.00S"."""
    seconds = events.clock(_text(text))
    return seconds / 60 if seconds is not None and (":" in text or text.startswith("PT")) else seconds


def dates(column):
    """Texts like 2025-11-08. The day of a season (1, 2, ...) stays a number: "Day 012"."""
    v = column.astype("string").str.strip()
    small = v.str.fullmatch(r"\d{1,3}(\.0)?").fillna(False)
    if small.any() and small.sum() >= .5 * v.notna().sum():
        return v.where(~small, "Day " + v.str.replace(r"\.0$", "", regex=True).str.zfill(3)).astype(object).where(v.notna(), None)
    unique = pd.Series(v.dropna().unique(), dtype="string")
    compact = unique.str.fullmatch(r"\d{8}")
    first = pd.to_numeric(unique.str.extract(r"^(\d{1,2})[/.-]\d{1,2}[/.-]\d{2,4}")[0], errors="coerce")
    parsed = pd.to_datetime(unique.where(~compact), errors="coerce", format="mixed", dayfirst=bool((first > 12).any()), utc=True)
    parsed = parsed.fillna(pd.to_datetime(unique.where(compact), errors="coerce", format="%Y%m%d", utc=True))
    known = {u: d.strftime("%Y-%m-%d") for u, d in zip(unique, parsed) if not pd.isna(d)}
    return v.map(lambda x: known.get(x) if isinstance(x, str) else None).astype(object).where(lambda x: x.notna(), None)


def season_of(date):
    """A season runs from July to June."""
    if not date or not re.match(r"\d{4}-", date):
        return None
    year, month = int(date[:4]), int(date[5:7])
    start = year if month >= 7 else year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def _site(text):
    """H, A or N for the team on the line."""
    v = str(text or "").strip().lower()
    if v in ("n", "neutral"):
        return "N"
    if "@" in v or v in ("a", "away", "road", "visitor", "v", "0"):
        return "A"
    if not v or v in ("h", "home", "1", "vs", "vs.") or "vs" in v:
        return "H"
    return "N"


class _Game:
    __slots__ = ("season", "sure", "date", "id", "home", "away", "score", "neutral", "type", "totals", "rows")

    def __init__(self, season, sure, date, id_, home, away):
        self.season, self.sure, self.date, self.id, self.home, self.away = season, sure, date, id_, home, away
        self.score, self.neutral, self.type = {}, True, "regular"
        self.totals = {}                  # {team: {stat: number}}
        self.rows = {"player_box": {}, "plays": [], "possessions": []}  # {team: line numbers} and line numbers

    def other(self, team):
        return self.away if team == self.home else self.home


class Dataset:
    """files: [{"kind", "columns" {field: heading}, "options", "name", "table"}]."""

    def __init__(self, files):
        self.notes, self.games, self.names, self.conferences = [], [], {}, {}
        self._ids, self._days, self._alias = defaultdict(list), defaultdict(list), {}
        self.players, self.plays, self.owned, self.shots = [], [], [], []
        self.people = {}  # the players of the team that is being read
        order = ["teams", "games", "team_box", "player_box", "possessions", "plays", "shots"]
        for f in sorted(files, key=lambda f: order.index(f["kind"])):
            table = self._fields(f)
            before = len(table)
            skipped = getattr(self, f"_add_{f['kind']}")(table, f)
            if skipped:
                self.notes.append(f"{f['name']}: {skipped:,} of {before:,} lines were left out, because the game, the team or a needed number is missing.")
        self._finish()

    # Reading ----------------------------------------------------------------------------------------------------------
    @staticmethod
    def _fields(f):
        table, options = f["table"], f.get("options") or {}
        out = pd.DataFrame({field: table[heading] for field, heading in f["columns"].items()}, index=table.index)
        for field, option in (("team", "team"), ("season", "season")):
            if options.get(option) and field not in out:
                out[field] = options[option]
        for field in formats.NUMBERS & set(out.columns) - {"MIN"}:
            out[field] = to_number(out[field])
        if "MIN" in out:
            out["MIN"] = pd.to_numeric(out["MIN"].map(_minutes), errors="coerce")
        if "date" in out:
            out["date"] = dates(out["date"])
        return out

    def _key(self, text):
        """The team a text stands for. The first spelling is the one that is shown."""
        key = name_key(text)
        key = self._alias.get(key, key)
        if key and key not in self.names:
            self.names[key] = re.sub(r"\.0$", "", str(text).strip())
        return key or None

    def _teams(self, column):
        found = {t: self._key(t) for t in column.dropna().unique() if _text(t)}
        return column.map(lambda t: found.get(t) if isinstance(t, str) else None).astype(object).where(lambda x: x.notna(), None)

    def _add_teams(self, table, f):
        bad = 0
        for r in table.to_dict("records"):
            if not _text(r["id"]) or not _text(r["name"]):
                bad += 1
                continue
            key = name_key(r["name"])
            self.names.setdefault(key, r["name"])
            self._alias[name_key(r["id"])] = key
            if _text(r.get("conference")):
                self.conferences[key] = r["conference"]
        return bad

    # Which game a line belongs to --------------------------------------------------------------------------------------
    def _same_team(self, new, game):
        """Another spelling in a file with the same game id: "duke" and "duke blue devils"."""
        for old in (game.home, game.away):
            if new and old and (new.startswith(old + " ") or old.startswith(new + " ")):
                return old
        return None

    def _find(self, season, date, id_, team, opponent):
        def fits(g):
            return (team in (g.home, g.away) and opponent in (g.home, g.away, None) and (not season or not g.sure or g.season == season)
                    and (not date or not g.date or g.date == date or id_ and g.id == id_))
        found = next((g for g in self._ids[id_] if fits(g)), None) if id_ else None
        return found or (next((g for g in self._days[date] if fits(g)), None) if date else None)

    def _game(self, season, date, id_, home, away, neutral=True, make=True):
        if id_:
            for g in self._ids[id_]:
                if {home, away} != {g.home, g.away} and (not date or not g.date or date == g.date) and (not season or not g.sure or season == g.season):
                    same = [self._same_team(t, g) or t for t in (home, away)]
                    if set(same) == {g.home, g.away}:
                        for new, old in zip((home, away), same):
                            if new != old:
                                self._alias[new] = old
                                self.names.pop(new, None)
                        home, away = same
        g = self._find(season, date, id_, home, away)
        if g is None:
            if not make or not home or not away or home == away:
                return None
            g = _Game(season or season_of(date) or "All games", bool(season), date, id_, home, away)
            self.games.append(g)
            if date:
                self._days[date].append(g)
        if id_ and g not in self._ids[id_]:
            self._ids[id_].append(g)
            g.id = g.id or id_
        g.date = g.date or date
        if season and not g.sure:
            g.season, g.sure = season, True
        if g.neutral and not neutral:
            g.neutral = False
            if g.home != home:
                g.home, g.away = g.away, g.home
        return g

    @staticmethod
    def _when(r):
        season = _text(r.get("season"))
        return re.sub(r"\.0$", "", season) if season else None, _text(r.get("date")), re.sub(r"\.0$", "", r["game"]) if _text(r.get("game")) else None

    def _by_team(self, table, make=True):
        """Finds the game of every line of a file with a "team" on it. Returns (line -> game, team keys)."""
        table["team"] = self._teams(table["team"])
        table["opponent"] = self._teams(table["opponent"]) if "opponent" in table else None
        both = None
        if "home" in table and "away" in table:
            both = self._teams(table["home"]), self._teams(table["away"])
        keys = [k for k in ("season", "date", "game") if k in table]
        pairs = {}
        if "game" in table:  # the two teams with this id are each other's opponents, whatever the opponent is called
            wide = [k for k in ("season", "game") if k in table]
            for key, teams in table.dropna(subset=["team"]).groupby(wide, dropna=False)["team"].unique().items():
                if len(teams) == 2:
                    pairs[key[-1] if isinstance(key, tuple) else key, key[0] if isinstance(key, tuple) and len(wide) == 2 else None] = teams
        if both:
            table["opponent"] = np.where(both[0] == table["team"], both[1], both[0])
        code = table.groupby([*keys, "team", "opponent"], dropna=False, sort=False).ngroup()
        first = ~code.duplicated()
        found = {}
        for c, r in zip(code[first], table[first].to_dict("records")):
            team, opponent = _text(r["team"]), _text(r["opponent"])
            if not team:
                continue
            season, date, id_ = self._when(r)
            two = pairs.get((r.get("game"), r.get("season") if "season" in table else None))
            if two is not None and team in two:
                opponent = two[0] if two[1] == team else two[1]
            if not season and not date and not id_:
                continue
            if opponent:
                site = _site(_text(r["site"])) if "site" in table else "H" if both is not None and both[0][r["_line"]] == team else "A" if both is not None else "N"
                home, away = (opponent, team) if site == "A" else (team, opponent)
                g = self._game(season, date, id_, home, away, site == "N", make)
            else:
                g = self._find(season, date, id_, team, None)
            if g:
                found[c] = g, self._alias.get(team, team)
        return code.map(found)

    # The kinds of files ------------------------------------------------------------------------------------------------
    def _add_games(self, table, f):
        for k in ("home", "away"):
            table[k] = self._teams(table[k])
        stats = {side: formats.side_stats(side, f["table"].columns, f["numeric"]) for side in ("home", "away")}
        extra = {side: {k: to_number(f["table"][h]) for k, h in stats[side].items()} for side in stats} if len(stats["home"]) > 4 else {}
        bad = 0
        for i, r in zip(table.index, table.to_dict("records")):
            home, away, a, b = _text(r["home"]), _text(r["away"]), r["home_score"], r["away_score"]
            if not home or not away or home == away or a != a or b != b or a + b == 0:
                bad += 1
                continue
            g = self._game(*self._when(r), home, away, events.made_or_not(r.get("neutral")) is True)
            g.score = {home: int(a), away: int(b)}
            g.type = _text(r.get("type")) or g.type
            for side, team in (("home", home), ("away", away)):
                if _text(r.get(f"{side}_conference")):
                    self.conferences[team] = r[f"{side}_conference"]
                if extra:
                    g.totals[team] = {"PTS": g.score[team], **{k: float(v[i]) for k, v in extra[side].items() if v[i] == v[i]}}
        return bad

    def _add_team_box(self, table, f):
        table["_line"] = table.index
        where = self._by_team(table)
        theirs = {k: to_number(f["table"][h]) for k, h in formats.side_stats("opp", f["table"].columns, f["numeric"]).items()}
        stats, bad = [k for k in formats.COUNTS if k in table], 0
        for i, r, place in zip(table.index, table.to_dict("records"), where):
            if not isinstance(place, tuple) or r["PTS"] != r["PTS"]:
                bad += 1
                continue
            g, team = place
            opponent = g.other(team)
            g.score[team] = int(r["PTS"])
            g.totals[team] = _whole({k: float(r[k]) for k in stats if r[k] == r[k]})
            if r.get("opp_points") is not None and r["opp_points"] == r["opp_points"]:
                g.score.setdefault(opponent, int(r["opp_points"]))
            line = _whole({k: float(v[i]) for k, v in theirs.items() if v[i] == v[i]})
            if len(line) > 3 and opponent not in g.totals:
                g.totals[opponent] = {"PTS": g.score.get(opponent, 0), **line}
            if _text(r.get("conference")):
                self.conferences[team] = r["conference"]
        return bad

    def _add_player_box(self, table, f):
        table["_line"] = table.index
        where = self._by_team(table)
        good = where.map(lambda p: isinstance(p, tuple)).astype(bool) & table["player"].map(lambda p: _text(p) is not None and name_key(p) not in ("team", "total", "totals", "school totals"))
        table, where = table[good].reset_index(drop=True), where[good].reset_index(drop=True)
        n, stats = len(self.players), [k for k in formats.COUNTS if k in table]
        self.players.append((table, stats))
        if table.empty:
            return int((~good).sum())
        code = pd.Series(pd.factorize(pd.Series([(id(g), t) for g, t in where], dtype=object))[0])
        sums = table[stats].groupby(code).sum(min_count=1).to_dict("index")
        for number, lines in code.groupby(code).indices.items():
            g, team = where[lines[0]]
            if team in g.rows["player_box"]:
                continue  # the same game in a second file
            g.rows["player_box"][team] = n, lines
            total = {k: float(v) for k, v in sums[number].items() if v == v}
            g.totals[team] = {**_whole(total), **g.totals.get(team, {})}
            if "PTS" in total:
                g.score.setdefault(team, int(total["PTS"]))
        return int((~good).sum())

    def _by_game(self, table, teams):
        """For files with many lines for each game: {game: line numbers}. teams: the columns with team names."""
        for k in ("home", "away", *teams):
            if k in table:
                table[k] = self._teams(table[k])
        keys = [k for k in ("season", "date", "game", "home", "away") if k in table]
        if not {"game", "date"} & set(keys):
            raise ValueError("Every line needs a game id or a date.")
        out = {}
        for key, lines in table.groupby(keys, dropna=False, sort=False).indices.items():
            r = table.iloc[lines[0]]
            season, date, id_ = self._when(r)
            home, away = _text(r.get("home")), _text(r.get("away"))
            if not home or not away:
                two = [t for t in pd.unique(table.iloc[lines][list(teams)].to_numpy().ravel()) if _text(t) and t not in ("home", "away", "visitor")]
                if len(two) != 2:
                    g = next(iter(self._ids[id_]), None) if id_ else None
                else:
                    g = self._game(season, date, id_, *two)
            else:
                g = self._game(season, date, id_, home, away, False)
            if g:
                out.setdefault(g, []).append(lines)
        return {g: np.concatenate(x) for g, x in out.items()}

    def _add_plays(self, table, f):
        ids = {side: table[f"{side}_id"].map(_text) if f"{side}_id" in table else None for side in ("home", "away")}
        if "team" in table:
            v = table["team"].map(lambda t: re.sub(r"\.0$", "", t) if isinstance(t, str) else None)
            for side in ("home", "away"):
                if side in table:
                    is_side = v.str.lower().isin([side] + (["visitor"] if side == "away" else [])).fillna(False)
                    if ids[side] is not None:
                        is_side |= v == ids[side].str.replace(r"\.0$", "", regex=True)
                    v = v.where(~is_side, table[side])
            table["team"] = v
        else:
            table["team"] = None
        n = len(self.plays)
        self.plays.append(table)
        kept = 0
        for g, lines in self._by_game(table, ["team"]).items():
            g.rows["plays"] = [n, lines]
            kept += len(lines)
        if "x" in table and "y" in table:
            self._shots_in(table, f)
        return len(table) - kept

    def _shots_in(self, table, f):
        """The shots of a play-by-play that says where they were taken."""
        kinds = {e for e in table["event"].dropna().unique() if (said := events.sort_out(e)) and said[0] == "shot"}
        rows = table[table["event"].isin(kinds) & table["x"].notna() & table["y"].notna()].copy()
        if "description" not in rows:
            rows["description"] = None
        found = [events.sort_out(e, d, m, _worth(v)) for e, d, m, v in zip(
            rows["event"], rows["description"], *(rows[k] if k in rows else [None] * len(rows) for k in ("made", "value")))]
        good = [x is not None and x[0] == "shot" for x in found]
        rows, found = rows[good].copy(), [x for x, ok in zip(found, good) if ok]
        if len(rows) < 20:
            return
        rows["made"], rows["value"] = ["1" if x[1] else "0" for x in found], [str(x[2]) for x in found]
        if "player" not in rows:
            rows["player"] = None
        rows["player"] = [events.player_in(d) or p if p is None or p != p or re.fullmatch(r"[\d.]+", p) else p for p, d in zip(rows["player"], rows["description"])]
        self._add_shots(rows, f)

    def _add_possessions(self, table, f):
        n = len(self.owned)
        table["end"] = table["end"].map(lambda v: _ENDS.get(formats.plain(v)) if isinstance(v, str) else None)
        good = table["end"].notna() & table["points"].notna()
        bad, table = int((~good).sum()), table[good].reset_index(drop=True)
        self.owned.append(table)
        teams = [k for k in ("offense", "defense") if k in table]
        for side in ("home", "away"):
            if side in table:
                table["offense"] = table["offense"].where(table["offense"].str.lower() != side, table[side])
        kept = 0
        for g, lines in self._by_game(table, teams).items():
            g.rows["possessions"] = [n, lines]
            kept += len(lines)
        return bad + len(table) - kept

    def _add_shots(self, table, f):
        made = table["made"].map(events.made_or_not)
        table["x"], table["y"] = ((table[k] if k in table else np.nan) for k in "xy")
        value = table["value"].astype(str).str.extract(r"([23])")[0] if "value" in table else pd.Series(None, index=table.index, dtype=object)
        court = (f.get("options") or {}).get("court") or "auto"
        table["x"], table["y"], how = on_court(table["x"], table["y"], court)
        if court == "auto" and how:
            self.notes.append(f"{f['name']}: read the shot locations as {formats.COURTS[how][0].lower() + formats.COURTS[how][1:]}. If the chart looks wrong, choose another one under Edit.")
        feet = np.hypot(table["x"], table["y"])
        table["feet"] = feet.fillna(table["distance"]) if "distance" in table else feet
        far = (table["feet"] >= 22.1) | (table["x"].abs() >= 21.6) & (table["y"] < CORNER)
        table["value"] = pd.to_numeric(value, errors="coerce").fillna(pd.Series(np.where(far, 3, 2), index=table.index)).astype(int)
        table["season_"] = [_season_text(r) for r in table[[k for k in ("season", "date") if k in table]].to_dict("records")] if {"season", "date"} & set(table) else None
        for k in ("home", "away", "team", "opponent"):
            if k in table:
                table[k] = self._teams(table[k])
        if "opponent" not in table:
            table["opponent"] = np.where(table["home"] == table["team"], table["away"], table["home"]) if {"home", "away"} <= set(table) else None
        if "game" in table:  # known from another file
            for id_ in table["game"].dropna().unique():
                games = self._ids.get(re.sub(r"\.0$", "", id_), [])
                if len(games) == 1:
                    at = table["game"] == id_
                    g = games[0]
                    table.loc[at, "season_"] = g.season
                    table.loc[at & (table["team"] == g.home), "opponent"], table.loc[at & (table["team"] == g.away), "opponent"] = g.away, g.home
        good = made.notna() & table["team"].map(lambda t: _text(t) is not None)
        table = table[good].copy()
        table["points"] = np.where(made[good].astype(bool), table["value"], 0)
        table["season_"] = table["season_"].map(lambda s: s if _text(s) else "All games")
        self.shots.append(table[[k for k in ("season_", "team", "opponent", "player", "x", "y", "feet", "value", "points") if k in table]].reset_index(drop=True))
        return int((~good).sum())

    # Putting it together ------------------------------------------------------------------------------------------------
    def _finish(self):
        known = [g for g in self.games if len(g.score) == 2]
        for g in self.games:
            if len(g.score) < 2 and g.rows["plays"]:  # the score, from the plays
                total = Counter({g.home: 0, g.away: 0})
                for p in self._played(g):
                    total[p["team"]] += p["points"]
                g.score = {t: total[t] for t in (g.home, g.away)}
            elif len(g.score) < 2 and g.rows["possessions"]:
                n, lines = g.rows["possessions"]
                points = self.owned[n].iloc[lines].groupby("offense")["points"].sum()
                g.score = {t: int(points.get(t, 0)) for t in (g.home, g.away)}
        self._check_plays([g for g in known if g.rows["plays"]])
        lost = [g for g in self.games if len(g.score) < 2]
        if lost:
            self.notes.append(f"{len(lost):,} games were left out, because only one team's score is known.")
        self.games = sorted((g for g in self.games if len(g.score) == 2), key=lambda g: g.date or "")
        self.seasons = defaultdict(list)
        for g in self.games:
            self.seasons[g.season].append(g)
        for table in self.shots:
            for c in ("team", "opponent"):  # spellings found out later
                table[c] = table[c].map(lambda t: self._alias.get(t, t) if isinstance(t, str) else None)
            for s in table["season_"].unique():
                if s == "All games" and len(self.seasons) == 1:
                    s = next(iter(self.seasons))
                    table.loc[table["season_"] == "All games", "season_"] = s
                self.seasons[s]  # noqa: B018 - makes an empty one
        self.shots = pd.concat(self.shots, ignore_index=True) if self.shots else None
        self.looks = look_values(self.shots) if self.shots is not None else None
        self.per_team = defaultdict(lambda: defaultdict(list))
        for s, games in self.seasons.items():
            for g in games:
                self.per_team[g.home][s].append(g)
                self.per_team[g.away][s].append(g)
        if self.shots is not None:
            for side in ("team", "opponent"):
                for t, s in self.shots[[side, "season_"]].dropna().drop_duplicates().itertuples(index=False):
                    self.per_team[t][s]  # noqa: B018
        self.lines = {s: self._season_lines(games) for s, games in self.seasons.items()}
        self.names = {t: self.names.get(t, t) for t in self.per_team}

    def _check_plays(self, games):
        """Do the plays add up to the score? Every so many games, not all of them: it takes a while."""
        some = games[::max(1, len(games) // CHECKED)][:CHECKED]
        off = 0
        for g in some:
            total = Counter()
            for p in self._played(g):
                total[p["team"]] += p["points"]
            off += any(abs(total[t] - g.score[t]) > max(3, .05 * g.score[t]) for t in (g.home, g.away))
        if off:
            self.notes.append(f"In {off} of {len(some)} games that were checked, the plays don't add up to the score. Some plays are missing or were not understood, "
                              "so take the possessions of those games with care.")

    def _season_lines(self, games):
        """One line for each team, with what the lab compares teams by."""
        lines, us, them, count = {}, defaultdict(Counter), defaultdict(Counter), Counter()
        for g in games:
            for t in (g.home, g.away):
                line = lines.setdefault(t, {"W": 0.0, "L": 0.0})
                line["W" if g.score[t] > g.score[g.other(t)] else "L"] += 1
                mine, theirs = g.totals.get(t), g.totals.get(g.other(t))
                if mine and theirs and "FGA" in mine and "FGA" in theirs:
                    count[t] += 1
                    us[t].update({**mine, "_poss": _pace(mine, theirs)})
                    them[t].update(theirs)
        srs = ratings(games)
        for t, line in lines.items():
            a, b, n, poss = us[t], them[t], count[t], us[t]["_poss"]
            has = lambda *keys, x=a: all(k in x for k in keys)  # noqa: E731
            line.update({"name": self.names.get(t, t), "conference": self.conferences.get(t), "SRS": srs[t], "POWER": None,
                         "PACE": poss / n if n else None, "OFF_RTG": 100 * a["PTS"] / poss if poss else None, "DEF_RTG": 100 * b["PTS"] / poss if poss else None,
                         "FGA": a["FGA"] if n else None, "3PA": a["3PA"] if has("3PA") else None, "3P_PCT": _share(a, "3PM", "3PA"),
                         "TOV_RATE": a["TOV"] / poss if poss and has("TOV") else None,
                         "OREB_RATE": a["OREB"] / (a["OREB"] + b["DREB"]) if has("OREB") and has("DREB", x=b) and a["OREB"] + b["DREB"] else None,
                         "OPP_FG_PCT": _share(b, "FGM", "FGA"), "OPP_3P_PCT": _share(b, "3PM", "3PA")})
            line["THREE_RATE"] = line["3PA"] / a["FGA"] if line["3PA"] is not None and a["FGA"] else None
        return lines

    def _played(self, g):
        """The possessions of a game's play-by-play."""
        n, lines = g.rows["plays"]
        out = []
        for r in self.plays[n].iloc[lines].to_dict("records"):
            feet, x, y = (r.get(k) for k in ("distance", "x", "y"))
            said = events.sort_out(r["event"], r.get("description"), r.get("made"), _worth(r.get("value")), feet if feet and feet == feet else None)
            if not said:
                continue
            team = _text(r["team"])
            player = _text(r.get("player"))
            if player is None or re.fullmatch(r"[\d.]+", player):
                player = events.player_in(r.get("description")) or player
            out.append({"kind": said[0], "made": said[1], "value": said[2], "zone": said[3], "team": self._alias.get(team, team), "player": self._player(player),
                        "period": events.period(r["period"]), "clock": events.clock(r.get("clock")), "five": (r.get("home_lineup"), r.get("away_lineup"))})
        return events.possessions([e for e in out if e["team"] in (g.home, g.away, None)])

    def _player(self, text):
        """An id for a player. The name stays with it."""
        text = _text(text)
        if not text:
            return None
        key = name_key(text)
        self.people.setdefault(key, {"name": re.sub(r"\.0$", "", text), "position": "", "class": "", "ovr": None})
        return key

    def _five(self, text):
        return [p for p in (self._player(x) for x in re.split(r"[;|/\n]|,\s*(?=[A-Z][\w.'’-]+ )", text)) if p][:5] if _text(text) else []

    def dynasty(self, team):
        self.people = {}
        seasons = [self._entry(s, team, sorted(games, key=lambda g: g.date or "")) for s, games in sorted(self.per_team[team].items())]
        return {"schema": dynasty.SCHEMA, "name": "Uploaded data", "uploaded": True, "team": team, "team_name": self.names[team], "seasons": seasons}

    def _entry(self, season, team, games):
        out, have = [], {"us": [], "them": []}
        for g in games:
            opponent = g.other(team)
            game = {"date": g.date, "type": g.type, "opponent": opponent, "site": "N" if g.neutral else "H" if g.home == team else "A",
                    "us": g.score[team], "them": g.score[opponent], "lineups": [], "possessions": []}
            box = self._box(g, team, opponent)
            if box:
                game["box"] = box
                have["us"].append(set(box["us"]) if not box["players"] else set.intersection(set(box["us"]), *(set(r) for r in box["players"])))
                have["them"].append(set(box["them"]))
            self._possessions(game, g, team)
            out.append(game)
        everyone = set(formats.COUNTS)
        fives = [g for g in out if any(len(x) == 5 for x in g["lineups"])]
        plays = [g for g in out if g["possessions"]]
        return {"season": season, "games": out, "players": dict(self.people),
                "teams": {**self.lines.get(season, {}), **({} if team in self.lines.get(season, {}) else {team: _blank(self.names[team], self.conferences.get(team))})},
                "missing": {k: sorted(everyone - set.intersection(*v)) if v else sorted(everyone) for k, v in have.items()},
                "periods": 4 if plays and np.median([_periods(g) for g in plays]) >= 4 else 2,
                "lineups": len(fives), "shots": self._season_shots(season, team, out)}

    def _box(self, g, team, opponent):
        us, them = g.totals.get(team), g.totals.get(opponent) or {}
        if not us or "FGA" not in us and team not in g.rows["player_box"]:
            return None
        rows = []
        if team in g.rows["player_box"]:
            n, lines = g.rows["player_box"][team]
            table, stats = self.players[n]
            for r in table.loc[lines].to_dict("records"):
                pid = self._player(r["player"])
                if _text(r.get("position")):
                    self.people[pid]["position"] = r["position"]
                line = _whole({k: 0.0 if r[k] != r[k] else float(r[k]) for k in stats})
                if "MIN" in line and not line["MIN"] and not any(line.values()):
                    continue  # didn't play
                rows.append({"player_id": pid, **line})
        minutes = sum(r.get("MIN", 0) for r in rows)
        return {"players": rows, "us": {**us, "MIN": minutes or us.get("MIN") or 200.0}, "them": dict(them)}

    def _possessions(self, game, g, team):
        index = {}
        side = 0 if g.home == team else 1
        if g.rows["possessions"]:
            n, lines = g.rows["possessions"]
            played = []
            for r in self.owned[n].iloc[lines].to_dict("records"):
                who = _text(r["offense"])
                shots = [[r["end"], int(r["points"]) if r["points"] <= 3 else 3 if r["end"] == "three" else 2, self._player(r.get("player"))]] if r["end"] in ("rim", "mid", "three") else []
                number = lambda k, r=r: 0 if r.get(k) is None or r[k] != r[k] else r[k]  # noqa: E731
                played.append({"team": self._alias.get(who, who), "points": int(r["points"]), "end": r["end"], "player": self._player(r.get("player")),
                               "orebs": int(number("orebs")), "period": events.period(r.get("period")), "seconds": float(number("seconds")), "shots": shots,
                               "five": (r.get("home_lineup"), r.get("away_lineup"))})
        elif g.rows["plays"]:
            played = self._played(g)
        else:
            return
        fives = {}
        for p in played:
            if p["team"] not in (g.home, g.away):
                continue
            text = (p["five"] or (None, None))[side]
            if text not in fives:
                fives[text] = tuple(sorted(self._five(text)))
            i, ours = index.setdefault(fives[text], len(index)), p["team"] == team
            game["possessions"].append([int(ours), i, p["points"], p["end"], (p["player"] or "unknown") if ours else None, p["orebs"], p["period"], p["seconds"],
                                        [s if ours else s[:2] for s in p["shots"]]])
        game["lineups"] = [list(x) for x in index]
        if any(p[4] == "unknown" for p in game["possessions"]):
            self.people.setdefault("unknown", {"name": "Unknown", "position": "", "class": "", "ovr": None})

    def _season_shots(self, season, team, games):
        """[[ours, player, x, y, feet, worth, points, what the average shot from there is worth]]"""
        t = self.shots
        if t is None:
            return []
        mine = t[(t["season_"] == season) & ((t["team"] == team) | (t["opponent"] == team))]
        out = []
        for r, look in zip(mine.to_dict("records"), self.looks[mine.index]):
            x, y, feet = (None if r[k] != r[k] else round(float(r[k]), 1) for k in ("x", "y", "feet"))
            out.append([int(r["team"] == team), self._player(r.get("player")) if r["team"] == team else None, x, y, feet, int(r["value"]), int(r["points"]), round(float(look), 3)])
        return out


def _periods(game):
    """How many there were, overtimes that are called OT left out."""
    return max((p[6] for p in game["possessions"] if p[6] <= 10), default=2)


def _blank(name, conference):
    return {"name": name, "conference": conference, "W": 0.0, "L": 0.0, "SRS": 0.0, "POWER": None, "PACE": None, "OFF_RTG": None, "DEF_RTG": None, "FGA": None, "3PA": None,
            "3P_PCT": None, "TOV_RATE": None, "OREB_RATE": None, "OPP_FG_PCT": None, "OPP_3P_PCT": None, "THREE_RATE": None}


def _season_text(r):
    season = _text(r.get("season"))
    return re.sub(r"\.0$", "", season) if season else season_of(_text(r.get("date")))


def _whole(line):
    """Fill in the rebounds that follow from the others."""
    if "REB" in line and "OREB" in line:
        line.setdefault("DREB", line["REB"] - line["OREB"])
    if "REB" in line and "DREB" in line:
        line.setdefault("OREB", line["REB"] - line["DREB"])
    if "OREB" in line and "DREB" in line:
        line.setdefault("REB", line["OREB"] + line["DREB"])
    return line


def _pace(a, b):
    """Possessions in a game, the usual estimate, from both box scores."""
    return sum(x["FGA"] - x.get("OREB", 0) + x.get("TOV", 0) + .44 * x.get("FTA", 0) for x in (a, b)) / 2


def _share(x, made, tried):
    return x[made] / x[tried] if made in x and x.get(tried) else None


def ratings(games):
    """{team: points better than the average team on a neutral floor}: margins, opponents and home court, all at once."""
    teams = sorted({t for g in games for t in (g.home, g.away)})
    where = {t: i for i, t in enumerate(teams)}
    a, b = SRS_PULL * np.eye(len(teams)), np.zeros(len(teams))
    for g in games:
        h, v = where[g.home], where[g.away]
        margin = g.score[g.home] - g.score[g.away] - (0 if g.neutral else HOME_EDGE)
        a[h, h] += 1
        a[v, v] += 1
        a[h, v] -= 1
        a[v, h] -= 1
        b[h] += margin
        b[v] -= margin
    fit = np.linalg.solve(a, b) if teams else b
    return {t: float(v) for t, v in zip(teams, fit - (fit.mean() if teams else 0))}


# ---------------------------
# Shots
# ---------------------------

def on_court(x, y, court="auto"):
    """Feet from the rim: x to the side, y up the court. Returns (x, y, how the numbers were read)."""
    x, y = pd.to_numeric(x, errors="coerce"), pd.to_numeric(y, errors="coerce")
    wrong = (x.abs() > 1000) | (y.abs() > 1000)  # some feeds write free throws as huge numbers
    x, y = x.mask(wrong), y.mask(wrong)
    known = x.notna() & y.notna()
    if known.sum() == 0:
        return x, y, None
    lowest, highest = (lambda v: v[known].quantile(.002)), (lambda v: v[known].quantile(.998))
    if court == "auto":
        spread = max(highest(x) - lowest(x), highest(y) - lowest(y))
        if spread > 120:
            court = "tenths"
        elif max(highest(x), highest(y)) > 55:
            court = "full"
        elif spread > 56 or min(lowest(x), lowest(y)) < -28:
            court = "center"
        elif min(lowest(x), lowest(y)) < -8:  # half the shots or so are close to the rim, so that is where 0, 0 is
            court = "rim" if (np.hypot(x, y)[known] < 6).mean() > .04 else "center"
        else:
            court = "half"
    if court == "tenths":
        return x / 10, y / 10, court
    if court in ("full", "center"):
        most = lambda v: highest(v.abs())  # noqa: E731 - the long side of the floor
        if most(y) > most(x):
            x, y = y, x
        if court == "full":
            x, y = x - 47, y - 25
        right = x >= 0
        return y.where(right, -y), 47 - RIM - x.abs(), court
    if court == "half":
        if highest(y) > 48 and highest(x) <= 48:
            x, y = y, x
        x = x - 25
        middle = y[known & (x.abs() < 3)]
        near = middle[middle <= middle.quantile(.5)].median() if len(middle) else RIM
        return x, y - (RIM if near > 3 else 0), court  # some feeds count from the rim, not the baseline
    return x, y, "rim"


def bands(table):
    """What kind of spot each shot is from."""
    out = pd.Series("Two-pointer", index=table.index, dtype=object)
    two, last = table["value"] == 2, -99
    for most, name in BANDS:
        out[two & (table["feet"] >= last) & (table["feet"] < most)] = name
        last = most
    corner = (table["x"].abs() >= 20) & (table["y"] < CORNER)
    out[~two] = "Three-pointer"
    out[~two & table["x"].notna()] = "Three, above the break"
    out[~two & corner] = "Corner three"
    return out


def look_values(table):
    """Points per shot from each shot's kind of spot, over everybody in the file."""
    return table["points"].groupby(bands(table)).transform("mean").to_numpy() if len(table) else np.zeros(0)


def source(files):
    """dynasty.Source over a dataset's files, with the notes and what there is as `data`."""
    whole = next((f["dynasty"] for f in files if f["kind"] == "dynasty"), None)
    if whole:
        found = dynasty.Source(whole["team"], {whole["team"]: whole["team_name"]}, lambda t: whole)
        found.notes, found.facts = [], {"games": sum(len(s["games"]) for s in whole["seasons"]), "teams": 1, "seasons": [s["season"] for s in whole["seasons"]]}
        return found
    data = Dataset(files)
    if not data.per_team:
        raise ValueError("No game in these files could be read. Check which column is which." + "".join(f" {n}" for n in data.notes[:2]))
    size = lambda t: (sum(len(g) for g in data.per_team[t].values()), len(data.shots[data.shots["team"] == t]) if data.shots is not None else 0)  # noqa: E731
    own = max(sorted(data.names), key=lambda t: size(t)[0])
    found = dynasty.Source(own, dict(sorted(data.names.items(), key=lambda x: x[1].lower())), data.dynasty)
    found.notes = data.notes
    found.facts = {"games": len(data.games), "teams": len(data.names), "seasons": sorted(data.seasons), "shots": len(data.shots) if data.shots is not None else 0,
                   "plays": sum(bool(g.rows["plays"] or g.rows["possessions"]) for g in data.games), "boxes": sum(bool(g.rows["player_box"]) for g in data.games)}
    return found
