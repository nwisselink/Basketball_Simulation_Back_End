"""The Analytics Lab: what each of its tabs shows. The math is in basketball_sim/analytics."""
from collections import Counter, OrderedDict
from threading import RLock

import numpy as np

from backend.common import NotFound
from basketball_sim import storage
from basketball_sim.analytics import dynasty, lab
from basketball_sim.analytics.uploads import formats, store
from basketball_sim.engine.schemes import ACTION_NAMES

PASSES = [("0 or 1", 0, 2), ("2 or 3", 2, 4), ("4 or more", 4, 99)]
TIRED = [("Fresh (under 25%)", 0, .25), ("Working (25-50%)", .25, .5), ("Tired (over 50%)", .5, 9)]
MOST_DATASETS, MOST_MAPS = 2, 2


class Lab:
    """A source of dynasties, with the slow floor maps it already worked out. key: changes with the games."""

    def __init__(self, key, source):
        self.key, self.source, self.maps = key, source, OrderedDict()

    def dynasty(self, team=None):
        if team and team not in self.source.teams:
            raise NotFound(f"There is no team called {team!r}.")
        return self.source.dynasty(team or None)

    def movement(self, team, seasons, ours):
        key = team, tuple(s["season"] for s in seasons), ours
        if key not in self.maps:
            self.maps[key] = lab.Movement(seasons, ours)
            while len(self.maps) > MOST_MAPS:
                self.maps.popitem(last=False)
        self.maps.move_to_end(key)
        return self.maps[key]


def of_career(entry):
    """The lab of an open career (careers._Open), kept until more games are played."""
    c = entry.career
    key = c.season.season, len(c.season.games), c.names["title"]
    if not entry.lab or entry.lab.key != key:
        entry.lab = Lab(key, dynasty.open_career(c))
    return entry.lab


class Datasets:
    """Uploaded data (basketball_sim/analytics/uploads), apart from any career. The last ones that were looked at stay in memory.
    key: an auth.Key, whose dataset it is and its name."""

    def __init__(self):
        self._open, self.lock = OrderedDict(), RLock()

    def do(self, owner, work, *args):
        """One of store's functions."""
        with self.lock:
            try:
                return work(*args, owner=owner)
            except LookupError as e:
                raise NotFound(str(e)) from e

    def add(self, key, raw, name, most):
        """A file. most: bytes somebody can have, all datasets together; 0: any number. The last file may go over it."""
        if most and storage.lab(key.owner).size() >= most:
            raise ValueError("Your uploads are full. Remove files or datasets you don't need any more first.")
        return self.do(key.owner, store.add, key.slug, raw, name)

    def look(self, key, view):
        """view(Lab) of a dataset."""
        with self.lock:
            now = self.do(key.owner, store.stamp, key.slug)
            if key not in self._open or self._open[key].key != now:
                self._open.pop(key, None)
                self._open[key] = Lab(now, store.open_data(key.slug, owner=key.owner))
                while len(self._open) > MOST_DATASETS:
                    self._open.popitem(last=False)
            self._open.move_to_end(key)
            return view(self._open[key])

    def saved(self, owner):
        return [{"slug": slug, "name": d["name"], "made": d["made"], "files": len(d["files"]), "rows": sum(f["rows"] for f in d["files"])}
                for slug, d in self.do(owner, store.every)]

    def page(self, key):
        """A dataset with its files, and what came out of them."""
        data = self.do(key.owner, store.info, key.slug)
        out = {"slug": key.slug, "name": data["name"], "files": [{**f, "needs": store.needs(f)} for f in data["files"]], "facts": None, "notes": [], "problem": None}
        if data["files"]:
            try:
                out.update(self.look(key, lambda x: {"facts": x.source.facts, "notes": x.source.notes}))
            except ValueError as e:
                out["problem"] = str(e)
        return out


def file_kinds():
    """What the lab can read, for the page that explains it."""
    return {"courts": formats.COURTS, "kinds": [
        {"id": k, "name": x["name"], "about": x["about"], "needs": x["needs"], "fields": [{"id": f, "name": label} for f, (label, _) in x["fields"].items()]}
        for k, x in formats.KINDS.items()]}


