import statistics

import pytest

from basketball_sim.entities.player import Player, PlayerGenerator


def test_ovr_is_mean_of_ratings(player_factory):
    p = player_factory(50, {"shooting": 70.0})
    assert p.ovr == pytest.approx(52.0)


def test_generator_is_deterministic_with_seed():
    a = PlayerGenerator(seed=1).create_college_player(60, "FR")
    b = PlayerGenerator(seed=1).create_college_player(60, "FR")
    assert a.name == b.name and a.ratings == b.ratings and a.potential == b.potential


@pytest.mark.parametrize("cls,elig", [("FR", 4), ("SO", 3), ("JR", 2), ("SR", 1), ("GR", 1)])
def test_college_player_class_and_eligibility(cls, elig):
    p = PlayerGenerator(seed=3).create_college_player(60, cls)
    assert p.class_year == cls
    assert p.eligibility_remaining == elig


def test_college_ratings_are_clamped():
    gen = PlayerGenerator(seed=4)
    for talent in (5, 60, 150):
        p = gen.create_college_player(talent, "SR")
        assert all(1 <= v <= 99 for v in p.ratings.values())


def test_truncated_normal_never_hangs_on_out_of_range_mean():
    gen = PlayerGenerator(seed=4)
    assert 25 <= gen._truncated_normal(-500, 1, 25, 95) <= 28
    assert 92 <= gen._truncated_normal(500, 1, 25, 95) <= 95
    assert 25 <= gen._truncated_normal(60, 7, 25, 95) <= 95


def test_potential_not_below_current_ability():
    gen = PlayerGenerator(seed=5)
    for _ in range(200):
        p = gen.create_college_player(60, "FR")
        assert p.potential >= min(99.0, p.ovr) - 1e-9
        assert p.potential <= 99.0


def test_upperclassmen_rate_higher_than_freshmen():
    gen = PlayerGenerator(seed=6)
    fr = statistics.mean(gen.create_college_player(60, "FR").ovr for _ in range(300))
    sr = statistics.mean(gen.create_college_player(60, "SR").ovr for _ in range(300))
    assert sr > fr + 3


def test_talent_level_drives_ratings():
    gen = PlayerGenerator(seed=8)
    low = statistics.mean(gen.create_college_player(50, "JR").ovr for _ in range(200))
    high = statistics.mean(gen.create_college_player(70, "JR").ovr for _ in range(200))
    assert high - low > 15


def test_college_names_come_from_cbb_pool():
    from basketball_sim.entities.data_loader import load_cbb_names
    names = load_cbb_names()
    p = PlayerGenerator(seed=9).create_college_player(60, "FR")
    last, first = [x.strip() for x in p.name.split(",")]
    assert first in names["first_names"] and last in names["last_names"]


def test_player_str_shows_class_and_ratings():
    p = PlayerGenerator(seed=10).create_college_player(60, "JR")
    text = str(p)
    assert "JR" in text and "OVR" in text and "Shooting" in text
    assert isinstance(p, Player)
