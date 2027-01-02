"""Stores in Postgres (Supabase), used when DATABASE_URL is set. The tables are in migrations/. See __init__.py.

A career's store opens a transaction with the first thing it writes, and write_save commits it. So a season's end is there
completely or not at all, and until then everybody else sees the career as it was. The connection string can be Supabase's
session pooler (IPv4), its transaction pooler or a direct one.
"""
import json
import logging
import os
import zlib
from contextlib import contextmanager
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

import psycopg
from psycopg import sql
from psycopg_pool import ConnectionPool

from basketball_sim.analytics import game_format
from basketball_sim.simulation.league import stats_export
from basketball_sim.storage.files import Stale

SEASONS = 3  # that keep every game of the league
MOST_CONNECTIONS = 8
LOCAL = ("localhost", "127.0.0.1", "::1")
OWN, ROSTERS = "own_season", "rosters"  # kinds of documents nobody else writes
STATS = {  # table: (columns, order)
    "player_seasons": (stats_export.PLAYER_SEASON_COLS, 'season, team collate "C", player_id collate "C"'),
    "team_seasons": (stats_export.TEAM_SEASON_COLS, "season, srs_rank"),
    "games": (stats_export.GAME_COLS, "season, coalesce(date, '9999') collate \"C\", game_id collate \"C\""),
    "awards": (stats_export.AWARD_COLS, "season, place"),
}
IDS = {"player_seasons": ("player_id", "team", "transfer_from"), "team_seasons": ("team",),  # columns with the id of a team in them
       "games": ("game_id", "home", "away", "winner"), "awards": ("player_id", "name", "team")}
_pool, _lock = None, Lock()
log = logging.getLogger("uvicorn.error")


# ---------------------------
# The database
# ---------------------------

def pool():
    global _pool
    url = os.environ["DATABASE_URL"]
    with _lock:
        if _pool is None or _pool.conninfo != url:
            if _pool is not None:
                _pool.close()
            options = {"prepare_threshold": None}  # the transaction pooler can't have prepared statements
            if urlsplit(url).hostname not in LOCAL and "sslmode" not in url:
                options["sslmode"] = "require"
            _pool = ConnectionPool(url, min_size=1, max_size=MOST_CONNECTIONS, kwargs=options, open=True, timeout=30,
                                   check=ConnectionPool.check_connection)
        return _pool


def close():
    global _pool
    with _lock:
        if _pool is not None:
            _pool.close()
            _pool = None


def migrate():
    """Apply the migrations that this database doesn't have yet, all or none of them."""
    with pool().connection() as db:
        db.execute("select pg_advisory_xact_lock(7302211)")  # two servers can start at the same time
        db.execute("create schema if not exists sim")
        db.execute("create table if not exists sim.migrations (name text primary key, applied_at timestamptz not null default now())")
        db.execute("alter table sim.migrations enable row level security")
        done = {name for name, in db.execute("select name from sim.migrations")}
        for path in sorted((Path(__file__).parent / "migrations").glob("*.sql")):
            if path.stem not in done:
                db.execute(path.read_text(encoding="utf-8"))
                db.execute("insert into sim.migrations (name) values (%s)", [path.stem])
        _lock_tables(db)


def _lock_tables(db):
    """Row level security on every table, also one where a migration forgot it or somebody turned it off. Nothing here has policies, so
    it keeps everybody out but the owner of the tables: this server."""
    for table, in db.execute("select relname from pg_class where relnamespace = 'sim'::regnamespace and relkind in ('r', 'p') "
                             "and not relrowsecurity order by relname").fetchall():
        log.warning("Row level security was off for sim.%s. It is on now.", table)
        db.execute(sql.SQL("alter table sim.{} enable row level security").format(sql.Identifier(table)))


def _pack(data):
    return zlib.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6)


def _unpack(blob):
    return json.loads(zlib.decompress(blob))


# ---------------------------
# Careers
# ---------------------------

def list_careers(owner):
    with pool().connection() as db:
        return db.execute("select slug, extract(epoch from saved_at)::float8 from sim.careers join sim.career_saves on career_id = id "
                          "where owner_id = %s order by saved_at desc", [owner]).fetchall()


