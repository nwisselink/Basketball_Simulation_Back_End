"""The lab for uploaded data: reading files, recognizing columns, and the same numbers as the lab of a career."""
import csv
import io
import itertools
import json
import random

import pandas as pd
import pytest

from basketball_sim.analytics import dynasty, lab
from basketball_sim.analytics.uploads import convert, events, formats, reading, store
from basketball_sim.engine.advanced import AdvancedGame
from basketball_sim.entities import data_loader as dl

SEASON = "2025-26"


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(dl, "CBB_DIR", tmp_path)
    return store.create("My league")


def sheet(rows):
    text = io.StringIO()
    csv.writer(text).writerows(rows)
    return text.getvalue().encode()


def records(rows):
    return sheet([list(rows[0]), *([r[k] for k in rows[0]] for r in rows)])


def opened(slug, *files):
    for i, raw in enumerate(files):
        raw, name = raw if isinstance(raw, tuple) else (raw, f"{i}.csv")
        f = store.add(slug, raw, name)
        assert not store.needs(f), (f["kind"], store.needs(f), f["columns"])
    return store.open_data(slug)


@pytest.fixture(scope="module")
def simulated():
    """Four teams, everybody twice: [(home, away, date, result)] and {player id: name}."""
    from tests.conftest import make_team
    rules, settings = dl.load_cbb_rules(), dl.load_cbb_settings()
    names, out = {}, []
    for i, (a, b) in enumerate(itertools.permutations(("Aford", "Beeville", "Cee State", "Dee Tech"), 2)):
        teams = [make_team(rules, settings, name=t, team_id=t, spread=8) for t in (a, b)]
        for t in teams:
            for j, p in enumerate(t.roster):
                p.id = f"{t.name}-{j}"
                names[p.id] = f"{t.name.split()[0]} Player{'ABCDEFGHIJKLMNOP'[j]}"
        g = AdvancedGame(*teams, rules=rules, engine=settings["engine"], rng=random.Random(i))
        g.track = True
        out.append((a, b, f"2025-11-{i + 1:02d}", g.run()))
    return out, names


def native(simulated, team, teams):
    """What the career's own lab would be given for these games."""
    games, names = simulated
    rows = [{"date": d, "type": "regular", "home": a, "away": b, "neutral_site": False, "home_score": r["final"]["home"], "away_score": r["final"]["away"]}
            for a, b, d, r in games]
    players = {pid: {"name": n} for pid, n in names.items()}
    return [dynasty._entry(SEASON, rows, {i: x[3] for i, x in enumerate(games)}, teams, players, team)]


def boxes(simulated):
    games, names = simulated
    return records([{"game_date": d, "team": t, "opponent": o, "home_away": side, "player_name": names[p["player_id"]], **{k: p[k] for k in formats.COUNTS if k in p}}
                    for a, b, d, r in games for side, t, o in (("home", a, b), ("away", b, a)) for p in r["box_score"][side]])


def test_the_same_numbers_as_a_career(simulated, data):
    games, names = simulated
    owned = records([{"date": d, "home": a, "away": b, "offense": a if p["offense"] == "home" else b, "period": p["period"], "seconds": p["seconds"], "end": p["end"],
                      "points": p["points"], "player": names.get(p["player"], ""), "orebs": p["orebs"],
                      "home_lineup": "; ".join(names[x] for x in p["home"]), "away_lineup": "; ".join(names[x] for x in p["away"])}
                     for a, b, d, r in games for p in r["possession_log"]])
    source = opened(data, boxes(simulated), owned)
    assert source.facts["games"] == 12 and source.facts["teams"] == 4 and source.notes == []
    ours = source.dynasty("cee state")["seasons"]
    theirs = native(simulated, "Cee State", {**ours[0]["teams"], **{ours[0]["teams"][t]["name"]: x for t, x in ours[0]["teams"].items()}})
    assert [(g["date"], g["site"], g["us"], g["them"]) for g in ours[0]["games"]] == [(g["date"], g["site"], g["us"], g["them"]) for g in theirs[0]["games"]]
    for mine, real in zip(lab.four_factors(ours), lab.four_factors(theirs)):
        assert mine == pytest.approx(real)
    drop = lambda rows: [{k: v for k, v in r.items() if k not in ("id", "ids", "players")} for r in rows]  # noqa: E731
    for mine, real in zip(drop(lab.player_stats(ours)), drop(lab.player_stats(theirs))):
        assert mine.pop("name") == real.pop("name") and mine == pytest.approx(real, rel=.01)  # box scores round the minutes
    assert lab.breakdown(ours)["us"]["ends"] == lab.breakdown(theirs)["us"]["ends"]
    assert lab.breakdown(ours)["them"]["points"] == pytest.approx(lab.breakdown(theirs)["them"]["points"])
    assert lab.clutch(ours) == lab.clutch(theirs)
    a, b = ({frozenset(r["players"]): (r["possessions"], round(r["net"], 4)) for r in lab.lineups(x, 5, 40)} for x in (ours, theirs))
    assert a == b and a
    a, b = ({r["name"]: round(r["total"], 6) for r in lab.impact(x)} for x in (ours, theirs))
    assert a == pytest.approx(b)
    assert not lab.lacking(ours)["us"]


