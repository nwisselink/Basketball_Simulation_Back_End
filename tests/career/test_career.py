"""Coach mode (Career): play a mini season as one team, recruit, and start the next."""
import pickle

import pytest

from basketball_sim import storage
from basketball_sim.simulation.career import Career, list_careers, slugify
from tests.conftest import MINI_SEASON


@pytest.fixture
def career(isolated_data):
    root, membership = isolated_data
    team = membership["acc"][0]
    return Career("Test Career", team, start_season=MINI_SEASON, seed=11)


def test_slugify():
    assert slugify("My Duke Run!") == "my_duke_run"
    with pytest.raises(ValueError):
        slugify("!!!")


def test_new_career_is_isolated_and_saved(career, isolated_data):
    root, _ = isolated_data
    assert career.store == storage.career("test_career")
    assert career.store.exists() and career.store.has(MINI_SEASON, "season")
    assert [s for s, _ in list_careers()] == ["test_career"]
    assert career.phase == "regular_season"
    s = career.summary()
    assert s["record"] == "0-0" and s["rounds_played"] == 0 and s["rounds_total"] > 0


def test_duplicate_name_needs_overwrite(career, isolated_data):
    _, membership = isolated_data
    with pytest.raises(FileExistsError):
        Career("Test Career", membership["acc"][1], start_season=MINI_SEASON)
    again = Career("Test Career", membership["acc"][1], start_season=MINI_SEASON, overwrite=True)
    assert again.team_id == membership["acc"][1]


def test_unknown_team_rejected(isolated_data):
    with pytest.raises(ValueError):
        Career("Bad", "not_a_team", start_season=MINI_SEASON)


def test_play_until_next_game_returns_user_game(career):
    games = career.play_until_next_game()
    assert len(games) == 1
    g = games[0]
    assert career.team_id in (g["home"], g["away"])
    rows = career.schedule_rows()
    played = [r for r in rows if r["result"]]
    assert len(played) == 1 and played[0]["game_index"] is not None
    box = career.box_score(played[0]["game_index"])
    assert box and {"home", "away"} == set(box["box_score"])
    assert sum(r["GP"] for r in career.roster_rows()) >= 5


def test_roster_shows_who_starts_not_who_finished(career):
    def shown():
        return {r["id"] for r in career.roster_rows() if r["starter"]}

    by_minutes = [r["id"] for r in career.roster_rows()]
    career.team.active_lineup = career.team.roster[-5:]  # the end of the bench finished the last game
    assert shown() == set(by_minutes[:5])
    chosen = by_minutes[1:4] + by_minutes[6:8]
    career.set_rotation(None, chosen)
    career.team.active_lineup = career.team.roster[-5:]
    assert shown() == set(chosen)
    career.team.reset_for_game()  # the next tip-off
    assert {p.id for p in career.team.active_lineup} == set(chosen)
    career.set_rotation(None, chosen[:2])  # the rest of the five by minutes
    assert shown() == set(chosen[:2]) | set([i for i in by_minutes if i not in chosen[:2]][:3])
    career.set_rotation()
    assert shown() == set(by_minutes[:5])


def test_rotation_and_strategy(career):
    rows = career.roster_rows()
    ids = [r["id"] for r in rows]
    with pytest.raises(ValueError):
        career.set_rotation({ids[0]: 30}, [])
    with pytest.raises(ValueError):
        career.set_rotation({i: 20 for i in ids}, ids[:6])
    with pytest.raises(ValueError):
        career.set_rotation({"nobody": 20}, [])

    minutes = {i: (40 if n < 5 else 0) for n, i in enumerate(ids[::-1])}
    starters = ids[::-1][:5]
    career.set_rotation(minutes, starters)
    by_id = {r["id"]: r for r in career.roster_rows()}
    assert all(by_id[i]["minutes_target"] == pytest.approx(40) for i in starters)
    assert career.season.rosters[career.team_id]["rotation"]["starters"] == starters

    career.play_until_next_game()
    box_rows = {r["id"]: r for r in career.roster_rows()}
    assert all(box_rows[i]["GP"] == 1 for i in starters)

    career.set_rotation(None, None)
    assert "rotation" not in career.season.rosters[career.team_id]

    career.set_strategy(pace=0.9, three_point_emphasis=0.2)
    assert career.team.coach["pace"] == 0.9 and career.team.coach["three_point_emphasis"] == 0.2
    with pytest.raises(ValueError):
        career.set_strategy(pace=1.5)


def test_phase_guards(career):
    with pytest.raises(RuntimeError):
        career.play_postseason()
    with pytest.raises(RuntimeError):
        career.begin_offseason()


def test_save_load_round_trip(career):
    career.play_until_next_game()
    loaded = Career.load(career.store)
    assert loaded.summary() == career.summary()
    assert loaded.season.next_round == career.season.next_round
    loaded.play_until_next_game()  # still playable after unpickling
    pickle.dumps(loaded)


