"""Teams have made-up ids. Careers and name files from before that still work."""
import json
import pickle
from pathlib import Path

import pytest

from basketball_sim import storage
from basketball_sim.analytics import game_format
from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.career import Career
from basketball_sim.simulation.league import names as league_names
from basketball_sim.simulation.league import old_ids
from tests.conftest import MINI_SEASON

PACKAGE = Path(__file__).parents[2] / "name_packs" / "real_teams.json"


def forget():
    old_ids._known.cache_clear()
    old_ids.rename.cache_clear()


@pytest.fixture
def backwards(monkeypatch):
    """Runs something with the ids the other way around, to make what somebody had before."""
    def run(work):
        now = dl.load_old_ids()
        with monkeypatch.context() as m:
            m.setattr(dl, "load_old_ids", lambda: {**now, **{k: {new: old for old, new in now[k].items()} for k in ("teams", "pro_teams")}})
            forget()
            try:
                return work()
            finally:
                forget()
    forget()
    yield run
    forget()


def test_every_team_has_a_new_id():
    teams, old = {t["id"] for t in dl.load_cbb_teams()}, dl.load_old_ids()["teams"]
    assert set(old.values()) == teams and len(old) == 365 and not teams & set(old)


def test_new_names_stay():
    for i, t in dl.load_default_names()["teams"].items():
        for text in (i, f"coach_{i}", f"{t['name']} Head Coach"):
            assert old_ids.rename(text) == text


@pytest.mark.parametrize("before, after", [
    ("duke", "durham"), ("coach_duke", "coach_durham"), ("duke_2025_01", "durham_2025_01"), ("w2026_duke_3", "w2026_durham_3"),
    ("2025-11-03_duke_at_north_carolina", "2025-11-03_durham_at_chapel_hill"), ("Duke Head Coach", "Durham Head Coach"),
    ("The Boston Celtics take the Durham SF.", "The Boston Lanterns take the Durham SF."), ("2026 NBA Draft", "2026 Pro Basketball Draft"),
    ("Duke", "Duke"), ("dukes", "dukes"), ("r2026_0001", "r2026_0001"), ("Price, Gavin", "Price, Gavin"), ("durham", "durham"), ("acc", "acc")])
def test_what_changes(before, after):
    assert old_ids.rename(before) == after == old_ids.rename(after)


def test_a_pickle_only_gets_other_texts():
    data = {"duke": [1.5, None, "x" * 300, b"duke"], ("kansas", 2): {"duke", "é"}, "long": list(range(70000))}
    for protocol in (4, 5):
        now = pickle.loads(old_ids.convert_pickle(pickle.dumps(data, protocol)))
        assert now == {"durham": data["duke"], ("lawrence", 2): {"durham", "é"}, "long": data["long"]}


def everything(store):
    return {
        "documents": {k: store.read(MINI_SEASON, k) for k in ("season", "conferences", "programs")}, "rosters": store.rosters(MINI_SEASON),
        "tables": {k: store.table(k) for k in ("player_seasons", "team_seasons", "games", "awards", "player_careers", "team_all_time")},
        "own": store.own_seasons(), "finished": store.finished_seasons(),
        "games": {t: store.team_games(MINI_SEASON, t) for t in store.read(MINI_SEASON, "programs")["prestige"]}}


def test_a_career_from_before(isolated_data, backwards):
    made = Career("duke", isolated_data[1]["acc"][0], start_season=MINI_SEASON, seed=4, auto_recruiting=True)  # a name that looks like an id
    made.sim_regular_season()
    made.play_postseason()
    made.begin_offseason()
    store = storage.career("duke")
    want, save = everything(store), store.read_save()

    def older():
        store.convert(old_ids.rename, old_ids.convert)
        store.write_save(old_ids.convert_pickle(save))
    backwards(older)
    assert everything(storage.career("duke")) != want

    c = Career.load(storage.career("duke"))
    assert everything(storage.career("duke")) == want
    assert (c.name, c.slug, c.team_id) == ("duke", "duke", made.team_id)
    assert c.season.srs == made.season.srs and c.season.rosters == made.season.rosters and c.drafts == made.drafts and c.names == made.names
    c.finish_offseason()
    again = storage.career("duke")
    version = again.version()
    Career.load(again)
    assert again.version() == version  # only once


def test_a_packed_game_keeps_everything_else():
    game = {"anything": [1, {"duke": "duke_2025_01"}]}
    assert game_format.unpack(game_format.rename(game_format.pack_json(game), old_ids.rename)) == {"anything": [1, {"durham": "durham_2025_01"}]}


def test_a_file_with_names_from_before(isolated_data, backwards):
    new = json.loads(PACKAGE.read_text("utf-8"))
    old = backwards(lambda: {**new, "teams": {old_ids.rename(t): v for t, v in new["teams"].items()}})
    assert "duke" in old["teams"] and league_names.check(old) == league_names.check(new)
