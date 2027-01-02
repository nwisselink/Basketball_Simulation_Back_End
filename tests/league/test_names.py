"""Made-up names by default, other names from a file, the same teams either way."""
import json
import re
from pathlib import Path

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


def test_the_package_to_upload_has_the_real_names(isolated_data):
    package = Path(__file__).parents[2] / "name_packs" / "real_teams.json"
    key = league_names.save_upload(package.read_bytes())
    assert league_names.packs()[key] == "Real teams" and league_names.load(key) == league_names.base()
    c = start(league_names.load(key))
    assert (c.tournament_name(), c.tournament_name("acc"), c.tournament_name("mvc")) == ("NCAA Tournament", "ACC Tournament", "Arch Madness")


def test_tournament_names(isolated_data):
    default = league_names.load()
    assert default["league"]["tournament_name"] == "NCHA Tournament" and default["conferences"]["acc"]["tournament_name"] == "ASC Tournament"
    names = league_names.load(league_names.save_upload(as_file(
        league={"tournament_name": "The Dance"}, conferences={"acc": {"short_name": "My Conf"}, "sec": {"tournament_name": "Southern Showdown"}})))
    assert names["league"] == {**default["league"], "tournament_name": "The Dance"}
    assert names["conferences"]["acc"]["tournament_name"] == "My Conf Tournament"  # follows the new short name
    assert names["conferences"]["sec"]["tournament_name"] == "Southern Showdown"
    c = start(names)
    assert c.tournament_name() == "The Dance" and c.tournament_name("sec") == "Southern Showdown"
    # Names kept in a career from before tournaments had any
    for part in (names["league"], *names["conferences"].values()):
        del part["tournament_name"]
    c.season.conferences["mvc"]["tournament_name"] = "Arch Madness"  # as in conferences.json, for a new season
    c.set_names(names)
    assert c.tournament_name() == "NCHA Tournament" and c.tournament_name("mvc") == "GRC Tournament"


def test_event_names(isolated_data):
    default = league_names.load()
    assert set(default["events"]) == {e["id"] for e in dl.load_cbb_settings()["nonconference_scheduling"]["events"]}
    key = league_names.save_upload(as_file(events={"coral_island_classic": {"name": "Turnip Cup"}}))
    names = league_names.load(key)
    assert names["events"]["coral_island_classic"] == {"name": "Turnip Cup", "about": ""}
    assert names["events"]["palm_row_shootout"] == default["events"]["palm_row_shootout"]
    c = start()

    def called():
        return {g["event"]: g["event_name"] for g in c.season.schedule if g.get("event")}["coral_island_classic"]

    assert called() == "Coral Island Classic"
    while not any(g.get("event") == "coral_island_classic" for g in c.season.games):
        c.play_next_round()
    c.set_names(names)
    assert called() == "Turnip Cup" and "Turnip Cup" in {e["name"] for e in c.season.events()}
    assert {g["event_name"] for g in c.season.games if g.get("event") == "coral_island_classic"} == {"Turnip Cup"}
    del names["events"], c.season.event_names  # kept in a career from before events had names
    c.set_names(names)
    assert called() == "Coral Island Classic"
    for bad, problem in (({"nope": {"name": "X"}}, "Unknown event ids"), ({"palm_row_shootout": {"name": "coral island classic"}}, "same name")):
        with pytest.raises(ValueError, match=problem):
            league_names.save_upload(as_file(events=bad))


def test_remove_an_upload(isolated_data):
    key = league_names.save_upload(as_file(teams={"durham": {"name": "Dookies"}}))
    league_names.remove_upload(key)
    assert set(league_names.packs()) == {"default"}
    for other in (key, "default", "real", "../default"):
        with pytest.raises(ValueError, match="no uploaded names"):
            league_names.remove_upload(other)
    assert league_names.load("default") and league_names.load("real")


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
        teams={"durham": {"name": "Dookies", "colors": ["#00ff00", "#000000"]}}))
    assert league_names.packs()[key] == "Mine"
    names = league_names.load(key)
    assert names["teams"]["durham"]["name"] == "Dookies" and names["teams"]["durham"]["colors"] == ["#00FF00", "#000000"]
    assert names["teams"]["lawrence"] == league_names.load()["teams"]["lawrence"]  # left out: the default
    c = start(names)
    assert c.team_name("durham") == c.season.teams["durham"].name == "Dookies"
    assert c.league_name == "XYZ" and c.season.conferences["acc"]["short_name"] == "My Conf"
    # The files that come with the game can't be replaced by an upload
    before = (league_names.folder() / "default.json").read_bytes()
    copy = league_names.save_upload(before)
    assert copy not in ("default", "real") and league_names.packs()[copy] == "Fictional teams (uploaded)"
    assert (league_names.folder() / "default.json").read_bytes() == before


@pytest.mark.parametrize("raw,problem", [
    (b"not json", "valid JSON"), (b"[]", "names file"), (b'{"schema": "other"}', "names file"),
    (as_file(), "doesn't name"), (as_file(teams={"dook": {"name": "X"}}), "Unknown team ids: dook"),
    (as_file(teams=["durham"]), "laid out"), (as_file(teams={"durham": {"name": ""}}), "durham name"),
    (as_file(teams={"durham": {"colors": ["red", "blue"]}}), "durham colors"),
    (as_file(teams={"durham": {"name": "Same"}, "lawrence": {"name": "same"}}), "same name"),
    (as_file(teams={"durham": {"name": "x" * 200}}), "longer"),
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
    again = Career.load(c.store)
    assert again.names["title"] == "Real teams" and again.team_name("durham") == "Duke"


def test_older_saves_keep_the_real_names(isolated_data):
    c = start(league_names.load("real"))
    del c.names, c.season.league_name
    for meta in c.season.teams_meta.values():
        del meta["colors"]
    c.save()
    c = Career.load(c.store)
    assert c.league_name == "NCAA" and c.names["title"] == "Real teams"
    c.sim_rest_of_season()
    c.begin_offseason()
    c.finish_offseason()
    assert c.team_name("durham") == "Duke"
