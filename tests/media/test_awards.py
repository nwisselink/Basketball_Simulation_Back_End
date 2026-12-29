"""Season awards."""
from basketball_sim.simulation.career import Career
from basketball_sim.simulation.media import awards
from tests.conftest import MINI_SEASON


def test_awards_come_out_stage_by_stage(isolated_data):
    _, membership = isolated_data
    c = Career("Awards", membership["acc"][0], start_season=MINI_SEASON, seed=3)
    assert c.season.awards == {} and c.award_rows() == []
    c.play_until_next_game()
    leaders = c.award_race(3)
    assert len(leaders["poy"]) == 3 and leaders["poy"][0]["PPG"] > 0
    assert c.season.awards == {}  # the race hands nothing out
    c.sim_regular_season()
    assert set(c.season.awards) == {"conference"}
    c.sim_to_selection_sunday()
    assert set(c.season.awards) == {"conference", "national"}
    c.play_postseason()
    assert set(c.season.awards) == {"conference", "national", "tournament"}
    assert c.season.awards["tournament"]["mop"]["team"] == c.season.ncaa["champion"]
    assert c.history[-1]["awards"]["poy"]["name"] == c.season.awards["national"]["poy"]["name"]
    assert {r["award"] for r in c.stats_table("awards")} >= {"National Player of the Year", "All-America 1st Team"}
    assert all(r["you"] for r in c.award_rows(mine=True))

    # Honors follow a player into next season's roster
    returning = {p["id"] for r in c.season.rosters.values() for p in r["players"]
                 if p.get("honors") and p["eligibility_remaining"] > 1}
    c.begin_offseason()
    c.finish_offseason()
    after = {p["id"] for r in c.season.rosters.values() for p in r["players"] if p.get("honors")}
    assert after and after <= returning


def test_awards_in_batch_seasons(mini_league):
    first, second = mini_league["seasons"][:2]
    n = first.awards["national"]
    for key in ("first", "second", "third", "freshmen", "defense"):
        assert len(n[key]) == 5
    teams = [p["id"] for key in ("first", "second", "third") for p in n[key]]
    assert len(set(teams)) == 15 and n["poy"]["id"] == n["first"][0]["id"]
    assert n["foy"]["class"] == "FR"
    assert "mip" not in n and "transfer" not in n  # nobody has a last season yet
    assert "mip" in second.awards["national"] and "transfer" in second.awards["national"]
    for conf, members in first.membership.items():
        a = first.awards["conference"][conf]
        assert all(p["team"] in members for p in a["first"] + a["second"])
        assert a["coy"]["team"] in members and a["poy"]["id"] == a["first"][0]["id"]
    # National sixth man comes off the bench
    six = n["sixth"]
    assert six["id"] not in awards._starters(first.teams[six["team"]])
    assert mini_league["history"][0]["awards"]["mop"]["team"] == first.ncaa["champion"]
    assert (mini_league["root"] / "seasons" / MINI_SEASON / "results" / "awards.json").exists()
