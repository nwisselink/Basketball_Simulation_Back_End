import random
from collections import Counter, defaultdict
from itertools import combinations

import pytest

from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.league.schedule import (
    build_schedule, conference_rounds, nonconference_quotas, nonconference_rounds, round_robin_rounds,
)


def teams(n):
    return [f"t{i}" for i in range(n)]


@pytest.mark.parametrize("n", [6, 7, 9, 12, 18])
def test_round_robin_plays_every_pair_once(n):
    rounds = round_robin_rounds(teams(n), random.Random(1))
    pairs = [frozenset(p) for r in rounds for p in r]
    assert Counter(pairs) == Counter(frozenset(c) for c in combinations(teams(n), 2))
    for r in rounds:
        flat = [t for p in r for t in p]
        assert len(flat) == len(set(flat))


@pytest.mark.parametrize("n,target,expected", [
    (10, 18, 18),   # full double round robin
    (8, 14, 14),    # Ivy-style
    (7, 12, 12),    # odd size, double round robin
    (9, 20, 16),    # capped at 2 * (n - 1)
    (18, 20, 20),   # ACC: single round robin plus 3 rematches
    (16, 18, 18),
    (12, 8, 8),     # fewer games than a single round robin
])
def test_conference_games_per_team(n, target, expected):
    rounds = conference_rounds(teams(n), target, random.Random(2))
    count = Counter(t for r in rounds for p in r for t in p)
    assert set(count) == set(teams(n))
    if n % 2 == 0 or expected == 2 * (n - 1):
        assert set(count.values()) == {expected}
    else:
        assert max(count.values()) <= expected and min(count.values()) >= expected - 1


def test_conference_rematches_swap_home_court():
    rounds = conference_rounds(teams(8), 14, random.Random(3))
    games = Counter((h, a) for r in rounds for h, a in r)
    assert all(v == 1 for v in games.values())


def test_nonconference_rules():
    team_conf = {f"t{i}": f"c{i % 4}" for i in range(40)}
    needs = {t: 8 for t in team_conf}
    rounds = nonconference_rounds(needs, team_conf, {t: 0 for t in team_conf}, random.Random(4))
    seen, count = set(), Counter()
    for r in rounds:
        flat = [t for h, a, _ in r for t in (h, a)]
        assert len(flat) == len(set(flat))
        for h, a, _ in r:
            assert team_conf[h] != team_conf[a]
            assert frozenset((h, a)) not in seen
            seen.add(frozenset((h, a)))
            count[h] += 1
            count[a] += 1
    assert max(count.values()) <= 8
    assert sum(count.values()) >= 0.9 * 8 * 40


@pytest.fixture(scope="module")
def real_schedule():
    cfg = dl.load_cbb_season("2025-26")
    membership = dl.load_cbb_season_conferences("2025-26")
    talent = {t: 60 for m in membership.values() for t in m}
    return cfg, membership, build_schedule(cfg, membership, talent, random.Random(5))


def test_full_schedule_game_counts(real_schedule):
    cfg, membership, games = real_schedule
    per_team = Counter(t for g in games for t in (g["home"], g["away"]))
    assert len(per_team) == 365
    assert max(per_team.values()) <= cfg["schedule"]["games_per_team"]
    assert sum(per_team.values()) / 365 >= cfg["schedule"]["games_per_team"] - 1


def test_full_schedule_conference_games(real_schedule):
    cfg, membership, games = real_schedule
    conf_games = Counter(t for g in games if g["type"] == "conference" for t in (g["home"], g["away"]))
    overrides = cfg["schedule"]["conference_games"]["overrides"]
    for conf, members in membership.items():
        target = min(overrides.get(conf, cfg["schedule"]["conference_games"]["default"]), 2 * (len(members) - 1))
        for t in members:
            assert target - 1 <= conf_games[t] <= target, (conf, t)


def test_full_schedule_no_team_twice_per_date(real_schedule):
    _, _, games = real_schedule
    by_date = defaultdict(list)
    for g in games:
        by_date[g["date"]] += [g["home"], g["away"]]
    for d, ts in by_date.items():
        assert len(ts) == len(set(ts)), d


def test_full_schedule_game_ids_unique_and_conference_games_in_conference(real_schedule):
    _, membership, games = real_schedule
    team_conf = {t: c for c, m in membership.items() for t in m}
    assert len({g["game_id"] for g in games}) == len(games)
    for g in games:
        if g["type"] == "conference":
            assert team_conf[g["home"]] == team_conf[g["away"]] == g["conference"]
        else:
            assert team_conf[g["home"]] != team_conf[g["away"]]


def test_agreed_games_are_on_the_schedule():
    cfg = dl.load_cbb_season("2025-26")
    membership = dl.load_cbb_season_conferences("2025-26")
    conf = {t: c for c, m in membership.items() for t in m}
    quota = nonconference_quotas(cfg, membership)
    ids = sorted(conf)
    me, away = ids[0], random.Random(1).sample(ids, 40)
    agreed = [(t, me, False) for t in away if conf[t] != conf[me]][:quota[me]]
    others = [(a, b, True) for a, b in zip(ids[50:90:2], ids[51:91:2]) if conf[a] != conf[b] and me not in (a, b)]
    same = (membership["acc"][0], membership["acc"][1], False)  # not allowed: they only meet in conference games
    games = build_schedule(cfg, membership, dict.fromkeys(conf, 60), random.Random(5), agreed=[*agreed, *others, same])
    found = Counter((g["home"], g["away"], g["neutral_site"]) for g in games if g["type"] == "non_conference")
    assert all(found[g] == 1 for g in agreed + others) and same not in found
    pairs = Counter(frozenset(g[:2]) for g in found)
    assert max(pairs.values()) == 1
    per_day = Counter((g["date"], t) for g in games for t in (g["home"], g["away"]))
    assert max(per_day.values()) == 1
    per_team = Counter(t for g in games for t in (g["home"], g["away"]))
    assert max(per_team.values()) <= cfg["schedule"]["games_per_team"]
    first_conference_day = min(g["date"] for g in games if g["type"] == "conference")
    assert all(g["date"] < first_conference_day for g in games if g["type"] == "non_conference")
