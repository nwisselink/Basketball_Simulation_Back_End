"""Coach mode (Career): play a mini season as one team, recruit, and start the next."""
import os
import pickle
import subprocess
import sys
from pathlib import Path

import pytest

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
    assert career.root == root / "careers" / "test_career"
    assert career.save_path.exists()
    assert (career.root / "seasons" / MINI_SEASON / "season.json").exists()
    assert not (root / "seasons" / MINI_SEASON / "schedule.json").exists()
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
    loaded = Career.load(career.save_path)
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
    assert (career.root / "history.json").exists()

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
    assert not (career.root.parent.parent / "seasons" / report["season"]).exists()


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


@pytest.mark.slow
def test_dashboard_smoke(isolated_data, monkeypatch):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    _, membership = isolated_data
    at = AppTest.from_file(str(Path(__file__).resolve().parents[2] / "app" / "dashboard.py"), default_timeout=120)
    at.run()
    assert not at.exception
    assert any("College Basketball Coach" in t.value for t in at.title)

    next(b for b in at.selectbox if b.label == "Starting season").select(MINI_SEASON).run()
    at.text_input[0].input("Smoke").run()
    next(b for b in at.button if b.label == "Start career").click().run()
    assert not at.exception
    assert "career" in at.session_state

    def press(label):
        next(b for b in at.button if label in b.label).click().run()
        assert not at.exception, label

    press("Coach next game")
    assert at.session_state["page"] == "Live Game" and at.session_state["career"].live
    press("Next possession")
    press("Timeout")
    next(r for r in at.radio if r.label == "Defense").set_value("Press").run()
    live = at.session_state["career"].live
    assert live.tactics["defense"] == "Press" and live.timeouts[live.user] == 3
    out = live.team.get_lineup()[0].id
    bench = [r["id"] for r in live.player_rows(live.user) if not r["on"]]
    for pid, on in ((out, False), (bench[0], True)):
        next(x for x in at.checkbox if str(x.key).endswith(f"_{pid}")).set_value(on).run()
    press("Sub")
    assert bench[0] in {p.id for p in at.session_state["career"].live.team.get_lineup()}
    press("Next stoppage")
    at.sidebar.radio[0].set_value("Home").run()
    press("Back to the game")
    press("Auto-play")
    press("Pause")
    press("Sim to end")
    press("Record the result")
    assert at.session_state["page"] == "Home" and at.session_state["career"].games_played() == 1

    next(b for b in at.button if "Play next game" in b.label).click().run()
    assert not at.exception
    c = at.session_state["career"]
    assert any(r["result"] for r in c.schedule_rows())

    def visit_all():
        for page in list(at.sidebar.radio[0].options)[1:] + ["Home"]:
            at.sidebar.radio[0].set_value(page).run()
            assert not at.exception, page

    visit_all()
    at.sidebar.radio[0].set_value("Teams").run()
    picker = next(x for x in at.selectbox if x.label == "Team")
    other = next(o for o in picker.options if o != c.team_name(c.team_id))
    picker.set_value(next(t for t in c.season.teams if c.team_name(t) == other)).run()
    assert not at.exception and any("neutral floor" in m.value for m in at.markdown)
    at.sidebar.radio[0].set_value("Analytics Lab").run()
    for size in (2, 1):
        next(x for x in at.selectbox if x.label == "Group").set_value(size).run()
        assert not at.exception
    # Difficulty: a level, the sliders, and one team on top
    at.sidebar.radio[0].set_value("Settings").run()
    next(r for r in at.radio if r.label == "CPU difficulty").set_value("Hard").run()
    next(s for s in at.slider if s.label.startswith("Recruiting, all")).set_value(40).run()
    press("Apply difficulty")
    c = at.session_state["career"]
    assert c.opponents.level == "Hard" and c.opponents.base == {"power": 2.0, "recruiting": 40, "planning": 3}
    rival = next(t for t in c.season.teams if t != c.team_id)
    next(s for s in at.selectbox if s.label == "Conference or team").set_value(rival).run()
    next(s for s in at.slider if s.label == "Extra team power").set_value(6.0).run()
    press("Set for")
    assert at.session_state["career"].opponents.power(rival) == 8.0
    at.sidebar.radio[0].set_value("League News").run()
    next(t for t in at.toggle if t.label == "Only my team").set_value(True).run()
    assert not at.exception
    # Turn everything on: three classes and manual NIL
    at.sidebar.radio[0].set_value("Settings").run()
    next(r for r in at.radio if r.label == "Complexity").set_value("Advanced").run()
    press("Apply")
    c = at.session_state["career"]
    assert c.preset == "Advanced"
    # Training: harder practice, saved with the table, and back to the staff's plan
    at.sidebar.radio[0].set_value("Player Development").run()
    next(r for r in at.radio if r.label == "Practice during the season").set_value("Hard").run()
    press("Save training plan")
    assert at.session_state["career"].training["intensity"] == "Hard"
    press("Ask the staff")
    assert at.session_state["career"].training is None
    # The advanced engine: a playbook, a live game with it, and its tab in the lab
    at.sidebar.radio[0].set_value("Roster & Strategy").run()
    next(s for s in at.selectbox if s.label == "Offense").set_value("Triangle").run()
    press("Apply playbook")
    assert at.session_state["career"].scheme()["play"] == "Triangle"
    at.sidebar.radio[0].set_value("Gameplan").run()
    press("Ask the assistants")
    c = at.session_state["career"]
    opponent = c.upcoming_opponents()[0][0]
    assert c.gameplan(opponent) == c.suggest_gameplan(opponent)[0]
    next(s for s in at.selectbox if s.label == "Tempo").set_value("Slow").run()
    press("Save gameplan")
    assert at.session_state["career"].gameplan(opponent)["scheme"]["tempo"] == "Slow"
    at.sidebar.radio[0].set_value("Home").run()
    press("Coach next game")
    assert at.session_state["career"].live.tactics["tempo"] == "Slow"
    next(s for s in at.selectbox if s.label == "Run").set_value("Horns").run()
    next(s for s in at.selectbox if s.label == "Guarding the pick").set_value("Blitz").run()
    live = at.session_state["career"].live
    assert not at.exception and live.tactics["play"] == "Horns" and live.tactics["coverage"] == "Blitz"
    press("Sim to end")
    press("Record the result")
    at.sidebar.radio[0].set_value("Analytics Lab").run()
    assert not at.exception and any(s.label == "Player" for s in at.selectbox)
    next(r for r in at.radio if r.key == "lab_play_side").set_value("Your defense").run()
    assert not at.exception
    for side, shows in (("Your offense", ("Your players", "Their defenders")), ("Your defense", ("The ball", "Their players"))):
        next(r for r in at.radio if r.key == "lab_floor_side").set_value(side).run()
        for show in shows:
            next(s for s in at.selectbox if s.label == "Show").set_value(show).run()
            assert not at.exception
        for label in ("Lineup", "Player"):
            for box in [s for s in at.selectbox if s.label == label and "lab_floor" in s.key]:
                box.select_index(1).run()
                assert not at.exception
    picker = next(s for s in at.selectbox if s.label == "Team")
    picker.set_value(opponent).run()  # the lab for another team
    assert not at.exception and any("You're studying" in i.value for i in at.info)
    assert any(m.label == "Net" for m in at.metric)
    next(s for s in at.selectbox if s.label == "Team").set_value(c.team_id).run()
    monkeypatch.setattr("app.lab.opponents.PLAN_GAMES", 3)
    prep = next(s for s in at.selectbox if s.label == "Prepare for").value
    press("Save gameplan")
    press("times with each plan")
    assert at.session_state["lab_tested"][0] == prep and "No plan" in at.session_state["lab_tested"][2]
    visit_all()
    at.sidebar.radio[0].set_value("Recruiting").run()
    next(r for r in at.radio if r.label == "Class").set_value(2).run()
    assert not at.exception
    press("Ask the assistants")
    press("Clear plan")
    at.sidebar.radio[0].set_value("NIL").run()
    press("Save deals")
    at.sidebar.radio[0].set_value("Settings").run()
    next(r for r in at.radio if r.label == "Complexity").set_value("Custom").run()
    next(s for s in at.selectbox if s.label == "NIL").set_value("auto").run()
    next(s for s in at.selectbox if s.label == "How far ahead you recruit").set_value(1).run()
    press("Apply")
    assert at.session_state["career"].options == {"auto_recruiting": False, "nil": "auto", "future_classes": 1,
                                                    "engine": "mine", "development": "manual", "play_calling": "simple"}
    at.sidebar.radio[0].set_value("Recruiting").run()
    next(b for b in at.button if "Ask the assistants" in b.label).click().run()
    plan = dict(at.session_state["career"].recruits.plan)
    assert plan
    next(b for b in at.button if b.label == "Save plan").click().run()
    assert not at.exception and at.session_state["career"].recruits.plan == plan
    next(t for t in at.toggle if t.label == "Automatic recruiting").set_value(True).run()
    assert not at.exception and at.session_state["career"].auto_recruiting
    at.sidebar.radio[0].set_value("Home").run()

    next(b for b in at.button if "Sim rest of regular season" in b.label).click().run()
    next(b for b in at.button if "Play next day" in b.label).click().run()
    visit_all()
    next(b for b in at.button if "Selection Sunday" in b.label).click().run()
    visit_all()
    next(b for b in at.button if "Sim rest of postseason" in b.label).click().run()
    assert at.session_state["career"].phase == "season_complete"
    visit_all()
    next(b for b in at.button if "Start the offseason" in b.label).click().run()
    assert not at.exception
    assert at.session_state["career"].phase == "recruiting"
    at.sidebar.radio[0].set_value("Recruiting").run()
    assert not at.exception
    offers = set(at.session_state["career"].offers)
    next(b for b in at.button if b.label == "Save offers").click().run()
    assert not at.exception and at.session_state["career"].offers == offers
    next(b for b in at.button if "Signing day" in b.label).click().run()
    assert not at.exception
    assert at.session_state["career"].phase == "regular_season"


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


