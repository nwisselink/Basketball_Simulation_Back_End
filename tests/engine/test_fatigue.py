import pytest


def test_on_court_players_tire_and_log_minutes(team_factory):
    team = team_factory()
    lineup = list(team.get_lineup())
    team.update_game_progress(30, fatigue_on=0.02, recovery_off=0.01)
    for p in lineup:
        assert p.fatigue == pytest.approx(0.02)
        assert p.minutes_played == pytest.approx(0.5)


def test_bench_recovers_but_not_below_zero(team_factory):
    team = team_factory()
    bench = [p for p in team.roster if p not in team.get_lineup()]
    bench[0].fatigue = 0.05
    team.update_game_progress(30, fatigue_on=0.01, recovery_off=0.02)
    assert bench[0].fatigue == pytest.approx(0.03)
    assert all(p.fatigue >= 0 for p in bench)
    team.update_game_progress(30, fatigue_on=0.01, recovery_off=0.5)
    assert all(p.fatigue == 0 for p in bench)


def test_exhausted_player_is_subbed_out(team_factory):
    team = team_factory()
    tired = team.get_lineup()[0]
    tired.fatigue = 0.9
    team.substitute()
    assert tired not in team.get_lineup()
    assert len(team.get_lineup()) == 5


def test_tired_player_stays_in_when_no_one_can_replace_him(team_factory):
    team = team_factory(n=5)
    tired = team.get_lineup()[0]
    tired.fatigue = 0.9
    team.substitute()
    assert tired in team.get_lineup()


def test_fatigue_accumulates_over_a_game(team_factory, rules, settings, rng):
    from basketball_sim.engine.game_engine import Game
    home, away = team_factory(name="Home"), team_factory(name="Away")
    Game(home, away, rules=rules, engine=settings["engine"], rng=rng).run()
    assert any(p.fatigue > 0 for p in home.roster)
    assert all(p.fatigue >= 0 for p in home.roster + away.roster)
