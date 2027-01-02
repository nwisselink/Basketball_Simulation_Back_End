"""Stores in a folder: seasons/<season>/, stats/, and for a career also analytics/ and career.pkl. See __init__.py."""
import csv
import json
import re
import shutil
import time
from pathlib import Path

from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.league import cbb_rosters, stats_export
from basketball_sim.storage import game_log

EVERYBODY = "00000000-0000-0000-0000-000000000000"  # the owner without a login


class Stale(Exception):
    """Somebody else saved the career since it was read. What was going to be saved is gone."""

    def __init__(self):
        super().__init__("This career was changed somewhere else at the same time. Try again.")


class Files:
    def __init__(self, root):
        self.root = Path(root)

    def __eq__(self, other):
        return type(self) is type(other) and self.root == other.root

    def __hash__(self):
        return hash(self.root)

    def __str__(self):
        return str(self.root)

    # -----------------------
    # Seasons
    # -----------------------
    def _document(self, season, name):
        return self.root / "seasons" / season / f"{name}.json"

    def has(self, season, name):
        return self._document(season, name).exists()

    def read(self, season, name):
        return dl._read(self._document(season, name))

    def write(self, season, name, data):
        dl.write_json(self._document(season, name), data)

    def membership(self, season):
        return self.read(season, "conferences")["conferences"]

    def _rosters(self, season):
        return self.root / "seasons" / season / "rosters"

    def rosters(self, season):
        return {t: dl._read(path) for t, path in cbb_rosters.roster_files(self._rosters(season)).items()}

    def write_rosters(self, season, rosters):
        cbb_rosters.save_rosters(rosters, self._rosters(season), self.membership(season))

    # -----------------------
    # Stats
    # -----------------------
    def table(self, name):
        return stats_export.read_csv(self.root / "stats" / f"{name}.csv")

    def record_stats(self, season, tables):
        stats_export.record(self.root / "stats", season, tables)

    def drop_stats_from(self, season):
        stats_export.drop_seasons_from(self.root / "stats", season)

    # -----------------------
    # Games
    # -----------------------
    def _log(self):
        return self.root / "analytics" / "league.db"

    def add_games(self, season, rows):
        """rows: [(place in CBBSeason.games, home, away, data, paths)]. A game played again replaces the old one.
        False if the file is locked: keep the rows and try again later."""
        return game_log.add(self._log(), season, rows)

    def finish_games(self, season, summary, own):
        """summary: what the lab needs to know about the finished season. own: the program, whose games keep the ball's paths."""
        return game_log.finish(self._log(), season, summary, own)

    def team_games(self, season, team):
        """{place: result} of one team."""
        return game_log.team_games(self._log(), season, team)

    def finished_seasons(self):
        """{season: summary}, of the last few."""
        return game_log.summaries(self._log())

    def own_seasons(self):
        return {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in sorted((self.root / "analytics").glob("*.json"))}

    def write_own_season(self, season, entry):
        folder = self.root / "analytics"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{season}.json").write_text(json.dumps(entry, separators=(",", ":")), encoding="utf-8")