def test_save_retries_when_file_locked(career, monkeypatch):
    from pathlib import Path
    real = Path.replace
    calls = {"n": 0}

    def flaky(self, target):
        calls["n"] += 1
        if calls["n"] < 3:
            raise PermissionError("locked by OneDrive")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", flaky)
    monkeypatch.setattr("basketball_sim.simulation.career.saves.time.sleep", lambda s: None)
    assert career.save() == career.save_path
    assert calls["n"] == 3


def test_overwrite_survives_locked_folders(career, isolated_data, monkeypatch):
    """OneDrive can refuse to remove folders; overwriting a career must still work."""
    from pathlib import Path
    from basketball_sim.simulation import career as career_mod

    career.sim_regular_season()
    stale = career.root / "seasons" / MINI_SEASON / "results"
    stale.mkdir(parents=True, exist_ok=True)
    (stale / "old.json").write_text("{}")

    real_rmdir = Path.rmdir

    def locked_rmdir(self):
        if self.name in ("results", "rosters") or self == career.root:
            raise PermissionError("[WinError 5] Access is denied")
        return real_rmdir(self)

    monkeypatch.setattr(Path, "rmdir", locked_rmdir)
    _, membership = isolated_data
    again = Career("Test Career", membership["acc"][2], start_season=MINI_SEASON, overwrite=True)
    assert not (stale / "old.json").exists()
    assert again.phase == "regular_season" and again.summary()["record"] == "0-0"
    assert again.save_path.exists()
    career_mod.clear_folder(again.root / "does_not_exist")  # no error


