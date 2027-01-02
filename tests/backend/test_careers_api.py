"""Careers through the API: every page and action the React app uses, on a small league of its own."""
import json
import time

import pytest
from fastapi.testclient import TestClient

from backend import career_actions, career_routes, career_views, main
from backend.auth import Key
from basketball_sim import storage
from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.career import RATING_KEYS, Career
from basketball_sim.simulation.league import names as league_names
from tests.conftest import MINI_SEASON, _build_data_dir

ME = "durham"
PAGES = ["", "/home", "/news", "/live", "/roster", "/development", "/gameplans", "/gameplans/lawrence", "/schedule", "/teams/durham",
         "/teams/lawrence", "/standings", "/standings?conference=sec", "/polls", "/brackets", "/conference-polls", "/picks", "/computer", "/events", "/next-schedule", "/next-schedule/lawrence",
         "/computer?conference=acc", "/postseason", "/team-stats", "/draft", "/history", "/awards", "/players", "/players?team=duke",
         "/leaders/BLK", "/tables/player_seasons", "/tables/games?mine=false", "/tables/team_all_time", "/recruiting", "/settings",
         "/classes", "/classes/2031/durham"]
LAB = ["overview", "possessions", "floor", "gravity", "advanced", "playbook", "lineups", "matchups", "opponent"]


class Api:
    """The client, for one career. Fails on anything the server refuses, unless told what to expect."""

    def __init__(self, client, slug):
        self.client, self.slug, self.key = client, slug, Key(storage.EVERYBODY, slug)

    def __call__(self, method, path, body=None, status=200):
        r = self.client.request(method, f"/api/careers/{self.slug}{path}", json=body)
        assert r.status_code == status, f"{method} {path}: {r.status_code} {r.text[:300]}"
        return r.json()

    def get(self, path, status=200):
        return self("GET", path, status=status)

    def job(self, path, body=None):
        return finish(self.client, self("POST", path, body))

    @property
    def phase(self):
        return self.get("")["phase"]


def finish(client, job, seconds=120):
    end = time.time() + seconds
    while not job["done"]:
        assert time.time() < end, f"{job['label']} takes too long"
        job = client.get(f"/api/jobs/{job['job']}").json()
    assert not job["error"], job["error"]
    return job["result"]


@pytest.fixture
def fresh(isolated_data, monkeypatch):
    monkeypatch.setattr(career_routes, "careers", career_routes.Careers())
    monkeypatch.setattr("backend.auth.login", None)
    return TestClient(main.app)


def new(client, name="Test run", status=200, **changes):
    r = client.post("/api/careers", json={"name": name, "team": ME, "season": MINI_SEASON, "seed": 5, **changes})
    assert r.status_code == status, r.text
    return Api(client, finish(client, r.json())["slug"]) if status == 200 else r.json()


def everything(api):
    """Every page as one text."""
    out = {p: api.get(p) for p in PAGES}
    if out[""]["nil"]:
        out["/nil"] = api.get("/nil")
    if out[""]["has_games"]:
        for tab in LAB:
            for ours in (True, False):
                out[f"{tab} {ours}"] = api("POST", f"/lab/{tab}", {"ours": ours, "opponent": "lawrence"})
    return out