class CareerFiles(Files):
    def __init__(self, root, owner=EVERYBODY):
        super().__init__(root)
        self.owner = owner

    @property
    def _save(self):
        return self.root / "career.pkl"

    def __str__(self):
        return str(self._save)

    def exists(self):
        return self._save.exists()

    def clear(self):
        clear_folder(self.root)

    def delete(self):
        self.clear()

    def rollback(self):
        """Files are written at once. The next try writes them again."""

    def version(self):
        s = self._save.stat()
        return s.st_mtime_ns, s.st_size

    def convert(self, rename, convert):
        """Other team ids in everything but the save itself. See league/old_ids.py."""
        for path in [*(self.root / "seasons").rglob("*.json"), *(self.root / "analytics").glob("*.json")]:
            old = dl._read(path)
            new = path.with_name(f"{rename(path.stem)}.json")
            if new != path or convert(old) != old:
                dl.write_json(new, convert(old))
            if new != path:
                _retry(path.unlink)
        for path in (self.root / "stats").glob("*.csv"):
            with open(path, newline="", encoding="utf-8") as f:
                rows = [["|".join(map(rename, x.split("|"))) for x in row] for row in csv.reader(f)]  # a player's teams: a|b
            with open(path, "w", newline="", encoding="utf-8") as f:
                csv.writer(f).writerows(rows)
        if not game_log.rename(self._log(), rename):
            raise RuntimeError("This career's games can't be opened right now. Try again in a moment.")

    def read_save(self):
        return self._save.read_bytes()

    def write_save(self, data):
        """All or nothing. Retries the final rename because OneDrive or antivirus can hold career.pkl open for a moment on Windows."""
        self.root.mkdir(parents=True, exist_ok=True)
        new = self._save.with_suffix(".tmp")
        new.write_bytes(data)
        _retry(new.replace, self._save)


class LabFiles:
    """One folder for each dataset: info.json and its files."""

    def __init__(self, root):
        self.root = Path(root)

    def _folder(self, slug):
        found = self.root / slug
        if not re.fullmatch(r"[a-z0-9_]+", slug) or not (found / "info.json").exists():
            raise LookupError("There is no such dataset.")
        return found

    def every(self):
        return [(p.parent.name, json.loads(p.read_text(encoding="utf-8"))) for p in self.root.glob("*/info.json")]

    def size(self):
        """Bytes, of all datasets together."""
        return sum(p.stat().st_size for p in self.root.glob("*/*") if p.is_file() and p.stem != "info")

    def exists(self, slug):
        return (self.root / slug).exists()

    def info(self, slug):
        return json.loads((self._folder(slug) / "info.json").read_text(encoding="utf-8"))

    def version(self, slug):
        return (self._folder(slug) / "info.json").stat().st_mtime_ns

    def write(self, slug, info):
        path = self.root / slug / "info.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        new = path.with_suffix(".new")
        new.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
        new.replace(path)

    def delete(self, slug):
        shutil.rmtree(self._folder(slug))

    def read_file(self, slug, file_id):
        return (self._folder(slug) / file_id).read_bytes()

    def write_file(self, slug, file_id, data):
        (self._folder(slug) / file_id).write_bytes(data)

    def remove_file(self, slug, file_id):
        (self._folder(slug) / file_id).unlink(missing_ok=True)


class NamesFiles:
    def __init__(self, root):
        self.root = Path(root)

    def titles(self):
        found = {}
        for path in self.root.glob("*.json"):
            try:
                found[path.stem] = str(dl._read(path).get("title") or path.stem)
            except (ValueError, AttributeError):
                continue  # not a names file
        return found

    def read(self, key):
        path = self.root / f"{key}.json"
        return dl._read(path) if re.fullmatch(r"[a-z0-9_]+", key) and path.exists() else None

    def write(self, key, data):
        dl.write_json(self.root / f"{key}.json", data)

    def remove(self, key):
        if re.fullmatch(r"[a-z0-9_]+", key):
            (self.root / f"{key}.json").unlink(missing_ok=True)


def _retry(fn, *args, attempts=20):
    """Run fn, retrying on PermissionError (OneDrive / antivirus / indexer locks on Windows)."""
    for attempt in range(attempts):
        try:
            return fn(*args)
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


def clear_folder(path):
    """Delete everything under path. Files are removed (with retries); folders that
    OneDrive is holding open are left in place empty instead of failing, since an empty
    folder is harmless and gets reused."""
    path = Path(path)
    if not path.exists():
        return
    for f in sorted(path.rglob("*"), key=lambda x: -len(x.parts)):
        if f.is_dir():
            try:
                f.rmdir()
            except OSError:
                pass
        else:
            try:
                f.chmod(0o666)
            except OSError:
                pass
            _retry(f.unlink)
    try:
        path.rmdir()
    except OSError:
        pass
