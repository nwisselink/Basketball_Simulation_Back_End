"""Every game of a career's league, so the Analytics Lab can study any team.

<career>/analytics/league.db is a small SQLite file with one row per game (analytics/game_format.py), read a team at a time, so the
career itself stays small. A finished season also gets a summary row with the names and team lines the lab needs later, and only the
program's own games keep the ball's paths. Only the last SEASONS seasons are kept.
"""
import sqlite3
from contextlib import closing

from basketball_sim.analytics import game_format

SEASONS = 3


def _write(path, work):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, timeout=5)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS league_games (season TEXT, id INTEGER, home TEXT, away TEXT, data BLOB, paths BLOB, "
                       "PRIMARY KEY (season, id))")
            db.execute("CREATE TABLE IF NOT EXISTS league_seasons (season TEXT PRIMARY KEY, data BLOB)")
            work(db)
        return True
    except (sqlite3.Error, OSError):
        return False


def add(path, season, rows):
    return _write(path, lambda db: db.executemany("INSERT OR REPLACE INTO league_games VALUES (?, ?, ?, ?, ?, ?)", [(season, *r) for r in rows]))


def finish(path, season, summary, own):
    def work(db):
        db.execute("INSERT OR REPLACE INTO league_seasons VALUES (?, ?)", (season, game_format.pack_json(summary)))
        db.execute("UPDATE league_games SET paths = NULL WHERE season = ? AND home <> ? AND away <> ?", (season, own, own))
        old = [s for s, in db.execute("SELECT season FROM league_seasons ORDER BY season DESC")][SEASONS:]
        for table in ("league_games", "league_seasons"):
            db.executemany(f"DELETE FROM {table} WHERE season = ?", [(s,) for s in old])
    return _write(path, work)


def rename(path, change):
    """Other ids in every game and summary. True if there is no file, False if it is locked."""
    def work(db):
        db.executemany("UPDATE league_games SET home = ?, away = ?, data = ? WHERE season = ? AND id = ?", [
            (change(home), change(away), game_format.rename(data, change), season, i)
            for season, i, home, away, data in db.execute("SELECT season, id, home, away, data FROM league_games").fetchall()])
        db.executemany("UPDATE league_seasons SET data = ? WHERE season = ?", [
            (game_format.rename(data, change), season) for season, data in db.execute("SELECT season, data FROM league_seasons").fetchall()])
    return not path.exists() or _write(path, work)


def _read(path, query, values=()):
    if not path.exists():
        return []
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=5)) as db:
        return db.execute(query, values).fetchall()


def team_games(path, season, team):
    return {i: game_format.unpack(data, paths) for i, data, paths in _read(
        path, "SELECT id, data, paths FROM league_games WHERE season = ? AND (home = ? OR away = ?)", (season, team, team))}


def summaries(path):
    return {s: game_format.unpack_json(blob) for s, blob in _read(path, "SELECT season, data FROM league_seasons")}
