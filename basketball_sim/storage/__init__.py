"""Where leagues and careers are kept. Nothing else reads or writes a career's data.

    base()            the league in data/cbb: the starting season, and what batch sims write
    career(slug)      one career, whether it exists or not
    list_careers()    [(slug, when it was saved)], newest first

    lab(), names()    datasets for the Analytics Lab and team names that were uploaded
    prepare(), close()  when a server starts and stops

What the first two return is called a store. There are two kinds: files (files.py) in SAVES_DIR or data/cbb, and Postgres
(postgres.py) when DATABASE_URL is set. base() is always files. Everything belongs to an owner, the id of a user;
without a login (backend/auth.py) that is EVERYBODY. A store keeps, for a league:

    has, read, write(season, name)      documents of a season: "season", "conferences", "programs", "draft"...
    membership(season)                  {conference: [team ids]}
    rosters, write_rosters(season)      {team id: roster}
    table(name)                         rows of a stats table (stats_export.py); every value is text, "" if there is none
    record_stats, drop_stats_from       a season's rows in all of them, and none from a season on
    add_games, finish_games             the log of every game (analytics/game_format.py)
    team_games, finished_seasons        and what the Analytics Lab reads of it
    own_seasons, write_own_season       the program's finished seasons, as the lab wants them (analytics/dynasty.py)

and for a career also:

    exists, clear, delete               clear forgets everything about it, at the next write_save. delete does it now
    read_save, write_save               the career itself, as bytes
    version()                           changes whenever it is saved
    rollback()                          forget what was written since the last save, after something went wrong

What was written can be read back at once, but it only has to survive a crash after the next write_save. So a career always
writes its save last, and in the database it is all one transaction. write_save raises Stale when the career was saved by
somebody else since this store read it. Files don't notice that.
"""
import os
import uuid

from basketball_sim.entities import data_loader as dl
from basketball_sim.storage.files import EVERYBODY, CareerFiles, Files, LabFiles, NamesFiles, Stale

__all__ = ["EVERYBODY", "Stale", "base", "career", "close", "lab", "list_careers", "names", "prepare"]


def base():
    return Files(dl.CBB_DIR)


def _database():
    """The module, if careers are in Postgres. Only then is psycopg needed."""
    if not os.environ.get("DATABASE_URL"):
        return None
    from basketball_sim.storage import postgres
    return postgres


def prepare():
    if db := _database():
        db.migrate()


def close():
    if db := _database():
        db.close()


def _folder(owner, what):
    """Files of somebody who logged in are in users/<his id>."""
    if owner == EVERYBODY:
        return dl.saves_dir() / what
    return dl.saves_dir() / "users" / str(uuid.UUID(owner)) / what


def career(slug, owner=EVERYBODY):
    db = _database()
    return db.PostgresCareer(owner, slug) if db else CareerFiles(_folder(owner, "careers") / slug, owner)


def lab(owner=EVERYBODY):
    db = _database()
    return db.PostgresLab(owner) if db else LabFiles(_folder(owner, "lab"))


def names(owner=EVERYBODY):
    db = _database()
    return db.PostgresNames(owner) if db else NamesFiles(_folder(owner, "league_names"))


def list_careers(owner=EVERYBODY):
    if db := _database():
        return db.list_careers(owner)
    found = [(p.parent.name, p.stat().st_mtime) for p in _folder(owner, "careers").glob("*/career.pkl")]
    return sorted(found, key=lambda x: -x[1])
