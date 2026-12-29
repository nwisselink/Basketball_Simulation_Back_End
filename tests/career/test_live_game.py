"""Coaching a game live."""
import pickle

import pytest

from basketball_sim.simulation.career import Career
from basketball_sim.simulation.coaching.live_game import LiveGame
from tests.conftest import MINI_SEASON


@pytest.fixture
def make(rules, settings, team_factory):
    def _make(seed=1, **kw):
        home, away = team_factory(name="Home", spread=8), team_factory(name="Away", spread=8)
        return LiveGame(home, away, "away", rules, settings["engine"], neutral=True, seed=seed, **kw)
    return _make


def test_play_through_every_stop(make):
    live = make()
    assert live.win_probability() == pytest.approx(0.5)
    assert live.advance("possession") and live.minutes_played() > 0
    assert live.advance("stoppage") and live.stop_reason
    live.advance("period")
    assert live.game.period == 2 and live.minutes_played() == 20
    live.advance("end")
    assert live.finished and live.win_probability() in (0, 1)
    res = live.result()
    for side in ("home", "away"):
        assert sum(r["PTS"] for r in res["box_score"][side]) == res["final"][side]
        assert sum(r["MIN"] for r in res["box_score"][side]) == pytest.approx(
            200 + 25 * res["final"]["overtimes"], abs=1)
    last = res["plays"][-1]
    assert last["text"] == "Final" and (last["home"], last["away"]) == (res["final"]["home"], res["final"]["away"])
    assert live.margins[-1][1] == live.margin
    for change in (lambda: live.set_tactics(tempo="Push"), live.call_timeout):
        with pytest.raises(RuntimeError):
            change()


def test_plays_track_the_score(make):
    live = make(seed=4)
    live.advance("end")
    home = away = 0
    for p in live.game.plays:
        assert p["home"] >= home and p["away"] >= away
        home, away = p["home"], p["away"]
    kinds = {p["kind"] for p in live.game.plays}
    assert {"score", "miss", "rebound", "turnover", "foul", "free_throw", "sub", "period"} <= kinds


def test_manual_subs_stick_until_auto_is_back(make):
    live = make()
    bench = [p.id for p in live.team.roster if p not in live.team.get_lineup()][:5]
    live.set_lineup(bench)
    for _ in range(30):
        live.advance("possession")
    assert {p.id for p in live.team.get_lineup()} == set(bench)
    assert live.team.get_lineup()[0].fatigue > 0
    live.auto_subs()
    live.advance("period")
    assert {p.id for p in live.team.get_lineup()} != set(bench)
    for bad in (bench[:4], bench[:4] + bench[:1], bench[:4] + ["nobody"]):
        with pytest.raises(ValueError):
            live.set_lineup(bad)
    live.team.roster[0].fouls = live.team.foul_limit
    with pytest.raises(ValueError):
        live.set_lineup([p.id for p in live.team.roster[:5]])


def test_automatic_rotation_spreads_minutes_and_closes_with_the_best(make):
    bench_by_half, off_target = 0, []
    for seed in range(12):
        live = make(seed=seed)
        live.advance("period")
        bench_by_half += sum(p.minutes_played > 0 for p in live.team.roster) > 7
        live.advance("end")
        if not live.game.overtimes:
            off_target += [abs(p.minutes_played - p.minutes) for p in live.team.roster if p.fouls < 5]
        if abs(live.margin) < 10:
            best = sorted((p for p in live.team.roster if p.fouls < 5), key=lambda p: -p.minutes)[:5]
            assert set(live.team.get_lineup()) == set(best)
    assert bench_by_half >= 10
    assert sum(off_target) / len(off_target) < 2


def test_foul_out_is_replaced_even_with_manual_subs(make):
    live = make()
    live.set_lineup([p.id for p in live.team.get_lineup()])
    star = live.team.get_lineup()[0]
    star.fouls = live.team.foul_limit
    live.advance("possession")
    assert star not in live.team.get_lineup() and len(live.team.get_lineup()) == 5
    assert live.stop_reason == "One of your players fouled out"


