"""NIL, later recruiting classes, and choosing how much of it to manage."""
from pathlib import Path

import pytest

from basketball_sim.simulation.career import PRESETS, Career
from basketball_sim.simulation.recruiting.season_recruiting import SeasonRecruiting
from tests.conftest import MINI_SEASON


def start(isolated_data, seed=5, **options):
    _, membership = isolated_data
    return Career("Options", membership["acc"][0], start_season=MINI_SEASON, seed=seed, **options)


def next_season(c):
    c.sim_rest_of_season()
    c.begin_offseason()
    return c.finish_offseason()


# ---------------------------
# Options
# ---------------------------

def test_presets_and_switching(isolated_data):
    c = start(isolated_data)
    assert c.preset == "Custom" and c.nil is None and c.future == {}  # no presets by default: nothing extra
    c.play_until_next_game()
    c.set_options(**PRESETS["Advanced"])
    assert c.preset == "Advanced" and c.nil and sorted(c.future) == [1, 2]
    assert all(rec.week == c.recruits.week for rec in c.classes)
    c.play_until_next_game()
    c.set_options(**PRESETS["Simple"])
    assert c.preset == "Simple" and c.nil is None and c.future == {} and c.recruits.nil is None
    assert c.recruits.plan  # the assistants took over
    c.play_until_next_game()
    c.set_options(**PRESETS["Standard"])
    assert c.preset == "Standard" and c.retention
    for bad in ({"nil": "lots"}, {"future_classes": 3}, {"engine": "turbo"}, {"development": "magic"}):
        with pytest.raises(ValueError):
            c.set_options(**bad)
    loaded = Career.load(c.save_path)
    assert loaded.options == c.options


def test_options_can_change_in_the_offseason(isolated_data):
    c = start(isolated_data, **PRESETS["Simple"])
    c.sim_rest_of_season()
    c.set_options(**PRESETS["Advanced"])
    assert c.future == {}  # later classes start with the next season
    c.begin_offseason()
    c.set_options(nil="off")
    c.set_options(nil="auto")
    c.set_options(auto_recruiting=True)
    assert c.offers and c.nil_offers
    c.finish_offseason()
    assert sorted(c.future) == [1, 2] and c.nil


def test_saves_from_before_these_features(isolated_data):
    c = start(isolated_data)
    c.play_until_next_game()
    del c.engine_mode, c.season.engine_mode
    del c.nil_mode, c.nil, c.future_classes, c.future, c.retention, c.nil_offers
    del c.season.awards, c.season.final_four_lines
    for k in ("fc", "years_out", "class_year", "siblings", "nil", "nil_auto", "nil_budget", "nil_offers",
              "nil_deals"):
        del c.recruits.__dict__[k]
    del c.settings["nil"], c.settings["recruiting"]["in_season"]["future"]
    c.save()
    old = Career.load(c.save_path)
    assert old.options == {"auto_recruiting": False, "nil": "off", "future_classes": 0, "engine": "simple",
                           "development": "simple", "play_calling": "simple"}
    old.play_until_next_game()
    old.set_options(**PRESETS["Advanced"])
    next_season(old)
    assert old.award_history() is not None and sorted(old.future) == [1, 2]


# ---------------------------
# NIL
# ---------------------------

def test_nil_budget_is_enforced(isolated_data):
    c = start(isolated_data, nil="manual")
    rows = c.retention_rows()
    budget = c.nil_budget
    assert rows and budget > 0
    with pytest.raises(ValueError):
        c.set_retention({rows[0]["id"]: budget + 10})
    with pytest.raises(ValueError):
        c.set_retention({"nobody": 1})
    with pytest.raises(ValueError):
        c.set_retention({rows[0]["id"]: -5})
    c.set_retention({rows[0]["id"]: 100})
    assert c.nil_summary()["left"] == budget - 100

    pid = c.season_recruit_rows(limit=1)[0]["id"]
    c.set_recruiting_plan({pid: 10}, nil={pid: 200})
    assert c.nil_summary()["left"] == budget - 300
    with pytest.raises(ValueError):
        c.set_recruiting_plan({pid: 10}, nil={pid: budget})
    c.set_recruiting_plan({})
    assert c.recruits.nil_offers == {}  # no scholarship offer, no NIL offer
    c.set_options(nil="auto")
    with pytest.raises(ValueError):
        c.set_retention({})


