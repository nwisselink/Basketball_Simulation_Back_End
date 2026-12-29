"""Every game of a career's league, so the Analytics Lab can study any team.

<career>/analytics/league.db is a small SQLite file with one row per game: the box score and the
possession log, compressed. It is only read a team at a time, and the career itself stays small.
A finished season also gets a summary row with the names and team lines the lab needs later. Only
the last SEASONS seasons are kept: with the advanced engine for every game one takes about 70 MB.
"""
import json
import sqlite3
import zlib
from contextlib import closing
from pathlib import Path

SEASONS = 3
KEEP = ("box_score", "team_stats", "possession_log")


def pack(data):
    return zlib.compress(json.dumps(data, separators=(",", ":")).encode("utf-8"), 6)


def unpack(blob):
    return json.loads(zlib.decompress(blob))


def row(index, home, away, result):
    """One game, ready for write(). index: its place in CBBSeason.games."""
    return index, home, away, pack({k: result[k] for k in KEEP if k in result})


def _path(root):
    return Path(root) / "analytics" / "league.db"


def write(root, season, rows=(), summary=None):
    """Add games (a game played again replaces the old one). Returns False if the file is locked:
    keep the rows and try again later."""
    path = _path(root)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=5)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS games (season TEXT, id INTEGER, home TEXT, away TEXT, data BLOB, "
                       "PRIMARY KEY (season, id)) WITHOUT ROWID")
            db.execute("CREATE TABLE IF NOT EXISTS seasons (season TEXT PRIMARY KEY, data BLOB)")
            db.executemany("INSERT OR REPLACE INTO games VALUES (?, ?, ?, ?, ?)", [(season, *r) for r in rows])
            if summary is not None:
                db.execute("INSERT OR REPLACE INTO seasons VALUES (?, ?)", (season, pack(summary)))
                old = [s for s, in db.execute("SELECT season FROM seasons ORDER BY season DESC")][SEASONS:]
                for table in ("games", "seasons"):
                    db.executemany(f"DELETE FROM {table} WHERE season = ?", [(s,) for s in old])
        return True
    except (sqlite3.Error, OSError):
        return False


def _read(root, query, values=()):
    path = _path(root)
    if not path.exists():
        return []
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)) as db:
        return db.execute(query, values).fetchall()


def team_games(root, season, team):
    """{index: result} for one team."""
    return {i: unpack(blob) for i, blob in _read(
        root, "SELECT id, data FROM games WHERE season = ? AND (home = ? OR away = ?)", (season, team, team))}


def summaries(root):
    """{season: summary} of the finished seasons."""
    return {s: unpack(blob) for s, blob in _read(root, "SELECT season, data FROM seasons")}
