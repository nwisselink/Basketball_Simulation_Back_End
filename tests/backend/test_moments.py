"""The steps of a year and its milestones, at every point of it and for different endings."""
import pytest

from backend import career_moments, career_views
from basketball_sim.simulation.career import Career
from tests.conftest import MINI_SEASON


def look(c, seen):
    steps, now = career_moments.steps(c), career_moments.moment(c)
    assert [s["state"] for s in steps].count("now") == 1 and len(steps) == 6
    if now:
        assert now["title"] and now["after"] and all(isinstance(t, str) and t for t in now["text"] + now["after"])
        seen.setdefault(now["key"].split(":")[1], now)
    return now


@pytest.mark.parametrize("team,seed", [("durham", 3), ("lawrence", 4), ("tuscaloosa", 5), ("spokane", 6)])
def test_a_year_of_milestones(isolated_data, team, seed):
    _, membership = isolated_data
    team = team if any(team in m for m in membership.values()) else membership["wcc"][0]
    c, seen = Career("Year", team, start_season=MINI_SEASON, seed=seed), {}
    look(c, seen)
    while c.phase == "regular_season":
        c.play_next_round()
        look(c, seen)
    assert {"start", "conference"} <= set(seen) and ("tourney" in seen or "missed" in seen)
    while c.phase == "postseason":
        out = career_views.postseason(c)
        ids = [g["id"] for g in out["games"]]
        assert ids == list(range(len(ids)))
        for g in out["games"]:
            assert g["next"] is None or g["next"] > g["id"]
            if g["next"] is not None and g["played"]:
                assert out["games"][g["next"]]["teams"][g["slot"]]["id"] == next(t["id"] for t in g["teams"] if t["won"])
        assert bool(out["stakes"]) == (not c.field_selected or c.still_alive)
        now = look(c, seen)
        assert now["over"] == (c.field_selected and not c.still_alive)
        c.play_next_postseason_day()
    now = look(c, seen)
    assert now["over"] and now["key"].endswith(("complete", "champions"))
    if c.season.ncaa["champion"] != c.team_id:
        assert "left_out" in seen or "ncaa_lost" in seen  # the end of the user's season is never silent
    c.begin_offseason()
    assert look(c, seen)["go"][0] == "recruiting"


def test_projected_brackets_are_whole(isolated_data):
    _, membership = isolated_data
    c = Career("Lines", membership["acc"][0], start_season=MINI_SEASON, seed=3)
    for p in career_views.brackets(c)["projections"].values():
        assert len(p["games"]) == 63 and p["games"][-1]["next"] is None and p["games"][-1]["round"] == "Championship"
        for g in p["games"][:-1]:
            there = p["games"][g["next"]]["teams"][g["slot"]]
            assert there["teams"] == next(t for t in g["teams"] if t["won"])["teams"]
    for p in c.media.projections.values():
        del p["ratings"]  # a save from before they were kept
    for p in career_views.brackets(c)["projections"].values():
        assert len(p["games"]) == 63 and all(g["teams"] == [None, None] for g in p["games"] if g["round"] != "Round of 64")
