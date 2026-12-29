"""What the schools, the conferences and the league are called, and team colors.

Names come from one swappable file, data/cbb/league_names/<key>.json. "default" is made up,
uploads are saved next to it (or in SAVES_DIR/league_names, see data_loader.saves_dir). "real" has the real ones: careers from before
names could be changed use it, but it isn't offered as a choice. Teams and conferences keep the
same ids whatever they are called, and ratings, prestige, rosters and schedules are stored under
the ids, so changing names never changes how good anybody is.

A file may name only some teams or conferences; the default file has the rest.
"""
import json
import re

from basketball_sim.entities import data_loader as dl

SCHEMA = "cbb.league_names/v1"
DEFAULT, REAL = "default", "real"
TEAM_KEYS = ("name", "mascot", "abbreviation", "school")
MAX_LENGTH = 80


def folder():
    return dl.CBB_DIR / "league_names"


def uploads():
    """Where the names somebody uploaded are. The same folder, unless saves are kept somewhere else."""
    return dl.saves_dir() / "league_names"


def packs():
    """{key: title} of the names to choose from, the default first. The real ones aren't offered."""
    found = {}
    for path in sorted({*uploads().glob("*.json"), *folder().glob("*.json")}, key=lambda p: (p.parent == folder(), p)):
        if path.stem == REAL:
            continue
        try:
            found[path.stem] = str(dl._read(path).get("title") or path.stem)
        except (ValueError, AttributeError):
            continue  # not a names file
    return {k: found[k] for k in sorted(found, key=lambda k: (k != DEFAULT, found[k]))}


def base():
    """The names in teams.json, conferences.json and colors.json."""
    colors = dl.load_cbb_colors()
    return {
        "schema": SCHEMA, "title": "Real teams",
        "league": {"name": "National Collegiate Athletic Association", "short_name": "NCAA"},
        "conferences": {i: {k: c[k] for k in ("name", "short_name")} for i, c in dl.load_cbb_conferences().items()},
        "teams": {t["id"]: {**{k: t[k] for k in TEAM_KEYS}, "colors": colors.get(t["id"], ["#444444", "#FFFFFF"])}
                  for t in dl.load_cbb_teams()},
    }


def load(key=DEFAULT):
    """A complete set of names. key: a file in the folder."""
    path = folder() / f"{key}.json"
    if key not in (DEFAULT, REAL) and (uploads() / path.name).exists():
        path = uploads() / path.name
    if not path.exists():
        if key in (DEFAULT, REAL):
            return base()
        raise ValueError(f"There is no names file called {key!r}.")
    return check(dl._read(path), None if key == DEFAULT else load(DEFAULT))


def _text(value, where):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where} has to be text.")
    value = " ".join(value.split())
    if len(value) > MAX_LENGTH:
        raise ValueError(f"{where} is longer than {MAX_LENGTH} characters.")
    return value


def _part(data, key):
    part = data.get(key, {})
    if not isinstance(part, dict) or (key != "league" and not all(isinstance(v, dict) for v in part.values())):
        raise ValueError(f'"{key}" has to be laid out like in the default file.')
    return part


def check(data, fallback=None):
    """The complete set of names in this file, or a ValueError saying what is wrong with it."""
    fallback = fallback or base()
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise ValueError(f'This isn\'t a names file: it has to say "schema": "{SCHEMA}".')
    league, conferences, teams = (_part(data, k) for k in ("league", "conferences", "teams"))
    for kind, given, known in (("conference", conferences, fallback["conferences"]), ("team", teams, fallback["teams"])):
        unknown = sorted(set(given) - set(known))
        if unknown:
            raise ValueError(f"Unknown {kind} ids: {', '.join(unknown[:5])}. Keep the ids from the default file "
                             "and change only what comes after them.")
    if not (league or conferences or teams):
        raise ValueError("The file doesn't name anything.")
    out = {"schema": SCHEMA, "title": _text(data.get("title", "My teams"), "The title"),
           "league": {k: _text(league.get(k, v), f"League {k}") for k, v in fallback["league"].items()},
           "conferences": {i: {k: _text(conferences.get(i, {}).get(k, v), f"{i} {k}") for k, v in old.items()}
                           for i, old in fallback["conferences"].items()},
           "teams": {}}
    for i, old in fallback["teams"].items():
        new = teams.get(i, {})
        team = {k: _text(new.get(k, new.get("name", old[k]) if k == "school" else old[k]), f"{i} {k}") for k in TEAM_KEYS}
        colors = new.get("colors", old["colors"])
        if not (isinstance(colors, list) and len(colors) == 2
                and all(isinstance(x, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", x) for x in colors)):
            raise ValueError(f'{i} colors have to be two like ["#003087", "#FFFFFF"].')
        out["teams"][i] = {**team, "colors": [x.upper() for x in colors]}
    for kind, names in (("teams", [t["name"] for t in out["teams"].values()]),
                        ("conferences", [x["short_name"] for x in out["conferences"].values()])):
        seen = set()
        twice = sorted({n for n in names if n.lower() in seen or seen.add(n.lower())})
        if twice:
            raise ValueError(f"Two {kind} have the same name: {', '.join(twice[:5])}.")
    return out


def save_upload(raw):
    """Check an uploaded file (bytes) and keep it. Returns its key. The same title replaces an older upload."""
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as e:
        raise ValueError(f"The file isn't valid JSON: {e}") from None
    names = check(data, load(DEFAULT))
    if names["title"] in (load(DEFAULT)["title"], load(REAL)["title"]):  # tell it from the built-in one
        names["title"] += " (uploaded)"
    key = re.sub(r"[^a-z0-9]+", "_", names["title"].lower()).strip("_") or "uploaded"
    if key in (DEFAULT, REAL):
        key += "_names"
    dl.write_json(uploads() / f"{key}.json", names)
    return key


def apply(season, names):
    """Rename everything in a season."""
    for i, meta in season.teams_meta.items():
        new = names["teams"].get(i)
        if new:
            meta.update(new, full_name=f"{new['name']} {new['mascot']}")
    for i, conf in season.conferences.items():
        conf.update(names["conferences"].get(i, {}))
    season.league_name = names["league"]["short_name"]
    for i, team in getattr(season, "teams", {}).items():
        team.name, team.abbreviation = season.teams_meta[i]["name"], season.teams_meta[i]["abbreviation"]
