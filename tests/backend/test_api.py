"""The endpoints the React app calls."""
import pytest
from fastapi.testclient import TestClient

from backend import games
from backend import main
from backend.schemas import NewLiveGame

MATCHUP = {"home": "durham", "away": "lawrence", "seed": 7}
ENGINES = ["simple", "intermediate", "advanced"]


@pytest.fixture(scope="module")
def client():
    return TestClient(main.app)


def start(client, **changes):
    r = client.post("/api/live", json={**MATCHUP, **changes})
    assert r.status_code == 201, r.text
    return r.json()


def test_teams_use_the_made_up_names_and_have_rosters(client):
    league = client.get("/api/teams").json()
    assert len(league["teams"]) == 365 and league["league"]["short_name"] != "NCAA"
    assert [t["overall"] for t in league["teams"]] == sorted((t["overall"] for t in league["teams"]), reverse=True)
    conferences = {c["id"] for c in league["conferences"]}
    assert all(t["conference"] in conferences and len(t["colors"]) == 2 for t in league["teams"])
    team = client.get("/api/teams/durham").json()
    assert team["name"] != "Duke" and len(team["players"]) >= 10
    assert sum(p["minutes"] for p in team["players"]) == pytest.approx(200, abs=2)
    assert client.get("/api/teams/nobody").status_code == 404


@pytest.mark.parametrize("engine", ENGINES)
def test_a_simulated_game_adds_up_and_repeats_with_its_seed(client, engine):
    body = {**MATCHUP, "engine": engine}
    game = client.post("/api/games", json=body).json()
    for side in ("home", "away"):
        assert sum(p["PTS"] for p in game["box_score"][side]) == game["final"][side] == game["team_stats"][side]["PTS"]
        assert sum(p[side] for p in game["periods"]) == game["final"][side]
        assert {"BLK", "FLAGRANT"} <= set(game["team_stats"][side])
    assert client.post("/api/games", json=body).json() == game
    assert client.post("/api/games", json={**body, "seed": 8}).json()["box_score"] != game["box_score"]
    unseeded = client.post("/api/games", json={**body, "seed": None}).json()
    assert client.post("/api/games", json={**body, "seed": unseeded["seed"]}).json() == unseeded


def test_schemes_reach_the_engine(client):
    plain = client.post("/api/games", json=MATCHUP).json()
    pressed = client.post("/api/games", json={**MATCHUP, "home_scheme": {"defense": "1-2-1-1 press", "tempo": "Push"}}).json()
    assert pressed["possessions"] > plain["possessions"]


def test_a_series_counts_every_game(client):
    s = client.post("/api/series", json={**MATCHUP, "engine": "simple", "games": 12}).json()
    assert s["wins"]["home"] + s["wins"]["away"] == s["games"] == len(s["margins"]) == 12
    assert s["wins"]["home"] == sum(m > 0 for m in s["margins"])
    one = client.post("/api/games", json={**MATCHUP, "engine": "simple"}).json()["final"]
    assert s["margins"][0] == one["home"] - one["away"]  # the first one is the game with that seed


@pytest.mark.parametrize("path, change", [
    ("games", {"away": "durham"}), ("games", {"engine": "magic"}), ("games", {"seed": -1}), ("games", {"nuetral": True}),
    ("games", {"home_scheme": {"defense": "Sit down"}}), ("games", {"engine": "simple", "home_scheme": {"tempo": "Push"}}),
    ("series", {"games": 100000}), ("live", {"coach": "both"}),
])
def test_bad_requests_say_what_is_wrong(client, path, change):
    r = client.post(f"/api/{path}", json={**MATCHUP, **change})
    assert r.status_code == 422 and r.json()["detail"]


def test_unknown_teams_games_and_endpoints(client):
    assert client.post("/api/games", json={**MATCHUP, "home": "nobody"}).status_code == 404
    assert client.get("/api/live/nothing").status_code == 404
    assert client.get("/api/nothing").status_code == 404