def test_tactics_change_the_game(make):
    def totals(**tactics):
        out = dict.fromkeys(("poss", "3PA", "FGA", "opp_tov"), 0)
        for seed in range(25):
            live = make(seed=seed)
            live.set_tactics(**tactics)
            live.advance("end")
            res = live.result()
            mine, theirs = res["team_stats"]["away"], res["team_stats"]["home"]
            out["poss"] += res["possessions"]
            out["3PA"] += mine["3PA"]
            out["FGA"] += mine["FGA"]
            out["opp_tov"] += theirs["TOV"]
        return out

    normal = totals()
    assert totals(tempo="Slow")["poss"] < normal["poss"] < totals(tempo="Push")["poss"]
    threes, rim = totals(shots="Shoot threes"), totals(shots="Attack the rim")
    assert threes["3PA"] / threes["FGA"] > normal["3PA"] / normal["FGA"] > rim["3PA"] / rim["FGA"]
    assert totals(defense="Press")["opp_tov"] > normal["opp_tov"]


def test_go_to_player_and_bad_calls(make):
    def attempts(go_to):
        n = 0
        for seed in range(15):
            live = make(seed=seed)
            star = live.team.get_lineup()[0]
            live.set_tactics(go_to=star.id if go_to else None)
            live.advance("end")
            n += live.game.data.player_stats[star]["FGA"]
        return n

    assert attempts(True) > 1.4 * attempts(False)
    for bad in ({"tempo": "Warp"}, {"zone": True}, {"go_to": "nobody"}):
        with pytest.raises(ValueError):
            make().set_tactics(**bad)


def test_fouling_on_purpose_stops_the_clock_and_sends_them_to_the_line(make):
    live = make()
    live.set_tactics(foul=True)
    while live.game.defense is not live.team:
        live.advance("possession")
    clock = live.game.clock
    plays = live.advance("possession")
    assert clock - live.game.clock == 5
    assert any(p["kind"] == "free_throw" and p["side"] == live.opp for p in plays)


def test_timeouts(make):
    live = make()
    for p in live.team.get_lineup():
        p.fatigue = 0.5
    live.game.scoring_run = (live.opp, 9)
    live.call_timeout()
    assert all(p.fatigue < 0.5 for p in live.team.get_lineup()) and live.game.scoring_run[1] == 0
    for _ in range(3):
        live.call_timeout()
    with pytest.raises(ValueError):
        live.call_timeout()


def test_live_game_pickles_midway(make):
    live = make()
    live.advance("stoppage")
    copy = pickle.loads(pickle.dumps(live))
    live.advance("end")
    copy.advance("end")
    assert copy.result() == live.result()


# ---------------------------
# In a career
# ---------------------------

@pytest.fixture
def career(isolated_data):
    _, membership = isolated_data
    return Career("Live", membership["acc"][0], start_season=MINI_SEASON, seed=21)


def test_coached_game_counts_once(career):
    live = career.start_live_game()
    live.advance("stoppage")
    for blocked in (career.play_next_round, career.sim_regular_season, career.start_live_game,
                    lambda: career.set_rotation(None, None)):
        with pytest.raises(RuntimeError):
            blocked()
    with pytest.raises(RuntimeError):
        career.finish_live_game()
    career.save()
    career = Career.load(career.save_path)  # quit and come back mid-game
    assert career.live.team is career.team
    career.live.advance("end")
    final = career.live.result()["final"]
    before = career.season.next_round
    games = career.finish_live_game()
    assert career.live is None and career.season.next_round == before + 1
    assert len(games) == 1 and (games[0]["home_score"], games[0]["away_score"]) == (final["home"], final["away"])
    assert career.games_played() == 1 and not career.season.finished_games
    teams = [t for g in career.season.games if g["date"] == games[0]["date"] for t in (g["home"], g["away"])]
    assert len(teams) == len(set(teams))
    row = next(r for r in career.schedule_rows() if r["result"])
    assert career.box_score(row["game_index"])["plays"]


def test_coach_through_the_postseason(career):
    career.sim_regular_season()
    coached = 0
    while career.phase == "postseason":
        live = career.start_live_game()
        if not live:
            break
        live.advance("end")
        coached += 1
        assert len(career.finish_live_game()) == 1
    mine = [g for g in career.user_games(career.season.games) if g["type"] in ("ncaa", "conference_tournament")]
    assert coached == len(mine) > 0
    assert not career.still_alive
