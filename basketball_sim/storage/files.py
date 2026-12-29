"""Stores in a folder: seasons/<season>/, stats/, and for a career also analytics/ and career.pkl. See __init__.py."""
import json
import time
from pathlib import Path

from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.league import cbb_rosters, stats_export
from basketball_sim.storage import game_log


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
    @property
    def _save(self):
        return self.root / "career.pkl"

    def __str__(self):
        return str(self._save)

    def exists(self):
        return self._save.exists()

    def clear(self):
        clear_folder(self.root)

    def version(self):
        s = self._save.stat()
        return s.st_mtime_ns, s.st_size

    def read_save(self):
        return self._save.read_bytes()

    def write_save(self, data):
        """All or nothing. Retries the final rename because OneDrive or antivirus can hold career.pkl open for a moment on Windows."""
        self.root.mkdir(parents=True, exist_ok=True)
        new = self._save.with_suffix(".tmp")
        new.write_bytes(data)
        _retry(new.replace, self._save)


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
