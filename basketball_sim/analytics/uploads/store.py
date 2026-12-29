"""Datasets on disk, one folder each in data/cbb/lab: info.json and the uploaded tables. Nothing here touches a career.

    info.json   {"name", "made", "files": [{"id", "name", "kind", "columns" {field: heading}, "options", "headings", "numeric", "rows", "sample"}]}
    <id>.csv    a table the way reading.py understood it, or <id>.json, a dynasty exported from a career
"""
import json
import re
import shutil
import time
import uuid
from pathlib import Path

import pandas as pd

from basketball_sim.analytics import dynasty
from basketball_sim.analytics.uploads import convert, formats, reading
from basketball_sim.entities import data_loader as dl

SAMPLE = 5
MOST_FILES = 40


def root():
    return dl.saves_dir() / "lab"


def folder(slug):
    found = root() / slug
    if not re.fullmatch(r"[a-z0-9_]+", slug) or not (found / "info.json").exists():
        raise LookupError("There is no such dataset.")
    return found


def info(slug):
    return json.loads((folder(slug) / "info.json").read_text(encoding="utf-8"))


def _save(slug, data):
    path = root() / slug / "info.json"
    new = path.with_suffix(".new")
    new.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    new.replace(path)
    return data


def _name(text):
    name = " ".join(str(text).split())[:80]
    if not name:
        raise ValueError("Give the dataset a name.")
    return name


def every():
    """[(slug, info)], newest first."""
    found = [(p.parent.name, json.loads(p.read_text(encoding="utf-8"))) for p in root().glob("*/info.json")]
    return sorted(found, key=lambda x: -x[1]["made"])


def create(name):
    name = _name(name)
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "data"
    slug, n = base, 1
    while (root() / slug).exists():
        n += 1
        slug = f"{base}_{n}"
    (root() / slug).mkdir(parents=True)
    _save(slug, {"name": name, "made": time.time(), "files": []})
    return slug


def rename(slug, name):
    return _save(slug, {**info(slug), "name": _name(name)})


def delete(slug):
    shutil.rmtree(folder(slug))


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


def add(slug, raw, name=""):
    """Put a file in a dataset and guess what it is."""
    data = info(slug)
    if len(data["files"]) >= MOST_FILES:
        raise ValueError(f"A dataset holds up to {MOST_FILES} files.")
    name = Path(name.replace("\\", "/")).name[:120] or "file"
    table, whole = reading.read(raw, name)
    if (whole and data["files"]) or any(f["kind"] == "dynasty" for f in data["files"]):
        raise ValueError("A dynasty file is a whole dataset. Put it in a new one.")
    f = {"id": uuid.uuid4().hex[:12], "name": name, "options": {}, "columns": {}}
    if whole:
        f.update(kind="dynasty", rows=sum(len(s["games"]) for s in whole["seasons"]), headings=[], numeric=[], sample=[])
        (root() / slug / f"{f['id']}.json").write_bytes(dynasty.export(whole))
    else:
        numbers = sorted(reading.numeric(table))
        kind = formats.guess(list(table.columns), numbers)
        f.update(kind=kind, rows=len(table), headings=list(table.columns), numeric=numbers,
                 columns=formats.match(kind, table.columns, numbers) if kind else {},
                 sample=table.head(SAMPLE).fillna("").to_dict("records"))
        table.to_csv(root() / slug / f"{f['id']}.csv", index=False, encoding="utf-8")
    data["files"].append(f)
    _save(slug, data)
    return f


def _file(data, file_id):
    found = next((f for f in data["files"] if f["id"] == file_id), None)
    if not found:
        raise LookupError("There is no such file in this dataset.")
    return found


def change(slug, file_id, kind=None, columns=None, options=None):
    """kind: another kind of file, which guesses the columns again unless they are given too."""
    data = info(slug)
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
    _save(slug, data)
    return f


def remove(slug, file_id):
    data = info(slug)
    f = _file(data, file_id)
    data["files"].remove(f)
    _save(slug, data)
    for path in (root() / slug).glob(f"{f['id']}.*"):
        path.unlink()
    return data


def stamp(slug):
    """Changes when the dataset does."""
    return slug, (folder(slug) / "info.json").stat().st_mtime_ns


def open_data(slug):
    """dynasty.Source of a dataset, see convert.source."""
    data, where = info(slug), folder(slug)
    ready = [f for f in data["files"] if not needs(f)]
    if not ready:
        raise ValueError("Add a file with games first." if not data["files"] else "Choose what is still missing for the files below first.")
    files = []
    for f in ready:
        if f["kind"] == "dynasty":
            files.append({"kind": "dynasty", "dynasty": dynasty.parse((where / f"{f['id']}.json").read_bytes())})
            continue
        table = pd.read_csv(where / f"{f['id']}.csv", dtype=str, usecols=lambda h, f=f: h in _used(f), low_memory=False)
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
