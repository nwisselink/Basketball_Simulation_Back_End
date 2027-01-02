import pytest

from basketball_sim.simulation.league import stats_export as se

S1, S2 = "2030-31", "2031-32"


# ---------------------------
# Unit: aggregation and CSV round trip
# ---------------------------

def season_row(season, team, gp=30, pts=300, ovr=60.0, cls="SO", stars=3):
    row = {k: 0 for k in se.COUNTING}
    row.update({"season": season, "player_id": "p1", "name": "Test Player", "team": team, "class": cls,
                "ovr": ovr, "stars": stars, "GP": gp, "MIN": 600.0, "PTS": pts, "FGM": 110, "FGA": 240,
                "3PM": 30, "3PA": 90, "FTM": 50, "FTA": 70, "REB": 150, "AST": 60, "STL": 20})
    return row


def test_careers_combine_seasons_and_schools():
    rows = [season_row(S1, "durham", pts=300, ovr=60), season_row(S2, "lawrence", pts=450, ovr=66, cls="JR")]
    (c,) = se.careers(rows)
    assert c["teams"] == "durham|lawrence"
    assert c["seasons"] == 2 and c["GP"] == 60 and c["PTS"] == 750
    assert c["PPG"] == 12.5
    assert c["peak_ovr"] == 66 and c["last_class"] == "JR"
    assert c["first_season"] == S1 and c["last_season"] == S2
    assert c["FG_PCT"] == pytest.approx(220 / 480, abs=0.001)


def team_row(season, result=None, champ=0, w=20, l=10):
    return {"season": season, "team": "durham", "name": "Duke", "conference": "acc", "W": w, "L": l,
            "SRS": 10.0, "SRS_RANK": 5, "REG_SEASON_CHAMP": 1, "CONF_TOURNEY_CHAMP": 0,
            "NCAA_RESULT": result, "NATIONAL_CHAMP": champ}


def test_team_all_time_counts_tournament_runs():
    rows = [team_row("2030-31", "champion", 1), team_row("2031-32", "s16"), team_row("2032-33", None),
            team_row("2033-34", "f4")]
    (t,) = se.team_all_time(rows)
    assert t["seasons"] == 4 and t["W"] == 80 and t["WIN_PCT"] == pytest.approx(0.667, abs=0.001)
    assert t["ncaa_appearances"] == 3
    assert t["sweet_16s"] == 3
    assert t["final_fours"] == 2
    assert t["title_games"] == 1
    assert t["national_titles"] == 1
    assert t["reg_season_titles"] == 4


def test_csv_round_trip(tmp_path):
    path = tmp_path / "x.csv"
    se.write_csv(path, [{"season": S1, "a": 1, "b": None}], ["season", "a", "b"])
    assert se.read_csv(path) == [{"season": S1, "a": "1", "b": ""}]
    assert se.read_csv(tmp_path / "missing.csv") == []


# ---------------------------
# Integration: the mini league's CSVs
# ---------------------------

@pytest.fixture(scope="module")
def stats(mini_league):
    folder = mini_league["root"] / "stats"
    return {name: se.read_csv(folder / f"{name}.csv")
            for name in ("player_seasons", "team_seasons", "games", "player_careers", "team_all_time")}


pytestmark_slow = pytest.mark.slow


@pytestmark_slow
def test_all_csvs_written(stats):
    for name, rows in stats.items():
        assert rows, name


@pytestmark_slow
def test_csv_headers(stats):
    assert list(stats["player_seasons"][0]) == se.PLAYER_SEASON_COLS
    assert list(stats["team_seasons"][0]) == se.TEAM_SEASON_COLS
    assert list(stats["games"][0]) == se.GAME_COLS
    assert list(stats["player_careers"][0]) == se.CAREER_COLS
    assert list(stats["team_all_time"][0]) == se.TEAM_ALL_TIME_COLS


@pytestmark_slow
def test_one_row_per_player_per_season(mini_league, stats):
    for season in mini_league["seasons"]:
        rows = [r for r in stats["player_seasons"] if r["season"] == season.season]
        expected = sum(len(r["players"]) for r in season.rosters.values())
        assert len(rows) == expected
        assert len({r["player_id"] for r in rows}) == expected


