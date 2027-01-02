import random
import statistics
from types import SimpleNamespace

import pytest

from basketball_sim.simulation.helpers import mean_rating
from basketball_sim.simulation.recruiting import offseason


@pytest.fixture
def off_cfg(settings):
    return settings["offseason"]


def player(level=60.0, potential=70.0, cls="FR"):
    return {"class": cls, "potential": potential, "ratings": {k: level for k in "abcdefghij"}}


def test_development_grows_young_players(off_cfg):
    rng = random.Random(1)
    gains = []
    for _ in range(200):
        p = player(60, 70, "FR")
        offseason.develop(p, off_cfg["class_progression"], off_cfg, rng)
        gains.append(mean_rating(p["ratings"]) - 60)
    assert statistics.mean(gains) == pytest.approx(off_cfg["class_progression"]["FR"], rel=0.25)


def test_no_growth_at_potential(off_cfg):
    rng = random.Random(2)
    gains = []
    for _ in range(200):
        p = player(60, 60, "FR")
        offseason.develop(p, off_cfg["class_progression"], off_cfg, rng)
        gains.append(mean_rating(p["ratings"]) - 60)
    assert abs(statistics.mean(gains)) < 0.3


def test_freshmen_grow_more_than_juniors(off_cfg):
    rng = random.Random(3)
    def avg_gain(cls):
        out = []
        for _ in range(200):
            p = player(60, 72, cls)
            offseason.develop(p, off_cfg["class_progression"], off_cfg, rng)
            out.append(mean_rating(p["ratings"]) - 60)
        return statistics.mean(out)
    assert avg_gain("FR") > avg_gain("JR") + 1


def test_ratings_capped_at_99(off_cfg):
    p = player(98.5, 99, "FR")
    offseason.develop(p, {"FR": 50}, off_cfg, random.Random(4))
    assert all(v <= 99 for v in p["ratings"].values())


def test_early_entry_probability(off_cfg):
    lo, hi = off_cfg["early_entry_min_ovr"], off_cfg["early_entry_full_ovr"]
    assert offseason.early_entry_prob(player(lo - 1, cls="JR"), off_cfg) == 0
    assert offseason.early_entry_prob(player(hi + 5, cls="JR"), off_cfg) == pytest.approx(off_cfg["early_entry_max_prob"])
    mid = offseason.early_entry_prob(player((lo + hi) / 2, cls="SO"), off_cfg)
    assert 0 < mid < off_cfg["early_entry_max_prob"]
    assert offseason.early_entry_prob(player(hi + 5, cls="FR"), off_cfg) == 0


def test_initial_prestige_follows_talent(settings):
    rosters = {"a": {"program_talent": 66}, "b": {"program_talent": 58}, "c": {}}
    conferences = {"x": {"talent_mean": 60}}
    pr = offseason.initial_prestige(rosters, {"a": "x", "b": "x", "c": "x"}, conferences, settings["prestige"])
    assert pr["a"] > pr["c"] > pr["b"]
    assert all(settings["prestige"]["min"] <= v <= settings["prestige"]["max"] for v in pr.values())


def test_ncaa_furthest_round():
    ncaa = {
        "first_four": [{"teams": ["ff1", "ff2"], "winner": "ff1"}],
        "games": [
            {"round": "r64", "teams": ["a", "ff1"]},
            {"round": "r64", "teams": ["b", "c"]},
            {"round": "r32", "teams": ["a", "b"]},
        ],
        "champion": "a",
    }
    best = offseason.ncaa_furthest_round(ncaa)
    assert best == {"ff1": "r64", "ff2": "first_four", "a": "champion", "b": "r32", "c": "r64"}


def test_update_prestige_rewards_results(settings):
    teams = [f"t{i}" for i in range(20)]
    season = SimpleNamespace(teams=teams, srs={t: 20 - i for i, t in enumerate(teams)},
                             ncaa={"first_four": [], "games": [{"round": "final", "teams": ["t0", "t1"]}],
                                   "champion": "t0"})
    before = {t: 50.0 for t in teams}
    after, furthest = offseason.update_prestige(before, season, settings["prestige"])
    assert after["t0"] > after["t10"] > after["t19"]
    assert furthest["t0"] == "champion"
    assert all(settings["prestige"]["min"] <= v <= settings["prestige"]["max"] for v in after.values())


def test_season_line():
    line = offseason.season_line({"GP": 10, "MIN": 300, "PTS": 155, "REB": 52, "AST": 31, "STL": 9, "BLK": 12}, "2030-31", "durham")
    assert line == {"season": "2030-31", "team": "durham", "gp": 10, "min": 30.0, "pts": 15.5,
                    "reb": 5.2, "ast": 3.1, "stl": 0.9, "blk": 1.2}
    assert offseason.season_line({}, "2030-31", "durham")["gp"] == 0
