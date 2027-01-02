"""Weekly Top 25 poll and the experts' projected brackets."""
import pytest

from basketball_sim.simulation.career import Career
from basketball_sim.simulation.media.experts import EXPERTS
from basketball_sim.simulation.media.media import preseason_weight
from tests.conftest import MINI_SEASON


@pytest.fixture
def career(isolated_data):
    _, membership = isolated_data
    return Career("Media", membership["acc"][0], start_season=MINI_SEASON, seed=8)


def check_projection(season, proj):
    teams = [t for seeds in proj["bracket"].values() for ts in seeds.values() for t in ts]
    assert len(teams) == len(set(teams)) == 68 == len(proj["seeds"])
    assert all(sorted(seeds) == list(range(1, 17)) for seeds in proj["bracket"].values())
    assert sorted(season.team_conf[t] for t in proj["auto_bids"]) == sorted(season.membership)
    assert set(proj["last_four_in"]) <= set(teams)
    assert not set(proj["first_four_out"] + proj["next_four_out"]) & set(teams)


def test_preseason_poll_and_brackets(career):
    media = career.media
    assert [p["label"] for p in media.polls] == ["Preseason"]
    rows = media.polls[0]["rows"]
    assert [r["rank"] for r in rows] == list(range(1, 26))
    points = [r["points"] for r in rows]
    assert points == sorted(points, reverse=True)
    assert sum(points) + sum(o["points"] for o in media.polls[0]["others"]) == len(EXPERTS) * sum(range(1, 26))
    assert set(media.projections) == {e["id"] for e in EXPERTS}
    for proj in media.projections.values():
        check_projection(career.season, proj)


def test_polls_and_brackets_through_the_year(career):
    career.sim_regular_season()
    media = career.media
    assert len(media.polls) > 5
    assert any(r["previous"] != r["rank"] for r in media.polls[-1]["rows"])
    assert len({tuple(sorted(p["seeds"].items())) for p in media.projections.values()}) > 1  # they disagree
    assert media.scorecard(career.season) == []

    career.play_next_postseason_day()
    assert media.projections_date == career.season.games[-1]["date"]
    career.sim_to_selection_sunday()
    final = media.projections
    champions = {v["champion"] for v in career.season.conf_tourney.values()}
    for proj in final.values():
        check_projection(career.season, proj)
        assert set(proj["auto_bids"]) == champions
    card = media.scorecard(career.season)
    assert len(card) == len(EXPERTS) and all(r["exact_seed"] <= r["within_one"] <= r["teams_right"] for r in card)
    career.play_postseason()
    assert media.projections is final  # frozen once the real bracket is out
    assert media.polls[-1]["label"] == "Final"
    assert media.polls[-1]["rows"][0]["team"] == career.season.ncaa["champion"]
    assert career.summary()["poll_rank"] == media.rank(career.team_id)


def test_preseason_votes_and_awards(career):
    media, season = career.media, career.season
    for conf, members in season.membership.items():
        poll = media.polls[0]["conferences"][conf]
        assert sorted(r["team"] for r in poll) == sorted(members)
        assert sum(r["first_place"] for r in poll) == len(EXPERTS)
        picks = media.picks["conference"][conf]["preseason"]
        assert set(picks["regular"].values()) | set(picks["tournament"].values()) <= set(members)
    for eid, p in media.picks["national"]["preseason"].items():
        assert len(set(p["final_four"])) == 4 and p["champion"] in p["final_four"]
    pre = media.preseason_awards
    assert len(pre["national"]["first"]) == 5 and pre["national"]["foy"]["class"] == "FR"
    assert set(pre["conference"]) == set(season.membership)

    career.sim_regular_season()
    assert "regular" not in media.picks["conference"]["acc"]["bracket"]
    assert all(t in season.conf_tourney["acc"]["field"]
               for t in media.picks["conference"]["acc"]["bracket"]["tournament"].values())
    assert "bracket" not in media.picks["national"]
    career.sim_to_selection_sunday()
    picked = media.picks["national"]["bracket"]
    for p in picked.values():
        assert {season.ncaa["seeds"][t]["region"] for t in p["final_four"]} == set(season.ncaa_cfg["regions"])
    career.play_postseason()
    assert media.picks["national"]["bracket"] is picked and media.preseason_awards is pre


def test_early_polls_stay_close_to_the_preseason(career):
    preseason = {r["team"] for r in career.media.polls[0]["rows"]}
    weights = [preseason_weight(career.season, career.team_id)]
    while career.week < 1 or career.games_played() < 1:
        career.play_next_round()
    weights.append(preseason_weight(career.season, career.team_id))
    early = {r["team"] for r in career.media.polls[-1]["rows"]}
    assert weights[0] == 1 > weights[1] > 0.5
    assert len(early & preseason) >= 20
    career.sim_regular_season()
    assert preseason_weight(career.season, career.team_id) == 0
