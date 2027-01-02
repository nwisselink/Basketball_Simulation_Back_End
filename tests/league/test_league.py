"""End-to-end: a 72-team league run for two seasons in a temporary data folder."""
import json
from collections import Counter

import pytest

from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.league.league import ensure_season_config, next_season_id
from basketball_sim.simulation.league.season import CBBSeason

pytestmark = pytest.mark.slow

S1, S2 = "2030-31", "2031-32"


def load(root, rel):
    return json.loads((root / rel).read_text(encoding="utf-8"))


def rosters(root, season):
    folder = root / "seasons" / season / "rosters"
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in folder.rglob("*.json")}


# ---------------------------
# Helpers
# ---------------------------

@pytest.mark.parametrize("season,expected", [("2025-26", "2026-27"), ("2029-30", "2030-31"), ("2099-00", "2100-01")])
def test_next_season_id(season, expected):
    assert next_season_id(season) == expected


def test_ensure_season_config_shifts_dates(isolated_data):
    root, _ = isolated_data
    ensure_season_config(S2, S1)
    old = load(root, f"seasons/{S1}/season.json")
    new = load(root, f"seasons/{S2}/season.json")
    assert new["season"] == S2
    assert new["start_date"][:4] == str(int(old["start_date"][:4]) + 1)
    assert new["schedule"] == old["schedule"]
    assert load(root, f"seasons/{S2}/conferences.json")["conferences"] == load(root, f"seasons/{S1}/conferences.json")["conferences"]


def test_ensure_season_config_keeps_existing_realignment(isolated_data):
    root, membership = isolated_data
    custom = {c: list(m) for c, m in membership.items()}
    moved = custom["wcc"].pop()
    custom["mwc"].append(moved)
    folder = root / "seasons" / S2
    folder.mkdir(parents=True)
    dl.write_json(folder / "conferences.json", {"schema": "cbb.season_conferences/v1", "season": S2,
                                                "team_count": 72, "conferences": custom})
    ensure_season_config(S2, S1)
    assert load(root, f"seasons/{S2}/conferences.json")["conferences"]["mwc"][-1] == moved


def test_season_only_builds_member_teams_and_generates_missing_rosters(isolated_data):
    root, membership = isolated_data
    s = CBBSeason(S1, seed=1, log=None)
    assert set(s.teams) == {t for m in membership.values() for t in m}
    assert len(list((root / "seasons" / S1 / "rosters").rglob("*.json"))) == 72
    # drop one roster: only that team is regenerated, the rest are reused
    target = root / "seasons" / S1 / "rosters" / "acc" / f"{membership['acc'][0]}.json"
    before = load(root, f"seasons/{S1}/rosters/acc/{membership['acc'][1]}.json")
    target.unlink()
    CBBSeason(S1, seed=2, log=None)
    assert target.exists()
    assert load(root, f"seasons/{S1}/rosters/acc/{membership['acc'][1]}.json") == before


def test_unknown_team_in_conferences_is_rejected(isolated_data):
    root, membership = isolated_data
    bad = {c: list(m) for c, m in membership.items()}
    bad["acc"].append("not_a_team")
    dl.write_json(root / "seasons" / S1 / "conferences.json",
                  {"schema": "cbb.season_conferences/v1", "season": S1, "team_count": 73, "conferences": bad})
    with pytest.raises(ValueError, match="not_a_team"):
        CBBSeason(S1, log=None)


# ---------------------------
# Season results
# ---------------------------

def test_both_seasons_wrote_results(mini_league):
    root = mini_league["root"]
    for season in (S1, S2):
        for f in ("schedule.json", "results/season_summary.json", "results/games.json", "results/player_stats.json"):
            assert (root / "seasons" / season / f).exists(), f
    for f in ("recruiting.json", "transfer_portal.json", "offseason.json", "programs.json"):
        assert (root / "seasons" / S2 / f).exists(), f


