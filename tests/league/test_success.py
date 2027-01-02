"""Starting rosters that follow real results."""
import copy

import pytest

from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.career import Career
from basketball_sim.simulation.league.cbb_rosters import generate_all
from basketball_sim.simulation.league.success import apply_current_success, margins, roster_level
from tests.conftest import MINI_SEASON


def test_data_covers_every_team():
    data = dl.load_current_success()
    real = margins(data, [0.75, 0.25])
    assert set(real) == {t["id"] for t in dl.load_cbb_teams()}
    assert (dl.CBB_DIR / "seasons" / data["season"]).exists()
    assert list(data["seasons"])[0] == data["season"]


def test_margins_use_the_seasons_a_team_has():
    data = {"seasons": {"b": {"x": 10.0, "new": 4.0}, "a": {"x": 2.0}}}
    assert margins(data, [0.75, 0.25]) == {"x": 8.0, "new": 4.0}


def test_weight(settings):
    cfg = settings["roster_generation"]
    teams = dl.load_cbb_teams()
    membership = dl.load_cbb_season_conferences("2025-26")
    base = generate_all(teams, membership, dl.load_cbb_conferences(), "2030-31", cfg, seed=2, settings=settings)
    data = dl.load_current_success()
    real = margins(data, cfg["current_success"]["season_weights"])
    level = lambda rosters, t: roster_level(rosters[t], cfg["rotation_minutes"])
    average = lambda rosters: sum(level(rosters, t) for t in rosters) / len(rosters)

    same = copy.deepcopy(base)
    apply_current_success(same, data, cfg, weight=0)
    assert same == base
    full = copy.deepcopy(base)
    apply_current_success(full, data, cfg, weight=1)
    order = sorted(real, key=lambda t: -real[t])
    assert [level(full, t) for t in order[::40]] == sorted((level(full, t) for t in order[::40]), reverse=True)
    assert average(full) == pytest.approx(average(base), abs=0.1)
    one = copy.deepcopy(base)
    apply_current_success(one, data, cfg, weight=1, only=["durham"])
    assert one["durham"] != base["durham"] and all(one[t] == base[t] for t in base if t != "durham")
    with pytest.raises(ValueError):
        apply_current_success(one, data, cfg, weight=2)


def test_career_slider(isolated_data):
    _, membership = isolated_data
    make = lambda w: Career("Success", membership["acc"][0], start_season=MINI_SEASON, seed=5, overwrite=True,  # noqa: E731
                            regenerate_rosters=True, current_success=w)
    talent = lambda c: {t: r["program_talent"] for t, r in c.season.rosters.items()}  # noqa: E731
    luck, results = talent(make(0)), talent(make(1.0))
    cfg = dl.load_cbb_settings()["roster_generation"]["current_success"]
    real = margins(dl.load_current_success(), cfg["season_weights"])
    best = sorted(luck, key=lambda t: -real[t])[:10]
    assert sum(results[t] - luck[t] for t in best) > 10
