"""Blocks and flagrant fouls, in all three engines."""
import random

import pytest

from basketball_sim.engine.advanced import AdvancedGame
from basketball_sim.engine.game_engine import Game
from basketball_sim.engine.intermediate import IntermediateGame

ENGINES = [Game, IntermediateGame, AdvancedGame]


def games(cls, rules, settings, team_factory, n=25, live=False, track=False, home=None, **engine):
    for seed in range(n):
        g = cls(home or team_factory(name="H", spread=8), team_factory(name="A", spread=8), rules=rules,
                engine={**settings["engine"], **engine}, rng=random.Random(seed))
        g.track = track
        if live:
            g.go_live()
        yield g, g.run()


@pytest.mark.parametrize("cls", ENGINES)
def test_blocks_are_missed_shots(cls, rules, settings, team_factory):
    total = 0
    for _, res in games(cls, rules, settings, team_factory):
        for side, other in (("home", "away"), ("away", "home")):
            mine, theirs = res["team_stats"][side], res["team_stats"][other]
            assert mine["BLK"] == sum(r["BLK"] for r in res["box_score"][side])
            assert mine["BLK"] <= theirs["FGA"] - theirs["FGM"]
            total += mine["BLK"]
    assert 1.5 < total / 50 < 6


@pytest.mark.parametrize("cls", ENGINES)
def test_big_rim_protectors_block_the_most(cls, rules, settings, team_factory):
    team = team_factory(name="H")
    big = team.roster[0]
    big.measurables = {"height": 85, "weight": 250}
    big.ratings["interior_defense"] = 90
    mine = others = 0
    for _, res in games(cls, rules, settings, team_factory, n=15, home=team):
        for r in res["box_score"]["home"]:
            mine, others = (mine + r["BLK"], others) if r["player_id"] == big.id else (mine, others + r["BLK"])
    assert mine > others / 4 * 1.5


@pytest.mark.parametrize("cls", ENGINES)
def test_no_rates_no_blocks_or_flagrants(cls, rules, settings, team_factory):
    none = dict.fromkeys(("rim", "short", "mid", "three"), 0)
    for _, res in games(cls, rules, settings, team_factory, n=3, block_rates=none, flagrant_share_of_fouls=0):
        assert all(res["team_stats"][s][k] == 0 for s in ("home", "away") for k in ("BLK", "FLAGRANT"))


@pytest.mark.parametrize("cls", ENGINES)
def test_flagrants_eject_and_the_game_still_adds_up(cls, rules, settings, team_factory):
    ejected = 0
    for g, res in games(cls, rules, settings, team_factory, n=8, live=True, track=True, flagrant_share_of_fouls=.25):
        for side in ("home", "away"):
            team, rows = getattr(g, side), res["box_score"][side]
            assert sum(r["PTS"] for r in rows) == res["final"][side]
            assert sum(p["points"] for p in res["possession_log"] if p["offense"] == side) == res["final"][side]
            assert all(r["PTS"] == 2 * r["FGM"] + r["3PM"] + r["FTM"] and r["FLAGRANT"] <= r["FOULS"] <= 5 for r in rows)
            assert all(p.ejected == (p.flagrants >= 2) or p.ejected for p in team.roster)
            assert not any(team.is_out(p) for p in team.get_lineup())
        out = sum(p.ejected for team in (g.home, g.away) for p in team.roster)
        ejected += out
        texts = [x["text"] for x in g.plays]
        assert sum("has been ejected" in t for t in texts) == out
        assert any(t.startswith("Flagrant 1 foul on") for t in texts)
        g.home.reset_for_game()
        assert not any(p.ejected or p.flagrants for p in g.home.roster)
    assert ejected


def test_offense_keeps_the_ball_after_a_flagrant(rules, settings, team_factory):
    g = Game(team_factory(name="H"), team_factory(name="A"), rules=rules, rng=random.Random(4), engine={
        **settings["engine"], "non_shooting_foul_rate": 1.0, "flagrant_share_of_fouls": 1.0, "flagrant_2_share": 0,
        "max_offensive_rebound_chain": 1, "shooting_foul_on_miss_rate": 0})
    g.start()
    g._play_possession(g.home, g.away, 15)
    line = g.result()["team_stats"]
    # Fouled before the play, twice: two shots each time, and still the ball to finish with
    assert line["home"]["FTA"] >= 4 and line["away"]["FLAGRANT"] >= 2
    assert line["home"]["FGA"] + line["home"]["TOV"] == 0 and line["away"]["FGA"] == 0


def test_ejected_players_cannot_come_back(team_factory):
    team = team_factory(name="H")
    gone = team.get_lineup()[0]
    gone.ejected = True
    team.substitute()
    assert gone not in team.get_lineup() and len(team.get_lineup()) == 5
    with pytest.raises(ValueError, match="Out of the game"):
        team.set_lineup([gone.id] + [p.id for p in team.get_lineup()[:4]])


def test_games_saved_before_blocks_go_on(rules, settings, team_factory):
    g = Game(team_factory(name="H"), team_factory(name="A"), rules=rules, engine=settings["engine"], rng=random.Random(2))
    g.start()
    for _ in range(40):
        g.step()
    for key in ("block_rates", "flagrant_share_of_fouls", "flagrant_2_share"):
        g.cfg.pop(key)
    for line in g.data.player_stats.values():
        del line["BLK"], line["FLAGRANT"]
    while not g.finished:
        g.step()
    assert g.result()["team_stats"]["home"]["BLK"] >= 0
