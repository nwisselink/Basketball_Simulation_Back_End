"""What only a database does. Run with --postgres (compose.yaml)."""
import psycopg
import pytest

from basketball_sim import storage
from basketball_sim.simulation.career import Career
from basketball_sim.simulation.league import stats_export
from tests.conftest import MINI_SEASON


@pytest.fixture(autouse=True)
def database(postgres, isolated_data):
    if not postgres:
        pytest.skip("needs --postgres")
    with psycopg.connect(postgres, autocommit=True) as db:
        yield db


def count(db, table):
    return db.execute(f"select count(*) from sim.{table}").fetchone()[0]


@pytest.fixture
def career(isolated_data):
    return Career("Mine", isolated_data[1]["acc"][0], start_season=MINI_SEASON, seed=3, auto_recruiting=True)


def test_a_stale_save_is_refused_and_changes_nothing(career):
    other = Career.load(storage.career("mine"))
    career.play_next_round()
    with pytest.raises(storage.Stale):
        other.play_next_round()
    now = Career.load(storage.career("mine"))
    assert now.season.games == career.season.games
    career.play_next_round()  # the one that was in time goes on
    fresh = storage.career("mine")
    with pytest.raises(storage.Stale):
        fresh.write_save(b"never read what is there")


def test_a_replaced_career_can_not_be_saved_over(career, isolated_data):
    Career("Mine", isolated_data[1]["acc"][1], start_season=MINI_SEASON, overwrite=True)
    with pytest.raises(storage.Stale):
        career.play_next_round()
    assert Career.load(storage.career("mine")).team_id == isolated_data[1]["acc"][1]


def test_a_crash_at_the_end_of_a_season_leaves_nothing_behind(career, database, monkeypatch):
    career.sim_regular_season()
    games = count(database, "league_games")
    assert games == len(career.season.games)

    def full(self, data):
        with self._changing() as (db, _):
            db.execute("select 1 / 0")

    with monkeypatch.context() as broken:
        broken.setattr(type(career.store), "write_save", full)
        with pytest.raises(psycopg.Error):
            career.play_postseason()
    assert count(database, "player_seasons") == count(database, "league_seasons") == 0 and count(database, "league_games") == games
    again = Career.load(storage.career("mine"))
    assert again.phase == "postseason"
    again.play_postseason()
    assert count(database, "league_seasons") == 1 and count(database, "league_games") == len(again.season.games)


def test_a_failed_start_keeps_the_old_career(career, isolated_data, monkeypatch):
    with monkeypatch.context() as broken:
        broken.setattr(Career, "_start_weekly", lambda self: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            Career("Mine", isolated_data[1]["acc"][2], start_season=MINI_SEASON, overwrite=True)
    career.play_next_round()
    assert Career.load(storage.career("mine")).team_id == career.team_id


def number(text):
    try:
        return float(text)
    except ValueError:
        return text


def test_an_abandoned_career_lets_go_of_the_database(isolated_data, database):
    store = storage.career("abandoned")
    store.write(MINI_SEASON, "draft", {})
    del store
    database.execute("set lock_timeout = '2s'")
    database.execute("truncate sim.careers cascade")


def test_stats_read_like_the_csvs(career, tmp_path):
    career.sim_rest_of_season()
    tables = stats_export.season_tables(career.season, career.prestige)
    stats_export.record(tmp_path, MINI_SEASON, tables)
    for name in ("player_seasons", "team_seasons", "games", "awards", "player_careers", "team_all_time"):
        rows, want = career.store.table(name), stats_export.read_csv(tmp_path / f"{name}.csv")
        assert len(rows) == len(want) > 0, name

        for a, b in zip(rows, want):
            assert {k: number(v) for k, v in a.items()} == {k: number(v) for k, v in b.items()}, name


def test_deleting_a_career_deletes_all_of_it(career, database):
    career.play_next_round()
    career.store.clear()
    career.store._end(lambda db: db.commit())
    tables = [t for t, in database.execute("select tablename from pg_tables where schemaname = 'sim' and tablename not in ('migrations')")]
    assert len(tables) == 12 and {t: count(database, t) for t in tables} == dict.fromkeys(tables, 0)


def test_migrating_again_changes_nothing(database):
    before = database.execute("select * from sim.migrations").fetchall()
    storage.prepare()
    assert database.execute("select * from sim.migrations").fetchall() == before and before


def test_nobody_else_gets_in(database):
    """Supabase's public roles own nothing here."""
    database.execute("drop role if exists visitor")
    database.execute("create role visitor")
    try:
        assert not database.execute("select has_schema_privilege('visitor', 'sim', 'usage')").fetchone()[0]
        open_tables = database.execute("select relname from pg_class join pg_namespace n on n.oid = relnamespace "
                                       "where nspname = 'sim' and relkind = 'r' and not relrowsecurity").fetchall()
        assert open_tables == []
    finally:
        database.execute("drop role visitor")


def test_owners_do_not_see_each_other():
    me, you = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
    storage.career("one", me).write_save(b"mine")
    assert [s for s, _ in storage.list_careers(me)] == ["one"] and storage.list_careers(you) == [] == storage.list_careers()
    assert not storage.career("one", you).exists()
    storage.career("one", you).write_save(b"yours")
    assert storage.career("one", me).read_save() == b"mine"
    storage.lab(me).write("data", {"files": []})
    storage.names(me).write("mine", {"title": "Mine"})
    assert not storage.lab(you).exists("data") and storage.names(you).titles() == {} and storage.names(me).titles() == {"mine": "Mine"}
    storage.names(you).remove("mine")
    assert storage.names(me).titles() == {"mine": "Mine"}
    storage.names(me).remove("mine")
    assert storage.names(me).titles() == {}


def test_row_level_security_is_on_for_every_table(career, database):
    off = ("select relname from pg_class where relnamespace = 'sim'::regnamespace and relkind in ('r', 'p') and not relrowsecurity")
    assert count(database, "careers") == 1 and database.execute(off).fetchall() == []
    database.execute("drop role if exists sim_test_outsider")
    database.execute("create role sim_test_outsider")
    try:
        database.execute("alter table sim.careers disable row level security")
        database.execute("create table sim.forgotten (id int)")
        storage.postgres.migrate()  # as when the server starts
        assert database.execute(off).fetchall() == []
        # Even somebody who is let into the schema sees nothing and can't add anything
        database.execute("grant usage on schema sim to sim_test_outsider")
        database.execute("grant all on all tables in schema sim to sim_test_outsider")
        database.execute("set role sim_test_outsider")
        assert count(database, "careers") == count(database, "career_saves") == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            database.execute("insert into sim.careers (owner_id, slug) values (gen_random_uuid(), 'x')")
    finally:
        database.execute("reset role")
        database.execute("drop table if exists sim.forgotten")
        database.execute("drop owned by sim_test_outsider")
        database.execute("drop role sim_test_outsider")
