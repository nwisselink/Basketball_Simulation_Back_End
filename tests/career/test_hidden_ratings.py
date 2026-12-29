"""With ratings hidden, no page gives away how good a player is."""
import re
from pathlib import Path

import pytest

from basketball_sim.simulation.career import Career
from tests.conftest import MINI_SEASON

DASHBOARD = str(Path(__file__).resolve().parents[2] / "app" / "dashboard.py")


def start(isolated_data, **kw):
    _, membership = isolated_data
    return Career("Fog", membership["acc"][0], start_season=MINI_SEASON, seed=5, **kw)


def open_dashboard(c):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(DASHBOARD, default_timeout=120)
    at.session_state["career"] = c
    return at.run()


def leaks(at, page):
    from app.common import HIDDEN
    out, tables = [], 0
    for table in at.dataframe:
        tables += 1
        df = table.value
        bad = set(df.columns) & HIDDEN
        if page == "Recruiting":  # the scouting board: columns are there, numbers only once scouted
            bad = {x for x in bad if not set(df[x].dropna()) <= {"Above", "Below"}}
        out += [f"{page}: {sorted(bad)}"] if bad else []
    for box in at.selectbox:
        out += [f"{page}: {o}" for o in box.options if re.search(r", (defense )?\d\d(/\d\d)?\)$", str(o))]
    for box in at.checkbox:
        out += [f"{page}: {box.label}"] if re.search(r", \d\d\)$", box.label) else []
    return out, tables


def look_everywhere(at):
    found, seen = [], 0
    for page in list(at.sidebar.radio[0].options):
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, page
        bad, tables = leaks(at, page)
        found, seen = found + bad, seen + tables
    return found, seen


def test_nothing_leaks_on_any_page(isolated_data):
    c = start(isolated_data, engine="mine", nil="manual", development="auto", hide_ratings=True)
    assert Career.load(c.save_path).hide_ratings
    at = open_dashboard(c)
    found, seen = look_everywhere(at)
    assert seen > 8 and found == []
    at.sidebar.radio[0].set_value("Home").run()
    next(b for b in at.button if "Coach next game" in b.label).click().run()
    assert not at.exception and leaks(at, "Live Game") == ([], leaks(at, "Live Game")[1])
    assert any("'" in o for box in at.selectbox if box.label == "Go-to player" for o in box.options)  # heights instead
    next(b for b in at.button if "Sim to end" in b.label).click().run()
    next(b for b in at.button if "Record the result" in b.label).click().run()
    found, _ = look_everywhere(at)
    assert found == []

    # The same check finds ratings once they are shown, so it does look in the right places
    at.session_state["career"].set_hide_ratings(False)
    found, _ = look_everywhere(at)
    pages = {x.split(":")[0] for x in found}
    assert {"Roster & Strategy", "Teams", "Gameplan", "Stats", "NBA Draft", "NIL", "Player Development"} <= pages


def test_nothing_leaks_in_the_offseason(isolated_data):
    c = start(isolated_data, nil="auto", hide_ratings=True)
    c.sim_rest_of_season()
    c.begin_offseason()
    found, _ = look_everywhere(open_dashboard(c))
    assert found == []
    transfer = next(r for r in c.offseason_state["board"] if r.get("portal"))
    assert c.scouted(transfer) == (None, None)
    c.scout([transfer["id"]])
    assert c.scouted(transfer)[0] is not None
    c.set_hide_ratings(False)
    other = next(r for r in c.offseason_state["board"] if r.get("portal") and r is not transfer)
    assert c.scouted(other)[0] is not None
    c.set_hide_ratings(True)
    c.finish_offseason()
    assert c.scouts.fog
    found, _ = look_everywhere(open_dashboard(c))
    assert found == []


def test_scouting_only_compares_with_the_same_stars(isolated_data):
    from basketball_sim.simulation.helpers import mean_rating
    c = start(isolated_data, nil="auto", hide_ratings=True)
    pool = c.recruits.pool
    ovr = {r["id"]: mean_rating(r["ratings"]) for r in pool}
    pot = {r["id"]: r["potential"] for r in pool}
    first = c.season_recruit_rows(considering_only=False)
    assert all(r["ovr"] is None and r["potential"] is None for r in first if r["id"] not in c.scouts.known)
    c.scouts.points = 10 ** 6
    c.scout(list(ovr), list(pot))
    rows = c.season_recruit_rows(considering_only=False)
    for key, real in (("ovr", ovr), ("potential", pot)):
        for stars in {r["stars"] for r in rows}:
            level = [real[r["id"]] for r in pool if r["recruiting"]["stars"] == stars]
            level = level if len(level) > 1 else list(real.values())
            mean, shown = sum(level) / len(level), [r for r in rows if r["stars"] == stars]
            assert all((r[key] == "Above") == (real[r["id"]] > mean) for r in shown)
            assert len(level) < 20 or {r[key] for r in shown} == {"Above", "Below"}
    c.set_recruiting_plan({c.season_recruit_rows(limit=1)[0]["id"]: 5})
    at = open_dashboard(c)
    at.sidebar.radio[0].set_value("Recruiting").run()
    assert not at.exception and leaks(at, "Recruiting")[0] == []

    c.sim_rest_of_season()
    c.begin_offseason()
    before = [r["id"] for r in c.recruiting_board(considering_only=False)]
    c.scouts.points = 10 ** 6
    c.scout(before, before)
    rows = c.recruiting_board(considering_only=False)
    assert [r["id"] for r in rows] == before  # the order doesn't give the numbers away
    for kind in ("HS", "Transfer"):
        assert {r["ovr"] for r in rows if r["type"] == kind} == {"Above", "Below"}
    assert all(r["shooting"] is None for r in rows)
    c.set_offers([c.recruiting_board(limit=1)[0]["id"]])
    at = open_dashboard(c)
    at.sidebar.radio[0].set_value("Recruiting").run()
    assert not at.exception and leaks(at, "Recruiting")[0] == []
    c.set_hide_ratings(False)
    assert all(isinstance(r["ovr"], float) for r in c.recruiting_board())


def test_switch_in_settings(isolated_data):
    c = start(isolated_data)
    at = open_dashboard(c)
    at.sidebar.radio[0].set_value("Settings").run()
    next(t for t in at.toggle if t.label == "Hide ratings on every team").set_value(True).run()
    assert not at.exception and at.session_state["career"].hide_ratings


def test_playing_is_the_same(isolated_data):
    scores = []
    for hidden in (False, True):
        c = start(isolated_data, hide_ratings=hidden, overwrite=True)
        c.play_until_next_game()
        scores.append([(g["home"], g["home_score"], g["away_score"]) for g in c.season.games])
    assert scores[0] == scores[1]


def test_old_saves_show_ratings(isolated_data):
    c = start(isolated_data)
    del c.hide_ratings, c.scouts.fog
    c.save()
    assert Career.load(c.save_path).hide_ratings is False


@pytest.mark.parametrize("hidden", [False, True])
def test_player_label(hidden):
    from types import SimpleNamespace

    from app.common import player_label
    label = player_label(SimpleNamespace(hide_ratings=hidden), "Al Low", "SG", 77, "78")
    assert label == ("Al Low (SG, 6'5\")" if hidden else "Al Low (SG, 78)")
