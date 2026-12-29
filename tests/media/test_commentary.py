"""The media's daily column."""
import re

import pytest

from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.media import commentary
from basketball_sim.simulation.career import Career
from basketball_sim.simulation.media.experts import EXPERTS

from tests.conftest import MINI_SEASON, _build_data_dir


@pytest.fixture(scope="module")
def played(tmp_path_factory):
    """A whole season, played once for this file."""
    root = tmp_path_factory.mktemp("news") / "cbb"
    root.mkdir()
    _build_data_dir(root)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(dl, "CBB_DIR", root)
        yield _play_season()


def _play_season():
    membership = dl.load_cbb_season_conferences(MINI_SEASON)
    c = Career("News", membership["acc"][0], start_season=MINI_SEASON, seed=5, auto_recruiting=True)
    days = {c.season.season_cfg["start_date"]}
    while c.phase == "regular_season":
        c._play_round()
    c.play_postseason()
    days |= {g["date"] for g in c.season.games}
    return c, days


def test_a_column_for_every_day(played):
    c, days = played
    columns = c.media.columns
    assert columns[0]["title"] == "Preseason"
    assert [x["date"] for x in columns[1:]] == sorted(days)
    for x in columns:
        assert 1 <= len(x["items"]) <= commentary.MAX_ITEMS
        assert all(i["headline"] and i["kind"] in commentary.KINDS for i in x["items"])
        assert {q["expert"] for q in x["quotes"]} <= {e["id"] for e in EXPERTS}
        assert all(t in c.season.teams for i in x["items"] for t in i["teams"])


def test_the_words_are_clean(played):
    c, _ = played
    text = [t for x in c.media.columns for i in x["items"] for t in (i["headline"], i["text"])]
    text += [q["text"] for x in c.media.columns for q in x["quotes"]]
    for t in text:
        assert not re.search(r"None|\{|\}|  |(?<!\.)\.\.(?!\.)| ,|\ba 8\d|The The", t), t


def test_scores_and_records_are_true(played):
    c, _ = played
    mine = [g for g in c.season.games if c.team_id in (g["home"], g["away"])]
    written = [i for x in c.media.columns for i in x["items"] if i["kind"] == "you" and "record is" in i["text"]]
    assert len(written) == len(mine)
    w = l = 0
    for g, item in zip(mine, written):
        won = (g["home_score"] > g["away_score"]) == (g["home"] == c.team_id)
        w, l = w + won, l + (not won)
        high, low = max(g["home_score"], g["away_score"]), min(g["home_score"], g["away_score"])
        assert f"{'won' if won else 'lost'}, {high}-{low}" in item["text"] and item["text"].endswith(f"The record is {w}-{l}.")


def test_the_big_days_are_covered(played):
    c, _ = played
    items = [i for x in c.media.columns for i in x["items"]]
    kinds = {i["kind"] for i in items}
    assert {"you", "upset", "ranked", "star", "poll", "tournament", "title"} <= kinds
    assert any(i["headline"] == "The bracket is out" for i in items)
    champion = c.team_name(c.season.ncaa["champion"])
    assert champion in " ".join(i["headline"] for i in c.media.columns[-1]["items"])


def test_column_does_not_change_results(isolated_data, monkeypatch):
    def scores():
        c = Career("Same", dl.load_cbb_season_conferences(MINI_SEASON)["acc"][0], start_season=MINI_SEASON, seed=9,
                   auto_recruiting=True, overwrite=True)
        for _ in range(8):
            c.play_next_round()
        return [(g["home"], g["home_score"], g["away_score"]) for g in c.season.games]

    with_column = scores()
    monkeypatch.setattr(commentary, "write", lambda *a: None)
    assert scores() == with_column