def test_nil_moves_recruits_and_keeps_players(isolated_data):
    c = start(isolated_data, nil="manual")
    r = c.season_recruit_rows(limit=1)[0]
    before = c.recruits.win_probability(r["id"])
    c.set_recruiting_plan({r["id"]: 1}, nil={r["id"]: r["nil_market"]})
    assert c.recruits.win_probability(r["id"]) > before
    c.play_until_next_game()
    risky = max(c.retention_rows(), key=lambda x: x["leave_risk"])
    c.set_retention({risky["id"]: risky["ask"]})
    after = next(x for x in c.retention_rows() if x["id"] == risky["id"])
    assert after["leave_risk"] < risky["leave_risk"]


def test_staff_never_overspends(isolated_data):
    c = start(isolated_data, auto_recruiting=True, nil="auto")
    budget = c.nil_budget
    c.sim_rest_of_season()
    s = c.nil_summary()
    assert s["retention"] > 0 and s["left"] >= -0.5
    c.begin_offseason()
    s = c.nil_summary()
    assert s["left"] >= -0.5 and (s["offers"] > 0 or not c.open_spots)
    report = c.finish_offseason()
    assert 0 < sum(c.payroll.values()) <= budget + 0.5
    roster = {p["id"] for p in c.season.rosters[c.team_id]["players"]}
    assert set(c.payroll) <= roster
    assert all("nil" in x for x in report["signed"])


# ---------------------------
# Later classes
# ---------------------------

def test_hours_are_shared_between_classes(isolated_data):
    c = start(isolated_data, future_classes=2)
    ids = {k: [r["id"] for r in c.season_recruit_rows(limit=5, years_out=k)] for k in (0, 1, 2)}
    assert len({i[:5] for v in ids.values() for i in v}) == 3  # three different classes
    c.set_recruiting_plan({p: 10 for p in ids[0][:3]})
    c.set_recruiting_plan({p: 10 for p in ids[1][:2]}, years_out=1)
    with pytest.raises(ValueError):
        c.set_recruiting_plan({ids[2][0]: 1}, years_out=2)
    with pytest.raises(ValueError):
        start_id = ids[0][0]
        c.set_recruiting_plan({start_id: 5}, years_out=1)
    c.play_until_next_game()
    c.sim_regular_season()
    assert c.recruiting_class(1).invested[ids[1][0]] > 0


def test_a_class_grows_up(isolated_data):
    c = start(isolated_data, future_classes=2)
    juniors = c.recruiting_class(1)
    target = next(r["id"] for r in juniors.pool if juniors.considers_user(r["id"]))
    ovr = {r["id"]: sum(r["ratings"].values()) / 10 for r in juniors.pool}
    juniors.set_plan({target: 10})
    juniors.decision_week[target] = None
    c.sim_regular_season()
    c.play_postseason()
    commits, invested = dict(juniors.commits), dict(juniors.invested)
    assert commits and len(commits) < 0.3 * len(juniors.pool)
    c.begin_offseason()
    c.finish_offseason()

    now = c.recruits
    assert now.class_year == juniors.class_year and now.years_out == 0
    assert set(now.by_id) & set(ovr)
    assert [r["recruiting"]["rank"] for r in now.pool] == list(range(1, len(now.pool) + 1))
    changed = [abs(sum(r["ratings"].values()) / 10 - ovr[r["id"]]) for r in now.pool if r["id"] in ovr]
    assert max(changed) > 2
    if target not in commits:
        assert 0 < now.invested[target] < invested[target]
    kept = {p: t for p, t in now.commits.items() if commits.get(p) == t}
    assert set(now.commits) == set(kept) and 0.5 * len(commits) < len(kept) <= len(commits)
    for s in now.schools.values():
        assert s["needs"]["open"] >= 0
    assert sorted(c.future) == [1, 2] and c.future[1].by_id.keys() & set(ovr) == set()
    ids = [r["id"] for rec in c.classes for r in rec.pool]
    assert len(ids) == len(set(ids))


