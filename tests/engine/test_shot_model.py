import random

import pytest

from basketball_sim.engine.possession import Possession


def make_rate(off, dfn, shot_type, distance, n=4000, **kw):
    p = Possession(off, dfn, rng=random.Random(5), **kw)
    return sum(p._shot_result(off[0], shot_type, distance) for _ in range(n)) / n


@pytest.fixture
def even(player_factory):
    return [player_factory(60) for _ in range(5)], [player_factory(60) for _ in range(5)]


def test_even_matchup_base_rates(even):
    off, dfn = even
    # rim 2: 0.50 - small distance penalty; 3: 0.35 - ~0.07 penalty
    assert make_rate(off, dfn, 2, 2) == pytest.approx(0.50 - 2 / 30 * 0.08, abs=0.03)
    assert make_rate(off, dfn, 3, 24) == pytest.approx(0.35 - 24 / 30 * 0.08, abs=0.03)


def test_better_finisher_makes_more(player_factory, even):
    _, dfn = even
    good = [player_factory(60, {"finishing": 85})] + [player_factory(60) for _ in range(4)]
    bad = [player_factory(60, {"finishing": 35})] + [player_factory(60) for _ in range(4)]
    assert make_rate(good, dfn, 2, 3) > make_rate(bad, dfn, 2, 3) + 0.3


def test_better_perimeter_defense_lowers_three_point_pct(player_factory, even):
    off, _ = even
    lockdown = [player_factory(60, {"perimeter_defense": 85}) for _ in range(5)]
    sieve = [player_factory(60, {"perimeter_defense": 35}) for _ in range(5)]
    assert make_rate(off, lockdown, 3, 24) < make_rate(off, sieve, 3, 24) - 0.3


def test_longer_shots_are_harder(even):
    off, dfn = even
    assert make_rate(off, dfn, 2, 2) > make_rate(off, dfn, 2, 18)


def test_shot_bonus_raises_make_rate(even):
    off, dfn = even
    assert make_rate(off, dfn, 2, 10, shot_bonus=0.1) == pytest.approx(make_rate(off, dfn, 2, 10) + 0.1, abs=0.03)


def test_make_probability_is_clamped(player_factory):
    stars = [player_factory(99) for _ in range(5)]
    scrubs = [player_factory(1) for _ in range(5)]
    assert make_rate(stars, scrubs, 2, 1) <= 0.78
    assert make_rate(scrubs, stars, 3, 30) >= 0.03


def test_shot_distances_match_shot_type(even):
    p = Possession(*even, rng=random.Random(2))
    for _ in range(500):
        assert 0 <= p._generate_shot_distance(2) <= 22
        assert 22 <= p._generate_shot_distance(3) <= 32
