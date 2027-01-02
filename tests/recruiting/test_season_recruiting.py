"""In-season recruiting (coach mode)."""
import pytest

from basketball_sim.simulation.career import Career
from basketball_sim.simulation.recruiting import interest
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
    while career.week == 0:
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
    loaded = Career.load(career.store)
    assert loaded.recruits and loaded.media.polls and loaded.auto_recruiting is False
    loaded.play_next_round()


def test_the_parts_add_up_to_the_score(career):
    rec = career.recruits
    for r in rec.pool[:60]:
        score = interest.scorer(r, rec.cfg)
        for school in rec.schools.values():
            assert sum(interest.parts(r, school, rec.cfg).values()) == pytest.approx(score(school))
    pid = next(r["id"] for r in rec.pool if rec.considers_user(r["id"]))
    rec.set_plan({pid: 10})
    rec.advance_to(1)
    if pid in rec.commits or not rec.considers_user(pid):
        return
    rival, diff = rec.reasons(pid)
    assert sum(diff.values()) == pytest.approx(rec.user_score(pid) - rec.rival_scores(pid)[rival])


def test_top_lists_get_shorter_and_bind(career):
    rec = career.recruits
    rec.auto = True
    left_out = set()
    for week in range(1, rec.total_weeks + 1):
        rec.advance_to(week)
        for pid in rec.out:
            left_out.add(pid)
            assert pid in rec.commits or not rec.considers_user(pid)
    assert rec.announced and left_out
    for pid, lists in rec.announced.items():
        sizes = [len(x["teams"]) for x in lists]
        assert 1 <= len(sizes) <= 3 and all(2 <= n <= 15 for n in sizes)
        assert sizes == sorted(set(sizes), reverse=True)
        assert all(set(b["teams"]) <= set(a["teams"]) for a, b in zip(lists, lists[1:]))
    assert not left_out & {r["id"] for r in rec.user_commits()}
    assert not left_out & set(rec.plan)


def test_the_next_step_is_what_happens(career):
    rec = career.recruits
    pid = next(r["id"] for r in rec.pool if rec.considers_user(r["id"]) and rec.next_step(r["id"])["what"] == "list")
    step = rec.next_step(pid)
    rec.advance_to(step["week"] - 1)
    assert pid not in rec.announced
    rec.advance_to(step["week"])
    assert len(rec.announced[pid][0]["teams"]) <= step["size"]


def test_recruits_nobody_talks_to_lose_interest(career):
    rec = career.recruits
    start = {r["id"]: rec.place(r["id"]) for r in rec.pool if rec.considers_user(r["id"])}
    score = {pid: rec.user_score(pid) for pid in start}
    for week in range(1, rec.total_weeks + 1):
        rec.advance_to(week)
        for pid in start:
            if pid not in rec.commits and rec.considers_user(pid):
                if week > 2:
                    assert sum(rec.chances(pid).values()) < 1.001
                    assert rec.cold(pid) and rec.user_score(pid) < score[pid]
                assert rec.interest(pid)[0] != "Favorite" or start[pid] == 1
    assert not [r for r in rec.pool if r["id"] not in start and r["id"] not in rec.commits and rec.considers_user(r["id"])]


def test_hours_win_a_cold_recruit_back(career):
    rec = career.recruits
    rec.decision_week.update(dict.fromkeys(rec.decision_week))
    rec._lists_due = lambda pid: {}
    pid = next(r["id"] for r in rec.pool if rec.considers_user(r["id"]))
    rec.advance_to(6)
    cold, chance = rec.silence[pid], rec.outlook(pid, 20, 3)
    assert rec.quiet[pid] == 6 and chance > rec.outlook(pid, 0, 3)
    rec.set_plan({pid: 20})
    rec.advance_to(9)
    assert rec.silence.get(pid, 0) < cold and not rec.cold(pid) and pid not in rec.quiet
    assert rec.win_probability(pid) == pytest.approx(chance, abs=0.02)


def test_every_word_from_a_target_is_announced(career):
    career.recruits.auto = True
    rec, told, targets = career.recruits, 0, set()
    for week in range(1, rec.total_weeks + 1):
        rec.advance_to(week)
        targets |= set(rec.plan)
        rows = career.announcements(1000)
        told = len(rows)
    assert told and {x["kind"] for x in rows} >= {"list", "signed"}
    assert {x["recruit"] for x in rows if x["kind"] == "signed"} == {r["id"] for r in rec.user_commits()}
    assert len({x["id"] for x in rows}) == told
    for x in rows:
        if x["kind"] == "list":
            assert x["listed"] == any(s["you"] for s in x["schools"]) and len(x["schools"]) < x["was"]
        assert all(-3 <= e["edge"] <= 3 for e in x["why"])
    assert all(isinstance(x["team"], str) or x["kind"] == "list" and x["teams"] for x in career.recruiting_news())


def test_detail_and_classes(isolated_data):
    _, membership = isolated_data
    team, other = membership["acc"][:2]
    career = Career("Classes", team, start_season=MINI_SEASON, seed=5, auto_recruiting=True)
    rec = career.recruits
    career.sim_regular_season()
    pid = next(r["id"] for r in rec.pool if r["id"] not in rec.commits and rec.considers_user(r["id"]))
    d = career.recruit_detail(pid)
    pid = next((r["id"] for r in rec.pool if r["id"] not in rec.commits and len(rec.rival_scores(r["id"])) > 1), pid)
    d = career.recruit_detail(pid)
    assert sum(s["chance"] for s in d["standings"]) == pytest.approx(1, abs=0.02) or all(s["full"] for s in d["standings"] if not s["you"])
    assert not d["considered"] or [r["hours"] for r in d["outlook"]["rows"]] == [0, 5, 10, 20]
    gone = next(iter(rec.commits))
    assert career.recruit_detail(gone)["committed_to"]["team"] == career.team_name(rec.commits[gone])
    with pytest.raises(ValueError):
        career.recruit_detail("nobody")

    now = career.recruiting_class_table()
    assert [y["open"] for y in now["years"]] == [True] and now["year"] == rec.class_year
    assert sum(t["commits"] for t in now["teams"]) == len(rec.commits)
    row = now["teams"][0]
    assert len(career.recruiting_class_of(row["team_id"], now["year"])["commits"]) == row["commits"]
    assert all(other in rec.lists[x["id"]] for x in career.recruiting_class_of(other, now["year"])["finalist"])

    career.sim_rest_of_season()
    career.begin_offseason()
    for row in career.recruiting_board(limit=15):
        spring = career.recruit_detail(row["id"])
        assert spring["place"] == row["interest_rank"] and spring["spring"]
    signed = {s["id"] for s in career.finish_offseason()["signed"] if not s["transfer_from"]}
    years = career.class_years()
    assert [(y["year"], y["open"]) for y in years] == [(rec.class_year + 1, True), (rec.class_year, False)]
    old = career.recruiting_class_of(team, rec.class_year)
    assert {p["id"] for p in old["commits"]} == signed and all(p["now"] == "FR" and not p["left"] for p in old["commits"])
    with pytest.raises(ValueError):
        career.recruiting_class_table(1999)