def build(kind, source, q):
    """kind: one of TABS. q: schemas.LabQuery."""
    if kind not in TABS:
        raise NotFound(f"The lab has no {kind!r}.")
    d = source.dynasty(q.team)
    seasons = [s for s in d["seasons"] if not q.seasons or s["season"] in q.seasons]
    if kind != "overview" and not seasons:
        raise ValueError("Pick at least one season with games.")
    return TABS[kind](source, d, seasons, q)


def overview(source, d, seasons, q):
    return {"team": d["team"], "team_name": d["team_name"], "own": source.source.own, "teams": source.source.teams,
            "seasons": [s["season"] for s in d["seasons"]], "games": sum(len(s["games"]) for s in seasons),
            "uploaded": bool(d.get("uploaded")), "has": {
                "games": any(s["games"] for s in seasons), "possessions": bool(lab.tracked(seasons)), "boxes": bool(lab.boxed(seasons)),
                "lineups": any(len(five) == 5 for _, g in lab.tracked(seasons) for five in g["lineups"]), "shots": any(s.get("shots") for s in seasons)},
            "tracked": len(lab.tracked(seasons)), "plays": any(True for _ in lab.detailed(seasons)),
            "opponents": {t: x["name"] for t, x in seasons[-1]["teams"].items() if t != d["team"]} if seasons else {}}


def possessions(source, d, seasons, q):
    if not lab.tracked(seasons):
        return None
    b = lab.breakdown(seasons)
    us, them = b["us"], b["them"]
    return {
        "offense": 100 * us["points"], "defense": 100 * them["points"], "possessions": us["possessions"] + them["possessions"],
        "attempts": [{"name": label, "you": us["chances"][k], "opponents": them["chances"][k]} for k, label in lab.ENDS if k != "turnover"],
        "ends": [{"name": label, "you": 100 * us["ends"][k]["share"], "opponents": 100 * them["ends"][k]["share"]} for k, label in lab.ENDS]
        + [{"name": "(any) after an offensive rebound", "you": 100 * us["second_chance"], "opponents": 100 * them["second_chance"]}],
        "zones": [{"name": label, **{f"{who}_{k}": v * scale for who, x in (("you", us), ("opp", them))
                                     for k, v, scale in (("share", x["zones"][z]["share"], 100), ("made", x["zones"][z]["made"], 100),
                                                         ("points", x["zones"][z]["points"], 1))}} for z, label in lab.ZONES],
        "finishers": [{**r, **{k: 100 * r[k] for k in ("share", "turnovers", "rim", "mid", "three")}} for r in lab.finishers(seasons)]}


def floor(source, d, seasons, q):
    m = source.movement(d["team"], seasons, q.ours)
    if not len(m):
        return None
    lineups = m.options("lineup")[:25]
    lineup = next((v for v, _ in lineups if "|".join(v) == q.lineup), None)
    if q.lineup and lineup is None:
        raise ValueError("That lineup isn't one of the choices.")
    mask = m.select(q.play or None, q.defense or None, lineup)
    n = m.possessions(mask)
    who = q.player if q.player in m.names else None
    layer = q.layer if q.layer in ("ball", "offense", "defense") else "ball"
    nodes, edges = lab.network(m, mask) if n else ([], [])
    return {
        "possessions": n, "touches": int(mask.sum()),
        "options": {"lineup": [{"value": "|".join(v), "name": ", ".join(m.names[p].split()[-1] for p in v), "count": k} for v, k in lineups],
                    **{x: [{"value": v, "name": v, "count": k} for v, k in m.options(x)] for x in ("play", "defense")}},
        "players": [{"value": p, "name": m.names[p]} for p in m.players() if not lineup or p in lineup],
        "heat": lab.heat(lab.places(m, mask, layer, who)) if n else [], "nodes": nodes, "edges": edges[:40],
        "areas": lab.pass_areas(m, mask) if n else []}


