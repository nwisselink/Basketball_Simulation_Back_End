"""Asking other programs for a game next season."""
import pytest

from basketball_sim.simulation.career import Career
from basketball_sim.simulation.league import slate
from basketball_sim.simulation.league.tiers import team_tiers
from tests.conftest import MINI_SEASON


def start(isolated_data, conference="wcc", nil="manual", seed=5):
    _, membership = isolated_data
    return Career("Slate", membership[conference][0], start_season=MINI_SEASON, seed=seed, nil=nil)


def ask_until(c, rows, site, said=True):
    return next(r["team"] for r in rows if r["team"] not in (c.next_games or {}) and not r["closed"] and c.ask_for_game(r["team"], site) == said)


def test_who_says_yes_depends_on_their_schedule(settings):
    cfg, tiers = settings["nonconference_scheduling"], {"me": "low_major", "big": "power", **{f"s{i}": "mid_major" for i in range(12)},
                                                        **{f"p{i}": "power" for i in range(12)}}
    power = {t: 20 if tiers[t] == "power" else 0 for t in tiers}
    small, peers = [f"s{i}" for i in range(12)], [f"p{i}" for i in range(12)]

    def chance(theirs, site="A"):
        return slate.answer("big", "me", site, theirs, 11, tiers, power, cfg)[0]

    assert chance([]) > chance(small[:8]) > 0  # enough games like this, and few dates left
    assert chance(peers[:3]) > chance(small[:6])
    assert chance(small[:11]) == 0  # full
    assert chance([]) > chance([], "N") > chance([], "H")
    assert chance([]) <= cfg["early"]["most"] < 1


def test_asking_for_games(isolated_data):
    c = start(isolated_data)
    page = c.next_schedule()
    assert page["rows"] and all(r["conference"] != c.conference for r in page["rows"])
    assert all(o["chance"] <= 0.95 for r in page["rows"] for o in r["offers"].values())
    big = [r for r in page["rows"] if r["tier"] == "power"]
    assert all(r["offers"]["A"]["pay"] > 0 == r["offers"]["H"]["pay"] for r in big)
    yes, no = ask_until(c, big, "A"), ask_until(c, big, "H", said=False)
    for team in (yes, no):
        with pytest.raises(ValueError):
            c.ask_for_game(team, "A")
    mate = next(t for t in c.season.membership[c.conference] if t != c.team_id)
    for team, site in ((mate, "A"), (big[-1]["team"], "X")):
        with pytest.raises(ValueError):
            c.ask_for_game(team, site)
    c = Career.load(c.store)  # the answers are kept
    assert yes in c.next_games and no in c.turned_down
    assert (c.team_id, "H") in c.next_opponents(yes)
    now = {r["team"]: r for r in c.next_schedule()["rows"]}
    assert now[yes]["agreed"]["site"] == "A" and now[yes]["closed"] and now[no]["closed"]
    c.call_off_game(yes)
    with pytest.raises(ValueError):
        c.ask_for_game(yes, "A")


def test_the_games_are_played_and_paid(isolated_data):
    c = start(isolated_data)
    page = c.next_schedule()
    agreed = 0
    for r in page["rows"]:
        if agreed < page["room"] and r["tier"] == "power" and not r["closed"]:
            agreed += c.ask_for_game(r["team"], "A")
    mine, pay = dict(c.next_games), sum(g["pay"] for g in c.next_games.values())
    assert mine and 0 < pay <= 0.2 * c.nil_budget
    others = [g for g in c.next_slate() if g[0] != c.team_id]
    c.sim_rest_of_season()
    c.begin_offseason()
    assert len(c.next_schedule()["rows"]) == len(page["rows"]) and c.next_games == mine  # still open until signing day
    c.finish_offseason()
    games = {(g["home"], g["away"], g["neutral_site"]) for g in c.season.schedule if g["type"] == "non_conference"}
    assert all((t, c.team_id, False) in games for t in mine) and all(tuple(g) in games for g in others)
    assert not c.next_games and not c.turned_down and c.nil_summary()["guarantees"] == pay
    budget = c.nil_budget
    c.set_options(nil="off")
    c.set_options(nil="auto")
    assert c.nil_budget == budget and c.nil.budgets[c.team_id] == budget


def test_without_nil_and_in_older_saves(isolated_data):
    c = start(isolated_data, nil="off")
    assert all(o["pay"] == 0 for r in c.next_schedule()["rows"] for o in r["offers"].values())
    del c.next_games, c.turned_down, c.guarantees, c._slate
    del c.settings["nonconference_scheduling"]["early"], c.settings["nil"]["guarantee"]
    c.save()
    old = Career.load(c.store)
    assert old.next_schedule()["rows"]


def test_bigger_programs_get_no_money(isolated_data, settings):
    c = start(isolated_data, "acc")
    tiers = team_tiers(c.season.membership, settings)
    assert tiers[c.team_id] == "power"
    assert all(o["pay"] == 0 for r in c.next_schedule()["rows"] for o in r["offers"].values())