def test_saves_from_before_the_code_was_split_into_folders(tmp_path):
    """Pickles name the module of every class, and old careers name the old ones."""
    from basketball_sim.simulation.career.saves import MOVED, MOVED_NAMES, read_pickle

    old = {"basketball_sim.simulation.season": "CBBSeason", "basketball_sim.simulation.career": "Career",
           "basketball_sim.simulation.live_game": "LiveGame", "basketball_sim.engine.game_engine": "DataManager"}
    for module, name in old.items():
        path = tmp_path / "career.pkl"
        path.write_bytes(f"c{module}\n{name}\n.".encode())  # a pickle holding just that class
        found = read_pickle(path)
        assert found.__name__ == name
        assert found.__module__ == MOVED_NAMES.get((module, name), MOVED.get(module))


def test_first_load_of_the_dashboard_only_draws_the_dashboard():
    """In a new process, because a page drawn by an import only shows up the first time."""
    root = Path(__file__).resolve().parents[2]
    code = ("from streamlit.testing.v1 import AppTest\n"
            "at = AppTest.from_file('app/dashboard.py', default_timeout=60).run()\n"
            "assert not at.exception\n"
            "print([t.value for t in at.title])")
    out = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True, encoding="utf-8",
                         env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert out.returncode == 0, out.stderr
    assert "Lab" not in out.stdout and out.stdout.count("'") == 2, out.stdout