def test_standings_cover_every_team(mini_league):
    summary = load(mini_league["root"], f"seasons/{S1}/results/season_summary.json")
    listed = [r["team"] for rows in summary["standings"].values() for r in rows]
    assert Counter(listed) == Counter(t for m in mini_league["membership"].values() for t in m)


def test_records_add_up(mini_league):
    season = mini_league["seasons"][0]
    wins = sum(r.w for r in season.records.values())
    losses = sum(r.l for r in season.records.values())
    assert wins == losses == len(season.games)


def test_conference_champions_are_members(mini_league):
    season = mini_league["seasons"][0]
    for conf, result in season.conf_tourney.items():
        assert result["champion"] in season.membership[conf]
        assert result["champion"] in result["field"]


def test_ncaa_tournament_structure(mini_league):
    ncaa = mini_league["seasons"][0].ncaa
    field = ncaa["field"]["auto_bids"] + ncaa["field"]["at_large"]
    assert len(field) == len(set(field)) == 68
    assert len(ncaa["first_four"]) == 4
    assert len(ncaa["games"]) == 63
    final = ncaa["games"][-1]
    assert final["round"] == "final" and final["winner"] == ncaa["champion"]
    assert ncaa["champion"] in field
    assert Counter(g["round"] for g in ncaa["games"]) == {"r64": 32, "r32": 16, "s16": 8, "e8": 4, "f4": 2, "final": 1}


def test_tournament_games_are_neutral(mini_league):
    games = mini_league["seasons"][0].games
    assert all(g["neutral_site"] for g in games if g["type"] in ("ncaa", "conference_tournament"))


def test_league_averages_in_realistic_range(mini_league):
    avg = mini_league["seasons"][0].league_averages()
    assert 60 <= avg["possessions_per_40"] <= 76
    assert 95 <= avg["points_per_100_possessions"] <= 120
    assert 0.10 <= avg["turnover_rate"] <= 0.25
    assert 0.20 <= avg["offensive_rebound_rate"] <= 0.38
    assert 0.5 <= avg["home_win_pct"] <= 0.75


def test_history_file(mini_league):
    history = load(mini_league["root"], "history.json")["seasons"]
    assert [e["season"] for e in history] == [S1, S2]
    for e, season in zip(history, mini_league["seasons"]):
        assert e["champion"] == season.ncaa["champion"]
        assert len(e["final_four"]) == 4
    assert history[0]["transfer_portal"]["entries"] >= history[0]["transfer_portal"]["signed"]


# ---------------------------
# Offseason: rosters carried into season 2
# ---------------------------

def test_every_roster_is_full(mini_league):
    size = mini_league["settings"]["roster_generation"]["roster_size"]
    for team, roster in rosters(mini_league["root"], S2).items():
        assert len(roster["players"]) == size, team
        assert roster["season"] == S2


def test_no_player_on_two_rosters(mini_league):
    ids = [p["id"] for r in rosters(mini_league["root"], S2).values() for p in r["players"]]
    assert len(ids) == len(set(ids))


def test_departed_players_are_gone(mini_league):
    root = mini_league["root"]
    report = load(root, f"seasons/{S2}/offseason.json")
    on_rosters = {p["id"] for r in rosters(root, S2).values() for p in r["players"]}
    assert report["graduated"]
    for gone in report["graduated"] + report["early_entry"]:
        assert gone["id"] not in on_rosters


def test_returning_players_advance_and_keep_history(mini_league):
    root = mini_league["root"]
    old = {p["id"]: p for r in rosters(root, S1).values() for p in r["players"]}
    nxt = {p["id"]: p for r in rosters(root, S2).values() for p in r["players"]}
    order = ["FR", "SO", "JR", "SR", "GR"]
    returning = [pid for pid in nxt if pid in old]
    assert returning
    for pid in returning:
        assert order.index(nxt[pid]["class"]) == order.index(old[pid]["class"]) + 1
        assert nxt[pid]["eligibility_remaining"] == old[pid]["eligibility_remaining"] - 1
        assert nxt[pid]["stats_history"][-1]["season"] == S1


