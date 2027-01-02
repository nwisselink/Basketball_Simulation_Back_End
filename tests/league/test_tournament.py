import random
from collections import Counter

import pytest

from basketball_sim.simulation.league.tournament import (
    bracket_order, conference_round_names, seed_lines, seed_ncaa_field, single_elimination,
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


# ---------------------------
# Teams of one conference
# ---------------------------

MATCHUPS = [(1, 16), (8, 9), (5, 12), (4, 13), (6, 11), (3, 14), (7, 10), (2, 15)]


def meetings(bracket, first_four, conference):
    """{round: how many pairs of one conference would first meet there}"""
    at, out = {s: i for i, pair in enumerate(MATCHUPS) for s in pair}, Counter()
    for by_seed in bracket.values():
        sides = [(s, {conference[x] for x in ([t] if isinstance(t, str) else first_four[t[1]]["teams"])}) for s, t in by_seed.items()]
        for i, (s, a) in enumerate(sides):
            for other, b in sides[i + 1:]:
                if a & b:
                    out["r64" if at[s] == at[other] else "r32" if at[s] // 2 == at[other] // 2 else "s16" if at[s] // 4 == at[other] // 4 else "e8"] += 1
    return out


def field_with(rng, big):
    """A random field in which some conferences have many teams. big: how many, for each of them."""
    autos, at_large = [f"auto{i}" for i in range(31)], [f"al{i}" for i in range(37)]
    conference = {t: f"c{i}" for i, t in enumerate(autos)}
    members = [f"c{i}" for i, n in enumerate(big) for _ in range(n - 1)]
    members += [f"c{i}" for i in range(len(big), len(big) + 37 - len(members))]
    rng.shuffle(members)
    conference.update(zip(at_large, members))
    rating = {t: rng.gauss(14, 5) for t in at_large}
    rating.update({t: rng.gauss(14 if i < len(big) else 2, 5) for i, t in enumerate(autos)})
    return autos, at_large, rating, conference


@pytest.mark.parametrize("seed", range(12))
def test_conference_teams_stay_apart(seed):
    autos, at_large, rating, conference = field_with(random.Random(seed), (10, 9, 8, 7, 4))
    regions = ["East", "West", "South", "Midwest"]
    args = autos, at_large, rating, regions
    bracket, first_four = seed_ncaa_field(*args, conference, MATCHUPS)
    found, plain = meetings(bracket, first_four, conference), meetings(*seed_ncaa_field(*args), conference)
    assert not found["r64"] and not found["r32"]
    assert found["s16"] < plain["s16"]
    placed = [t for r in regions for t in bracket[r].values() if isinstance(t, str)] + [t for ff in first_four for t in ff["teams"]]
    assert Counter(placed) == Counter(autos + at_large)
    assert all(list(bracket[r]) == list(range(1, 17)) for r in regions)
    lines = seed_lines(autos, at_large, rating)
    seeds = {t: s for r in regions for s, t in bracket[r].items() if isinstance(t, str)}
    assert {t for t, s in seeds.items() if s == 1} == {t for t, s in lines.items() if s == 1}
    assert sum(lines[t] != s for t, s in seeds.items()) <= 12  # hardly anybody leaves his line
    assert seed_ncaa_field(*args, conference, MATCHUPS) == (bracket, first_four)  # the same every time


def test_four_teams_of_a_conference_get_a_region_each():
    autos, at_large, rating, conference = field_with(random.Random(1), (4, 4, 4))
    bracket, first_four = seed_ncaa_field(autos, at_large, rating, ["East", "West", "South", "Midwest"], conference, MATCHUPS)
    assert not meetings(bracket, first_four, conference)


def test_unavoidable_meetings_still_give_a_full_bracket():
    autos, at_large, rating, _ = field_with(random.Random(2), (4,))
    conference = dict.fromkeys(autos + at_large, "only one")
    bracket, first_four = seed_ncaa_field(autos, at_large, rating, ["East", "West", "South", "Midwest"], conference, MATCHUPS)
    assert sum(len(b) for b in bracket.values()) == 64 and len(first_four) == 4