def keys_in(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield k, v
            if k != "gains":  # how much players improved isn't how good they are
                yield from keys_in(v)
    elif isinstance(x, list):
        for v in x:
            yield from keys_in(v)


def test_starting_and_finding_careers(fresh):
    choices = fresh.get("/api/new-career", params={"season": MINI_SEASON}).json()
    assert {t["id"] for t in choices["teams"]} >= {ME, "lawrence"} and list(choices["modes"]) == ["Casual", "Standard", "Advanced", "Full coach"]
    assert next(t for t in choices["teams"] if t["id"] == ME)["name"] != "Duke"
    assert fresh.get("/api/careers").json() == []
    api = new(fresh, options={"nil": "off"})
    assert [c["slug"] for c in fresh.get("/api/careers").json()] == [api.slug] == ["test_run"]
    shell = api.get("")
    assert shell["team"]["id"] == ME and shell["phase"] == "regular_season" and not shell["nil"]
    assert "already" in new(fresh, status=409)["detail"]
    new(fresh, overwrite=True)
    for wrong in ({"team": "nobody"}, {"season": "1999-00"}, {"level": "Nope"}, {"name": "???"}):
        assert new(fresh, **{"name": "Other", **wrong}, status=422)["detail"]
    for path in ("nothing", "..%2f..%2fteams", "test_run/teams/nobody", "test_run/box/99999", "test_run/tables/secrets"):
        assert fresh.get(f"/api/careers/{path}").status_code == 404


@pytest.mark.slow
def test_a_whole_year(fresh, monkeypatch):
    monkeypatch.setattr(career_actions, "TEST_GAMES", 10)
    api = new(fresh, options={"auto_recruiting": False, "nil": "manual", "future_classes": 1, "engine": "mine", "development": "manual"},
              level="Hard")
    everything(api)

    # Running the team
    players = api.get("/roster")["players"]
    ids = [p["id"] for p in players]
    api("PUT", "/rotation", {"minutes": dict.fromkeys(ids[:8], 25), "starters": ids[1:6]})
    after = {p["id"]: p for p in api.get("/roster")["players"]}
    assert all(after[i]["minutes_target"] == 25 for i in ids[:8]) and after[ids[5]]["starter"] and not after[ids[0]]["starter"]
    assert "5 players" in api("PUT", "/rotation", {"minutes": {ids[0]: 40}}, 422)["detail"]
    api("PUT", "/rotation", {})
    api("PUT", "/strategy", {"pace": .8, "threes": .3})
    api("PUT", "/scheme", {"play": "Horns", "defense": "2-3 zone"})
    roster = api.get("/roster")
    assert (roster["pace"], roster["threes"], roster["scheme"]["play"]) == (.8, .3, "Horns")
    api("PUT", "/scheme", {"play": "Nope"}, 422)
    api("PUT", "/training", {"programs": {ids[0]: "Shooting"}, "priority": ids[:2], "intensity": "Hard"})
    plan = api.get("/development")
    assert plan["intensity"] == "Hard" and {p["id"] for p in plan["players"] if p["priority"]} == set(ids[:2])
    api("PUT", "/training", {})

    # A gameplan, and a test of it
    opponent = api.get("/gameplans")[0]["id"]
    star = api.get(f"/gameplans/{opponent}")["theirs"][0]["id"]
    mine = {"scheme": {"defense": "Man"}, "players": {star: {"attention": "Double", "defender": ids[0]}}}
    api("PUT", f"/gameplans/{opponent}", mine)
    saved = api.get(f"/gameplans/{opponent}")["plan"]
    assert saved["players"] == {star: {"attention": "Double", "defender": ids[0]}} and api.get("/gameplans")[0]["planned"]
    api("PUT", f"/gameplans/{opponent}", {"players": {ids[0]: {"attention": "Double"}}}, 422)
    api("POST", f"/gameplans/{opponent}/staff")
    tested = api.job(f"/gameplans/{opponent}/test", mine)
    assert {"No plan", "What's on the screen"} <= {r["plan"] for r in tested["rows"]}
    api("DELETE", f"/gameplans/{opponent}")
    assert not api.get(f"/gameplans/{opponent}")["plan"]

    # Recruiting: hours, money and scouts
    board = api.get("/recruiting?limit=10")
    first, second = board["rows"][0]["id"], board["rows"][1]["id"]
    api("PATCH", "/recruiting/plan", {"hours": {first: 5, second: 4}, "nil": {first: 50}})
    api("PATCH", "/recruiting/plan", {"hours": {second: 0}})  # only what changes is sent
    rows = {r["id"]: r for r in api.get("/recruiting?mine=true")["rows"]}
    file = api.get(f"/recruiting/recruits/{first}")
    assert file["hours"] == 5 and file["place"] == rows[first]["place"] and file["standings"] and file["outlook"]
    api("GET", "/recruiting/recruits/nobody", status=422)
    api("GET", "/classes?year=1990", status=422)
    api("GET", "/classes/2031/nobody", status=404)
    assert set(rows) == {first} and rows[first]["hours"] == 5 and rows[first]["nil_offer"] == 50
    assert "budget" in api("PUT", f"/nil/offers/{first}", {"amount": 10**7}, 422)["detail"]
    api("PATCH", "/recruiting/plan", {"hours": {first: 10**6}}, 422)
    assert rows[first]["ovr"] is None
    api("POST", "/recruiting/scout", {"ovr": [first]})
    assert api.get("/recruiting?mine=true")["rows"][0]["ovr"] > 0
    api("POST", "/recruiting/staff-scouting", {})
    api("POST", "/recruiting/staff-plan", {})
    api("POST", "/recruiting/staff-plan", {"years_out": 1})
    assert api.get("/recruiting?years_out=1")["targets"]
    api("GET", "/recruiting?years_out=2", status=422)
    deal = next(p for p in api.get("/nil")["players"] if p["ask"] > 0)
    api("PUT", "/nil/deals", {"deals": {deal["id"]: 10}})
    assert api.get("/nil")["summary"]["retention"] == 10

    # Play, and coach one live
    assert api.job("/play", {"what": "next_game"})["text"][0] in "WL"
    everything(api)
    assert api.job("/live")["live"] and api.get("")["live"]
    api("PUT", "/rotation", {}, 409)  # not during a game
    assert "coaching" in finish_error(fresh, api("POST", "/play", {"what": "next_date"}))
    assert len(api("POST", "/live/advance", {"until": "possession"})["margins"]) == 2
    api("PATCH", "/live/tactics", {"defense": "Matchup zone"})
    api("PATCH", "/live/tactics", {"defense": "Nope"}, 422)
    career_routes.careers.forget(api.key)  # as if the server had been restarted
    assert api.get("/live")["tactics"]["defense"] == "Matchup zone"
    assert api("POST", "/live/advance", {"until": "end"})["finished"]
    api.job("/live/finish")
    assert api.get("/live") is None
    game = [g for g in api.get("/schedule") if g["game_index"] is not None][-1]
    assert api.get(f"/box/{game['game_index']}")["plays"]
    exported = fresh.get(f"/api/careers/{api.slug}/lab/export").content
    slug = fresh.post("/api/lab/datasets", json={"name": "From a career"}).json()["slug"]
    assert fresh.post(f"/api/lab/datasets/{slug}/files?name=x.json", content=b"{}").status_code == 422
    assert fresh.post(f"/api/lab/datasets/{slug}/files?name=x.json", content=exported).json()["facts"]["games"] == 2
    assert fresh.post(f"/api/lab/datasets/{slug}/lab/overview", json={}).json()["games"] == 2

    # The rest of the year
    api.job("/play", {"what": "regular_season"})
    assert api.phase == "postseason"
    everything(api)
    api("POST", "/recruiting/staff-plan", {})
    api.job("/play", {"what": "postseason_day"})
    api.job("/play", {"what": "selection_sunday"})
    assert api.get("/postseason")["selected"]
    everything(api)
    api.job("/play", {"what": "postseason"})
    assert api.phase == "season_complete" and api.get("/postseason")["champion"]
    everything(api)
    csv = fresh.get(f"/api/careers/{api.slug}/tables/player_seasons/csv")
    assert csv.content.decode("utf-8-sig").startswith("season,") and "attachment" in csv.headers["content-disposition"]

    # The offseason
    api.job("/offseason")
    assert api.phase == "recruiting"
    everything(api)
    board = api.get("/recruiting")
    want = [r["id"] for r in board["rows"] if r["interest"] in ("Favorite", "Strong", "In the mix")][:2]
    if board["open_spots"] and want:
        api("PATCH", "/recruiting/offers", {"offers": dict.fromkeys(want, True)})
        api("PATCH", "/recruiting/offers", {"nil": {want[0]: 5}})
        after = api.get("/recruiting")
        assert {r["id"] for r in after["offered"]} == set(want) and {r["id"]: r["nil_offer"] for r in after["offered"]}[want[0]] == 5
        api("PATCH", "/recruiting/offers", {"offers": {want[0]: False}})
        assert [r["id"] for r in api.get("/recruiting")["offered"]] == want[1:]
        api("DELETE", "/recruiting/offers")
    api("PUT", "/recruiting/automatic", {"on": True})
    everything(api)
    assert "Welcome" in api.job("/signing-day")["text"]
    shell = api.get("")
    assert shell["phase"] == "regular_season" and shell["summary"]["season"] != MINI_SEASON
    pages = everything(api)
    assert pages["/history"]["seasons"] and pages["/home"]["signing"] and pages["/draft"]["drafts"]


def finish_error(client, job):
    while not job["done"]:
        job = client.get(f"/api/jobs/{job['job']}").json()
    assert job["error"]
    return job["error"]


def test_hidden_ratings_never_leave_the_server(fresh):
    api = new(fresh, options={"nil": "auto", "engine": "all", "development": "auto"}, hide_ratings=True)
    career_routes.careers.view(api.key, lambda c: c.scouts.add_weeks(50))
    shown = api.get("/recruiting")["rows"][:6]
    api("POST", "/recruiting/scout", {"ovr": [r["id"] for r in shown], "potential": [r["id"] for r in shown]})
    api.job("/play", {"what": "next_game"})
    api.job("/live")

    def check():
        for page, data in everything(api).items():
            for k, v in keys_in(data):
                if page == "/recruiting" and k in ("ovr", "potential"):  # recruits: only above or below the average
                    assert v in (None, "Above", "Below") or isinstance(v, int) and v == data["scouts"][k], (page, k, v)
                elif page not in ("/recruiting",) and not page.startswith(tuple(LAB)):
                    assert k not in career_views.HIDDEN, (page, k)
        assert not set(RATING_KEYS) & {k for k, _ in keys_in(api.get("/recruiting"))}

    check()
    api("GET", "/players?sort=ovr", status=422)
    header = json.dumps(api.get("/tables/player_seasons"))
    assert '"OVR"' not in header
    api("PUT", "/settings/hide-ratings", {"on": False})
    assert api.get("/roster")["players"][0]["ovr"] > 0 and api.get("/live")["teams"]["home"]["players"][0]["ovr"] > 0


def test_no_page_shows_a_real_name(fresh):
    api, real = new(fresh, options={"nil": "auto"}), league_names.base()
    words = {t["name"] for t in real["teams"].values()} | {x["short_name"] for x in real["conferences"].values()}
    default = league_names.load()
    words -= {t["name"] for t in default["teams"].values()} | {x["short_name"] for x in default["conferences"].values()}

    def check():
        found = [(page, k, v) for page, data in everything(api).items() for k, v in keys_in(data)
                 if isinstance(v, str) and ("NCAA" in v or k not in ("hometown", "city", "state") and v in words)]
        assert not found, found[:20]

    api.job("/play", {"what": "next_game"})
    check()
    api.job("/play", {"what": "regular_season"})
    api.job("/play", {"what": "postseason"})
    check()
    assert fresh.get("/api/new-career").json()["names"] == {"default": default["title"]}  # the real ones aren't offered


def test_settings(fresh):
    api = new(fresh)
    api("PATCH", "/settings/options", {"nil": "off", "engine": "simple"})
    assert api.get("")["options"]["nil"] == "off" and api.get("")["options"]["development"] == "auto"
    api("GET", "/nil", status=422)
    api("PUT", "/settings/opponents", {"level": "Hard", "planning": 4, "recruiting": 10})
    api("PUT", "/settings/opponents/lawrence", {"planning": 1})
    api("PUT", "/settings/opponents/durham", {"planning": 1}, 422)
    api("PUT", "/settings/opponents", {"level": "Hard", "planning": 40, "recruiting": 10}, 422)
    now = api.get("/settings")
    assert (now["level"], now["now"]) == ("Hard", {"power": 0, "planning": 4, "recruiting": 10}) and now["extra"][0]["id"] == "lawrence"
    api("DELETE", "/settings/opponents")
    assert not api.get("/settings")["extra"]
    for name, options in now["modes"].items():  # any time, in any order
        api("PATCH", "/settings/options", options)
        assert api.get("")["mode"] == name and api.get("/teams/lawrence")["prepares"] and not api.get("/teams/durham")["prepares"]
    api("PATCH", "/settings/options", now["modes"]["Casual"])
    assert api.get("")["mode"] == "Casual"
    names = fresh.get("/api/names").json()
    names["title"], names["teams"][ME]["name"] = "Mine", "Bull City"
    key = fresh.post("/api/names", content=json.dumps(names).encode()).json()["key"]
    api("PUT", "/settings/names", {"names": key})
    assert api.get("")["team"]["name"] == "Bull City"
    assert api.get("")["tournament"] == "NCHA Tournament" and all(x["tournament"] for x in api.get("")["conferences"])
    assert fresh.post("/api/names", content=b"nonsense").status_code == 422
    assert set(fresh.get("/api/names/uploaded").json()) == {"default", key}
    assert set(fresh.delete(f"/api/names/{key}").json()) == {"default"} and fresh.delete("/api/names/default").status_code == 422
    assert api.get("")["team"]["name"] == "Bull City"  # the career has its own copy
    r = fresh.delete(f"/api/careers/{api.slug}/settings/opponents", headers={"sec-fetch-site": "cross-site"})
    assert r.status_code == 403  # another website


def test_a_career_saved_by_something_else_is_read_again(fresh):
    api = new(fresh, options={"nil": "off"})
    assert api.get("/roster")["pace"] == api.get("/roster")["pace"]
    store = storage.career(api.slug)
    other = Career.load(store)
    other.set_strategy(pace=.95)
    assert api.get("/roster")["pace"] == .95
    api("PUT", "/strategy", {"pace": .1, "threes": .5})
    assert Career.load(store).team.coach["pace"] == .1


def test_a_crash_goes_back_to_the_save(fresh, monkeypatch):
    api = new(fresh, options={"nil": "off"})

    def broken(self):
        self.play_next_round()
        self.phase = "nonsense"
        raise KeyError("a bug")

    monkeypatch.setattr(Career, "sim_regular_season", broken)
    monkeypatch.setattr("threading.excepthook", lambda args: None)
    assert "went wrong" in finish_error(fresh, api("POST", "/play", {"what": "regular_season"}))
    assert api.phase == "regular_season"
    assert dl.CBB_DIR.name == "cbb"


def test_drawing_plays_and_the_call_sheet(fresh, monkeypatch):
    monkeypatch.setattr(career_actions, "PRACTICE_GAMES", 2)
    api = new(fresh, options={"nil": "off", "engine": "mine"})
    book = api.get("/plays")
    assert book["plays"] == [] and book["library"] and book["sheet"] == {"calls": {}, "looks": {}, "covers": {}}
    slip, pop = (next({k: v for k, v in p.items() if k != "about"} for p in book["library"] if p["name"] == n) for n in ("Pick and slip", "Pick and pop"))
    api("POST", "/plays", {"design": slip})
    api("POST", "/plays", {"design": slip}, 422)
    api("POST", "/plays", {"design": {**slip, "steps": []}}, 422)
    api("POST", "/plays", {"design": pop})
    sheet = {"calls": {slip["name"]: 3, "Horns": 2}, "looks": {"Man": 3, "2-3 zone": 1}, "covers": {"Drop": 1, "Switch": 1}}
    api("PUT", "/call-sheet", sheet)
    assert api.get("/plays")["sheet"] == sheet
    api("PUT", "/call-sheet", {"calls": {"Nope": 1}}, 422)

    opponent = next(t["id"] for t in api.get("/gameplans"))
    api("PUT", f"/gameplans/{opponent}", {"scheme": {"calls": {slip["name"]: 1, pop["name"]: 1}}})
    api("POST", "/plays", {"design": {**slip, "name": "Ghost"}, "replaces": slip["name"]})
    assert api.get("/plays")["sheet"]["calls"] == {"Ghost": 3, "Horns": 2}
    assert api.get(f"/gameplans/{opponent}")["plan"]["scheme"]["calls"] == {"Ghost": 1, pop["name"]: 1}

    rows = api.job("/plays/practice", {"design": slip})["rows"]
    assert len(rows) == 10 and all(r["count"] > 20 and 50 < r["points"] < 160 for r in rows)
    live = api.job("/live")["live"]
    assert live and api.get("/live")["drawn"] == ["Ghost", pop["name"]]
    api("PATCH", "/live/tactics", {"calls": {"Ghost": 1}, "looks": {}})
    now = api("POST", "/live/advance", {"until": "period"})
    assert now["habits"]["us"][0]["name"] and now["tactics"]["calls"] == {"Ghost": 1}
    api("DELETE", "/plays/Ghost", None, 409)  # not during a game
    api("POST", "/live/advance", {"until": "end"})
    api.job("/live/finish")
    api("DELETE", "/plays/Ghost")
    assert [p["name"] for p in api.get("/plays")["plays"]] == [pop["name"]] and api.get("/plays")["sheet"]["calls"] == {"Horns": 2}


def test_volatility_slider(fresh):
    api = new(fresh, volatility=20)
    page = api.get("/settings")
    assert page["volatility"] == 20 and len(page["upsets"]["at"]) == len(page["upsets"]["chances"][0][1])
    api("PUT", "/settings/volatility", {"volatility": 55})
    assert api.get("/settings")["volatility"] == 55
    api("PUT", "/settings/volatility", {"volatility": 101}, 422)


def test_advanced_play_calling(fresh, monkeypatch):
    monkeypatch.setattr(career_actions, "PRACTICE_GAMES", 2)
    api = new(fresh, options={"nil": "off", "engine": "mine"})
    simple = {"calls": {"Horns": 2, "Motion": 1}, "looks": {}, "covers": {}}
    api("PUT", "/call-sheet", simple)
    api("PATCH", "/settings/options", {"play_calling": "advanced"})
    assert api.get("")["options"]["play_calling"] == "advanced"
    book = api.get("/plays")
    sheet, drawn = book["sheet"], {p["name"] for p in book["plays"]}
    assert set(sheet["calls"]) == drawn and len(drawn) == 6 and set(sheet["looks"]) == {d["name"] for d in book["defenses"]} and len(sheet["looks"]) == 4
    assert api.get("/roster")["calling"] == "advanced"

    zone = {k: v for k, v in next(d for d in book["defense_library"] if d["name"] == "1-3-1 trap").items() if k not in ("about", "group")}
    api("POST", "/defenses", {"design": {**zone, "name": "Octopus"}})
    api("POST", "/defenses", {"design": {**zone, "jobs": ["trap"] * 5}}, 422)
    api("PUT", "/call-sheet", simple, 422)              # the standard sets are gone
    api("PUT", "/call-sheet", {**sheet, "looks": {}}, 422)
    api("PUT", "/call-sheet", {**sheet, "looks": {"Octopus": 1}})
    api("POST", "/defenses", {"design": {**zone, "name": "Squid"}, "replaces": "Octopus"})
    assert api.get("/plays")["sheet"]["looks"] == {"Squid": 1}
    rows = api.job("/defenses/practice", {"design": zone})["rows"]
    assert len(rows) == 11 and all(50 < r["points"] < 170 for r in rows)

    opponent = next(t["id"] for t in api.get("/gameplans"))
    api("POST", f"/gameplans/{opponent}/staff")
    plan = api.get(f"/gameplans/{opponent}")["plan"]["scheme"]
    assert set(plan["calls"]) <= drawn and set(plan) == {"calls", "looks"}

    api.job("/live")
    live = api.get("/live")
    assert len(live["opponent_plays"]) == 6 and len(live["opponent_defenses"]) >= 4
    assert len(api.get(f"/gameplans/{opponent}")["scheme"]["plays"]) == 6 and not api.get("/teams/" + api.get("")["team"]["id"])["scheme"]["plays"]
    assert set(live["choices"]) == {"tempo", "shots"} and "Squid" in live["defenses"] and live["calling"] == "advanced"
    api("PATCH", "/live/tactics", {"calls": {"Motion": 1}}, 422)
    api("PATCH", "/live/tactics", {"looks": {"Squid": 1}})
    api("PATCH", "/settings/options", {"play_calling": "simple"}, 409)  # not during a game
    api("POST", "/live/advance", {"until": "end"})
    api.job("/live/finish")

    api("DELETE", "/defenses/Squid")                    # something always has to be called
    assert len(api.get("/plays")["sheet"]["looks"]) == 4
    api("POST", "/call-sheet/staff")
    api("PATCH", "/settings/options", {"play_calling": "simple"})
    assert api.get("/plays")["sheet"] == simple and api.get("/plays")["plays"]  # everything is where it was


def test_playing_on_live_saves_at_the_next_stop_or_later(fresh, monkeypatch):
    api, careers = new(fresh), career_routes.careers
    api.job("/live")
    store, writes = storage.career(api.slug), []
    monkeypatch.setattr(type(store), "write_save", lambda self, data, write=type(store).write_save: (writes.append(1), write(self, data))[1])

    def possession(stopped):
        """Play until a possession that ended with a stop, or without one."""
        for _ in range(200):
            del writes[:]
            game = api("POST", "/live/advance", {"until": "possession"})
            assert not game["finished"]
            if bool(careers._open[api.key].career.live.stop_reason) == stopped:
                return game
        raise AssertionError("never happened")

    possession(True)
    assert writes and not careers._open[api.key].unsaved
    game = possession(False)
    assert not writes and careers._open[api.key].unsaved
    assert api.get("/live")["margins"] == game["margins"]  # the page sees it anyway
    assert len(Career.load(store).live.margins) < len(game["margins"])
    careers.close()  # the server stops
    assert writes and len(Career.load(store).live.margins) == len(game["margins"])

    monkeypatch.setattr("backend.careers.SAVE_AFTER", .05)
    game = possession(False)
    end = time.time() + 20
    while careers._open[api.key].unsaved and time.time() < end:
        time.sleep(.05)
    assert len(Career.load(store).live.margins) == len(game["margins"])


def test_a_career_saved_by_another_server_is_read_again(fresh):
    """Two servers run for a moment during a deploy."""
    api = new(fresh)
    api.get("")
    other = Career.load(storage.career(api.slug))
    other.play_next_round()
    assert career_routes.careers.view(api.key, lambda c: len(c.season.games)) == len(other.season.games) > 0


def test_a_database_that_does_not_answer(postgres, fresh):
    if not postgres:
        pytest.skip("needs --postgres")
    import psycopg

    def broken(*args):
        raise psycopg.OperationalError("no connection to secret-host")

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr("basketball_sim.storage.postgres.pool", broken)
        r = fresh.get("/api/careers")
    assert r.status_code == 503 and "secret-host" not in r.text
    assert fresh.get("/api/careers").status_code == 200


def test_saves_can_be_kept_somewhere_else(only_files, fresh, isolated_data, tmp_path, monkeypatch):
    """On a server the project's own folder is new after every deploy (SAVES_DIR)."""
    root, disk = isolated_data[0], tmp_path / "disk"
    before = sorted(p for p in root.rglob("*") if p.is_file())
    monkeypatch.setenv("SAVES_DIR", str(disk))
    names = fresh.get("/api/names").json()
    names["title"], names["teams"][ME]["name"] = "Mine", "Bull City"
    key = fresh.post("/api/names", content=json.dumps(names).encode()).json()["key"]
    assert set(fresh.get("/api/new-career").json()["names"]) == {"default", key}
    api = new(fresh, names=key)
    assert api.get("")["team"]["name"] == "Bull City"
    fresh.post("/api/lab/datasets", json={"name": "Data"})
    assert {p.name for p in disk.iterdir()} == {"careers", "lab", "league_names"}
    assert sorted(p for p in root.rglob("*") if p.is_file()) == before
    monkeypatch.setattr(career_routes, "careers", career_routes.Careers())  # the server starts again
    assert [c["slug"] for c in fresh.get("/api/careers").json()] == [api.slug] and api.get("/roster")


def test_events_and_invitations(fresh):
    api = new(fresh, team="ann_arbor", options={"nil": "off"})
    events = api.get("/events")
    assert events[0]["you"] and {e["kind"] for e in events} == {"bracket", "showcase", "challenge"}
    bracket = next(e for e in events if e["kind"] == "bracket")
    assert len(bracket["games"]) == 12 and sum(g["next"] is not None for g in bracket["games"]) == 6
    asked = [e for e in api.get("/next-schedule")["events"] if not e["set"] and e["kind"] == "bracket"]
    first, second = asked[0]["id"], asked[1]["id"]
    assert "You're in" in api("PUT", f"/invitations/{first}", {"yes": True})["text"]
    assert "You're in" in api("PUT", f"/invitations/{second}", {"yes": True}, 422)["detail"]
    api("PUT", f"/invitations/{first}", {"yes": False})
    assert not any(e["answer"] for e in api.get("/next-schedule")["events"] if not e["set"])
    api("PUT", "/invitations/nothing", {"yes": True}, 422)
    api("PUT", f"/invitations/{first}", {}, 422)


def test_scheduling_next_season(fresh):
    api = new(fresh, options={"nil": "off"})
    page = api.get("/next-schedule")
    assert page["room"] == 6 - 2 and page["event_games"] == 2  # a challenge and the Old Guard Classic, every year
    assert not page["games"] and "team" in page["rows"][0]
    said = {}
    for r in page["rows"][:12]:
        if not r["closed"] and len([x for x in said.values() if x == "success"]) < 2:
            said[r["team_id"]] = api("POST", f"/next-schedule/{r['team_id']}", {"site": "A"})["kind"]
    yes = next(t for t, kind in said.items() if kind == "success")
    assert "already" in api("POST", f"/next-schedule/{yes}", {"site": "A"}, 422)["detail"]
    assert {g["team_id"] for g in api.get("/next-schedule")["games"]} == {t for t, kind in said.items() if kind == "success"}
    assert ME in {x["team_id"] for x in api.get(f"/next-schedule/{yes}")}
    api("DELETE", f"/next-schedule/{yes}")
    assert yes not in {g["team_id"] for g in api.get("/next-schedule")["games"]}
    api("POST", f"/next-schedule/{yes}", {"site": "Z"}, 422)
    api("GET", "/next-schedule/nobody", status=404)