def test_recruits_signed_where_reported(mini_league):
    root = mini_league["root"]
    report = load(root, f"seasons/{S2}/recruiting.json")
    team_of = {p["id"]: t for t, r in rosters(root, S2).items() for p in r["players"]}
    signed = [r for r in report["recruits"] if r["committed_to"]]
    assert signed
    for r in signed:
        assert team_of[r["id"]] == r["committed_to"]
    unsigned = [r for r in report["recruits"] if not r["committed_to"]]
    assert all(r["id"] not in team_of for r in unsigned)


def test_transfer_portal_moves(mini_league):
    root = mini_league["root"]
    portal = load(root, f"seasons/{S2}/transfer_portal.json")
    team_of = {p["id"]: t for t, r in rosters(root, S2).items() for p in r["players"]}
    assert portal["entries"] > 0
    assert portal["signed"] + portal["unsigned"] == portal["entries"] == len(portal["players"])
    for move in portal["players"]:
        assert move["to"] != move["from"]
        if move["to"]:
            assert team_of[move["id"]] == move["to"]
        else:
            assert move["id"] not in team_of
    moved = next(m for m in portal["players"] if m["to"])
    player = next(p for p in rosters(root, S2)[moved["to"]]["players"] if p["id"] == moved["id"])
    assert player["recruiting"]["transfer_from"] == moved["from"]
    assert "portal" not in player


def test_prestige_moves_with_results(mini_league):
    root = mini_league["root"]
    before = load(root, f"seasons/{S1}/programs.json")["prestige"]
    after = load(root, f"seasons/{S2}/programs.json")["prestige"]
    assert set(before) == set(after)
    champ = mini_league["seasons"][0].ncaa["champion"]
    assert after[champ] >= before[champ] or after[champ] > 80


def test_generated_rosters_match_schema(mini_league):
    jsonschema = pytest.importorskip("jsonschema")
    schema = load(mini_league["root"], "schema/roster.schema.json")
    for season in (S1, S2):
        for roster in rosters(mini_league["root"], season).values():
            jsonschema.validate(roster, schema)


def test_rosters_are_read_and_kept_in_both_layouts(tmp_path):
    from basketball_sim.simulation.league.cbb_rosters import load_existing, save_rosters

    membership = {"acc": ["durham", "fort_hill"]}
    (tmp_path / "durham.json").write_text('{"players": []}', encoding="utf-8")  # the old, flat layout
    save_rosters({"durham": {"players": [1]}, "fort_hill": {"players": [2]}}, tmp_path, membership)
    assert sorted(p.relative_to(tmp_path).as_posix() for p in tmp_path.rglob("*.json")) == ["acc/fort_hill.json", "durham.json"]
    assert load_existing(tmp_path, ["durham", "fort_hill", "old_oak"]) == {"durham": {"players": [1]}, "fort_hill": {"players": [2]}}


def test_srs_is_margin_plus_schedule(mini_league):
    season = mini_league["seasons"][0]
    season._srs_games = None
    season.compute_srs()
    margin = {t: sum(m for _, m, _ in r.games) / len(r.games) for t, r in season.records.items()}
    want = dict(margin)
    for _ in range(season.settings["ratings"]["srs_iterations"]):
        new = {t: margin[t] + sum(want[o] for o, _, _ in r.games) / len(r.games) for t, r in season.records.items()}
        mean = sum(new.values()) / len(new)
        want = {t: v - mean for t, v in new.items()}
    assert season.srs == pytest.approx(want, abs=1e-9)
    assert all(type(v) is float for v in season.srs.values())


def test_srs_is_only_calculated_after_new_games(mini_league):
    season = mini_league["seasons"][0]
    season.compute_srs()
    before = season.srs
    season.compute_srs()
    assert season.srs is before
    a, b = list(season.records)[:2]
    try:
        season.records[a].games.append((b, 30, "nonconference"))
        season.records[b].games.append((a, -30, "nonconference"))
        season.compute_srs()
        assert season.srs is not before and season.srs[a] > before[a]
    finally:
        season.records[a].games.pop()
        season.records[b].games.pop()
        season.compute_srs()