def test_full_cycle_with_recruiting(career):
    career.sim_regular_season()
    assert career.phase == "postseason"
    career.play_postseason()
    assert career.phase == "season_complete"
    assert career.history[-1]["user_team"] == career.team_id
    assert career.stats_table("team_seasons")
    assert not career.store.has(MINI_SEASON, "results/games")  # only batch sims write those

    career.begin_offseason()
    assert career.phase == "recruiting"
    assert career.open_spots >= 0
    board = career.recruiting_board(limit=50)
    assert board and all(r["interest"] in {"Favorite", "Strong", "In the mix", "Long shot", "Left your program"}
                         for r in board)
    hs = career.recruiting_board(limit=10, include_transfers=False)
    assert all(r["type"] == "HS" for r in hs)

    with pytest.raises(ValueError):
        career.set_offers(["not_a_recruit"])
    with pytest.raises(ValueError):
        career.set_offers([r["id"] for r in career.recruiting_board()][:career.max_offers + 1])

    eligible = [r for r in board if r["interest"] != "Left your program"]
    want = [r["id"] for r in sorted(eligible, key=lambda r: r["interest_rank"])][:max(1, career.open_spots)]
    career.set_offers(want)
    report = career.finish_offseason()

    assert career.phase == "regular_season"
    assert career.season.season == report["season"] != MINI_SEASON
    roster_ids = {p["id"] for p in career.season.rosters[career.team_id]["players"]}
    assert {s["id"] for s in report["signed"]} <= set(want) & roster_ids
    assert set(report["missed"]) == set(want) - {s["id"] for s in report["signed"]}
    assert len(roster_ids) <= career.season.settings["roster_generation"].get("roster_size", 13) + 2
    # base data folder untouched by the career
    assert not storage.base().has(report["season"], "season")


def test_controlled_team_only_signs_offered(career):
    career.sim_rest_of_season()
    career.begin_offseason()
    kept = {p["id"] for p in career.offseason_state["rosters_next"][career.team_id]["players"]}
    career.set_offers([])
    report = career.finish_offseason()
    assert report["signed"] == []
    new = {p["id"] for p in career.season.rosters[career.team_id]["players"]} - kept
    assert all(str(pid).startswith("w") for pid in new)
    assert report["walk_ons"] == len(new)


def test_live_stats_midseason(career):
    for _ in range(2):
        career.play_until_next_game()
    players = career.live_stats("players")
    mine = [r for r in players if r["team"] == career.team_id and r["GP"]]
    assert len(mine) >= 5 and all(r["PPG"] >= 0 for r in mine)
    assert sum(r["PTS"] for r in mine) == sum(
        (g["home_score"] if g["home"] == career.team_id else g["away_score"])
        for g in career.season.games if career.team_id in (g["home"], g["away"]))
    teams = {r["team"]: r for r in career.live_stats("teams")}
    assert teams[career.team_id]["W"] + teams[career.team_id]["L"] == 2
    assert career.leaders("PTS", n=5)  # min games scales with games played
    with pytest.raises(ValueError):
        career.live_stats("nope")


def test_save_retries_when_file_locked(only_files, career, monkeypatch):
    from pathlib import Path
    real = Path.replace
    calls = {"n": 0}

    def flaky(self, target):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError("locked by OneDrive")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", flaky)
    monkeypatch.setattr("basketball_sim.storage.files.time.sleep", lambda s: None)
    before = career.store.version()
    career.save()
    assert calls["n"] == 3 and career.store.version() != before


def test_overwrite_survives_locked_folders(only_files, career, isolated_data, monkeypatch):
    """OneDrive can refuse to remove folders; overwriting a career must still work."""
    from pathlib import Path
    from basketball_sim.storage import files

    career.sim_regular_season()
    stale = career.store.root / "seasons" / MINI_SEASON / "results"
    stale.mkdir(parents=True, exist_ok=True)
    (stale / "old.json").write_text("{}")

    real_rmdir = Path.rmdir

    def locked_rmdir(self):
        if self.name in ("results", "rosters") or self == career.store.root:
            raise PermissionError("[WinError 5] Access is denied")
        return real_rmdir(self)

    monkeypatch.setattr(Path, "rmdir", locked_rmdir)
    _, membership = isolated_data
    again = Career("Test Career", membership["acc"][2], start_season=MINI_SEASON, overwrite=True)
    assert not (stale / "old.json").exists()
    assert again.phase == "regular_season" and again.summary()["record"] == "0-0"
    assert again.store.exists()
    files.clear_folder(again.store.root / "does_not_exist")  # no error


def test_saves_from_before_the_code_was_split_into_folders():
    """Pickles name the module of every class, and old careers name the old ones."""
    from basketball_sim.simulation.career.saves import MOVED, MOVED_NAMES, read_pickle

    old = {"basketball_sim.simulation.season": "CBBSeason", "basketball_sim.simulation.career": "Career",
           "basketball_sim.simulation.live_game": "LiveGame", "basketball_sim.engine.game_engine": "DataManager"}
    for module, name in old.items():
        found = read_pickle(f"c{module}\n{name}\n.".encode())  # a pickle holding just that class
        assert found.__name__ == name
        assert found.__module__ == MOVED_NAMES.get((module, name), MOVED.get(module))
