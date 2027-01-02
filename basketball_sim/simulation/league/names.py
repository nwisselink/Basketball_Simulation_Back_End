"""What the schools, the conferences, their tournaments, the in-season events and the league are called, and team colors.

Names come from one swappable file, data/cbb/league_names/<key>.json. "default" is made up,
uploads are kept by storage.names(). "real" has the real ones: careers from before
names could be changed use it, but it isn't offered as a choice. name_packs/real_teams.json is a
copy of it to upload. Teams and conferences keep the
same ids whatever they are called, and ratings, prestige, rosters and schedules are stored under
the ids, so changing names never changes how good anybody is.

A file may name only some teams or conferences; the default file has the rest. A tournament without
a name of its own is called after its league or conference: "ACC Tournament". "events" has the early-season
tournaments and challenges (events.py), each with a name and a line about it.
"""
import json
import re

from basketball_sim import storage
from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.league import old_ids
from basketball_sim.storage.files import NamesFiles

SCHEMA = "cbb.league_names/v1"
DEFAULT, REAL = "default", "real"
TEAM_KEYS = ("name", "mascot", "abbreviation", "school")
MAX_LENGTH = 80
MAX_ABOUT = 200  # the line about an event
MOST_UPLOADS = 20


def folder():
    return dl.CBB_DIR / "league_names"


def packs(owner=storage.EVERYBODY):
    """{key: title} of the names to choose from, the default first. The real ones aren't offered."""
    found = {**storage.names(owner).titles(), **NamesFiles(folder()).titles()}
    return {k: found[k] for k in sorted(found, key=lambda k: (k != DEFAULT, found[k])) if k != REAL}


def tournament(part):
    """What the tournament of a league or conference is called. Names saved in older careers don't say."""
    return part.get("tournament_name") or f"{part['short_name']} Tournament"


def base():
    """The names in teams.json, conferences.json and colors.json."""
    colors = dl.load_cbb_colors()
    return {
        "schema": SCHEMA, "title": "Real teams",
        "league": {"name": "National Collegiate Athletic Association", "short_name": "NCAA", "tournament_name": "NCAA Tournament"},
        "conferences": {i: {"name": c["name"], "short_name": c["short_name"], "tournament_name": tournament(c)}
                        for i, c in dl.load_cbb_conferences().items()},
        "teams": {t["id"]: {**{k: t[k] for k in TEAM_KEYS}, "colors": colors.get(t["id"], ["#444444", "#FFFFFF"])}
                  for t in dl.load_cbb_teams()},
        "events": (NamesFiles(folder()).read(DEFAULT) or {}).get("events", {}),
    }


def load(key=DEFAULT, owner=storage.EVERYBODY):
    """A complete set of names. key: a file in the folder."""
    built_in = NamesFiles(folder())
    data = built_in.read(key) if key in (DEFAULT, REAL) else storage.names(owner).read(key) or built_in.read(key)
    if data is None:
        if key in (DEFAULT, REAL):
            return base()
        raise ValueError(f"There is no names file called {key!r}.")
    return check(data, None if key == DEFAULT else load(DEFAULT))


def _text(value, where, most=MAX_LENGTH):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where} has to be text.")
    value = " ".join(value.split())
    if len(value) > most:
        raise ValueError(f"{where} is longer than {most} characters.")
    return value


def _part(data, key):
    part = data.get(key, {})
    if not isinstance(part, dict) or (key != "league" and not all(isinstance(v, dict) for v in part.values())):
        raise ValueError(f'"{key}" has to be laid out like in the default file.')
    return part


def _named(new, old, where):
    """A league or conference. One with another short name and no tournament name doesn't keep the old tournament's."""
    out = {k: _text(new.get(k, old[k]), f"{where} {k}") for k in ("name", "short_name")}
    called = new.get("tournament_name", old["tournament_name"] if out["short_name"] == old["short_name"] else None)
    return {**out, "tournament_name": tournament(out)[:MAX_LENGTH] if called is None else _text(called, f"{where} tournament_name")}


