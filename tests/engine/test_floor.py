"""Pass by pass: the ball's path through a possession, and everybody's place along the way."""
import math
import random
from collections import Counter

import pytest

from basketball_sim.engine import floor
from basketball_sim.engine.advanced import AdvancedGame, moving
from basketball_sim.engine.schemes import PLAYS


@pytest.fixture
def games(rules, settings, team_factory):
    def _games(n=12, track=True, **away):
        out, rng = [], random.Random(5)
        for _ in range(n):
            a, b = team_factory(name="A", spread=8), team_factory(name="B", spread=8)
            for t in (a, b):
                for i, p in enumerate(t.roster):
                    p.id = f"{t.name}{i}"
            g = AdvancedGame(a, b, rules=rules, engine=settings["engine"], neutral_site=True, rng=rng)
            g.tactics["away"].update(away)
            g.track = track
            out.append(g.run())
        return out
    return _games


def trips(results):
    for r in results:
        for p in r["possession_log"]:
            for k, path in enumerate(p.get("detail", {}).get("paths", ())):
                d = p["detail"]
                play, rules = ("Second chance", None) if k else (d["play"], d["defense"])
                yield p, d, k, path, floor.frames(path, play, rules, None if k else d["coverage"])


def test_every_play_has_a_formation():
    assert set(floor.FORMATIONS) == set(PLAYS) and all(len(f) == 5 for f in floor.FORMATIONS.values())


def test_paths_tell_the_same_story_as_the_log(games):
    kinds = Counter()
    for p, d, k, path, touches in trips(games()):
        side = p["offense"]
        assert touches[0].kind == "s" and touches[-1].kind in "xt"
        assert all(t.kind == "p" for t in touches[1:-1])
        assert all(a.player != b.player for a, b in zip(touches, touches[1:]) if b.kind == "p")  # nobody passes to himself
        kinds[touches[-1].kind] += 1
        if k == 0:
            assert d["passes"] == len(touches) - 2
        if k == len(d["paths"]) - 1 and p["end"] == "turnover":
            assert touches[-1].kind == "t" and p[side][touches[-1].player] == p["player"]
        for t in touches:
            for x, y in [t.ball, *t.offense, *t.defense]:
                assert abs(x) <= 25 and -5 <= y <= 41
            assert t.offense[t.player] == t.ball and len(t.defense) == 5
        assert touches == floor.frames(path, "Second chance" if k else d["play"], None if k else d["defense"], None if k else d["coverage"])
    assert kinds["x"] > 4 * kinds["t"] > 0


def test_the_last_touch_is_the_shot(games):
    checked = 0
    for p, d, k, _, touches in trips(games()):
        if len(d["paths"]) == 1 and len(d["shots"]) == 1:
            x, y, *_, assist, _ = d["shots"][0]
            shot = touches[-1]
            assert math.hypot(shot.ball[0] - x, shot.ball[1] - y) < 1.5
            assert p[p["offense"]][shot.player] == p["shots"][0][2]
            if assist:  # only the man who passed to the shooter gets one
                assert p[p["offense"]][touches[-2 if touches[-2].player != shot.player else -3].player] == assist
            checked += 1
    assert checked > 500


def test_logging_does_not_change_the_game(games):
    a, b = games(4, track=False), games(4)
    lines = [[[{k: v for k, v in row.items() if k != "name"} for side in r["box_score"].values() for row in side] for r in x] for x in (a, b)]
    assert [r["final"] for r in a] == [r["final"] for r in b] and lines[0] == lines[1]


def test_defenses_stand_differently(games):
    def big(**away):  # how far from the rim the biggest defender is
        spots = [math.hypot(*t.defense[-1]) for p, _, k, _, touches in trips(games(6, **away)) if p["offense"] == "home" and not k
                 and p["detail"]["defense"] for t in touches[1:]]
        return sum(spots) / len(spots)

    assert big(defense="2-3 zone") < big(defense="Man", switching="Never") - 2


def test_passes_average_what_the_play_asks_for():
    rng = random.Random(2)
    for mean in (.5, 1.7, 3.4):
        go_on, total = moving(mean), 0
        for _ in range(20000):
            n = 0
            while rng.random() < go_on[n]:
                n += 1
            total += n
        assert total / 20000 == pytest.approx(mean, abs=.06)


def test_areas_have_names():
    assert floor.area(0, 1) == "At the rim" and floor.area(-22, 1) == "Left corner" and floor.area(0, 26) == "Top"
    assert floor.area(16, 20) == "Right wing" and floor.area(0, 9) == "Paint" and floor.area(12, 10) == "Mid-range"
