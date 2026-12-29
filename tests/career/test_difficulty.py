"""How good the computer's programs are: levels, power and recruiting sliders, gameplans, live changes."""
import random

import pytest

from basketball_sim.engine import library
from basketball_sim.engine.advanced import AdvancedGame
from basketball_sim.engine.game_engine import Game
from basketball_sim.engine.intermediate import IntermediateGame
from basketball_sim.engine.schemes import check_players, check_scheme
from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.coaching import difficulty, scouting
from basketball_sim.simulation.career import Career
from basketball_sim.simulation.coaching.difficulty import LEVEL_PLANNING, LEVELS, RECRUITING_POINTS, Opponents
from basketball_sim.simulation.coaching.live_game import LiveGame
from basketball_sim.simulation.recruiting.season_recruiting import SeasonRecruiting

from tests.conftest import MINI_SEASON


def start(seed=5, **options):
    membership = dl.load_cbb_season_conferences(MINI_SEASON)
    return Career("Levels", membership["acc"][0], start_season=MINI_SEASON, seed=seed, **options)


def opponents(level="Easy", **kw):
    o = Opponents("me", level, **kw)
    o.team_conf = {"me": "acc", "a": "acc", "b": "sec"}
    return o


def test_numbers_add_up_and_never_touch_the_user():
    o = opponents("Medium", power=2, recruiting=10)
    o.set_extra("acc", power=1.5)
    o.set_extra("a", power=-4, recruiting=50)
    assert (o.power("a"), o.power("b"), o.power("me")) == (-0.5, 2.0, 0.0)
    assert (o.recruiting("a"), o.recruiting("b"), o.recruiting("me")) == (60, 10, 0)
    o.set("Extremely hard")
    assert o.power("b") == LEVELS["Extremely hard"]["power"] and o.power("a") == o.power("b") + 1.5 - 4
    o.set_extra("a")
    o.set_extra("acc")
    assert not o.extra
    for bad in (lambda: o.set_extra("me", 1), lambda: o.set_extra("nobody", 1), lambda: o.set_extra("a", 99),
                lambda: o.set("Impossible"), lambda: o.set(power=99), lambda: o.set(recruiting=-101)):
        with pytest.raises(ValueError):
            bad()


def test_no_two_ids_are_both_a_team_and_a_conference():
    assert not {t["id"] for t in dl.load_cbb_teams()} & set(dl.load_cbb_conferences())


@pytest.mark.parametrize("engine", [Game, IntermediateGame, AdvancedGame])
def test_power_is_worth_points(engine, team_factory, rules):
    def margin(edge, games=250):
        home, away, rng, total = team_factory(team_id="h"), team_factory(team_id="a"), random.Random(4), 0
        for _ in range(games):
            game = engine(home, away, rules=rules, neutral_site=True, rng=rng)
            game.edge = edge
            final = game.run()["final"]
            total += final["home"] - final["away"]
        return total / games

    assert margin(12) - margin(-12) == pytest.approx(24, abs=5)


def test_levels_plan_more_and_more(team_factory):
    mine = team_factory(team_id="m", spread=20)
    theirs = team_factory(team_id="me", spread=30)
    plans = {level: opponents(level).plan(mine, theirs) for level in LEVELS}
    assert plans["Easy"] is None
    assert not plans["Medium"]["scheme"] and plans["Medium"]["attack"] is None and plans["Medium"]["players"]
    assert plans["Hard"]["scheme"].keys() == {"play"}
    ids = {p.id for p in theirs.roster}, {p.id for p in mine.roster}
    for plan in list(plans.values())[1:]:
        scouting.check_plan(plan, *ids)
    # The best ones know what you saved for them, and answer it
    trap = {"scheme": {"play": "Isolation", "defense": "2-3 zone"}}
    plan = opponents("Extremely hard").plan(mine, theirs, trap)
    assert plan["scheme"]["play"] == scouting.BEATS["2-3 zone"] and plan["scheme"].get("defense") in ("2-3 zone", None)
    assert opponents("Hard").plan(mine, theirs, trap) == plans["Hard"]