def _event(new, old, where):
    """An in-season event. One with another name and nothing about it doesn't keep what the old one said."""
    name = _text(new.get("name", old["name"]), f"{where} name")
    about = new.get("about", old["about"] if name == old["name"] else "")
    return {"name": name, "about": _text(about, f"{where} about", MAX_ABOUT) if about else ""}


def event(season, i):
    """{"name", "about"} of an in-season event. Names saved in older careers don't have any, they get the default."""
    return (season.event_names or {}).get(i) or base()["events"].get(i) or {"name": i.replace("_", " ").title(), "about": ""}


def check(data, fallback=None):
    """The complete set of names in this file, or a ValueError saying what is wrong with it."""
    fallback = fallback or base()
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise ValueError(f'This isn\'t a names file: it has to say "schema": "{SCHEMA}".')
    league, conferences, teams, events = (_part(data, k) for k in ("league", "conferences", "teams", "events"))
    teams = {old_ids.rename(i): v for i, v in teams.items()}  # files from before the ids changed
    for kind, given, known in (("conference", conferences, fallback["conferences"]), ("team", teams, fallback["teams"]),
                               ("event", events, fallback["events"])):
        unknown = sorted(set(given) - set(known))
        if unknown:
            raise ValueError(f"Unknown {kind} ids: {', '.join(unknown[:5])}. Keep the ids from the default file "
                             "and change only what comes after them.")
    if not (league or conferences or teams or events):
        raise ValueError("The file doesn't name anything.")
    out = {"schema": SCHEMA, "title": _text(data.get("title", "My teams"), "The title"),
           "league": _named(league, fallback["league"], "League"),
           "conferences": {i: _named(conferences.get(i, {}), old, i) for i, old in fallback["conferences"].items()},
           "events": {i: _event(events.get(i, {}), old, i) for i, old in fallback["events"].items()},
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
                        ("conferences", [x["short_name"] for x in out["conferences"].values()]),
                        ("events", [e["name"] for e in out["events"].values()])):
        seen = set()
        twice = sorted({n for n in names if n.lower() in seen or seen.add(n.lower())})
        if twice:
            raise ValueError(f"Two {kind} have the same name: {', '.join(twice[:5])}.")
    return out


def save_upload(raw, owner=storage.EVERYBODY):
    """Check an uploaded file (bytes) and keep it. Returns its key. The same title replaces an older upload."""
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as e:
        raise ValueError(f"The file isn't valid JSON: {e}") from None
    names = check(data, load(DEFAULT))
    if names["title"] == load(DEFAULT)["title"]:  # tell it from the built-in one
        names["title"] += " (uploaded)"
    key = re.sub(r"[^a-z0-9]+", "_", names["title"].lower()).strip("_") or "uploaded"
    if key in (DEFAULT, REAL):
        key += "_names"
    mine = storage.names(owner)
    have = mine.titles()
    if key not in have and len(have) >= MOST_UPLOADS:
        raise ValueError(f"You can keep up to {MOST_UPLOADS} files with names. Upload one with a title you already have, to replace it.")
    mine.write(key, names)
    return key


def remove_upload(key, owner=storage.EVERYBODY):
    """Forget names that were uploaded. Careers that use them keep them."""
    if key in (DEFAULT, REAL) or key not in storage.names(owner).titles():
        raise ValueError("You have no uploaded names called that.")
    storage.names(owner).remove(key)


def apply(season, names):
    """Rename everything in a season."""
    for i, meta in season.teams_meta.items():
        new = names["teams"].get(i)
        if new:
            meta.update(new, full_name=f"{new['name']} {new['mascot']}")
    for i, conf in season.conferences.items():
        new = names["conferences"].get(i)
        if new:
            conf.update(new, tournament_name=tournament(new))
    season.event_names = names.get("events")
    for g in [*(getattr(season, "schedule", None) or []), *getattr(season, "games", [])]:
        if g.get("event"):
            g["event_name"] = event(season, g["event"])["name"]
    season.league_name = names["league"]["short_name"]
    for i, team in getattr(season, "teams", {}).items():
        team.name, team.abbreviation = season.teams_meta[i]["name"], season.teams_meta[i]["abbreviation"]