def test_play_by_play_becomes_the_same_possessions(simulated, data):
    games, names = simulated
    words = {"rim": "2-pt layup from 2 ft", "mid": "2-pt jump shot from 14 ft", "three": "3-pt jump shot from 25 ft"}
    rows = []
    for a, b, d, r in games:
        clock = {p["period"]: 0 for p in r["possession_log"]}
        for p in r["possession_log"]:
            clock[p["period"]] += p["seconds"]
        for p in r["possession_log"]:
            start, team, other = clock[p["period"]], *((a, b) if p["offense"] == "home" else (b, a))
            clock[p["period"]] = end = start - p["seconds"]
            line = lambda text, who=team, at=end, d=d, a=a, b=b, p=p: rows.append(  # noqa: E731
                {"date": d, "home": a, "away": b, "period": p["period"], "clock": f"{int(at // 60)}:{at % 60:04.1f}", "team": who, "event": text})
            misses, rebounds, thrown = sum(not s[1] for s in p["shots"]), p["orebs"], p["points"] - sum(s[1] for s in p["shots"])
            for s in p["shots"]:
                line(f"{names[s[2]]} {'makes' if s[1] else 'misses'} {words[s[0]]}")
                if not s[1] and rebounds:
                    line("Offensive rebound by Team")
                    rebounds -= 1
            for i in range(thrown):
                line(f"{names[p['player']]} makes free throw {i + 1} of {thrown}")
            if p["end"] == "turnover":
                line(f"Turnover by {names[p['player']]} (bad pass)")
            elif misses and not (p["shots"] and p["shots"][-1][1]) and not thrown:
                line("Defensive rebound by Team", other)
    ours = opened(data, records(rows)).dynasty("aford")["seasons"]
    theirs = native(simulated, "Aford", ours[0]["teams"])
    assert [(g["us"], g["them"]) for g in ours[0]["games"]] == [(g["us"], g["them"]) for g in theirs[0]["games"]]
    a, b = lab.breakdown(ours), lab.breakdown(theirs)
    for side in ("us", "them"):
        assert {k: z["attempts"] for k, z in a[side]["zones"].items()} == {k: z["attempts"] for k, z in b[side]["zones"].items()}
        # Trips that ended on missed free throws can't be written down from the log, everything else has to be there
        assert a[side]["possessions"] == pytest.approx(b[side]["possessions"], rel=.04)
        assert a[side]["points"] == pytest.approx(b[side]["points"], rel=.04)
        assert a[side]["ends"]["turnover"]["share"] == pytest.approx(b[side]["ends"]["turnover"]["share"], rel=.04)
    assert lab.breakdown(ours)["us"]["second_chance"] > 0
    assert ours[0]["periods"] == 2