def test_planning_only_counts_against_the_user(team_factory):
    mine, me, other = team_factory(team_id="a", spread=20), team_factory(team_id="me", spread=30), team_factory(team_id="b", spread=30)
    o = opponents("Easy", planning=2)
    assert o.plan(mine, me)["scheme"].keys() == {"play"} and o.plan(mine, other) is None and o.adjusts("a") == ()
    o.set_extra("acc", planning=3)
    assert (o.planning("a"), o.planning("b"), o.adjusts("a")) == (5, 2, ("half", "media"))
    o.set_extra("a", planning=-5)
    assert o.planning("a") == 0 and o.plan(mine, me) is None
    o.set("Hard")  # brings its own
    assert o.planning("b") == LEVEL_PLANNING["Hard"] == 3 and o.adjusts("b") == ("half",)
    for bad in (lambda: o.set(planning=6), lambda: o.set(planning=-1), lambda: o.set_extra("b", planning=-6)):
        with pytest.raises(ValueError):
            bad()


def test_saves_without_planning_prepare_as_their_level(isolated_data):
    c = start(level="Hard")
    del c.opponents.base["planning"]
    c.save()
    old = Career.load(c.save_path)
    assert old.opponents.base == {"power": 2.0, "recruiting": 25, "planning": 3}


def test_best_defense_takes_space_away():
    usual = {"play": "Motion", "defense": "Man", "switching": "Never", "coverage": "Drop"}
    changes, gain = scouting.best_defense("Spanish pick and roll", usual)
    assert gain > 0 and {**usual, **changes}["switching"] == "Everything"
    assert scouting.best_defense("Balanced", usual) == ({}, 0.0)


@pytest.mark.parametrize("engine", [Game, IntermediateGame, AdvancedGame])
def test_the_other_bench_adjusts(engine, team_factory, rules):
    def play(adjusts):
        home, away = team_factory(team_id="h", name="Home", spread=25), team_factory(team_id="a", name="Away")
        away.coach = {**away.coach, "scheme": {"play": "Isolation"}}  # a poor idea against a zone
        live = LiveGame(home, away, "h", rules, None, True, seed=3, game_class=engine, opp_adjusts=adjusts)
        while not live.finished:
            live.set_tactics(shots="Attack the rim", defense="Zone" if engine is Game else "2-3 zone")
            live.advance("minute")
        return live

    assert not any(p["kind"] == "adjust" for p in play(()).game.plays)
    live = play(("half", "media"))
    assert any(p["kind"] == "adjust" and "Away" in p["text"] for p in live.game.plays)
    if engine is Game:
        assert live.opp_plan["scheme"]["shots"] == "Shoot threes"
    else:
        scheme = {k: v for k, v in live.opp_plan["scheme"].items() if k in ("play", "defense", "switching", "coverage")}
        check_scheme(scheme)
        assert scheme["play"] == scouting.BEATS["2-3 zone"]
        check_players(live.opp_plan["players"], {p.id for p in live.team.roster}, {p.id for p in live.other.roster})


def test_recruiting_slider_moves_every_rival(isolated_data):
    c = start(level="Easy")
    rec = c.recruits
    pid = c.season_recruit_rows(limit=1)[0]["id"]
    before, chance = rec.rival_scores(pid), rec.win_probability(pid)
    c.set_opponents(recruiting=100)
    after = c.recruits.rival_scores(pid)
    assert all(after[t] == pytest.approx(before[t] + RECRUITING_POINTS) for t in before)
    assert c.recruits.win_probability(pid) < chance
    c.set_opponents(recruiting=-100)
    invested = {t: v["invested"] for t, v in rec.rivals[pid].items()}
    c.play_until_next_game()
    rec.advance_to(rec.week + 1)
    assert {t: v["invested"] for t, v in rec.rivals[pid].items()} == invested or pid in rec.commits
    team = next(iter(before))
    c.set_opponents(recruiting=0)
    c.set_opponent_extra(team, recruiting=60)
    assert c.recruits.boost == {team: 60}


def test_one_programs_recruiting_shows_in_its_class(isolated_data):
    c = start()
    who = c.season.membership["sec"][5]

    def points(boost):
        rec = SeasonRecruiting(c.season, c.prestige, c.settings, c.team_id, 2031, 20, random.Random(1),
                               boost={who: boost} if boost else None)
        rec.advance_to(20)
        return sum(1 / r["recruiting"]["rank"] ** .5 for r in rec.pool if rec.commits.get(r["id"]) == who)

    assert points(100) > points(-100)


