"""Where the shots of a live game were taken."""
import math
import random

import pytest

from basketball_sim.engine.advanced import AdvancedGame
from basketball_sim.engine.boxscore import likely_spot
from basketball_sim.engine.game_engine import Game
from basketball_sim.engine.intermediate import IntermediateGame


def beyond_the_arc(x, y):
    return math.hypot(x, y) >= 21.9 or abs(x) >= 21.5


@pytest.mark.parametrize("cls", [Game, IntermediateGame, AdvancedGame])
def test_every_shot_has_a_spot(cls, rules, settings, team_factory):
    for seed in range(5):
        g = cls(team_factory(name="H"), team_factory(name="A"), rules=rules, engine=settings["engine"], rng=random.Random(seed))
        g.track = True
        g.go_live()
        res = g.run()
        shots = [(p["side"], p["kind"], p["text"], p["shot"]) for p in g.plays if p["kind"] in ("score", "miss")]
        assert not any("shot" in p for p in g.plays if p["kind"] not in ("score", "miss"))
        for side in ("home", "away"):
            box, mine = res["team_stats"][side], [s for which, _, _, s in shots if which == side]
            threes = [s for s in mine if s["value"] == 3]
            assert (len(mine), sum(s["made"] for s in mine)) == (box["FGA"], box["FGM"])
            assert (len(threes), sum(s["made"] for s in threes)) == (box["3PA"], box["3PM"])
        for _, kind, text, s in shots:
            assert s["made"] == (kind == "score") and s["name"] in text and ("guess" in s) == (cls is Game)
            assert abs(s["x"]) <= 25 and -5.25 <= s["y"] <= 42
            assert beyond_the_arc(s["x"], s["y"]) if s["value"] == 3 else math.hypot(s["x"], s["y"]) <= 22.2
        logged = [spot[:2] for p in res["possession_log"] for spot in p.get("detail", {}).get("shots", ())]
        assert cls is Game or logged == [[s["x"], s["y"]] for *_, s in shots]


def test_a_likely_spot_fits_the_shot():
    rng = random.Random(1)
    for i in range(3000):
        value = rng.choice((2, 3))
        distance = round(rng.uniform(22, 32) if value == 3 else rng.uniform(0, 22), 1)
        x, y = likely_spot(value, distance, i)
        assert (x, y) == likely_spot(value, distance, i)
        assert math.hypot(x, y) == pytest.approx(distance, abs=.01) and abs(x) <= 24.01 and y > -5.25
        assert (math.hypot(x, y) >= 22.15 or abs(x) >= 21.65) == (value == 3)