def test_free_throws_and_and_ones():
    e = lambda kind, team="a", made=None, at=600, zone=None, value=0: {"kind": kind, "team": team, "made": made, "clock": at, "period": 1, "zone": zone, "value": value, "player": "p"}  # noqa: E731
    out = events.possessions([
        e("shot", made=True, at=590, zone="rim", value=2), e("ft", made=True, at=590),                                              # an and-one
        e("shot", "b", False, 575, "three", 3), e("rebound", "b", True, 573), e("ft", "b", False, 570), e("rebound", "b", True, 570),   # two shots,
        e("ft", "b", True, 570),                                                                                                     # one of them good
        e("turnover", at=560), e("shot", "b", False, 550, "mid", 2), e("rebound", "a", False, 548), e("ft", "a", True, 540), e("ft", "a", False, 540),
        e("rebound", "b", False, 539), e("turnover", "b", at=530)])
    assert [(p["team"], p["points"], p["end"], p["orebs"], p["seconds"]) for p in out] == [
        ("a", 3, "rim", 0, 10), ("b", 1, "free_throws", 1, 20), ("a", 0, "turnover", 0, 10), ("b", 0, "mid", 0, 12), ("a", 1, "free_throws", 0, 9), ("b", 0, "turnover", 0, 9)]


@pytest.mark.parametrize(("event", "text", "made", "want"), [
    ("JumpShot", "Ty Lane missed Three Point Jumper.", "false", ("shot", False, 3, "three")),
    ("LayUpShot", "Ty Lane made Layup. Assisted by Al Diaz.", "true", ("shot", True, 2, "rim")),
    ("Made Free Throw", "Ty Lane made Free Throw.", "true", ("ft", True, 1, "free_throws")),
    ("1", "Curry 26' 3PT Pullup Jump Shot (3 PTS)", None, ("shot", True, 3, "three")),
    ("2", "MISS James 15' Fadeaway Jumper", None, ("shot", False, 2, "mid")), ("3", "MISS James Free Throw 1 of 2", None, ("ft", False, 1, "free_throws")),
    ("5", "Curry Bad Pass Turnover (P1.T1)", None, ("turnover", None, 0, "turnover")), ("6", "Green S.FOUL (P1.T1)", None, None),
    ("J. Tatum misses 3-pt jump shot from 26 ft (block by A. Davis)", None, None, ("shot", False, 3, "three")),
    ("Defensive rebound by A. Davis", None, None, ("rebound", False, 0, None)), ("Block Shot", "Al Diaz Block.", "false", None), ("Steal", "Al Diaz Steal.", None, None),
    ("Jump ball: A. Davis vs. J. Embiid (tip to L. James)", None, None, None), ("Shooting foul by A. Davis (drawn by J. Tatum)", None, None, None),
    ("Turnover by Team (shot clock)", None, None, ("turnover", None, 0, "turnover"))])
def test_the_words_of_different_feeds(event, text, made, want):
    assert events.sort_out(event, text, made) == want


def test_march_madness_files(data):
    head = "Season,DayNum,WTeamID,WScore,LTeamID,LScore,WLoc,NumOT,WFGM,WFGA,WFGM3,WFGA3,WFTM,WFTA,WOR,WDR,WAst,WTO,WStl,WBlk,WPF,LFGM,LFGA,LFGM3,LFGA3,LFTM,LFTA,LOR,LDR,LAst,LTO,LStl,LBlk,LPF"
    raw = f"{head}\n2003,10,1104,68,1328,62,N,0,27,58,3,14,11,18,14,24,13,23,7,1,22,22,53,2,10,16,22,10,22,8,18,9,2,20\n2003,11,1328,81,1104,70,H,0,27,58,3,14,24,30,14,24,13,23,7,1,22,22,53,2,10,24,30,10,22,8,18,9,2,20\n"
    source = opened(data, raw.encode(), b"TeamID,TeamName\n1104,Alabama\n1328,Oklahoma\n")
    s = source.dynasty("alabama")["seasons"][0]
    assert source.teams == {"alabama": "Alabama", "oklahoma": "Oklahoma"} and s["season"] == "2003"
    assert [(g["date"], g["site"], g["us"], g["them"]) for g in s["games"]] == [("Day 010", "N", 68, 62), ("Day 011", "A", 70, 81)]
    box = s["games"][0]["box"]
    assert (box["us"]["OREB"], box["us"]["TOV"], box["them"]["3PA"], box["them"]["REB"]) == (14, 23, 10, 32)