def gravity(source, d, seasons, q):
    """Where a player (q.player, or everybody) attacks, and where the other teams attack him."""
    sides = {"offense": lab.attacks(seasons), "defense": lab.attacks(seasons, False)}
    if not any(sides.values()):
        return None
    names = {pid: p["name"] for s in seasons for pid, p in s["players"].items()}
    count = {side: Counter(r[0] for r in rows) for side, rows in sides.items()}
    players = [{"id": p, "name": names.get(p, p), "offense": count["offense"][p], "defense": count["defense"][p]}
               for p in {*count["offense"], *count["defense"]} - {None}]

    def view(everybody):
        rows = [r for r in everybody if not q.player or r[0] == q.player]
        return {"attacks": len(rows), "points": sum(r[3] for r in rows) / len(rows) if rows else None,
                "heat": lab.heat(np.array([r[1:3] for r in rows])), "areas": lab.attack_areas(rows, everybody)}

    return {"players": sorted(players, key=lambda r: (-r["offense"] - r["defense"], r["name"])), **{side: view(rows) for side, rows in sides.items()}}


FACTOR_NEEDS = {"efg": ("FGM", "3PM", "FGA"), "tov": ("TOV", "FGA", "FTA"), "orb": ("OREB",), "ftr": ("FTM", "FGA"), "ts": ("PTS", "FGA", "FTA")}
PLAYER_NEEDS = {  # what of ours, what of theirs
    "usage": (("FGA", "FTA", "TOV"), ()), "ts": (("PTS", "FGA", "FTA"), ()), "assist": (("AST", "FGM"), ()), "turnover": (("TOV", "FGA", "FTA"), ()),
    "oreb": (("OREB",), ("DREB",)), "dreb": (("DREB",), ("OREB",)), "steal": (("STL",), ("FGA", "FTA", "OREB", "TOV")), "block": (("BLK",), ("FGA", "3PA")),
    "three": (("3PA", "FGA"), ()), "ftr": (("FTA", "FGA"), ()), "per40": (("PTS",), ()),
    "game_score": (("PTS", "FGM", "FGA", "FTM", "FTA", "OREB", "DREB", "STL", "BLK", "AST", "FOULS", "TOV"), ())}


def advanced(source, d, seasons, q):
    if not lab.boxed(seasons):
        return None
    us, them = lab.four_factors(seasons)
    no = lab.lacking(seasons)

    def known(side, *stats):
        return not no[side] & set(stats)

    # A number that needs something the files didn't have is left empty, not zero
    for side, other, x in (("us", "them", us), ("them", "us", them)):
        for k, stats in FACTOR_NEEDS.items():
            if not known(side, *stats) or k == "orb" and not known(other, "DREB"):
                x[k] = None
    players = lab.player_stats(seasons)
    for r in players:
        for k, (mine, theirs) in PLAYER_NEEDS.items():
            if not known("us", *mine) or not known("them", *theirs):
                r[k] = None
    games = [{"date": g["date"], "opponent": g["opponent"], "score": f"{g['us']}-{g['them']}", "margin": g["us"] - g["them"],
              "deserved": g["deserved_us"] - g["deserved_them"],
              "luck": g["us"] - g["them"] - g["deserved_us"] + g["deserved_them"]} for g in lab.deserved(seasons)]
    return {
        "factors": [{"name": label, "you": us[k], "opponents": them[k], "edge": None if us[k] is None or them[k] is None else (us[k] - them[k]) * sign} for k, label, sign in (
            ("efg", "Shooting (effective FG%)", 1), ("tov", "Turnovers (per 100 plays)", -1), ("orb", "Offensive rebounds (% of misses)", 1),
            ("ftr", "Free throws made (per 100 shots)", 1), ("ts", "True shooting %", 1))],
        "players": players, "impact": lab.impact(seasons), "clutch": lab.clutch(seasons), "luck": lab.luck(seasons),
        "deserved": games[::-1], "stolen": sum(g["margin"] > 0 > g["deserved"] for g in games),
        "robbed": sum(g["margin"] < 0 < g["deserved"] for g in games)}