def test_career_uses_the_level_everywhere(isolated_data):
    c = start(engine="mine", level="Extremely hard", power=4, cpu_recruiting=0)
    opponent = c.upcoming_opponents()[0][0]
    plan = c.season.gameplan(opponent, c.team_id)
    assert plan and plan["scheme"] and c.gameplan(opponent) is None  # nobody plans for the user
    live = c.start_live_game()
    assert live.opp_adjusts == ("half", "media") and live.game.edge == (-4 if live.user == "home" else 4)
    assert live.game.tactics[live.opp]["calls"] == live.opp_plan["scheme"]["calls"]
    live.advance("end")
    c.finish_live_game()
    power = c.season.computer_ratings()["power"][c.team_id]
    c.set_opponents(power=-10)
    assert c.season.computer_ratings()["power"][c.team_id] > power
    loaded = Career.load(c.save_path)
    assert loaded.opponents.level == "Extremely hard" and loaded.season.opponents is loaded.opponents


def test_other_teams_run_named_plays(isolated_data):
    c = start(engine="mine", level="Hard")
    opponent = c.upcoming_opponents()[0][0]
    named = c.their_plays(opponent)
    assert len(named) == 6 and set(named) <= library.NAMES and not c.their_plays(c.team_id)
    assert len({tuple(c.their_plays(t)) for t in list(c.season.teams)[:40] if t != c.team_id}) > 30  # to suit each roster
    why = " ".join(c.suggest_gameplan(opponent)[1])
    assert "Defend their" not in why or named[0] in why
    live = c.start_live_game()
    opp = live.other.id
    assert live.team.staff_calls is None and live.other.staff_calls and live.team.staff_looks is None
    live.advance("end")
    ran = {p["detail"]["play"] for p in live.game.possession_log if p["offense"] == live.opp and p.get("detail")}
    assert ran - {"Transition", "Second chance"} and ran <= library.NAMES | {"Transition", "Second chance"}
    assert set(c.their_plays(opp)) & ran
    played = {p["detail"]["defense"] for p in live.game.possession_log if p["offense"] == live.user and p.get("detail")} - {None}
    assert len(c.their_defenses(opp)) == 4 and len(played) >= 3 and played <= library.GUARDS and not c.their_defenses(c.team_id)


def test_volatility_lets_underdogs_win(isolated_data):
    c = start(engine="simple", level="Easy", volatility=50)
    assert c.season.volatility == 50 and Career.load(c.save_path).volatility == 50
    drawn = [c.season.swing() for _ in range(4000)]
    assert abs(sum(drawn) / 4000) < .6 and 9 < (sum(x * x for x in drawn) / 4000) ** .5 < 11  # nobody gets better on average
    live = c.start_live_game()
    assert live.swing == 10 and abs(live.game.edge) > 0
    live.edge = 15
    unsure = live.win_probability()
    live.swing = 0.0
    assert unsure < live.win_probability()  # and you can't be as sure of a game
    live.advance("end")
    c.finish_live_game()
    c.set_volatility(0)
    state = c.season.rng.getstate()
    assert c.season.swing() == 0.0 and c.season.rng.getstate() == state  # seasons play out as before
    with pytest.raises(ValueError):
        c.set_volatility(101)
    assert difficulty.UPSETS["at"] == [0, 25, 50, 75, 100] and all(row == sorted(row) for _, row in difficulty.UPSETS["chances"])


def test_old_saves_start_on_easy(isolated_data):
    c = start(level="Hard")
    c.opponents = c.season.opponents = None
    c.save()
    old = Career.load(c.save_path)
    assert old.opponents.level == "Easy" and not any(old.opponents.base.values())
    old.play_until_next_game()
    assert old.media.columns


def test_testing_plans_leaves_the_season_alone(isolated_data):
    c = start(engine="mine", level="Hard")
    opponent = c.upcoming_opponents()[0][0]
    state, fatigue = c.season.rng.getstate(), [p.fatigue for p in c.team.roster]
    seen = []
    found = c.test_gameplans(opponent, {"No plan": None, "Staff": c.suggest_gameplan(opponent)[0]}, 5, seen.append)
    assert set(found) == {"No plan", "Staff"} and seen[-1] == 1.0
    assert all(r["margin"] == pytest.approx(r["scored"] - r["allowed"]) and r["error"] > 0 for r in found.values())
    assert c.season.rng.getstate() == state and [p.fatigue for p in c.team.roster] == fatigue and not c.season.games
    with pytest.raises(ValueError):
        c.test_gameplans(opponent, {"x": {"attack": "nobody"}}, 5)
