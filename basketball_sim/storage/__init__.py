"""Where leagues and careers are kept. Nothing else reads or writes a career's data.

    base()            the league in data/cbb: the starting season, and what batch sims write
    career(slug)      one career, whether it exists or not
    list_careers()    [(slug, when it was saved)], newest first

What they return is called a store. Files (files.py) is the only kind so far; docs/supabase_migration.md has the plan for one in
Postgres. A store keeps, for a league:

    has, read, write(season, name)      documents of a season: "season", "conferences", "programs", "draft"...
    membership(season)                  {conference: [team ids]}
    rosters, write_rosters(season)      {team id: roster}
    table(name)                         rows of a stats table (stats_export.py); every value is text, "" if there is none
    record_stats, drop_stats_from       a season's rows in all of them, and none from a season on
    add_games, finish_games             the log of every game (analytics/game_format.py)
    team_games, finished_seasons        and what the Analytics Lab reads of it
    own_seasons, write_own_season       the program's finished seasons, as the lab wants them (analytics/dynasty.py)

and for a career also:

    exists, clear                       clear forgets everything about it
    read_save, write_save               the career itself, as bytes
    version()                           changes whenever it is saved

What was written can be read back at once, but it only has to survive a crash after the next write_save. So a career always
writes its save last, and a store in a database can make one transaction of it all.
"""
from basketball_sim.entities import data_loader as dl
from basketball_sim.storage.files import CareerFiles, Files


def base():
    return Files(dl.CBB_DIR)


def _careers():
    return dl.saves_dir() / "careers"


def career(slug):
    return CareerFiles(_careers() / slug)


def list_careers():
    found = [(p.parent.name, p.stat().st_mtime) for p in _careers().glob("*/career.pkl")]
    return sorted(found, key=lambda x: -x[1])
