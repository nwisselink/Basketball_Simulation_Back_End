import random

import pytest

from basketball_sim.engine.game_engine import Game


def play(rules, settings, home, away, seed=1, **kw):
    return Game(home, away, rules=rules, engine=settings["engine"], rng=random.Random(seed), **kw).run()


@pytest.fixture
def game(rules, settings, team_factory):
    return play(rules, settings, team_factory(name="Home", spread=8), team_factory(name="Away", spread=8))


def test_game_has_two_halves_and_a_winner(game):
    assert len(game["periods"]) == 2 + game["final"]["overtimes"]
    assert game["final"]["home"] != game["final"]["away"]
    winner_side = "home" if game["final"]["home"] > game["final"]["away"] else "away"
    assert game["winner"] == game[winner_side]


def test_period_scores_add_up(game):
    for side in ("home", "away"):
        assert sum(p[side] for p in game["periods"]) == game["final"][side]


def test_box_score_points_match_final(game):
    for side in ("home", "away"):
        assert sum(r["PTS"] for r in game["box_score"][side]) == game["final"][side]
        assert game["team_stats"][side]["PTS"] == game["final"][side]


def test_player_stat_lines_are_consistent(game):
    for side in ("home", "away"):
        for r in game["box_score"][side]:
            assert r["FGM"] <= r["FGA"] and r["3PM"] <= r["3PA"] and r["FTM"] <= r["FTA"]
            assert r["3PA"] <= r["FGA"] and r["3PM"] <= r["FGM"]
            assert r["PTS"] == 2 * r["FGM"] + r["3PM"] + r["FTM"]
            assert r["REB"] == r["OREB"] + r["DREB"]


def test_team_minutes_equal_five_players_times_game_length(game):
    expected = 200 + 25 * game["final"]["overtimes"]
    for side in ("home", "away"):
        assert sum(r["MIN"] for r in game["box_score"][side]) == pytest.approx(expected, abs=1)


def test_possessions_in_college_range(rules, settings, team_factory):
    for seed in range(10):
        g = play(rules, settings, team_factory(name="H"), team_factory(name="A"), seed=seed)
        assert 50 <= g["possessions"] <= 95


def test_no_player_exceeds_foul_limit(rules, settings, team_factory):
    heavy = dict(settings["engine"], non_shooting_foul_rate=0.4, shooting_foul_on_miss_rate=0.4)
    for seed in range(15):
        home, away = team_factory(name="H"), team_factory(name="A")
        g = Game(home, away, rules=rules, engine=heavy, rng=random.Random(seed)).run()
        for side in ("home", "away"):
            assert all(r["FOULS"] <= rules["fouls"]["personal_foul_limit"] for r in g["box_score"][side])


def test_same_seed_same_game(rules, settings, team_factory):
    a = play(rules, settings, team_factory(name="H"), team_factory(name="A"), seed=42)
    b = play(rules, settings, team_factory(name="H"), team_factory(name="A"), seed=42)
    assert a["final"] == b["final"] and a["periods"] == b["periods"]


def test_overtime_breaks_ties(rules, settings, team_factory):
    overtimes = 0
    for seed in range(120):
        g = play(rules, settings, team_factory(name="H"), team_factory(name="A"), seed=seed)
        assert g["final"]["home"] != g["final"]["away"]
        overtimes += g["final"]["overtimes"]
    assert overtimes > 0  # evenly matched teams go to OT now and then


def test_better_team_usually_wins(rules, settings, team_factory):
    wins = sum(play(rules, settings, team_factory(name="Good", level=68), team_factory(name="Bad", level=55),
                    seed=s, neutral_site=True)["winner"] == "good" for s in range(40))
    assert wins >= 36


def test_home_court_advantage(rules, settings, team_factory):
    strong_home = dict(settings["engine"], home_court_make_prob_bonus=0.12)
    wins = 0
    for s in range(80):
        g = Game(team_factory(name="H"), team_factory(name="A"), rules=rules, engine=strong_home,
                 rng=random.Random(s)).run()
        wins += g["winner"] == "h"
    assert wins >= 56


def test_neutral_site_ignores_home_bonus(rules, settings, team_factory):
    huge = dict(settings["engine"], home_court_make_prob_bonus=0.5)
    wins = sum(Game(team_factory(name="H"), team_factory(name="A"), rules=rules, engine=huge,
                    neutral_site=True, rng=random.Random(s)).run()["winner"] == "h" for s in range(60))
    assert 15 <= wins <= 45


# ---------------------------
# Fouls and bonus
# ---------------------------

def test_bonus_thresholds(rules, team_factory):
    g = Game(team_factory(name="H"), team_factory(name="A"), rules=rules)
    assert not g._in_bonus(6)
    assert g._in_bonus(7)
    assert g._in_bonus(10)


def test_team_fouls_reset_at_half(rules, team_factory):
    g = Game(team_factory(name="H"), team_factory(name="A"), rules=rules)
    assert g._fouls_reset_now(2)
    assert not g._fouls_reset_now(1)


def test_only_and_ones_without_foul_rates(rules, settings, team_factory):
    quiet = dict(settings["engine"], non_shooting_foul_rate=0, shooting_foul_on_miss_rate=0)
    res = Game(team_factory(name="H"), team_factory(name="A"), rules=rules, engine=quiet,
               rng=random.Random(1)).run()
    for side in ("home", "away"):
        s = res["team_stats"][side]
        assert s["FTA"] <= s["FGM"]  # one free throw per and-one at most


def test_bonus_free_throws_follow_fouls(rules, settings, team_factory):
    foul_heavy = dict(settings["engine"], non_shooting_foul_rate=0.5, shooting_foul_on_miss_rate=0)
    res = Game(team_factory(name="H"), team_factory(name="A"), rules=rules, engine=foul_heavy,
               rng=random.Random(2)).run()
    assert res["team_stats"]["home"]["FTA"] > 10


def test_free_throw_pct_tracks_shooting(rules, settings, team_factory):
    g = Game(team_factory(name="H"), team_factory(name="A"), rules=rules, engine=settings["engine"],
             rng=random.Random(3))
    shooter = g.home.roster[0]
    shooter.ratings["shooting"] = 90
    made = sum(g._free_throws(shooter, 1, "home") for _ in range(2000))
    assert made / 2000 == pytest.approx(0.45 + 90 * 0.0045, abs=0.03)


# ---------------------------
# Defaults
# ---------------------------

def test_game_defaults_to_ncaa_rules_and_settings(team_factory):
    g = Game(team_factory(name="H"), team_factory(name="A"), rng=random.Random(1))
    assert g.periods == 2 and g.shot_clock_full == 30
    res = g.run()
    assert len(res["periods"]) == 2 + res["final"]["overtimes"]
    assert sum(r["MIN"] for r in res["box_score"]["home"]) == pytest.approx(200 + 25 * res["final"]["overtimes"], abs=1)
