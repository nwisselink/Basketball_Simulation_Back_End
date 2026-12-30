"""Uploaded datasets, kept by storage.lab(). owner: whose they are. Nothing here touches a career. Each has files, and info about them:

    info        {"name", "made", "files": [{"id", "name", "kind", "columns" {field: heading}, "options", "headings", "numeric", "rows", "sample"}]}
    <id>        a table (CSV) the way reading.py understood it, or a dynasty (JSON) exported from a career
"""
import io
import re
import time
import uuid
from pathlib import Path

import pandas as pd

from basketball_sim import storage
from basketball_sim.analytics import dynasty
from basketball_sim.analytics.uploads import convert, formats, reading

SAMPLE = 5
MOST_FILES = 40


def info(slug, owner=storage.EVERYBODY):
    return storage.lab(owner).info(slug)


def _save(slug, data, owner=storage.EVERYBODY):
    storage.lab(owner).write(slug, data)
    return data


def _name(text):
    name = " ".join(str(text).split())[:80]
    if not name:
        raise ValueError("Give the dataset a name.")
    return name


def every(owner=storage.EVERYBODY):
    """[(slug, info)], newest first."""
    return sorted(storage.lab(owner).every(), key=lambda x: -x[1]["made"])


def create(name, owner=storage.EVERYBODY):
    name = _name(name)
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "data"
    slug, n = base, 1
    while storage.lab(owner).exists(slug):
        n += 1
        slug = f"{base}_{n}"
    _save(slug, {"name": name, "made": time.time(), "files": []}, owner)
    return slug


def rename(slug, name, owner=storage.EVERYBODY):
    return _save(slug, {**info(slug, owner), "name": _name(name)}, owner)


def delete(slug, owner=storage.EVERYBODY):
    storage.lab(owner).delete(slug)


# ---------------------------
# Files
# ---------------------------

def needs(f):
    """What has to be chosen before a file can be used, in words."""
    if f["kind"] == "dynasty":
        return []
    if f["kind"] is None:
        return ["what kind of file this is"]
    kind, have, options = formats.KINDS[f["kind"]], set(f["columns"]), f["options"]
    out = [kind["fields"][k][0] for k in kind["needs"] if k not in have and not (k == "team" and options.get("team"))]
    if f["kind"] in ("team_box", "player_box") and not have & {"date", "game"}:
        out.append("Date or game id")
    if f["kind"] in ("plays", "possessions") and not have & {"date", "game"}:
        out.append("Date or game id")
    if f["kind"] == "team_box" and not have & {"opponent", "game"}:
        out.append("Opponent")
    if f["kind"] == "shots" and not have & {"x", "distance", "value"}:
        out.append("Shot location, distance or worth")
    return out


def add(slug, raw, name="", owner=storage.EVERYBODY):
    """Put a file in a dataset and guess what it is."""
    data = info(slug, owner)
    if len(data["files"]) >= MOST_FILES:
        raise ValueError(f"A dataset holds up to {MOST_FILES} files.")
    name = Path(name.replace("\\", "/")).name[:120] or "file"
    table, whole = reading.read(raw, name)
    if (whole and data["files"]) or any(f["kind"] == "dynasty" for f in data["files"]):
        raise ValueError("A dynasty file is a whole dataset. Put it in a new one.")
    f = {"id": uuid.uuid4().hex[:12], "name": name, "options": {}, "columns": {}}
    if whole:
        f.update(kind="dynasty", rows=sum(len(s["games"]) for s in whole["seasons"]), headings=[], numeric=[], sample=[])
        raw = dynasty.export(whole)
    else:
        numbers = sorted(reading.numeric(table))
        kind = formats.guess(list(table.columns), numbers)
        f.update(kind=kind, rows=len(table), headings=list(table.columns), numeric=numbers,
                 columns=formats.match(kind, table.columns, numbers) if kind else {},
                 sample=table.head(SAMPLE).fillna("").to_dict("records"))
        raw = table.to_csv(index=False).encode("utf-8")
    storage.lab(owner).write_file(slug, f["id"], raw)
    data["files"].append(f)
    _save(slug, data, owner)
    return f


def _file(data, file_id):
    found = next((f for f in data["files"] if f["id"] == file_id), None)
    if not found:
        raise LookupError("There is no such file in this dataset.")
    return found


def change(slug, file_id, kind=None, columns=None, options=None, owner=storage.EVERYBODY):
    """kind: another kind of file, which guesses the columns again unless they are given too."""
    data = info(slug, owner)
    f = _file(data, file_id)
    if f["kind"] == "dynasty":
        raise ValueError("There is nothing to choose for a dynasty file.")
    if kind and kind != f["kind"]:
        if kind not in formats.KINDS:
            raise ValueError("Pick a kind of file from the list.")
        f.update(kind=kind, columns=formats.match(kind, f["headings"], f["numeric"]))
    if columns is not None and f["kind"]:
        known = formats.KINDS[f["kind"]]["fields"]
        for field, heading in columns.items():
            if field not in known or heading and heading not in f["headings"]:
                raise ValueError(f"There is no column called {heading or field!r}.")
        f["columns"] = {k: v for k, v in columns.items() if v}
    if options is not None:
        if options.get("court", "auto") not in formats.COURTS:
            raise ValueError("Pick how shot locations are measured from the list.")
        f["options"] = {k: str(v).strip()[:80] for k, v in options.items() if k in ("team", "season", "court") and str(v or "").strip()}
    _save(slug, data, owner)
    return f


def remove(slug, file_id, owner=storage.EVERYBODY):
    data = info(slug, owner)
    f = _file(data, file_id)
    data["files"].remove(f)
    _save(slug, data, owner)
    storage.lab(owner).remove_file(slug, f["id"])
    return data


def stamp(slug, owner=storage.EVERYBODY):
    """Changes when the dataset does."""
    return slug, storage.lab(owner).version(slug)


def open_data(slug, owner=storage.EVERYBODY):
    """dynasty.Source of a dataset, see convert.source."""
    data = info(slug, owner)
    ready = [f for f in data["files"] if not needs(f)]
    if not ready:
        raise ValueError("Add a file with games first." if not data["files"] else "Choose what is still missing for the files below first.")
    files = []
    for f in ready:
        raw = storage.lab(owner).read_file(slug, f["id"])
        if f["kind"] == "dynasty":
            files.append({"kind": "dynasty", "dynasty": dynasty.parse(raw)})
            continue
        table = pd.read_csv(io.BytesIO(raw), dtype=str, usecols=lambda h, f=f: h in _used(f), low_memory=False)
        files.append({**f, "table": table})
    if all(f["kind"] == "teams" for f in files):
        raise ValueError("Add a file with games too. This one only has team names.")
    return convert.source(files)


def _used(f):
    used = set(f["columns"].values())
    if f["kind"] == "games":
        for side in ("home", "away"):
            used |= set(formats.side_stats(side, f["headings"], f["numeric"]).values())
    if f["kind"] == "team_box":
        used |= set(formats.side_stats("opp", f["headings"], f["numeric"]).values())
    return used