def test_nba_stats_and_a_team_game_log(data):
    nba = {"resultSets": [{"name": "LeagueGameLog", "headers": ["SEASON_ID", "TEAM_ID", "TEAM_ABBREVIATION", "TEAM_NAME", "GAME_ID", "GAME_DATE", "MATCHUP", "WL", "MIN", "FGM", "FGA", "FG3M", "FG3A", "FTM",
           "FTA", "OREB", "DREB", "AST", "STL", "BLK", "TOV", "PF", "PTS"], "rowSet": [
        [22024, 1, "LAL", "Los Angeles Lakers", "0022400062", "2024-10-22", "LAL vs. MIN", "W", 240, 42, 95, 5, 30, 21, 26, 15, 31, 22, 7, 5, 7, 22, 110],
        [22024, 2, "MIN", "Minnesota Timberwolves", "0022400062", "2024-10-22", "MIN @ LAL", "L", 240, 35, 85, 13, 41, 20, 25, 12, 35, 17, 3, 2, 16, 22, 103]]}]}
    source = opened(data, (json.dumps(nba).encode(), "log.json"))
    g = source.dynasty("minnesota timberwolves")["seasons"][0]["games"][0]
    assert (g["site"], g["us"], g["them"], g["opponent"]) == ("A", 103, 110, "los angeles lakers")

    slug = store.create("My team")  # Sports Reference: group titles on top, no column for the team, headings that come back
    f = store.add(slug, b",,,,,School,,,\nG,Date,,Opp,W/L,Tm,Opp,FG,FGA\n1,2024-11-04,,Ball State,W,91,60,32,60\n2,2024-11-08,@,Purdue,L,70,82,25,61\nG,Date,,Opp,W/L,Tm,Opp,FG,FGA\n", "log.csv")
    assert f["kind"] == "team_box" and store.needs(f) == ["Team"] and f["rows"] == 2
    with pytest.raises(ValueError, match="still missing"):
        store.open_data(slug)
    store.change(slug, f["id"], options={"team": "Butler"})
    s = store.open_data(slug).dynasty("butler")["seasons"][0]
    assert [(g["site"], g["us"], g["them"]) for g in s["games"]] == [("H", 91, 60), ("A", 70, 82)] and s["season"] == "2024-25"
    assert "TOV" in s["missing"]["us"] and "FGA" in s["missing"]["them"]


def test_combined_columns_and_excel(data):
    rows = [["Game Date", "Team", "Opponent", "Player", "MIN", "FG", "3PT", "FT", "REB", "PTS"], ["11/14/2025", "Aford", "Beeville", "Sam Lee", "31:30", "7-15", "2-6", "4-4", "5", "20"],
            ["11/14/2025", "Beeville", "Aford", "Max Roe", "20", "3-9", "1-2", "0-0", "8", "7"]]
    file = io.BytesIO()
    pd.DataFrame(rows).to_excel(file, header=False, index=False)
    source = opened(data, (file.getvalue(), "box.xlsx"))
    g = source.dynasty("aford")["seasons"][0]["games"][0]
    assert g["date"] == "2025-11-14" and (g["us"], g["them"]) == (20, 7)
    assert g["box"]["players"][0]["MIN"] == 31.5 and g["box"]["players"][0]["3PA"] == 6 and g["box"]["them"]["FGM"] == 3


@pytest.mark.parametrize(("court", "put"), [("rim", lambda x, y: (x, y)), ("tenths", lambda x, y: (10 * x, 10 * y)), ("half", lambda x, y: (x + 25, y + 5.25)),
                                            ("full", lambda x, y: (94 - 5.25 - y, x + 25)), ("center", lambda x, y: (5.25 + y - 47, -x))])
