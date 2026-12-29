"""In-season recruiting (coach mode)."""
import pytest

from basketball_sim.simulation.career import Career
from tests.conftest import MINI_SEASON


@pytest.fixture
def career(isolated_data):
    _, membership = isolated_data
    return Career("Recruiter", membership["acc"][0], start_season=MINI_SEASON, seed=5)


def test_plan_limits(career):
    ids = [r["id"] for r in career.season_recruit_rows(limit=30)]
    ic = career.recruits.ic
    for bad in ({"nobody": 5}, {ids[0]: ic["max_hours_per_recruit"] + 1},
                {i: ic["max_hours_per_recruit"] for i in ids[:4]}, {i: 1 for i in ids[:ic["max_targets"] + 1]}):
        with pytest.raises(ValueError):
            career.set_recruiting_plan(bad)
    career.set_recruiting_plan({ids[0]: 20, ids[1]: 10, ids[2]: 0})
    assert career.recruits.plan == {ids[0]: 20, ids[1]: 10}
    assert {r["id"] for r in career.season_recruit_rows(targets_only=True)} == set(ids[:2])


def test_hours_raise_interest_but_ratings_stay_hidden(career):
    rec = career.recruits
    pid = next(p for p, w in rec.decision_week.items() if w is None and rec.considers_user(p))  # won't commit during the test
    score, chance = rec.user_score(pid), rec.win_probability(pid)
    rec.set_plan({pid: 20})
    rec.advance_to(3)
    assert rec.invested[pid] == 60
    assert rec.user_score(pid) > score and rec.win_probability(pid) > chance
    assert rec.scouting_report(pid) == (None, None)


def test_scouting_points(career):
    rec, scouts = career.recruits, career.scouts
    assert rec.scouts is scouts
    row = career.season_recruit_rows(limit=1)[0]
    pid, player, before = row["id"], rec.by_id[row["id"]], scouts.points
    assert row["ovr"] is None and row["potential"] is None
    assert career.scout([pid]) == scouts.cost("ovr")
    assert rec.scouting_report(pid) == (pytest.approx(sum(player["ratings"].values()) / 10, abs=0.06), None)
    career.scout([pid], [pid])  # what is known is free
    assert rec.scouting_report(pid)[1] == player["potential"]
    assert scouts.points == before - scouts.cost("ovr") - scouts.cost("potential")
    with pytest.raises(ValueError):
        career.scout([r["id"] for r in rec.pool[:200]])
    points = scouts.points
    rec.advance_to(2)
    assert scouts.points == points + 2 * scouts.weekly
    career.ask_scouts()
    assert scouts.points < points
    weekly = rec.ic["scouting"]["weekly_points"]
    assert weekly["power"] > weekly["high_major"] > weekly["mid_major"] > weekly["low_major"] > 0


def test_only_schools_on_the_list_can_recruit_him(career):
    rec = career.recruits
    assert all(1 <= len(v) <= 20 for v in rec.lists.values())
    cold = next(r["id"] for r in rec.pool if not rec.considers_user(r["id"]))
    assert rec.interest(cold) == ("Not interested", None) and rec.win_probability(cold) == 0
    with pytest.raises(ValueError):
        career.set_recruiting_plan({cold: 5})
    assert cold not in {r["id"] for r in career.season_recruit_rows()}
    assert cold in {r["id"] for r in career.season_recruit_rows(considering_only=False)}


def test_nobody_commits_to_you_without_an_offer(career):
    rec = career.recruits
    rec.advance_to(rec.total_weeks)
    assert rec.commits
    assert not rec.user_commits()


def test_programs_never_take_more_than_their_openings(career):
    rec = career.recruits
    rec.auto = True
    rec.advance_to(rec.total_weeks)
    teams = list(rec.commits.values())
    for t, school in rec.schools.items():
        assert teams.count(t) == school["spots"] - school["needs"]["open"] <= school["spots"]
        assert school["needs"]["open"] >= 0
    assert rec.user_commits()
    assert not set(rec.plan) & set(rec.commits)


def test_recruiting_moves_with_the_calendar(career):
    assert career.recruits.week == 0
    career.play_next_round()
    career.play_next_round()
    assert career.recruits.week == career.week > 0
    career.sim_regular_season()
    assert career.recruits.commits
    before = career.recruits.week
    career.play_postseason()
    assert career.recruits.week == career.recruits.total_weeks > before


def test_auto_recruiting_runs_everything_and_signees_join(isolated_data):
    _, membership = isolated_data
    career = Career("Auto", membership["acc"][0], start_season=MINI_SEASON, seed=5, auto_recruiting=True)
    with pytest.raises(ValueError):
        career.set_recruiting_plan({})
    career.sim_rest_of_season()
    committed = {p["id"] for p in career.recruits.user_commits()}
    everyone = dict(career.recruits.commits)
    assert committed
    career.begin_offseason()
    state = career.offseason_state
    assert committed <= {p["id"] for p in state["rosters_next"][career.team_id]["players"]}
    assert not set(everyone) & {r["id"] for r in state["board"]}
    assert len(career.offers) <= career.max_offers and (career.offers or not career.open_spots)

    report = career.finish_offseason()
    size = career.settings["roster_generation"]["roster_size"]
    where = {}
    for t, roster in career.season.rosters.items():
        assert len(roster["players"]) == size, t
        for p in roster["players"]:
            assert where.setdefault(p["id"], t) == t
    assert all(where[pid] == t for pid, t in everyone.items())
    assert {s["id"] for s in report["signed"] if s["when"] == "in season"} == committed
    assert career.recruits.week == 0 and career.recruits.auto  # next class is up, still automatic
    assert not set(career.recruits.by_id) & set(where)


def test_old_saves_are_upgraded(career):
    career.play_next_round()
    del career.recruits, career.media, career.auto_recruiting, career.week
    career.save()
    loaded = Career.load(career.save_path)
    assert loaded.recruits and loaded.media.polls and loaded.auto_recruiting is False
    loaded.play_next_round()
