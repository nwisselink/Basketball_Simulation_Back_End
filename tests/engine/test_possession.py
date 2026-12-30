import random
from collections import Counter

import pytest

from basketball_sim.engine.possession import Possession
from basketball_sim.entities.lineup import Lineup

VALID = {"turnover_live", "turnover_dead", "2pt_make", "3pt_make", "free_throws",
         "2pt_miss_off_rebound", "2pt_miss_def_rebound", "3pt_miss_off_rebound", "3pt_miss_def_rebound"}


@pytest.fixture
def lineups(player_factory):
    return [player_factory(60) for _ in range(5)], [player_factory(60) for _ in range(5)]


def run_many(off, dfn, n=3000, seed=1, **kw):
    rng = random.Random(seed)
    return [Possession(off, dfn, rng=rng, **kw).run() for _ in range(n)]


def test_result_types_are_valid(lineups):
    for r in run_many(*lineups, n=1000):
        assert r["type"] in VALID


def test_players_in_results_belong_to_correct_side(lineups):
    off, dfn = lineups
    for r in run_many(off, dfn, n=1500):
        t = r["type"]
        if t.startswith("turnover"):
            assert r["player"] in off
            continue
        assert r["shooter"] in off
        if t.endswith("off_rebound"):
            assert r["rebounder"] in off
        elif t.endswith("def_rebound"):
            assert r["rebounder"] in dfn


def test_deterministic_with_same_seed(lineups):
    a = [r["type"] for r in run_many(*lineups, n=300, seed=9)]
    b = [r["type"] for r in run_many(*lineups, n=300, seed=9)]
    assert a == b


def test_accepts_lineup_object_or_list(lineups):
    off, dfn = lineups
    r1 = Possession(Lineup(off), Lineup(dfn), seed=3).run()
    r2 = Possession(off, dfn, seed=3).run()
    assert r1["type"] == r2["type"]


def test_zero_base_turnover_means_no_turnovers(lineups):
    types = [r["type"] for r in run_many(*lineups, base_turnover=0.0)]
    assert not any(t.startswith("turnover") for t in types)


def test_turnover_rate_scales_with_base_turnover(lineups):
    low = sum(r["type"].startswith("turnover") for r in run_many(*lineups, base_turnover=0.1))
    high = sum(r["type"].startswith("turnover") for r in run_many(*lineups, base_turnover=0.6))
    assert high > 3 * low


def test_good_ball_handlers_turn_it_over_less(player_factory):
    dfn = [player_factory(60) for _ in range(5)]
    sloppy = [player_factory(60, {"ball_handling": 30}) for _ in range(5)]
    secure = [player_factory(60, {"ball_handling": 90}) for _ in range(5)]
    tov = lambda off: sum(r["type"].startswith("turnover") for r in run_many(off, dfn, base_turnover=0.5))
    assert tov(secure) < tov(sloppy)


def test_defensive_rebound_weight_shifts_rebounds(lineups):
    def oreb_share(weight):
        misses = [r for r in run_many(*lineups, n=4000, def_reb_weight=weight) if "miss" in r["type"]]
        return sum(r["type"].endswith("off_rebound") for r in misses) / len(misses)
    even, weighted = oreb_share(1.0), oreb_share(2.4)
    assert even == pytest.approx(0.5, abs=0.05)
    assert weighted == pytest.approx(1 / 3.4, abs=0.05)


def test_shot_clock_is_configurable(lineups):
    p = Possession(*lineups, seed=1, shot_clock=30)
    assert p.shot_clock == 30
    r = p.run()
    assert 0 < r["shot_clock_remaining"] <= 30


def test_three_point_share_follows_shooting(player_factory):
    dfn = [player_factory(60) for _ in range(5)]
    def three_share(level):
        off = [player_factory(60, {"shooting": level}) for _ in range(5)]
        shots = [r for r in run_many(off, dfn, base_turnover=0) if "shooter" in r]
        c = Counter("3pt" in r["type"] or r.get("value") == 3 for r in shots)
        return c[True] / len(shots)
    assert three_share(90) > three_share(30)


def test_remembered_lineups_change_nothing(lineups):
    known = {}
    assert run_many(*lineups, n=500) == run_many(*lineups, n=500, units=known)
    assert len(known) == 2
    star = lineups[0][0].id
    assert run_many(*lineups, n=500, go_to=star, go_to_weight=2.0) == run_many(*lineups, n=500, go_to=star, go_to_weight=2.0, units=known)