class PostgresCareer:
    def __init__(self, owner, slug):
        self.owner, self.slug = owner, slug
        self._id = self._revision = None  # of the career as it was read or written here
        self._writing = None  # the connection with the open transaction
        self._tables = {}  # stats tables that were read, until they change

    def __eq__(self, other):
        return type(self) is type(other) and (self.owner, self.slug) == (other.owner, other.slug)

    def __hash__(self):
        return hash((self.owner, self.slug))

    def __str__(self):
        return f"{self.slug} (database)"

    # -----------------------
    # Reading and writing
    # -----------------------
    @contextmanager
    def _reading(self):
        if self._writing:
            yield self._writing
        else:
            with pool().connection() as db:
                yield db

    @contextmanager
    def _changing(self):
        """The connection of the open transaction, and the career's id. Anything that goes wrong undoes all of it."""
        try:
            if self._writing is None:
                self._writing = pool().getconn()
            db = self._writing
            if self._find(db) is None:
                self._id, = db.execute("insert into sim.careers (owner_id, slug) values (%s, %s) returning id", [self.owner, self.slug]).fetchone()
            yield db, self._id
        except psycopg.errors.ForeignKeyViolation as e:
            self.rollback()
            raise Stale() from e
        except BaseException:
            self.rollback()
            raise

    def _find(self, db):
        if self._id is None:
            found = db.execute("select id from sim.careers where owner_id = %s and slug = %s", [self.owner, self.slug]).fetchone()
            self._id = found and found[0]
        return self._id

    def _end(self, finish):
        db, self._writing = self._writing, None
        try:
            finish(db)
        finally:
            pool().putconn(db)  # which closes a broken one

    def rollback(self):
        if self._writing is not None:
            self._id, self._tables = None, {}
            try:
                self._end(lambda db: db.rollback())
            except psycopg.Error:
                pass  # the connection is gone, and what it had not committed with it

    def __del__(self):
        if getattr(self, "_writing", None) is not None:
            self.rollback()

    def _rows(self, query, *values):
        with self._reading() as db:
            career = self._find(db)
            return [] if career is None else db.execute(query, [career, *values]).fetchall()

    # -----------------------
    # The career
    # -----------------------
    def version(self):
        with self._reading() as db:
            found = db.execute("select id, revision from sim.careers join sim.career_saves on career_id = id where owner_id = %s and slug = %s",
                               [self.owner, self.slug]).fetchone()
        if not found:
            raise FileNotFoundError(f"There is no career called {self.slug!r}.")
        return found

    def exists(self):
        try:
            return bool(self.version())
        except FileNotFoundError:
            return False

    def clear(self):
        with self._changing() as (db, career):
            db.execute("delete from sim.careers where id = %s", [career])
        self._id, self._revision, self._tables = None, None, {}

    def delete(self):
        """clear, at once."""
        self.clear()
        self._end(lambda db: db.commit())

    def read_save(self):
        with self._reading() as db:
            found = db.execute("select id, revision, data from sim.careers join sim.career_saves on career_id = id "
                               "where owner_id = %s and slug = %s", [self.owner, self.slug], binary=True).fetchone()
        if not found:
            raise FileNotFoundError(f"There is no career called {self.slug!r}.")
        self._id, self._revision, data = found
        self._tables = {}
        return zlib.decompress(data)

    def write_save(self, data):
        blob = zlib.compress(data, 3)
        with self._changing() as (db, career):
            if self._revision is None:
                saved = db.execute("insert into sim.career_saves (career_id, revision, data) values (%s, 1, %s) on conflict do nothing "
                                   "returning revision", [career, blob]).fetchone()
            else:
                saved = db.execute("update sim.career_saves set data = %s, revision = revision + 1, saved_at = now() "
                                   "where career_id = %s and revision = %s returning revision", [blob, career, self._revision]).fetchone()
            if not saved:
                raise Stale()
        try:
            self._end(lambda db: db.commit())
        except BaseException:
            self._id, self._tables = None, {}
            raise
        self._revision, = saved

    def convert(self, rename, convert):
        """Other team ids in everything but the save itself. See league/old_ids.py."""
        with self._changing() as (db, career):
            for season, kind, data in db.execute("select season, kind, data from sim.season_documents where career_id = %s", [career]).fetchall():
                db.execute("update sim.season_documents set data = %s where career_id = %s and season = %s and kind = %s",
                           [_pack(convert(_unpack(data))), career, season, kind])
            for season, data in db.execute("select season, data from sim.league_seasons where career_id = %s", [career]).fetchall():
                db.execute("update sim.league_seasons set data = %s where career_id = %s and season = %s", [_pack(convert(_unpack(data))), career, season])
            games = db.execute("select season, place, home, away, data from sim.league_games where career_id = %s", [career]).fetchall()
            db.cursor().executemany("update sim.league_games set home = %s, away = %s, data = %s where career_id = %s and season = %s and place = %s", [
                (rename(home), rename(away), game_format.rename(data, rename), career, season, place) for season, place, home, away, data in games])
            for table, columns in IDS.items():
                for column in columns:
                    names = {"table": sql.Identifier("sim", table), "column": sql.Identifier(column)}
                    found = [x for x, in db.execute(sql.SQL("select distinct {column} from {table} where career_id = %s and {column} is not null").format(
                        **names), [career])]
                    changed = [(x, rename(x)) for x in found if rename(x) != x]
                    if changed:
                        db.execute(sql.SQL("update {table} set {column} = new from unnest(%s::text[], %s::text[]) as changed(old, new) "
                                           "where career_id = %s and {column} = old").format(**names), [*map(list, zip(*changed)), career])
        self._tables = {}

    # -----------------------
    # Seasons
    # -----------------------
    def has(self, season, name):
        return bool(self._rows("select 1 from sim.season_documents where career_id = %s and season = %s and kind = %s", season, name))

    def _document(self, season, name):
        found = self._rows("select data from sim.season_documents where career_id = %s and season = %s and kind = %s", season, name)
        return _unpack(found[0][0]) if found else None

    def read(self, season, name):
        data = self._document(season, name)
        if data is None:
            raise FileNotFoundError(f"{self.slug} has no {name} for {season}.")
        return data

    def write(self, season, name, data):
        with self._changing() as (db, career):
            db.execute("insert into sim.season_documents values (%s, %s, %s, %s) on conflict (career_id, season, kind) "
                       "do update set data = excluded.data", [career, season, name, _pack(data)])

    def membership(self, season):
        return self.read(season, "conferences")["conferences"]

    def rosters(self, season):
        return self._document(season, ROSTERS) or {}

    def write_rosters(self, season, rosters):
        self.write(season, ROSTERS, {**self.rosters(season), **rosters})

    def own_seasons(self):
        return {s: _unpack(data) for s, data in self._rows(
            'select season, data from sim.season_documents where career_id = %s and kind = %s order by season collate "C"', OWN)}

    def write_own_season(self, season, entry):
        self.write(season, OWN, entry)

    # -----------------------
    # Stats
    # -----------------------
    def table(self, name):
        if name not in self._tables:
            if name == "player_careers":
                rows = stats_export.player_careers(self.table("player_seasons"))
            elif name == "team_all_time":
                rows = stats_export.team_history(self.table("team_seasons"))
            else:
                columns, order = STATS[name]
                found = self._rows(sql.SQL("select {} from {} where career_id = %s order by {}").format(
                    _names(columns), sql.Identifier("sim", name), sql.SQL(order)))
                rows = stats_export.as_text([dict(zip(columns, r)) for r in found], columns)
            self._tables[name] = rows
        return [dict(r) for r in self._tables[name]]

    def record_stats(self, season, tables):
        with self._changing() as (db, career):
            for name, (columns, _) in STATS.items():
                place = ["place"] if name == "awards" else []
                table = sql.Identifier("sim", name)
                db.execute(sql.SQL("delete from {} where career_id = %s and season = %s").format(table), [career, season])
                with db.cursor().copy(sql.SQL("copy {} (career_id, {}) from stdin").format(table, _names([*place, *columns]))) as copy:
                    for i, r in enumerate(tables[name]):
                        copy.write_row([career, *([i] if place else []), *(r.get(c) for c in columns)])
        self._tables = {}

    def drop_stats_from(self, season):
        with self._changing() as (db, career):
            for name in STATS:
                db.execute(sql.SQL("delete from {} where career_id = %s and season >= %s").format(sql.Identifier("sim", name)), [career, season])
        self._tables = {}

    # -----------------------
    # Games
    # -----------------------
    def add_games(self, season, rows):
        with self._changing() as (db, career):
            db.cursor().executemany(
                "insert into sim.league_games values (%s, %s, %s, %s, %s, %s, %s) on conflict (career_id, season, place) do update "
                "set home = excluded.home, away = excluded.away, data = excluded.data, paths = excluded.paths", [(career, season, *r) for r in rows])
        return True

    def finish_games(self, season, summary, own):
        with self._changing() as (db, career):
            db.execute("insert into sim.league_seasons values (%s, %s, %s) on conflict (career_id, season) do update set data = excluded.data",
                       [career, season, _pack(summary)])
            db.execute("update sim.league_games set paths = null where career_id = %s and season = %s and home <> %s and away <> %s "
                       "and paths is not null", [career, season, own, own])
            old = [s for s, in db.execute("select season from sim.league_seasons where career_id = %s order by season desc offset %s", [career, SEASONS])]
            for table in ("league_games", "league_seasons"):
                db.execute(sql.SQL("delete from {} where career_id = %s and season = any(%s)").format(sql.Identifier("sim", table)), [career, old])
        return True

    def team_games(self, season, team):
        return {i: game_format.unpack(data, paths) for i, data, paths in self._rows(
            "select place, data, paths from sim.league_games where career_id = %s and season = %s and (home = %s or away = %s) order by place",
            season, team, team)}

    def finished_seasons(self):
        return {s: _unpack(data) for s, data in self._rows("select season, data from sim.league_seasons where career_id = %s order by season")}


