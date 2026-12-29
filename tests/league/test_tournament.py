import random
from collections import Counter

import pytest

from basketball_sim.simulation.league.tournament import (
    bracket_order, conference_round_names, seed_ncaa_field, single_elimination,
)


def test_bracket_order_known_values():
    assert bracket_order(2) == [1, 2]
    assert bracket_order(4) == [1, 4, 2, 3]
    assert bracket_order(8) == [1, 8, 4, 5, 2, 7, 3, 6]
    order = bracket_order(16)
    halves = [set(order[:8]), set(order[8:])]
    quarters = [set(order[i:i + 4]) for i in range(0, 16, 4)]
    assert any({1} <= h for h in halves) and not any({1, 2} <= h for h in halves)
    assert all(len(q & {1, 2, 3, 4}) == 1 for q in quarters)
    assert {1, 16, 8, 9} in quarters  # the 1 seed's pod meets the 8/9 winner


@pytest.mark.parametrize("size", [2, 4, 8, 16, 32])
def test_bracket_order_is_permutation_with_balanced_pairs(size):
    order = bracket_order(size)
    assert sorted(order) == list(range(1, size + 1))
    for a, b in zip(order[0::2], order[1::2]):
        assert a + b == size + 1


@pytest.mark.parametrize("n", [2, 4, 5, 8, 10, 12, 14, 16])
def test_single_elimination_game_count_and_byes(n):
    field = [f"s{i}" for i in range(1, n + 1)]
    games = []

    def play(hi, lo, rnd):
        games.append((hi, lo, rnd))
        return hi  # higher seed always wins

    champ = single_elimination(field, play)
    assert champ == "s1"
    assert len(games) == n - 1
    size = 1
    while size < n:
        size *= 2
    byes = size - n
    first_round = [g for g in games if g[2] == games[0][2]]
    playing = {t for g in first_round for t in g[:2]}
    for seed in range(1, byes + 1):
        assert f"s{seed}" not in playing  # top seeds skip the first round


def test_single_elimination_random_champion_from_field():
    field = [f"s{i}" for i in range(1, 12)]
    rng = random.Random(1)
    champ = single_elimination(field, lambda hi, lo, r: rng.choice([hi, lo]))
    assert champ in field


@pytest.mark.parametrize("n,names", [
    (2, ["final"]), (4, ["semifinal", "final"]), (8, ["quarterfinal", "semifinal", "final"]),
    (11, ["round_1", "quarterfinal", "semifinal", "final"]),
])
def test_conference_round_names(n, names):
    assert conference_round_names(n) == names


@pytest.fixture
def ncaa_field():
    autos = [f"auto{i}" for i in range(31)]
    at_large = [f"al{i}" for i in range(37)]
    rating = {t: 30 - i for i, t in enumerate(at_large)}
    rating.update({t: 10 - i for i, t in enumerate(autos)})
    regions = ["East", "West", "South", "Midwest"]
    return autos, at_large, rating, regions, seed_ncaa_field(autos, at_large, rating, regions)


def test_ncaa_field_has_16_seeds_per_region(ncaa_field):
    *_, regions, (bracket, first_four) = ncaa_field
    for r in regions:
        assert sorted(bracket[r]) == list(range(1, 17))


def test_ncaa_first_four(ncaa_field):
    autos, at_large, rating, regions, (bracket, first_four) = ncaa_field
    assert len(first_four) == 4
    auto_games = [ff for ff in first_four if all(t in autos for t in ff["teams"])]
    al_games = [ff for ff in first_four if all(t in at_large for t in ff["teams"])]
    assert len(auto_games) == 2 and len(al_games) == 2
    assert all(ff["seed"] == 16 for ff in auto_games)
    weakest_autos = sorted(autos, key=lambda t: rating[t])[:4]
    assert {t for ff in auto_games for t in ff["teams"]} == set(weakest_autos)
    for ff in first_four:
        assert bracket[ff["region"]][ff["seed"]][0] == "first_four"


def test_ncaa_every_team_placed_once(ncaa_field):
    autos, at_large, _, regions, (bracket, first_four) = ncaa_field
    placed = [t for r in regions for t in bracket[r].values() if isinstance(t, str)]
    placed += [t for ff in first_four for t in ff["teams"]]
    assert Counter(placed) == Counter(autos + at_large)


def test_ncaa_best_team_is_a_one_seed(ncaa_field):
    *_, regions, (bracket, _) = ncaa_field
    one_seeds = {bracket[r][1] for r in regions}
    assert "al0" in one_seeds