def test_shot_locations(court, put):
    rng = random.Random(1)
    real = [(rng.uniform(-24, 24), rng.uniform(-4, 28)) for _ in range(300)] + [(rng.gauss(0, 1), rng.uniform(0, 3)) for _ in range(200)]
    x, y = (pd.Series(v) for v in zip(*(put(a, b) for a, b in real)))
    a, b, how = convert.on_court(x, y)
    assert how == court
    assert b.tolist() == pytest.approx([p[1] for p in real], abs=.01)
    assert a.abs().tolist() == pytest.approx([abs(p[0]) for p in real], abs=.01)


def test_shots_without_games(data):
    rows = [["season", "team", "opponent", "player", "x", "y", "made"]] + [["2024", "Aford", "Beeville", "Sam Lee", -20 if i % 2 else 0, 15 if i % 2 else -1 + i % 3, int(i % 4 < 2)] for i in range(80)]
    source = opened(data, sheet(rows))
    seasons = source.dynasty("aford")["seasons"]
    out = lab.shot_spots(seasons)
    assert [(z["name"], z["shots"], z["made"]) for z in out["zones"]] == [("At the rim", 40, 50), ("Three-pointer", 40, 50)]
    assert out["shooters"][0]["points"] == pytest.approx(1.25) and lab.shot_spots(source.dynasty("beeville")["seasons"], ours=False)["count"] == 80


def test_files_that_fit_together(data):
    """The same games in several files, with an id in one and other spellings in another."""
    results = b"game_id,date,home_display_name,away_display_name,home_score,away_score,neutral_site,home_conference\n7,2025-11-08T19:00Z,Duke Blue Devils,Army Black Knights,100,58,FALSE,ACC\n"
    box = b"game_id,team,player,PTS,FGA\n7,Duke,Al Diaz,60,30\n7,Duke,Ray Cho,40,30\n7,Army,Ben Orr,58,60\n9,Navy,Nobody,5,5\n"
    source = opened(data, results, box)
    assert source.facts["games"] == 1 and list(source.teams.values()) == ["Army Black Knights", "Duke Blue Devils"]
    s = source.dynasty("duke blue devils")["seasons"][0]
    assert s["games"][0]["site"] == "H" and len(s["games"][0]["box"]["players"]) == 2 and s["teams"]["duke blue devils"]["conference"] == "ACC"
    assert any("1 of 4 lines" in n for n in source.notes)


def test_a_dynasty_is_a_dataset_of_its_own(simulated, data):
    exported = dynasty.export(opened(data, boxes(simulated)).dynasty("aford"))
    slug = store.create("My league")
    assert slug != data
    source = opened(slug, (exported, "aford_dynasty.json"))
    assert source.own == "aford" and source.facts["games"] == 6
    with pytest.raises(ValueError, match="whole dataset"):
        store.add(slug, boxes(simulated), "more.csv")


def test_what_is_refused(data):
    for raw, name, why in ((b"", "a.csv", "empty"), (b"\x89PNG\0\0\0\0", "a.csv", "isn't a table"), (b"{}", "a.json", "list of records"), (b"PK\x03\x04junk", "a.xlsx", "couldn't be opened"),
                           (b"Player,Tm,G,MP,FG,FGA,PTS\nSam Lee,Aford,30,33.1,7,14,20\n", "season.csv", "season totals"), (b"hello\n", "a.txt", "no table")):
        with pytest.raises(ValueError, match=why):
            store.add(data, raw, name)
    f = store.add(data, b"apples,pears\n1,2\n", "../../fruit.csv")
    assert f["kind"] is None and f["name"] == "fruit.csv"
    with pytest.raises(ValueError):
        store.change(data, f["id"], kind="games", columns={"home": "oranges"})
    for slug in ("../careers", "nothing", "my_league/.."):
        with pytest.raises(LookupError):
            store.info(slug)
    store.remove(data, f["id"])
    assert store.info(data)["files"] == []
    store.delete(data)
    assert store.every() == []


def test_examples_can_be_read():
    for kind, x in formats.KINDS.items():
        table, _ = reading.read(sheet(x["example"]), f"{kind}.csv")
        assert formats.guess(list(table.columns), reading.numeric(table)) == kind
        assert set(x["needs"]) <= set(formats.match(kind, table.columns, reading.numeric(table)))