def _names(columns):
    return sql.SQL(", ").join(sql.Identifier(c.lower()) for c in columns)


# ---------------------------
# What people uploaded
# ---------------------------

class PostgresLab:
    def __init__(self, owner):
        self.owner = owner

    def _one(self, what, slug):
        with pool().connection() as db:
            found = db.execute(sql.SQL("select {} from sim.lab_datasets where owner_id = %s and slug = %s").format(sql.SQL(what)), [self.owner, slug]).fetchone()
        if not found:
            raise LookupError("There is no such dataset.")
        return found[0]

    def every(self):
        with pool().connection() as db:
            return db.execute("select slug, info from sim.lab_datasets where owner_id = %s", [self.owner]).fetchall()

    def size(self):
        """Bytes, of all datasets together."""
        with pool().connection() as db:
            return db.execute("select coalesce(sum(length(data)), 0)::bigint from sim.lab_files join sim.lab_datasets on dataset_id = id "
                              "where owner_id = %s", [self.owner]).fetchone()[0]

    def exists(self, slug):
        try:
            return bool(self._one("id", slug))
        except LookupError:
            return False

    def info(self, slug):
        return self._one("info", slug)

    def version(self, slug):
        return self._one("array[id, revision]", slug)

    def write(self, slug, info):
        with pool().connection() as db:
            db.execute("insert into sim.lab_datasets (owner_id, slug, info) values (%s, %s, %s) on conflict (owner_id, slug) do update "
                       "set info = excluded.info, revision = lab_datasets.revision + 1", [self.owner, slug, json.dumps(info, ensure_ascii=False)])

    def delete(self, slug):
        dataset = self._one("id", slug)
        with pool().connection() as db:
            db.execute("delete from sim.lab_datasets where id = %s", [dataset])

    def read_file(self, slug, file_id):
        dataset = self._one("id", slug)
        with pool().connection() as db:
            found = db.execute("select data from sim.lab_files where dataset_id = %s and file_id = %s", [dataset, file_id], binary=True).fetchone()
        if not found:
            raise LookupError("There is no such file in this dataset.")
        return zlib.decompress(found[0])

    def write_file(self, slug, file_id, data):
        dataset = self._one("id", slug)
        with pool().connection() as db:
            db.execute("insert into sim.lab_files values (%s, %s, %s) on conflict (dataset_id, file_id) do update set data = excluded.data",
                       [dataset, file_id, zlib.compress(data, 6)])

    def remove_file(self, slug, file_id):
        dataset = self._one("id", slug)
        with pool().connection() as db:
            db.execute("delete from sim.lab_files where dataset_id = %s and file_id = %s", [dataset, file_id])


class PostgresNames:
    def __init__(self, owner):
        self.owner = owner

    def titles(self):
        with pool().connection() as db:
            return dict(db.execute("select key, coalesce(data->>'title', key) from sim.league_names where owner_id = %s", [self.owner]).fetchall())

    def read(self, key):
        with pool().connection() as db:
            found = db.execute("select data from sim.league_names where owner_id = %s and key = %s", [self.owner, key]).fetchone()
        return found and found[0]

    def write(self, key, data):
        with pool().connection() as db:
            db.execute("insert into sim.league_names values (%s, %s, %s) on conflict (owner_id, key) do update set data = excluded.data",
                       [self.owner, key, json.dumps(data, ensure_ascii=False)])

    def remove(self, key):
        with pool().connection() as db:
            db.execute("delete from sim.league_names where owner_id = %s and key = %s", [self.owner, key])
