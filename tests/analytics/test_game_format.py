"""The compact format of the league's games: nothing is lost, whatever the engine."""
import copy

import pytest

from basketball_sim.analytics import game_format
from basketball_sim.engine.advanced import AdvancedGame
from basketball_sim.engine.game_engine import Game
from basketball_sim.engine.intermediate import IntermediateGame


@pytest.fixture
def play(team_factory):
    def _play(engine, seed=3):
        import random
        game = engine(team_factory(name="A", spread=8), team_factory(name="B", spread=8), rng=random.Random(seed))
        game.track = True
        return game.run()
    return _play


def stored(result):
    """What should come back: everything that is kept, without the names."""
    out = copy.deepcopy({k: result[k] for k in game_format.KEEP})
    for rows in out["box_score"].values():
        for r in rows:
            del r["name"]
    return out


@pytest.mark.parametrize("engine", [Game, IntermediateGame, AdvancedGame])
def test_every_engine_comes_back_exactly(play, engine):
    for seed in range(8):
        result = play(engine, seed)
        data, paths = game_format.pack(result)
        assert data[:1] == b"\x01"  # not the JSON it falls back to
        assert bool(paths) == (engine is AdvancedGame)
        back = game_format.unpack(data, paths)
        assert back == stored(result) and isinstance(back["team_stats"]["home"]["MIN"], int)
        assert len(data) + len(paths or b"") < 0.6 * len(game_format.pack_json(stored(result)))


def test_without_the_paths_only_they_are_gone(play):
    result = play(AdvancedGame)
    want = stored(result)
    for p in want["possession_log"]:
        if p.get("detail"):
            p["detail"]["paths"] = None
    assert game_format.unpack(game_format.pack(result)[0]) == want


def test_what_does_not_fit_is_kept_as_json(play):
    def changed(change):
        result = play(AdvancedGame)
        change(result, next(p for p in result["possession_log"] if p.get("detail") and p["detail"]["shots"]))
        return result

    for change in (lambda g, p: p.update(new=1), lambda g, p: p["detail"].update(new=1), lambda g, p: p.update(seconds=12.345),
                   lambda g, p: p["home"].pop(), lambda g, p: p["detail"]["shots"][0].append(1), lambda g, p: p.update(points=None),
                   lambda g, p: g["box_score"]["home"][0].update(DUNKS=1), lambda g, p: g["box_score"]["home"][0].update(PTS=99),
                   lambda g, p: g["team_stats"]["home"].update(DUNKS=1), lambda g, p: g.pop("team_stats")):
        result = changed(change)
        data, paths = game_format.pack(result)
        assert data[:1] == b"x" and paths is None
        assert game_format.unpack(data) == {k: result[k] for k in game_format.KEEP if k in result}


def test_texts_that_are_not_in_the_list(play):
    """Plays a coach drew have names of their own."""
    result = play(AdvancedGame)
    for p in result["possession_log"]:
        if p.get("detail") and p["detail"]["play"] == "Transition":
            p["detail"]["play"] = "Fünf raus, “schnell”"
    data, paths = game_format.pack(result)
    assert data[:1] == b"\x01" and game_format.unpack(data, paths) == stored(result)


def test_games_from_a_newer_version_are_refused(play):
    data, _ = game_format.pack(play(Game))
    with pytest.raises(ValueError, match="newer"):
        game_format.unpack(b"\x02" + data[1:])


def test_the_list_of_texts_only_grows():
    """Saved games have the places in this list. Adding to the end is fine; then change these numbers."""
    assert len(game_format.TEXTS) == len(set(game_format.TEXTS)) >= 79
    assert (game_format.TEXTS[5], game_format.TEXTS[20], game_format.TEXTS[60], game_format.TEXTS[78]) == \
        ("free_throws", "Transition", "Drive and kick", "2-2-1 press")
