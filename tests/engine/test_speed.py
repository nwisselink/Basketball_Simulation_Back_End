"""Shortcuts the engines take must never change an answer."""
import copy
import pickle
import random

import pytest

from basketball_sim.engine.advanced import AdvancedGame
from basketball_sim.engine.boxscore import draw
from basketball_sim.engine.intermediate import IntermediateGame
from basketball_sim.engine.schemes import team_scheme
from basketball_sim.simulation.coaching import playcalling


def test_draw_is_what_choices_gives():
    a, b, numbers = random.Random(1), random.Random(1), random.Random(2)
    for _ in range(3000):
        weights = [numbers.choice((0, numbers.random(), 3 * numbers.random())) for _ in range(numbers.randint(1, 9))] + [.1]
        options = list(range(len(weights)))
        assert draw(a, options, weights) == b.choices(options, weights=weights)[0]
    assert a.getstate() == b.getstate()


def test_remembered_choices_follow_the_roster(team_factory):
    team = team_factory(team_id="same", spread=20)
    calls, looks, scheme = playcalling.staff_calls(team), playcalling.staff_looks(team), team_scheme(team)
    calls["mine"], looks["mine"], scheme["play"] = 1, 1, "mine"  # nobody else sees what a caller does with it
    assert "mine" not in {*playcalling.staff_calls(team), *playcalling.staff_looks(team), team_scheme(team)["play"]}
    seen = set()
    for i, p in enumerate(team.roster[:6]):
        for k in p.ratings:
            p.ratings[k] = 30 + (37 * i + 11 * len(k)) % 60  # in place, as players improve
        seen.add(tuple(playcalling.staff_calls(team)))
        assert list(playcalling.staff_calls(team)) == [p["name"] for p, _ in playcalling.pick_plays(team)]
    assert len(seen) > 1
    team.coach = {**team.coach, "scheme": {"play": "Horns"}}
    assert team_scheme(team)["play"] == "Horns"


@pytest.mark.parametrize("cls", [IntermediateGame, AdvancedGame])
def test_a_saved_game_goes_on_the_same(cls, rules, settings, team_factory):
    home, away = team_factory(team_id="h"), team_factory(team_id="a")
    for t in (home, away):
        t.staff_calls, t.staff_looks = playcalling.staff_calls(t), playcalling.staff_looks(t)
    game = cls(home, away, rules=rules, engine=settings["engine"], rng=random.Random(4))
    game.start()
    for _ in range(60):
        game.step()
    assert game.quick and "_quick" not in game.__getstate__()
    others = [pickle.loads(pickle.dumps(game)), copy.deepcopy(game)]
    for g in (game, *others):
        while not g.finished:
            g.step()
    assert all(g.result() == game.result() and g.rng.getstate() == game.rng.getstate() for g in others)