@pytest.mark.parametrize("engine", ENGINES)
def test_a_live_game_from_tip_off_to_final(client, engine):
    game = start(client, engine=engine, coach="away")
    url = f"/api/live/{game['id']}"
    assert game["coach"] == "away" and game["result"] is None and not game["finished"]
    assert all(sum(p["on"] for p in game["teams"][s]["players"]) == 5 for s in ("home", "away"))
    one = client.post(f"{url}/advance", json={}).json()
    assert len(one["margins"]) == 2 and client.get(url).json() == one
    half = client.post(f"{url}/advance", json={"until": "period"}).json()
    assert half["stop_reason"] == "Halftime" and half["period"] == "2nd half"
    end = client.post(f"{url}/advance", json={"until": "end"}).json()
    assert end["finished"] and end["result"]["final"]["home"] == end["teams"]["home"]["score"]
    shots = [(p["side"], p["shot"]) for p in end["plays"] if "shot" in p]
    for side in ("home", "away"):
        box, mine = end["result"]["team_stats"][side], [s for which, s in shots if which == side]
        assert (len(mine), sum(s["made"] for s in mine)) == (box["FGA"], box["FGM"])
    assert all(set(s) - {"guess"} == {"player", "name", "value", "made", "x", "y"} for _, s in shots)  # nothing about ratings
    assert end["win_probability"] == (1 if end["teams"]["away"]["score"] > end["teams"]["home"]["score"] else 0)
    assert client.post(f"{url}/timeout").status_code == 409
    assert client.delete(url).status_code == 204 and client.get(url).status_code == 404


def test_coaching_a_live_game(client):
    game = start(client)
    url, us, them = f"/api/live/{game['id']}", game["teams"]["home"], game["teams"]["away"]
    star, stopper = them["players"][0]["id"], us["players"][0]["id"]
    calls = {"defense": "2-3 zone", "go_to": stopper, "players": {star: {"attention": "Double", "defender": stopper}}}
    changed = client.patch(f"{url}/tactics", json=calls).json()["tactics"]
    assert changed["defense"] == "2-3 zone" and changed["go_to"] == stopper
    assert changed["players"][star]["attention"] == "Double"
    assert changed["tempo"] == game["tactics"]["tempo"]  # what isn't sent stays
    assert client.patch(f"{url}/tactics", json={"go_to": None}).json()["tactics"]["go_to"] is None

    five = [p["id"] for p in us["players"]][1:6]
    subbed = client.put(f"{url}/lineup", json={"players": five}).json()
    assert {p["id"] for p in subbed["teams"]["home"]["players"] if p["on"]} == set(five) and not subbed["automatic_subs"]
    assert client.put(f"{url}/substitutions", json={"automatic": True}).json()["automatic_subs"]
    assert client.post(f"{url}/timeout").json()["teams"]["home"]["timeouts"] == us["timeouts"] - 1

    for call, bad in (("tactics", {"defense": "Nope"}), ("tactics", {"go_to": star}), ("tactics", {"attack": stopper})):
        assert client.patch(f"{url}/{call}", json=bad).status_code == 422
    assert client.put(f"{url}/lineup", json={"players": five[:4] + [five[0]]}).status_code == 422
    assert client.get(url).json()["tactics"]["defense"] == "2-3 zone"  # refused calls change nothing


def test_the_simple_engine_has_no_plays(client):
    game, options = start(client, engine="simple"), client.get("/api/options").json()
    assert "play" not in options["engines"]["simple"]["tactics"] and "play" in options["engines"]["advanced"]["tactics"]
    assert client.patch(f"/api/live/{game['id']}/tactics", json={"play": "Motion"}).status_code == 422


def test_old_live_games_are_dropped():
    store = games.LiveGames(most=2)
    ids = [store.create("me", NewLiveGame(**MATCHUP, engine="simple"))["id"] for _ in range(2)]
    store.view("me", ids[0])  # used last, so the other one goes
    store.create("me", NewLiveGame(**MATCHUP, engine="simple"))
    store.view("me", ids[0])
    with pytest.raises(games.UnknownGame):
        store.view("me", ids[1])