def test_hard_work_earns_verbals_that_can_be_dropped(isolated_data):
    c = start(isolated_data, future_classes=1)
    rec: SeasonRecruiting = c.recruiting_class(1)
    if not rec.spots:
        pytest.skip("no scholarships in that class")
    rec.fc = {**rec.fc, "push_weekly_chance": 1.0}
    pid = [r["id"] for r in rec.tracked if rec.considers_user(r["id"])][-1]
    rec.decision_week[pid] = None
    rec.rivals[pid] = {}
    rec.user_base[pid] = 50.0
    rec.set_plan({pid: 20})
    rec.advance_to(4)
    assert rec.commits[pid] == c.team_id
    spots = rec.spots
    c.drop_verbal(pid, 1)
    assert pid not in rec.commits and rec.spots == spots + 1
    with pytest.raises(ValueError):
        c.recruits.release(pid)


def test_three_seasons_on_every_setting(isolated_data):
    c = start(isolated_data, auto_recruiting=True, nil="auto", future_classes=2)
    size = c.settings["roster_generation"]["roster_size"]
    for _ in range(3):
        next_season(c)
        everyone = [p["id"] for r in c.season.rosters.values() for p in r["players"]]
        assert len(everyone) == len(set(everyone)) == size * len(c.season.rosters)


# ---------------------------
# Position minimums and NIL offers one at a time
# ---------------------------

def test_every_team_reaches_the_position_minimums(isolated_data):
    c = start(isolated_data, auto_recruiting=True, nil="auto", future_classes=1)
    minimums = c.settings["recruiting"]["position_minimums"]
    for season in range(3):
        for t, roster in c.season.rosters.items():
            positions = [p["position"] for p in roster["players"]]
            assert all(positions.count(p) >= minimums[p] for p in ("PG", "SG", "SF", "PF", "C")), (season, t)
        if season < 2:
            next_season(c)


def test_saves_without_position_counts(isolated_data):
    c = start(isolated_data, auto_recruiting=True)
    c.play_until_next_game()
    want = {t: dict(s["needs"]["positions"]) for t, s in c.recruits.schools.items()}
    for s in c.recruits.schools.values():
        del s["needs"]["positions"], s["needs"]["missing"]
    for k in ("position_minimums", "position_mix", "assistant_need"):
        del c.settings["recruiting"][k]
    c.save()
    old = Career.load(c.save_path)
    assert {t: s["needs"]["positions"] for t, s in old.recruits.schools.items()} == want
    next_season(old)


def test_set_one_nil_offer(isolated_data):
    c = start(isolated_data, nil="auto")
    pid = c.season_recruit_rows(limit=1)[0]["id"]
    c.set_recruiting_plan({pid: 10})
    c.set_nil_offer(pid, 45)  # the staff works around it
    c.play_until_next_game()
    if pid not in c.recruits.commits:
        assert c.recruits.nil_offers[pid] == 45
        c.set_nil_offer(pid, 0)
        assert pid not in c.recruits.nil_fixed
    c = start(isolated_data, seed=6, nil="auto", overwrite=True)
    pid = c.season_recruit_rows(limit=1)[0]["id"]
    c.set_recruiting_plan({pid: 10})
    c.set_options(nil="manual")
    c.set_nil_offer(pid, 55)
    assert c.recruits.nil_offers == {pid: 55} and c.recruits.plan == {pid: 10}
    with pytest.raises(ValueError):
        c.set_nil_offer(c.season_recruit_rows(limit=2)[1]["id"], 50)


