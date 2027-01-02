"""How often visitors may start a career, and how much the server does at once."""
from threading import Event
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import career_actions, career_routes, limits, main
from backend.careers import MOST_RUNNING, Busy, Careers
from backend.limits import Limit, visitor


def ask(headers=None, host="10.0.0.1"):
    return SimpleNamespace(client=SimpleNamespace(host=host), headers=headers or {})


def test_a_limit_is_for_each_visitor_and_ends(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(limits.time, "monotonic", lambda: now[0])
    limit = Limit(2, 60, "Too many.")

    def go(who):
        with limit.turn(who):
            now[0] += 1

    go("a")
    go("a")
    with pytest.raises(HTTPException) as refused:
        go("a")
    assert refused.value.status_code == 429 and refused.value.headers["Retry-After"] == "58" and "1 minute." in refused.value.detail
    go("b")
    now[0] = 1060.0
    go("a")  # his first one is a minute ago
    now[0] = 1060.0
    with pytest.raises(HTTPException):
        go("a")


def test_what_fails_does_not_count():
    limit = Limit(1, 60, "Too many.")
    for _ in range(3):
        with pytest.raises(ValueError):
            with limit.turn("a"):
                raise ValueError
    with limit.turn("a"):
        pass
    with pytest.raises(HTTPException):
        with limit.turn("a"):
            pass


def test_visitors_who_left_are_forgotten(monkeypatch):
    monkeypatch.setattr(limits, "MOST_VISITORS", 3)
    now = [0.0]
    monkeypatch.setattr(limits.time, "monotonic", lambda: now[0])
    limit = Limit(1, 60, "Too many.")
    for i in range(10):
        with limit.turn(i):
            now[0] += 61
    assert len(limit._seen) <= 4


def test_who_the_visitor_is(monkeypatch):
    faked = {"cf-connecting-ip": "1.2.3.4", "x-forwarded-for": "5.6.7.8, 10.0.0.9"}
    monkeypatch.delenv("VISITOR_HEADER", raising=False)
    assert visitor(ask(faked)) == "10.0.0.1"  # headers mean nothing without a proxy
    monkeypatch.setenv("VISITOR_HEADER", "cf-connecting-ip")
    assert visitor(ask(faked)) == "1.2.3.4"
    assert visitor(ask({"x-forwarded-for": "5.6.7.8, 10.0.0.9"})) == "5.6.7.8"
    assert visitor(ask()) == "10.0.0.1"
    home = [visitor(ask({"cf-connecting-ip": f"2001:db8:1:2::{i}"})) for i in (1, 2)]
    assert home[0] == home[1] != visitor(ask({"cf-connecting-ip": "2001:db8:1:3::1"}))


def test_starting_careers_is_limited(isolated_data, monkeypatch):
    monkeypatch.setattr(career_routes, "careers", Careers())
    monkeypatch.setattr(career_routes, "new_careers", Limit(2, 3600, "A lot of careers."))
    monkeypatch.setattr(career_actions, "create", lambda body, owner: {"slug": body.name})
    client = TestClient(main.app)

    def start(name, team="durham"):
        return client.post("/api/careers", json={"name": name, "team": team, "season": "2030-31"})

    assert start("wrong", "nobody").status_code == 422  # doesn't count
    assert [start(n).status_code for n in ("one", "two", "three")] == [200, 200, 429]
    r = start("four")
    assert "Try again in 60 minutes" in r.json()["detail"] and int(r.headers["retry-after"]) > 3500


def test_simulating_is_limited(monkeypatch):
    monkeypatch.setattr(limits, "one_game", Limit(2, 60, "A lot of games."))
    monkeypatch.setattr(limits, "one_series", Limit(1, 60, "A lot of series."))
    client = TestClient(main.app)
    home, away = (t["id"] for t in client.get("/api/teams").json()["teams"][:2])
    match = {"home": home, "away": away, "engine": "simple"}
    assert client.post("/api/games", json={**match, "home": "nobody"}).status_code in (404, 422)  # doesn't count
    assert client.post("/api/games", json={**match, "engine": "nothing"}).status_code == 422
    assert client.post("/api/games", json=match).status_code == 200
    assert client.post("/api/live", json=match).status_code == 201
    for path in ("games", "live", "careers/mine/play", "careers/mine/live", "careers/mine/plays/practice", "careers/mine/defenses/practice",
                 "careers/mine/gameplans/durham/test"):
        r = client.post(f"/api/{path}", json=match)
        assert r.status_code == 429 and "Try again in 1 minute." in r.json()["detail"], path
    assert [client.post("/api/series", json={**match, "games": 2}).status_code for _ in range(2)] == [200, 429]
    assert client.get("/api/teams").status_code == 200  # looking around goes on


def test_the_server_only_does_so_much_at_once():
    careers, wait = Careers(), Event()
    jobs = [careers._start("Playing", f"career{i}", lambda job: wait.wait(20)) for i in range(MOST_RUNNING)]
    with pytest.raises(Busy, match="other careers"):
        careers._start("Playing", "one more", lambda job: None)
    with pytest.raises(Busy, match="This career"):
        careers._start("Playing", "career0", lambda job: None)
    wait.set()
    assert all(j.finished.wait(20) for j in jobs)
    assert careers._start("Playing", "one more", lambda job: "done").view(20)["result"] == "done"
