"""Integrity of the static CBB data in data/cbb (the real files, not a copy)."""
import json
import re

import pytest

from basketball_sim.entities import data_loader as dl

SEASON = "2025-26"


def norm(s):
    return re.sub(r"[^a-z0-9]+", "", s.lower().replace("&", ""))


@pytest.fixture(scope="module")
def teams():
    return dl.load_cbb_teams()


@pytest.fixture(scope="module")
def membership():
    return dl.load_cbb_season_conferences(SEASON)


def test_365_teams_with_unique_ids_and_abbreviations(teams):
    assert len(teams) == 365
    ids = [t["id"] for t in teams]
    abbrs = [t["abbreviation"] for t in teams]
    assert len(set(ids)) == len(ids)
    assert len(set(abbrs)) == len(abbrs)


def test_team_ids_are_snake_case(teams):
    for t in teams:
        assert re.fullmatch(r"[a-z0-9_]+", t["id"]), t["id"]


def test_every_team_in_exactly_one_conference(teams, membership):
    listed = [t for members in membership.values() for t in members]
    assert len(listed) == len(set(listed))
    assert set(listed) == {t["id"] for t in teams}


def test_season_conferences_are_defined(membership):
    conferences = dl.load_cbb_conferences()
    assert set(membership) <= set(conferences)
    for c in conferences.values():
        assert 40 <= c["talent_mean"] <= 80
        teams = c["tournament"]["teams"]
        assert teams == "all" or (isinstance(teams, int) and teams >= 2)


def test_aliases_cover_every_team_and_never_collide(teams):
    aliases = dl.load_cbb_aliases()
    assert set(aliases["aliases"]) == {t["id"] for t in teams}
    seen = {}
    for tid, names in aliases["aliases"].items():
        assert names, tid
        for a in names:
            assert seen.setdefault(norm(a), tid) == tid, f"{a!r} maps to {tid} and {seen[norm(a)]}"


@pytest.mark.parametrize("alias,team", [
    ("St. John's (NY)", "utopia_parkway"), ("Miami (Ohio)", "oxford_hills"), ("UConn", "storrs"),
    ("Texas A&M-Commerce", "commerce_am"), ("IUPUI", "circle_city"), ("LSU", "baton_rouge"),
    ("Saint Mary's (CA)", "moraga"), ("Ole Miss", "velvet_ditch"), ("Mississippi", "velvet_ditch"),
])
def test_known_aliases_resolve(alias, team):
    index = {norm(a): t for t, names in dl.load_cbb_aliases()["aliases"].items() for a in names}
    assert index[norm(alias)] == team


def test_ambiguous_names_do_not_resolve():
    data = dl.load_cbb_aliases()
    index = {norm(a) for names in data["aliases"].values() for a in names}
    assert data["ambiguous"]
    for name, candidates in data["ambiguous"].items():
        assert norm(name) not in index
        assert len(candidates) >= 2


def test_ncaa_rules():
    rules = dl.load_cbb_rules()
    assert rules["game"]["periods"] == 2
    assert rules["game"]["period_length_minutes"] == 20
    assert rules["shot_clock"]["full_seconds"] == 30
    assert rules["fouls"]["personal_foul_limit"] == 5
    assert rules["fouls"]["one_and_one_at"] < rules["fouls"]["double_bonus_at"]


def test_settings_have_all_sections(settings):
    for section in ("engine", "roster_generation", "offseason", "recruiting", "prestige", "transfer_portal"):
        assert section in settings, section
    rot = settings["roster_generation"]["rotation_minutes"]
    assert len(rot) == settings["roster_generation"]["roster_size"]
    assert sum(settings["roster_generation"]["class_mix"].values()) == settings["roster_generation"]["roster_size"]


def test_ncaa_tournament_config():
    cfg = dl.load_ncaa_tournament()
    assert cfg["field_size"] == 68
    assert len(cfg["regions"]) == 4
    seeds = sorted(s for pair in cfg["first_round_matchups"] for s in pair)
    assert seeds == list(range(1, 17))


# ---------------------------
# JSON Schemas
# ---------------------------

jsonschema = pytest.importorskip("jsonschema")


def _load(rel):
    return json.loads((dl.CBB_DIR / rel).read_text(encoding="utf-8"))


@pytest.mark.parametrize("schema,doc", [
    ("schema/teams.schema.json", "teams/teams.json"),
    ("schema/aliases.schema.json", "teams/aliases.json"),
    ("schema/season_conferences.schema.json", f"seasons/{SEASON}/conferences.json"),
    ("schema/roster.schema.json", "templates/roster.example.json"),
])
def test_files_match_schema(schema, doc):
    jsonschema.validate(_load(doc), _load(schema))


def test_every_team_has_two_colors(teams):
    colors = dl.load_cbb_colors()
    assert set(colors) == {t["id"] for t in teams}
    for tid, pair in colors.items():
        assert len(set(pair)) == 2 and all(re.fullmatch(r"#[0-9A-F]{6}", x) for x in pair), tid