def test_nil_offers_on_the_recruiting_page(isolated_data):
    from streamlit.testing.v1 import AppTest
    c = start(isolated_data, nil="auto")
    ids = [r["id"] for r in c.season_recruit_rows(limit=2)]
    c.set_recruiting_plan({ids[0]: 10, ids[1]: 10})
    at = AppTest.from_file(str(Path(__file__).resolve().parents[2] / "app" / "dashboard.py"), default_timeout=120)
    at.session_state["career"] = c
    at.run()
    at.sidebar.radio[0].set_value("Recruiting").run()

    def use(kind, label):
        return next(x for x in getattr(at, kind) if x.label == label)

    use("number_input", "Offer ($K)").set_value(25.0).run()  # while the staff handles the rest
    use("button", "Set offer").click().run()
    assert not at.exception and 25.0 in at.session_state["career"].recruits.nil_offers.values()
    use("button", "Let the assistants scout").click().run()
    assert not at.exception and at.session_state["career"].scouts.known
    use("toggle", "Make the NIL offers myself").set_value(True).run()
    assert not at.exception and at.session_state["career"].nil_mode == "manual"
    use("selectbox", "Recruit").set_value(ids[1]).run()
    assert use("selectbox", "Recruit").value == ids[1]
    use("number_input", "Offer ($K)").set_value(35.0).run()
    use("button", "Set offer").click().run()
    assert not at.exception and at.session_state["career"].recruits.nil_offers[ids[1]] == 35.0
    assert use("selectbox", "Recruit").value == ids[1]
    c = at.session_state["career"]
    c.sim_rest_of_season()
    c.begin_offseason()
    if c.open_spots:
        c.set_offers(c.auto_offers())
        at.sidebar.radio[0].set_value("Home").run()
        at.sidebar.radio[0].set_value("Recruiting").run()
        assert not at.exception
        use("number_input", "Offer ($K)").set_value(15.0).run()
        use("button", "Set offer").click().run()
        assert not at.exception and 15.0 in at.session_state["career"].nil_offers.values()


def test_nil_offer_while_the_assistants_recruit(isolated_data):
    c = start(isolated_data, auto_recruiting=True, nil="auto")
    c.set_auto_recruiting(True)  # plan the first week now
    pid = next(iter(c.recruits.plan))
    c.set_nil_offer(pid, 95)
    assert c.recruits.nil_offers[pid] == 95 and c.nil_summary()["left"] >= -0.5
    with pytest.raises(ValueError):
        c.set_nil_offer(pid, c.nil_budget + 10)
    c.play_until_next_game()
    if pid in c.recruits.commits:
        assert c.recruits.nil_deals.get(pid, 95) == 95
    else:
        assert pid in c.recruits.plan and c.recruits.nil_offers[pid] == 95
    c.sim_rest_of_season()
    c.begin_offseason()
    if c.offers:
        pid = sorted(c.offers)[0]
        c.set_nil_offer(pid, 20)
        assert c.nil_offers[pid] == 20 and pid in c.offers
        c._staff_offers()
        assert c.nil_offers[pid] == 20 and pid in c.offers
    c.finish_offseason()


def test_saves_from_before_lists_and_scouts(isolated_data):
    c = start(isolated_data, auto_recruiting=True)
    c.play_until_next_game()
    c.set_auto_recruiting(True)  # plan this week now
    pid = next(iter(c.recruits.plan))
    rec = c.recruits
    del rec.lists, rec.scouts, rec.nil_fixed, rec.typical_gap, c.scouts, c.nil_fixed
    for s in rec.schools.values():
        del s["id"]
    del c.settings["recruiting"]["interest"], rec.ic["scouting"], rec.ic["user_reach"]
    c.save()
    old = Career.load(c.save_path)
    assert old.recruits.considers_user(pid) and old.scouts.points > 0 and old.recruits.scouts is old.scouts
    old.ask_scouts()
    next_season(old)


def test_offers_typed_into_the_table():
    import pandas as pd

    from app.recruiting.in_season import add_scouting, changed_offers
    edited = pd.DataFrame({"id": ["a", "b", "c", "d"], "nil_offer": [50.0, 20.0, None, 0.0]})
    assert changed_offers(edited, {"a": 40.0, "b": 20.0, "c": 5.0}) == {"a": 50.0, "c": 0.0}
    board = add_scouting(pd.DataFrame({"id": ["a", "b"], "ovr": [None, 61.0], "potential": [None, None]}))
    assert list(board["scout_ovr"]) == [False, True] and not board["scout_pot"].any()
