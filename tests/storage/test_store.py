"""What every store has to do (basketball_sim/storage/__init__.py)."""
import pytest

from basketball_sim import storage
from basketball_sim.analytics import game_format

S = "2030-31"
CONFERENCES = {"conferences": {"acc": ["durham", "fort_hill"]}}
RESULT = {"box_score": {}, "team_stats": {}, "possession_log": []}


@pytest.fixture
def store(isolated_data):
    store = storage.career("one")
    yield store
    store.rollback()


def test_a_career_that_does_not_exist(store):
    assert not store.exists() and storage.list_careers() == []
    assert not store.has(S, "season") and store.rosters(S) == {} and store.table("games") == []
    assert store.team_games(S, "durham") == {} == store.finished_seasons() == store.own_seasons()
    store.clear()  # nothing to do


def test_saves_and_versions(store):
    store.write_save(b"first")
    before = store.version()
    assert store.exists() and store.read_save() == b"first" and store.version() == before
    store.write_save(b"second one")
    assert store.read_save() == b"second one" and store.version() != before
    storage.career("two").write_save(b"x")
    assert {slug for slug, _ in storage.list_careers()} == {"one", "two"}
    assert store == storage.career("one") != storage.career("two")
    store.clear()
    assert not store.exists()
    store.write_save(b"started over")
    assert storage.career("one").read_save() == b"started over"


def test_documents_and_rosters(store):
    store.write(S, "conferences", CONFERENCES)
    assert store.has(S, "conferences") and store.membership(S) == CONFERENCES["conferences"] and not store.has("2031-32", "conferences")
    store.write_rosters(S, {"durham": {"players": [1]}, "fort_hill": {"players": [2]}})
    store.write_rosters(S, {"durham": {"players": [3]}})  # the others stay
    assert store.rosters(S) == {"durham": {"players": [3]}, "fort_hill": {"players": [2]}}
    store.write_own_season(S, {"season": S, "games": []})
    assert store.own_seasons() == {S: {"season": S, "games": []}}
    assert not storage.career("two").has(S, "conferences")


def row(i, home, away, paths=None):
    return i, home, away, game_format.pack(RESULT)[0], paths


def test_games(store):
    assert store.add_games(S, [row(0, "durham", "fort_hill"), row(1, "fort_hill", "wake")])
    assert store.add_games(S, [row(1, "fort_hill", "wake")])  # played again
    assert store.team_games(S, "durham") == {0: RESULT} and sorted(store.team_games(S, "fort_hill")) == [0, 1]
    assert store.team_games(S, "nobody") == {} == store.team_games("2031-32", "durham")


def test_only_the_last_three_seasons_keep_every_game(store):
    for year in range(2030, 2035):
        season = f"{year}-{year - 1999}"
        assert store.add_games(season, [row(0, "durham", "fort_hill")]) and store.finish_games(season, {"players": {}}, own="durham")
    assert sorted(store.finished_seasons()) == ["2032-33", "2033-34", "2034-35"]
    assert store.team_games(S, "durham") == {} and store.team_games("2034-35", "fort_hill") == {0: RESULT}


def test_a_finished_season_keeps_only_our_paths(store, team_factory):
    import random

    from basketball_sim.engine.advanced import AdvancedGame
    game = AdvancedGame(team_factory(name="A", spread=8), team_factory(name="B", spread=8), rng=random.Random(1))
    game.track = True
    blobs = game_format.pack(game.run())
    store.add_games(S, [(0, "durham", "fort_hill", *blobs), (1, "fort_hill", "wake", *blobs), (2, "wake", "durham", *blobs)])

    def paths(team):
        return {i: any(p["detail"]["paths"] for p in g["possession_log"] if p.get("detail")) for i, g in store.team_games(S, team).items()}

    assert paths("fort_hill") == {0: True, 1: True}
    store.finish_games(S, {}, own="durham")
    assert paths("fort_hill") == {0: True, 1: False} and paths("durham") == {0: True, 2: True}


def test_other_data_stays_out_of_the_starting_season(store):
    store.write(S, "season", {"season": "changed"})
    assert storage.base().read(S, "season")["season"] == S
