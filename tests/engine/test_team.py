import pytest

from basketball_sim.entities.team import Team


def test_rotation_template_sums_to_200_minutes(team_factory):
    team = team_factory(spread=10)
    assert sum(p.minutes for p in team.roster) == pytest.approx(200, abs=0.5)


def test_best_players_get_most_minutes(team_factory):
    team = team_factory(spread=10)
    ranked = sorted(team.roster, key=lambda p: -p.ovr)
    minutes = [p.minutes for p in ranked]
    assert minutes == sorted(minutes, reverse=True)


def test_initial_lineup_is_five_highest_minutes(team_factory):
    team = team_factory(spread=10)
    lineup = team.get_lineup()
    assert len(lineup) == 5
    assert min(p.minutes for p in lineup) >= max(p.minutes for p in team.roster if p not in lineup)


def test_ovr_share_allocation_when_no_template(rules, player_factory):
    roster = [player_factory(50 + i) for i in range(10)]
    team = Team("Share U", roster=roster, total_minutes=200, foul_limit=5)
    assert sum(p.minutes for p in team.roster) == pytest.approx(200, abs=0.5)
    assert len({p.minutes for p in team.roster}) > 1


def test_substitute_keeps_five_when_everyone_is_over_minutes(team_factory):
    team = team_factory()
    for p in team.roster:
        p.minutes_played = 99
    team.substitute()
    assert len(team.get_lineup()) == 5


def test_fouled_out_player_is_replaced(team_factory):
    team = team_factory()
    starter = team.get_lineup()[0]
    starter.fouls = team.foul_limit
    team.substitute()
    assert starter not in team.get_lineup()
    assert len(team.get_lineup()) == 5


def test_emergency_lineup_when_bench_exhausted(team_factory):
    team = team_factory(n=6)
    for p in team.roster:
        p.minutes_played = 99
    team.substitute()
    assert len(team.get_lineup()) == 5


def test_lineup_shrinks_only_when_fewer_than_five_eligible(team_factory):
    team = team_factory(n=6)
    for p in team.roster[:2]:
        p.fouls = team.foul_limit
    team.substitute()
    lineup = team.get_lineup()
    assert len(lineup) == 4
    assert all(p.fouls < team.foul_limit for p in lineup)


def test_reset_for_game_clears_state(team_factory):
    team = team_factory()
    for p in team.roster:
        p.fatigue, p.fouls, p.minutes_played = 0.5, 3, 20
    team.reset_for_game()
    assert all(p.fatigue == 0 and p.fouls == 0 and p.minutes_played == 0 for p in team.roster)
    assert len(team.get_lineup()) == 5


def test_college_defaults(player_factory):
    team = Team("Default U", [player_factory(60) for _ in range(13)])
    assert team.total_minutes == 200
    assert team.foul_limit == 5
    assert team.roster_size == 13
    assert sum(p.minutes for p in team.roster) == pytest.approx(200, abs=0.5)


def test_add_and_drop_player(team_factory, player_factory):
    team = team_factory(n=12)
    team.roster_size = 13
    newcomer = player_factory(70)
    team.add_player(newcomer)
    assert newcomer in team.roster
    team.drop_player(newcomer.name)
    assert newcomer not in team.roster
    assert sum(p.minutes for p in team.roster) == pytest.approx(200, abs=0.5)
