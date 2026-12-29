"""Analytics Lab: possession logs, dynasty import and the numbers built on them."""
import copy
import json
import random

import pytest

from basketball_sim.analytics import dynasty, lab
from basketball_sim.engine.game_engine import Game
from basketball_sim.simulation.career import Career
from tests.conftest import MINI_SEASON


def test_tracking_adds_up_and_changes_nothing(team_factory):
    results = []
    for track in (False, True):
        a, b = team_factory(name="A", spread=8), team_factory(name="B", spread=8)
        for t in (a, b):
            for i, p in enumerate(t.roster):
                p.id = f"{t.name}{i}"
        g = Game(a, b, rng=random.Random(4))
        g.track = track
        results.append(g.run())
    plain, tracked = results
    log = tracked.pop("possession_log")
    assert json.dumps([plain["final"], plain["periods"]]) == json.dumps([tracked["final"], tracked["periods"]])
    assert [r["PTS"] for r in plain["box_score"]["home"]] == [r["PTS"] for r in tracked["box_score"]["home"]]
    for side in ("home", "away"):
        mine = [p for p in log if p["offense"] == side]
        stats = tracked["team_stats"][side]
        shots = [s for p in mine for s in p["shots"]]
        assert sum(p["points"] for p in mine) == stats["PTS"]
        assert len(shots) == stats["FGA"] and sum(s[1] > 0 for s in shots) == stats["FGM"]
        assert sum(s[0] == "three" for s in shots) == stats["3PA"]
        assert sum(p["end"] == "turnover" for p in mine) == stats["TOV"]
        assert sum(p["orebs"] for p in mine) == stats["OREB"]
    assert all(len(set(p["home"])) == 5 == len(set(p["away"])) and p["end"] for p in log)


@pytest.fixture
def career(isolated_data):
    _, membership = isolated_data
    c = Career("Lab", membership["acc"][0], start_season=MINI_SEASON, seed=2, auto_recruiting=True)
    c.play_until_next_game()
    return c


def test_import_a_dynasty(career):
    live = career.start_live_game()
    live.advance("end")
    career.finish_live_game()
    d = dynasty.from_career(career)
    assert len(lab.tracked(d["seasons"])) == 2  # one simmed, one coached
    career.sim_rest_of_season()
    career.begin_offseason()
    career.finish_offseason()
    career.play_until_next_game()

    before = career.save_path.read_bytes()
    d = dynasty.load_folder(career.root)
    assert career.save_path.read_bytes() == before
    assert [s["season"] for s in d["seasons"]] == [MINI_SEASON, career.season.season]
    games = d["seasons"][0]["games"]
    assert len(lab.tracked(d["seasons"])) == len(games) + 1
    for g in games:
        for off, points in ((1, g["us"]), (0, g["them"])):
            assert sum(p[2] for p in g["possessions"] if p[0] == off) == points
        assert {i for ids in g["lineups"] for i in ids} <= set(d["seasons"][0]["players"])
    assert dynasty.parse(dynasty.export(d)) == json.loads(json.dumps(d))
    assert dynasty.find_careers(career.root.parent) == [career.root] == dynasty.find_careers(career.root)

    # Without the lab's own files, finished seasons still come back from the stats
    for f in (career.root / "analytics").glob("*.json"):
        f.unlink()
    old = dynasty.load_folder(career.root)["seasons"][0]
    assert [(g["opponent"], g["us"], g["them"]) for g in old["games"]] == \
        [(g["opponent"], g["us"], g["them"]) for g in sorted(games, key=lambda g: 0)] or \
        sorted((g["opponent"], g["us"]) for g in old["games"]) == sorted((g["opponent"], g["us"]) for g in games)
    assert not lab.tracked([old]) and lab.by_style([old], career.team_id)

    b = lab.breakdown(d["seasons"])
    for side in ("us", "them"):
        assert sum(e["share"] for e in b[side]["ends"].values()) == pytest.approx(1)
        # Every shot is in the chart, and all points are somewhere
        assert all(b[side]["chances"][k]["count"] == z["attempts"] for k, z in b[side]["zones"].items())
        assert all(z["points"] <= b[side]["chances"][k]["points"] < z["points"] + 0.3 for k, z in b[side]["zones"].items())
        assert sum(x["count"] * x["points"] for x in b[side]["chances"].values()) == \
            pytest.approx(b[side]["points"] * b[side]["possessions"])
    assert sum(r["share"] for r in lab.finishers(d["seasons"])) == pytest.approx(1)
    rows = lab.projections(d["seasons"][0], career.team_id)
    assert len(rows) == len(career.season.teams) - 1 and rows[0]["win"] >= rows[-1]["win"]


