"""The postseason played one date at a time."""
import pytest

from basketball_sim.simulation.career import Career
from tests.conftest import MINI_SEASON


@pytest.fixture
def career(isolated_data):
    _, membership = isolated_data
    c = Career("March", membership["acc"][0], start_season=MINI_SEASON, seed=3)
    c.sim_regular_season()
    return c


def test_day_by_day(career):
    season, cfg = career.season, career.season.season_cfg
    dates, rounds = [], {}
    while career.phase == "postseason":
        day = season.next_postseason_date
        if len(dates) == 2:  # save and resume mid-tournament
            career = Career.load(career.save_path)
            season = career.season
        games = career.play_next_postseason_day()
        assert games and {g["date"] for g in games} == {day}
        teams = [t for g in games for t in (g["home"], g["away"])]
        assert len(teams) == len(set(teams))  # nobody plays twice in a day
        dates.append(day)
        for g in games:
            if g["type"] == "ncaa":
                rounds.setdefault(g["round"], []).append(day)
        if day <= cfg["conference_tournaments_end"]:
            assert all(g["type"] == "conference_tournament" for g in games)
    assert dates == sorted(set(dates))
    assert dates[0] > cfg["regular_season_end"] and dates[-1] == cfg["championship_game"]
    assert {r: len(d) for r, d in rounds.items()} == {"first_four": 4, "r64": 32, "r32": 16, "s16": 8, "e8": 4,
                                                      "f4": 2, "final": 1}
    assert {r: len(set(d)) for r, d in rounds.items()} == {"first_four": 2, "r64": 2, "r32": 2, "s16": 2, "e8": 2,
                                                           "f4": 1, "final": 1}
    order = ["first_four", "r64", "r32", "s16", "e8", "f4", "final"]
    assert all(max(rounds[a]) < min(rounds[b]) for a, b in zip(order, order[1:]))
    assert all(g["winner"] in g["teams"] for g in season.postseason_games)
    assert career.phase == "season_complete" and career.history[-1]["champion"] == season.ncaa["champion"]


def test_play_to_next_game_and_upcoming_schedule(career):
    career.sim_to_selection_sunday()
    assert career.field_selected and career.phase == "postseason"
    assert not any(g["type"] == "ncaa" for g in career.season.games)
    alive = career.still_alive
    assert alive == any(not r["result"] for r in career.schedule_rows())
    mine = career.play_until_next_postseason_game()
    assert bool(mine) == alive
    career.play_postseason()
    assert not career.still_alive and all(r["result"] for r in career.schedule_rows())