def playbook(source, d, seasons, q):
    if not any(True for _ in lab.detailed(seasons)):
        return None
    ours, rows = q.ours, lab.shot_rows(seasons, q.ours)

    def results(key):
        return [{**r, "share": 100 * r["share"]} for r in lab.playbook(seasons, key, ours)]

    def grid(column):
        cells = lab.matchup_grid(seasons, ours, column)
        columns = sorted({c for _, c in cells})
        return {"columns": columns, "rows": [{"name": p, **{c: cells.get((p, c), (None,))[0] for c in columns}}
                                             for p in sorted({p for p, _ in cells})]}

    def named(found):
        return [{**r, "name": ACTION_NAMES.get(r["name"], r["name"])} for r in found]

    who = q.player or None
    return {
        "plays": results("play"), "defenses": results("defense"), "coverages": results("coverage"), "focus": [] if ours else results("focus"),
        "grids": {"defense": grid("defense"), "coverage": grid("coverage")},
        "shots": [{k: r[k] for k in ("x", "y", "points", "quality")} for r in rows if not who or r["player"] == who],
        "shooter_names": [r["name"] for r in lab.shooters(rows, min_shots=1)] if ours else [],
        "shooters": lab.shooters(rows) if ours else [], "shot_types": named(lab.shot_types(rows, who)) if ours and who else [],
        "defenders": [] if ours else lab.defenders(rows), "actions": named(lab.shooters(rows, "action")),
        "pairs": [{"passer": a, "scorer": b, "baskets": n, "points": p} for a, b, n, p in lab.assist_pairs(rows)] if ours else [],
        "passes": lab.splits(seasons, "passes", PASSES, ours), "tired": lab.splits(seasons, "tired" if ours else "def_tired", TIRED, ours)}


def results(source, d, seasons, q):
    """Uploaded data: the games, and averages."""
    teams, players = lab.averages(seasons)
    names = {"us": d["team_name"], "them": "Opponents"}
    return {"games": lab.results(seasons), "teams": [{**r, "name": names[r["side"]]} for r in teams], "players": players, "luck": lab.luck(seasons)}


def shots(source, d, seasons, q):
    """Uploaded data: where the shots came from."""
    return lab.shot_spots(seasons, q.ours, q.player or None)


def lineups(source, d, seasons, q):
    return lab.lineups(seasons, q.size, q.minimum) if lab.tracked(seasons) else None


def matchups(source, d, seasons, q):
    season = seasons[-1]
    teams, mine = season["teams"], season["teams"][d["team"]]
    groups = {
        "conference": [t for t, x in teams.items() if x["conference"] == mine["conference"]],
        "top": sorted(teams, key=lambda t: -(teams[t].get("POWER") or teams[t]["SRS"] or 0))[:25],
        "played": sorted({g["opponent"] for g in season["games"]} & set(teams)), "everyone": None}
    return {"styles": lab.by_style(seasons, d["team"]), "season": season["season"],
            "rows": [{**r, "win": 100 * r["win"]} for r in lab.projections(season, d["team"], groups[q.group])]}


def opponent(source, d, seasons, q):
    """q.opponent. scheme: what they run, if the career knows (see career_routes)."""
    season, opp = seasons[-1], q.opponent
    if opp == d["team"] or opp not in season["teams"] and not q.scheme:
        raise ValueError("Pick another team that has played.")
    seen = lab.seen(seasons, opp)
    scheme = q.scheme or {k: seen[k][0][0] for k in ("defense", "play") if seen[k]}
    defense, play, named, guards = (scheme.get(k) for k in ("defense", "play", "plays", "defenses"))
    return {
        "habits": lab.habits(season, opp) if opp in season["teams"] else [], "scheme": q.scheme,
        "meetings": lab.meetings(seasons, opp), "seen": {k: [{"name": n, "share": 100 * s} for n, s in v[:4]] for k, v in seen.items()},
        "against_defense": {"name": "the defenses they play", "rows": lab.versus(seasons, "play", defense=guards)} if guards else defense and {"name": defense, "rows": lab.versus(seasons, "play", defense=defense)},
        "against_play": ({"name": "the plays they run", "rows": lab.versus(seasons, "defense", False, play=named)} if named else
                         {"name": play, "rows": lab.versus(seasons, "defense", False, play=play)} if play and play != "Balanced" else None)}


TABS = {f.__name__: f for f in (overview, possessions, floor, gravity, advanced, playbook, lineups, matchups, opponent, results, shots)}