def test_bad_files_are_refused(career, tmp_path):
    good = dynasty.from_career(career)
    broken = copy.deepcopy(good)
    broken["seasons"][0]["games"][0]["possessions"][0] = [1, 2]
    for raw in (b"hello", b"[]", b'{"schema": "other"}', dynasty.export(broken)):
        with pytest.raises(ValueError):
            dynasty.parse(raw)
    with pytest.raises(ValueError):
        dynasty.load_folder(tmp_path)
    assert dynasty.find_careers(tmp_path / "nope") == []


def test_a_rebounded_miss_still_counts_as_a_miss():
    miss, make = ["three", 0, "a"], ["three", 3, "a"]
    log = [[1, 0, 3, "three", "a", 0, 1, 20, [make]], [1, 0, 0, "three", "a", 0, 1, 20, [miss]],
           [1, 0, 2, "rim", "b", 1, 1, 20, [miss, ["rim", 2, "b"]]],
           [1, 0, 0, "turnover", "b", 1, 1, 20, [miss]],
           [1, 0, 4, "three", "a", 0, 1, 20, [make]],                # and-one
           [1, 0, 1, "free_throws", "b", 1, 1, 20, [miss]],
           [1, 0, 1, "three", "a", 1, 1, 20, [miss]]]                # a free throw, a rebound, a miss
    three = lab.breakdown([{"games": [{"possessions": log}]}])["us"]["chances"]
    assert (three["three"]["count"], three["three"]["points"]) == (7, 1.0)
    assert (three["free_throws"]["count"], three["free_throws"]["points"]) == (2, 1.0)
    assert (three["rim"]["count"], three["turnover"]["count"]) == (1, 1)


def fake_dynasty(edge, n_games=30, seed=1):
    """Six players; possessions with "a" on the floor are worth `edge` more points."""
    rng = random.Random(seed)
    lineups = [["a", "b", "c", "d", "e"], ["b", "c", "d", "e", "f"]]
    games = [{"date": None, "type": "conference", "opponent": "opp", "site": "N", "us": 1, "them": 0, "lineups": lineups,
              "possessions": [[off, i, 2 if rng.random() < 0.5 + (edge / 2 if off and i == 0 else 0) else 0, "mid",
                               "b" if off else None, 0, 1, 20, []]
                              for _ in range(35) for off in (0, 1) for i in (0, 1)]} for _ in range(n_games)]
    return [{"season": "x", "games": games, "teams": {"opp": {"SRS": 0.0}},
             "players": {p: {"name": p.upper()} for p in "abcdef"}}]


def test_lineup_verdicts():
    good = next(r for r in lab.lineups(fake_dynasty(0.3), size=5) if "a" in r["ids"])
    assert good["verdict"] == "Works" and good["diff"] == pytest.approx(30, abs=12)
    assert 0 < good["estimate"] < good["diff"]
    on_off = {r["ids"][0]: r for r in lab.lineups(fake_dynasty(0.3), size=1)}
    assert on_off["a"]["verdict"] == "Works" and on_off["f"]["verdict"] == "Doesn't work"
    assert "b" not in on_off  # never off the floor, so nothing to compare with
    # With no real difference, a clear verdict should be rare
    clear = sum(r["verdict"] in ("Works", "Doesn't work")
                for seed in range(40) for r in lab.lineups(fake_dynasty(0.0, 4, seed), size=5)[:1])
    assert clear <= 7
    assert lab.lineups(fake_dynasty(0.3), min_possessions=10**6) == []


def test_analytics_lab_runs_on_its_own(career):
    pytest.importorskip("streamlit")
    from pathlib import Path

    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(str(Path(__file__).resolve().parents[2] / "app" / "analytics_lab.py"), default_timeout=60)
    at.run()
    assert not at.exception and any(m.label == "Net" for m in at.metric)
    at.text_input[0].input("C:/no/such/folder").run()
    assert not at.exception and any("No saved careers" in i.value for i in at.info)
