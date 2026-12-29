"""Hiding ratings: what the scouts still tell, and that nothing else changes. That no page of the API gives a rating away is in
backend/test_careers_api.py."""
from basketball_sim.simulation.career import Career
from tests.conftest import MINI_SEASON


def start(isolated_data, **kw):
    _, membership = isolated_data
    return Career("Fog", membership["acc"][0], start_season=MINI_SEASON, seed=5, **kw)


def test_scouting_transfers(isolated_data):
    c = start(isolated_data, nil="auto", hide_ratings=True)
    assert Career.load(c.save_path).hide_ratings
    c.sim_rest_of_season()
    c.begin_offseason()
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
    c.set_hide_ratings(False)
    assert all(isinstance(r["ovr"], float) for r in c.recruiting_board())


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