def test_pages_come_from_the_build(client, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DIST", tmp_path)
    assert client.get("/teams").status_code == 404
    (tmp_path / "index.html").write_text("<p>app</p>")
    assert client.get("/teams/durham").text == client.get("/").text == "<p>app</p>"
    assert client.get("/api/nothing").status_code == 404


def test_uploaded_data_has_a_lab_of_its_own(tmp_path, monkeypatch):
    from basketball_sim.entities import data_loader as dl
    monkeypatch.setattr(dl, "CBB_DIR", tmp_path)
    client = TestClient(main.app)
    kinds = client.get("/api/lab/kinds").json()["kinds"]
    slug = client.post("/api/lab/datasets", json={"name": "Valley league"}).json()["slug"]
    home = f"/api/lab/datasets/{slug}"
    assert client.get(home).json()["facts"] is None
    for k in kinds:  # the examples are about the same game
        page = client.post(f"{home}/files", params={"name": f"{k['id']}.csv"}, content=client.get(f"/api/lab/examples/{k['id']}").content)
        assert page.status_code == 200, page.text
    page = page.json()
    assert [f["kind"] for f in page["files"]] == [k["id"] for k in kinds] and not any(f["needs"] for f in page["files"])
    assert page["facts"]["games"] == 2 and page["facts"]["teams"] == 3
    seen = client.post(f"{home}/lab/overview", json={"team": "rivertown"}).json()
    assert seen["uploaded"] and seen["has"] == {"games": True, "possessions": True, "boxes": True, "lineups": True, "shots": True}
    for tab in ("results", "advanced", "possessions", "shots", "lineups", "matchups"):
        for ours in (True, False):
            r = client.post(f"{home}/lab/{tab}", json={"team": "rivertown", "ours": ours, "group": "everyone"})
            assert r.status_code == 200 and r.json() is not None, tab
    assert client.post(f"{home}/lab/opponent", json={"team": "rivertown", "opponent": "lakeside"}).json()["meetings"][0]["us"] == 78
    assert client.post(f"{home}/lab/overview", json={"team": "nobody"}).status_code == 404

    results = page["files"][0]
    path = f"{home}/files/{results['id']}"
    assert client.patch(path, json={"columns": {"home": "nothing like it"}}).status_code == 422
    assert client.patch(path, json={"columns": {**results["columns"], "home_score": None}}).json()["files"][0]["needs"] == ["Home score"]
    assert len(client.delete(path).json()["files"]) == len(kinds) - 1
    assert client.get(f"{home}/export", params={"team": "rivertown"}).json()["team_name"] == "Rivertown"
    assert client.patch(home, json={"name": "New name"}).json()["name"] == "New name"
    assert client.get("/api/lab/datasets").json()[0]["name"] == "New name"
    assert client.delete(home).json() == [] and client.get(home).status_code == 404


def test_only_the_hosted_app_may_call_from_another_site(client, monkeypatch):
    """The app on Vercel (FRONTEND_ORIGINS) gets through, other websites don't."""
    import importlib

    ours, body = "https://our-app.vercel.app", {"home": "nobody", "away": "nobody"}

    def post(c, origin):
        return c.post("/api/games", json=body, headers={"origin": origin, "sec-fetch-site": "cross-site"})

    assert post(client, ours).status_code == 403  # nobody by default
    try:
        monkeypatch.setenv("FRONTEND_ORIGINS", f" {ours}/ , https://other.example")
        hosted = TestClient(importlib.reload(main).app)
        r = post(hosted, ours)
        assert r.status_code not in (200, 403) and r.headers["access-control-allow-origin"] == ours  # the reason can be read
        r = post(hosted, "https://evil.example")
        assert r.status_code == 403 and "access-control-allow-origin" not in r.headers
        asks = {"access-control-request-method": "PATCH", "access-control-request-headers": "content-type"}
        assert hosted.options("/api/games", headers={"origin": ours, **asks}).status_code == 200
        assert hosted.options("/api/games", headers={"origin": "https://evil.example", **asks}).status_code == 400
    finally:
        monkeypatch.delenv("FRONTEND_ORIGINS")
        importlib.reload(main)
