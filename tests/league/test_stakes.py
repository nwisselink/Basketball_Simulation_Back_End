"""What a win or a loss in a conference tournament is worth."""
from basketball_sim.simulation.career import Career
from basketball_sim.simulation.league import stakes
from tests.conftest import MINI_SEASON


def test_stakes_through_the_conference_tournaments(isolated_data):
    _, membership = isolated_data
    c = Career("March", membership["acc"][0], start_season=MINI_SEASON, seed=3)
    season = c.season
    assert stakes.outlook(season, c.team_id) is None
    c.sim_regular_season()
    alive = next(t for t in season.conf_tourney["wcc"]["field"])
    before = {k: list(g["teams"]) for k, g in enumerate(season.postseason_games)}
    while not c.field_selected:
        for team in (c.team_id, alive):
            out = stakes._outlook(season, team)
            playing = any(g["winner"] is None and team in g["teams"] for g in season.postseason_games)
            assert bool(out["next"]) == playing
            for x in [out["now"], *([out["win"], out["lose"], *out["finishes"]] if playing else [])]:
                assert 0 <= x["bid"] <= 1 and (x["seeds"] is None or 1 <= x["seeds"][0] <= x["seeds"][1] <= 16)
            if playing:
                assert out["finishes"][-1]["round"] is None and out["finishes"][-1]["bid"] == 1  # the champion is in
                assert out["win"]["bid"] >= out["lose"]["bid"]
                assert abs(sum(f["chance"] for f in out["finishes"]) - 1) < 0.15
                if out["next"]["round"] == "final":
                    assert out["win"]["bid"] == 1
            elif season.conf_tourney[season.team_conf[team]]["champion"] == team:
                assert out["now"]["bid"] == 1
        c.play_next_postseason_day()
    assert stakes.outlook(season, c.team_id) is None
    assert all(None in t or before[k] == t for k, t in before.items())


def test_looking_changes_nothing(isolated_data):
    _, membership = isolated_data
    results = []
    for look in (True, False):
        c = Career("Look", membership["sec"][0], start_season=MINI_SEASON, seed=8, overwrite=True)
        c.sim_regular_season()
        if look:
            first = stakes.outlook(c.season, c.team_id)
            assert stakes.outlook(c.season, c.team_id) is first  # worked out once a day
        c.play_postseason()
        results.append([(g["home"], g["home_score"], g["away_score"]) for g in c.season.games])
    assert results[0] == results[1]
