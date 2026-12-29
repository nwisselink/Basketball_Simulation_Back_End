"""The three computer rating systems."""
from types import SimpleNamespace

import pytest

from basketball_sim.simulation.media import ratings


def fake_season(games, ovr=None):
    """games: (winner, loser, margin) on neutral floors."""
    teams = sorted({t for g in games for t in g[:2]} | set(ovr or {}))
    return SimpleNamespace(
        teams={t: SimpleNamespace(roster=[SimpleNamespace(ovr=(ovr or {}).get(t, 60), minutes=40)]) for t in teams},
        games=[{"home": w, "away": l, "home_score": 70 + m, "away_score": 70, "neutral_site": True, "possessions": 68}
               for w, l, m in games])


def test_results_ignores_margin():
    close = [("a", "b", 1), ("b", "c", 1), ("c", "d", 1), ("a", "d", 1)]
    blowouts = [(w, l, 30) for w, l, _ in close]
    assert ratings.compute(fake_season(close))["results"] == ratings.compute(fake_season(blowouts))["results"]


def test_results_rewards_schedule():
    # x and y both go 1-0, but x beat a team that otherwise wins
    r = ratings.compute(fake_season([("x", "good", 5), ("good", "p", 5), ("good", "q", 5),
                                     ("y", "bad", 5), ("p", "bad", 5), ("q", "bad", 5)]))["results"]
    assert r["x"] > r["y"]


def test_victory_credit_has_diminishing_returns():
    c = ratings.victory_credit
    assert c(1) > 5 and c(10) - c(1) > c(30) - c(21) > 0
    assert c(-8) == -c(8) and c(0) == 0


def test_power_starts_from_talent_and_learns():
    talent = {"a": 70, "b": 60, "c": 60, "d": 50}
    before = ratings.compute(fake_season([], talent))
    assert before["power"]["a"] == pytest.approx(3.2 * 10, abs=0.1)
    assert set(before["results"].values()) == {50.0} and set(before["victory"].values()) == {0.0}
    after = ratings.compute(fake_season([("d", "a", 20)] * 12, talent))["power"]
    assert after["d"] > after["a"]


def test_every_team_is_rated_in_a_real_season(mini_league):
    s = mini_league["seasons"][0]
    r = s.computer_ratings()
    assert r is s.computer_ratings()  # cached until more games are played
    for system in ("results", "victory", "power", "sos"):
        assert set(r[system]) == set(s.teams)
        assert sorted(ratings.ranks(r[system]).values()) == list(range(1, len(s.teams) + 1))
    assert len({tuple(sorted(r[k], key=r[k].get)) for k in ("results", "victory", "power")}) == 3
