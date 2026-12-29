"""Made-up names by default, other names from a file, the same teams either way."""
import json
import re

import pytest

from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.career import Career
from basketball_sim.simulation.league import names as league_names
from tests.conftest import MINI_SEASON


def norm(s):
    return re.sub(r"[^a-z0-9]+", "", s.lower().replace("&", ""))


def as_file(**data):
    return json.dumps({"schema": league_names.SCHEMA, "title": "Mine", **data}).encode()


def start(names=None, name="Names", **kw):
    membership = dl.load_cbb_season_conferences(MINI_SEASON)
    return Career(name, membership["acc"][0], start_season=MINI_SEASON, seed=5, names=names, **kw)


def test_default_names_every_team_and_uses_no_real_name():
    default, real = league_names.load(), league_names.base()
    assert set(default["teams"]) == set(real["teams"]) and len(default["teams"]) == 365
    aliases = {norm(a) for names in dl.load_cbb_aliases()["aliases"].values() for a in names}
    assert not [t["name"] for t in default["teams"].values() if norm(t["name"]) in aliases]
    for i, t in default["teams"].items():
        old = real["teams"][i]
        assert t["mascot"] != old["mascot"] and t["school"] != old["school"], i
        assert t["colors"] != old["colors"] and len(set(t["colors"])) == 2, i
    shorts = [t["abbreviation"] for t in default["teams"].values()]
    assert len(set(shorts)) == 365 and not set(shorts) & {t["abbreviation"] for t in real["teams"].values()}
    assert set(default["conferences"]) == set(real["conferences"])
    assert not {x["name"] for x in default["conferences"].values()} & {x["name"] for x in real["conferences"].values()}
    assert default["league"]["short_name"] != "NCAA"


def test_real_file_matches_the_base_data():
    assert league_names.load("real") == league_names.base()


def test_names_change_nothing_else(isolated_data):
    got = []
    for key in ("default", "real"):
        c = start(league_names.load(key), overwrite=True)
        ratings = {t: [p["ratings"] for p in r["players"]] for t, r in c.season.rosters.items()}
        prestige = dict(c.prestige)
        c.play_until_next_game()
        got.append((ratings, prestige, [(g["home"], g["away"], g["home_score"], g["away_score"]) for g in c.season.games],
                    [r["recruiting"]["hometown"] for r in c.recruits.pool], c.recruits.lists))
        assert c.league_name == ("NCHA" if key == "default" else "NCAA")
    assert got[0] == got[1]


def test_upload(isolated_data):
    key = league_names.save_upload(as_file(
        league={"short_name": "XYZ"}, conferences={"acc": {"short_name": "My Conf"}},
        teams={"duke": {"name": "Dookies", "colors": ["#00ff00", "#000000"]}}))
    assert league_names.packs()[key] == "Mine"
    names = league_names.load(key)
    assert names["teams"]["duke"]["name"] == "Dookies" and names["teams"]["duke"]["colors"] == ["#00FF00", "#000000"]
    assert names["teams"]["kansas"] == league_names.load()["teams"]["kansas"]  # left out: the default
    c = start(names)
    assert c.team_name("duke") == c.season.teams["duke"].name == "Dookies"
    assert c.league_name == "XYZ" and c.season.conferences["acc"]["short_name"] == "My Conf"
    # The files that come with the game can't be replaced by an upload
    before = (league_names.folder() / "default.json").read_bytes()
    copy = league_names.save_upload(before)
    assert copy not in ("default", "real") and league_names.packs()[copy] == "Fictional teams (uploaded)"
    assert (league_names.folder() / "default.json").read_bytes() == before


@pytest.mark.parametrize("raw,problem", [
    (b"not json", "valid JSON"), (b"[]", "names file"), (b'{"schema": "other"}', "names file"),
    (as_file(), "doesn't name"), (as_file(teams={"dook": {"name": "X"}}), "Unknown team ids: dook"),
    (as_file(teams=["duke"]), "laid out"), (as_file(teams={"duke": {"name": ""}}), "duke name"),
    (as_file(teams={"duke": {"colors": ["red", "blue"]}}), "duke colors"),
    (as_file(teams={"duke": {"name": "Same"}, "kansas": {"name": "same"}}), "same name"),
    (as_file(teams={"duke": {"name": "x" * 200}}), "longer"),
])
def test_bad_uploads_say_why(isolated_data, raw, problem):
    files = sorted(league_names.folder().iterdir())
    with pytest.raises(ValueError, match=problem):
        league_names.save_upload(raw)
    assert sorted(league_names.folder().iterdir()) == files


def test_switching_in_a_career(isolated_data):
    c = start()
    c.set_names(league_names.load("real"))
    assert c.league_name == "NCAA" and c.team_name(c.team_id) == league_names.base()["teams"][c.team_id]["name"]
    again = Career.load(c.save_path)
    assert again.names["title"] == "Real teams" and again.team_name("duke") == "Duke"


def test_older_saves_keep_the_real_names(isolated_data):
    c = start(league_names.load("real"))
    del c.names, c.season.league_name
    for meta in c.season.teams_meta.values():
        del meta["colors"]
    c.save()
    c = Career.load(c.save_path)
    assert c.league_name == "NCAA" and c.names["title"] == "Real teams"
    c.sim_rest_of_season()
    c.begin_offseason()
    c.finish_offseason()
    assert c.team_name("duke") == "Duke"


def test_dashboard_shows_only_the_chosen_names(isolated_data):
    from pathlib import Path

    from streamlit.testing.v1 import AppTest
    path = str(Path(__file__).resolve().parents[2] / "app" / "dashboard.py")
    at = AppTest.from_file(path, default_timeout=120).run()
    assert not at.exception
    pick = next(b for b in at.selectbox if b.label == "Team names")
    assert pick.options == ["Fictional teams"] and pick.value == "default"  # the real ones aren't offered
    program = lambda: next(b for b in at.selectbox if b.label == "Program").options  # noqa: E731
    assert any(o.startswith("Durham Blue Fiends") for o in program())
    mine = league_names.save_upload(as_file(teams={"duke": {"name": "Dookies"}}))
    at.run()
    next(b for b in at.selectbox if b.label == "Team names").set_value(mine).run()
    assert any(o.startswith("Dookies Blue Fiends") for o in program())

    c = start(nil="auto")
    c.sim_rest_of_season()
    c.begin_offseason()
    real = league_names.base()
    words = {t["name"] for t in real["teams"].values()} | {x["short_name"] for x in real["conferences"].values()} \
        | set(real["teams"]) | {"NCAA"}
    at = AppTest.from_file(path, default_timeout=120)
    at.session_state["career"] = c
    at.run()
    found = []
    for page in list(at.sidebar.radio[0].options):
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, page
        for table in at.dataframe:
            df = table.value
            for col in df.columns:
                if col not in ("id", "player_id", "game_id", "hometown", "name", "recruit"):
                    found += [(page, col, x) for x in df[col].astype(str).unique() if x in words]
        for box in at.selectbox:
            if box.label != "Team names":
                found += [(page, box.label, o) for o in box.options if o in words]
        found += [(page, "text", x.value) for kind in (at.markdown, at.caption, at.info, at.success)
                  for x in kind if "NCAA" in x.value]
        found += [(page, "tab", x.label) for x in at.tabs if "NCAA" in x.label]
    assert not found, found[:20]
    at.sidebar.radio[0].set_value("Settings").run()
    next(b for b in at.selectbox if b.label == "Team names").set_value(mine).run()
    next(b for b in at.button if b.label == "Use these names").click().run()
    assert not at.exception and at.session_state["career"].team_name("duke") == "Dookies"
