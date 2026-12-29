"""Training, better and worse developers, and the NBA Draft in a career."""
import statistics

import pytest

from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.career import Career
from basketball_sim.simulation.helpers import mean_rating
from tests.conftest import MINI_SEASON


def start(isolated_data, seed=5, **options):
    _, membership = isolated_data
    return Career("Training", membership["acc"][0], start_season=MINI_SEASON, seed=seed, auto_recruiting=True, **options)


def everybody(c):
    return {p["id"]: mean_rating(p["ratings"]) for r in c.season.rosters.values() for p in r["players"]}


def test_simple_development_waits_for_the_summer(isolated_data):
    c = start(isolated_data)
    before = everybody(c)
    c.sim_rest_of_season()
    assert everybody(c) == before
    with pytest.raises(ValueError):
        c.set_training(intensity="Hard")
    c.begin_offseason()
    assert c.growth_report and all(r["season"] == 0 and r["program"] is None for r in c.growth_report)


def test_a_year_with_your_own_plan(isolated_data):
    c = start(isolated_data, development="manual")
    rows = c.training_rows()
    ids = [r["id"] for r in rows]
    for bad in ({"programs": {"nobody": "Shooting"}}, {"programs": {ids[0]: "Napping"}}, {"priority": ids[:4]}, {"intensity": "Extreme"}):
        with pytest.raises(ValueError):
            c.set_training(**bad)
    c.set_training({ids[0]: "Playmaking"}, ids[:2], "Hard")
    plan = c.training_plan()
    assert plan["programs"][ids[0]] == "Playmaking" and plan["priority"] == ids[:2] and len(plan["programs"]) == len(ids)
    rival = next(t for t in c.season.teams if t != c.team_id)
    assert c.season.edge(c.team_id, rival) == pytest.approx(-.6) and c.season.edge(rival, c.team_id) == pytest.approx(.6)

    before = everybody(c)
    c.sim_regular_season()
    c = Career.load(c.save_path)
    now = everybody(c)
    assert statistics.fmean(now[i] - before[i] for i in now) > .2
    for t, team in c.season.teams.items():  # the players on the floor are the ones who improved
        assert all(p.ovr == round(now[p.id], 1) for p in team.roster), t
    row = next(r for r in c.training_rows() if r["id"] == ids[0])
    assert len(row["trend"]) > 5 and row["trend"][0] == round(before[ids[0]], 2)

    c.play_postseason()
    assert c._growth["share"] == pytest.approx(c.settings["development"]["season_share"])
    c.begin_offseason()
    report = {r["id"]: r for r in c.growth_report}
    assert all(r["now"] == pytest.approx(r["start"] + r["season"] + r["summer"], abs=.21) for r in report.values())
    c.finish_offseason()
    assert c.season.edge(c.team_id, rival) == pytest.approx(-.6)  # the plan carries over
    c.set_training()
    assert c.training is None and c.season.edge(c.team_id, rival) == 0


def test_good_programs_grow_better_players(isolated_data):
    for mode in ("simple", "auto"):
        c = start(isolated_data, development=mode)
        teams = list(c.season.teams)
        c._program_dev = {t: 90.0 if i % 2 else 10.0 for i, t in enumerate(teams)}
        good = {t for i, t in enumerate(teams) if i % 2}
        before = everybody(c)
        c.sim_rest_of_season()
        c.begin_offseason()
        gains = {True: [], False: []}
        for t, r in c.offseason_state["rosters_next"].items():
            gains[t in good] += [mean_rating(p["ratings"]) - before[p["id"]] for p in r["players"] if p["id"] in before]
        assert statistics.fmean(gains[True]) > 1.6 * statistics.fmean(gains[False]) > 0
        c.root.joinpath("career.pkl").unlink()


def test_players_leave_for_the_draft(isolated_data):
    c = start(isolated_data, nil="auto")
    c.sim_rest_of_season()
    board = {r["id"]: r for r in c.draft_board(None)}
    risk = {r["id"]: r["leave_risk"] for r in c.retention_rows()}
    assert all(risk[i] >= round(100 * board[i]["chance"]) - 1 for i in risk)
    c.begin_offseason()
    with pytest.raises(RuntimeError):
        c.draft_board()
    entry, st = c.drafts[-1], c.offseason_state
    gone = {p["id"] for p in st["graduated"] + st["declared"]}
    assert len(entry["picks"]) == 60 and {p["id"] for p in entry["picks"]} <= gone
    assert st["declared"] and all(board[d["id"]]["chance"] > 0 for d in st["declared"])
    left = {p["id"] for r in st["rosters_next"].values() for p in r["players"]} | {p["id"] for p in st["entrants"]}
    assert not left & gone
    column = c.media.columns[-1]
    assert column["title"].endswith("NBA Draft") and column["items"][0]["headline"].startswith(entry["picks"][0]["name"])
    assert sum(r["picks"] for r in c.draft_table()) == 60
    ratings = dict(c.program_development)
    report = c.finish_offseason()
    saved = dl._read(dl.cbb_season_dir(report["season"], c.root) / "draft.json")
    assert saved["picks"] == entry["picks"]
    assert c.program_development != ratings and set(c.program_development) == set(c.season.teams)
    assert Career.load(c.save_path).drafts == c.drafts


def test_saves_from_before_training_and_the_draft(isolated_data):
    c = start(isolated_data)
    c.play_until_next_game()
    for k in ("development", "_growth", "_program_dev"):
        c.__dict__.pop(k, None)
    del c.settings["development"], c.settings["draft"]
    c.save()
    c = Career.load(c.save_path)
    assert c.options["development"] == "simple" and c.draft_board(5) and c.training_rows()
    c.sim_regular_season()
    c.set_options(development="auto")  # half a season late
    c.play_postseason()
    assert 0 < c._growth["share"] < c.settings["development"]["season_share"]
    c.begin_offseason()
    c.finish_offseason()
    assert c.drafts and c.training_rows()