@pytestmark_slow
def test_player_points_match_box_scores(mini_league, stats):
    season = mini_league["seasons"][0]
    rows = {r["player_id"]: r for r in stats["player_seasons"] if r["season"] == season.season}
    for pid, totals in list(season.player_totals.items())[:200]:
        assert int(rows[pid]["PTS"]) == int(totals["PTS"])
        assert int(rows[pid]["GP"]) == int(totals["GP"])


@pytestmark_slow
def test_team_records_match_season(mini_league, stats):
    season = mini_league["seasons"][0]
    rows = {r["team"]: r for r in stats["team_seasons"] if r["season"] == season.season}
    assert len(rows) == len(season.teams)
    for t, rec in season.records.items():
        assert int(rows[t]["W"]) == rec.w and int(rows[t]["L"]) == rec.l
        assert int(rows[t]["PF"]) == rec.pf
    champ = season.ncaa["champion"]
    assert rows[champ]["NATIONAL_CHAMP"] == "1" and rows[champ]["NCAA_RESULT"] == "champion"
    assert sum(int(r["NATIONAL_CHAMP"]) for r in rows.values()) == 1
    assert sum(1 for r in rows.values() if r["NCAA_SEED"]) == 68


@pytestmark_slow
def test_team_points_equal_sum_of_player_points(mini_league, stats):
    season = mini_league["seasons"][0]
    team_pts = {r["team"]: int(r["PTS"]) for r in stats["team_seasons"] if r["season"] == season.season}
    player_pts = {}
    for r in stats["player_seasons"]:
        if r["season"] == season.season:
            player_pts[r["team"]] = player_pts.get(r["team"], 0) + int(r["PTS"])
    assert team_pts == player_pts


@pytestmark_slow
def test_games_csv_has_every_game(mini_league, stats):
    for season in mini_league["seasons"]:
        rows = [r for r in stats["games"] if r["season"] == season.season]
        assert len(rows) == len(season.games)
        assert len({r["game_id"] for r in rows}) == len(rows)
        assert sum(1 for r in rows if r["type"] == "ncaa") == 67


@pytestmark_slow
def test_careers_span_both_seasons(stats):
    two = [r for r in stats["player_careers"] if r["seasons"] == "2"]
    assert two
    seasons_by_player = {}
    for r in stats["player_seasons"]:
        seasons_by_player.setdefault(r["player_id"], []).append(r)
    for c in two[:50]:
        rows = seasons_by_player[c["player_id"]]
        assert int(c["PTS"]) == sum(int(r["PTS"]) for r in rows)
        assert int(c["GP"]) == sum(int(r["GP"]) for r in rows)


@pytestmark_slow
def test_transfers_show_two_schools_in_career(mini_league, stats):
    import json
    portal = json.loads((mini_league["root"] / "seasons" / S2 / "transfer_portal.json").read_text())
    moved = {m["id"]: m for m in portal["players"] if m["to"]}
    careers = {r["player_id"]: r for r in stats["player_careers"]}
    for pid, m in list(moved.items())[:20]:
        assert careers[pid]["teams"] == f"{m['from']}|{m['to']}"


@pytestmark_slow
def test_all_time_titles_equal_seasons_played(mini_league, stats):
    assert sum(int(r["national_titles"]) for r in stats["team_all_time"]) == len(mini_league["seasons"])
    assert len(stats["team_all_time"]) == 72


@pytestmark_slow
def test_rerecording_a_season_replaces_its_rows(mini_league, stats, tmp_path):
    import shutil
    folder = tmp_path / "stats"
    shutil.copytree(mini_league["root"] / "stats", folder)
    before = len(se.read_csv(folder / "player_seasons.csv"))
    se.record(folder, S1, se.season_tables(mini_league["seasons"][0]))
    assert len(se.read_csv(folder / "player_seasons.csv")) == before


@pytestmark_slow
def test_drop_seasons_from(mini_league, tmp_path):
    import shutil
    folder = tmp_path / "stats"
    shutil.copytree(mini_league["root"] / "stats", folder)
    se.drop_seasons_from(folder, S2)
    assert {r["season"] for r in se.read_csv(folder / "team_seasons.csv")} == {S1}
    assert {r["season"] for r in se.read_csv(folder / "games.csv")} == {S1}
    assert all(r["seasons"] == "1" for r in se.read_csv(folder / "player_careers.csv"))
