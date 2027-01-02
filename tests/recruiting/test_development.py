"""Detailed player development and the Pro Basketball Draft."""
import random
import statistics

import pytest

from basketball_sim.entities.player import RATING_KEYS
from basketball_sim.simulation.helpers import mean_rating
from basketball_sim.simulation.recruiting import development, draft


def player(pid="p", ovr=60.0, potential=75.0, cls="FR", **kw):
    return {"id": pid, "first_name": "A", "last_name": pid, "class": cls, "position": "SG", "archetype": "Slasher",
            "ratings": {k: ovr for k in RATING_KEYS}, "potential": potential, "eligibility_remaining": 3,
            "measurables": {"height_in": 78, "weight_lb": 200}, **kw}


def grown(settings, rating=50, program="Balanced", n=150, **kw):
    out = []
    for i in range(n):
        p = player(f"p{i}", **kw)
        development.summer(p, rating, settings, 1.0, random.Random(i), program)
        out.append(p)
    return out


def test_programs_move_growth_without_adding_any():
    for name, weights in development.WEIGHTS.items():
        assert sum(weights.values()) == pytest.approx(len(RATING_KEYS)) and set(weights) == set(RATING_KEYS), name
        assert all(w > .5 for w in weights.values())
    assert set(development.BY_ARCHETYPE.values()) <= set(development.PROGRAMS)


def test_growth_follows_the_program_and_the_school(settings):
    def gain(players, key=None):
        return statistics.fmean((p["ratings"][key] if key else mean_rating(p["ratings"])) - 60 for p in players)

    usual, shooters = grown(settings), grown(settings, program="Shooting")
    assert gain(shooters, "shooting") > 1.4 * gain(usual, "shooting")
    assert gain(shooters) == pytest.approx(gain(usual), abs=.3)
    assert gain(grown(settings, 85)) > gain(usual) + .5 > gain(grown(settings, 15)) + 1
    assert abs(gain(grown(settings, potential=60.0))) < .2  # no room left
    assert gain(grown(settings, cls="SR")) < .5 * gain(usual)


def test_weekly_practice_adds_up_to_its_share(settings):
    """Small weekly steps survive rounding to one decimal."""
    roster = {"players": [player(f"p{i}") for i in range(60)]}
    year = statistics.fmean(development.yearly(p, 50, settings) for p in roster["players"])
    rng, minutes = random.Random(1), {f"p{i}": 12.5 for i in range(60)}
    for _ in range(20):
        development.week(roster, 50, settings, .4 / 20, rng, minutes)
    gain = statistics.fmean(mean_rating(p["ratings"]) - 60 for p in roster["players"])
    assert gain == pytest.approx(.4 * year, rel=.12)
    assert all(v == round(v, 1) for p in roster["players"] for v in p["ratings"].values())


def test_extra_time_comes_from_somewhere():
    players = [player(f"p{i}") for i in range(13)]
    time = development.attention(players, ["p1", "p2"], .4)
    assert time["p1"] == 1.4 and time["p5"] < 1 and sum(time.values()) == pytest.approx(13)


def test_programs_drift_but_the_average_stays(settings):
    cfg, teams = settings["development"], [f"t{i}" for i in range(200)]
    first = development.new_ratings(teams, {}, cfg, "x")
    assert first == development.new_ratings(teams, {}, cfg, "x") != development.new_ratings(teams, {}, cfg, "y")
    assert max(first.values()) > 75 and min(first.values()) < 25
    picks, rng, now = [{"team": "t0", "round": 1}] * 3, random.Random(2), first
    for _ in range(8):
        now = development.drift(now, picks, cfg, rng)
    assert statistics.fmean(now.values()) == pytest.approx(statistics.fmean(first.values()), abs=.5)
    assert all(5 <= v <= 95 for v in now.values()) and now != first


class FakeSeason:
    season = "2030-31"

    def __init__(self, players):
        self.rosters = {"x": {"players": players}}
        self.player_totals = {p["id"]: {"GP": 10, "PTS": 150, "REB": 50, "AST": 30} for p in players}


def test_the_better_the_pick_the_likelier_he_leaves(settings):
    rng = random.Random(3)
    season = FakeSeason([player(f"p{i}", ovr := rng.uniform(55, 80), ovr + 5, rng.choice(["FR", "SO", "JR", "SR"]),
                                eligibility_remaining=rng.choice([1, 2, 3])) for i in range(500)])
    rows = draft.board(season, settings)
    assert rows == draft.board(season, settings)  # scouts don't change their minds every time they're asked
    assert [r["projected"] for r in rows] == sorted(r["projected"] for r in rows)
    assert all(r["chance"] == 1 for r in rows if r["last_year"])
    stay = [r for r in rows if not r["last_year"]]
    assert stay[0]["chance"] > .8 and stay[-1]["chance"] == 0 and rows[0]["ppg"] == 15

    leaving = {r["id"] for r in rows if r["chance"] > .5}
    picks = draft.run(rows, leaving, settings, rng)
    assert [p["pick"] for p in picks] == list(range(1, min(draft.PICKS, len(leaving)) + 1))
    assert {p["id"] for p in picks} <= leaving and len({p["id"] for p in picks}) == len(picks)
    assert picks[0]["round"] == 1 and picks[-1]["round"] == 2
    assert len({p["pro_team"] for p in picks[:30]}) == 30
