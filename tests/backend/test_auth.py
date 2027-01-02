"""Logging in, and that nobody gets at what is somebody else's."""
import base64
import hashlib
import hmac
import json
import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from backend import auth, career_routes, league, limits, main
from backend.auth import Key, Login
from basketball_sim import storage
from basketball_sim.simulation.career import Career
from tests.backend.test_careers_api import finish
from tests.conftest import MINI_SEASON

URL = "https://project.supabase.co"
ANN, BEN = str(uuid.UUID(int=1)), str(uuid.UUID(int=2))
SECRET, OTHER = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())


def public(key, kid):
    return {**json.loads(jwt.algorithms.ECAlgorithm.to_jwk(key.public_key())), "kid": kid, "alg": "ES256", "use": "sig"}


def token(who=ANN, key=SECRET, kid="one", algorithm="ES256", drop=(), **changes):
    claims = {"sub": who, "aud": "authenticated", "iss": f"{URL}/auth/v1", "exp": time.time() + 3600, "role": "authenticated", **changes}
    return jwt.encode({k: v for k, v in claims.items() if k not in drop}, key, algorithm=algorithm, headers={"kid": kid})


def signed_with(secret, token):
    """The token, signed again with a shared secret. PyJWT refuses to do this with a public key."""
    def part(data):
        return base64.urlsafe_b64encode(data).rstrip(b"=").decode()

    text = f'{part(json.dumps({"alg": "HS256", "typ": "JWT", "kid": "one"}).encode())}.{token.split(".")[1]}'
    return f"{text}.{part(hmac.new(secret, text.encode(), hashlib.sha256).digest())}"


@pytest.fixture
def login(monkeypatch):
    made = Login(URL + "/")
    made.published, made.asked = [public(SECRET, "one")], 0

    def fetch():
        made.asked += 1
        if made.published is None:
            raise OSError("no network")
        return made.published

    monkeypatch.setattr(made, "_fetch", fetch)
    monkeypatch.setattr(auth, "login", made)
    return made


@pytest.fixture
def real_teams():
    """Single games use the real season, which the small one of isolated_data doesn't have."""
    league.overview()


@pytest.fixture
def api(login, real_teams, isolated_data, monkeypatch):
    monkeypatch.setattr(career_routes, "careers", career_routes.Careers())
    monkeypatch.setattr(career_routes, "datasets", career_routes.lab_views.Datasets())
    return TestClient(main.app)


def test_the_limit_on_games_is_for_each_user(api, monkeypatch):
    monkeypatch.setattr(limits, "one_game", limits.Limit(1, 60, "A lot of games."))
    home, away = list(league.overview()["teams"])[:2]
    match = {"home": home["id"], "away": away["id"], "engine": "simple"}
    assert [user(api, w).post("/api/games", json=match).status_code for w in (ANN, ANN, BEN)] == [200, 429, 200]


def user(api, who):
    """A client that is logged in."""
    client = TestClient(main.app)
    client.headers["Authorization"] = f"Bearer {token(who)}"
    return client


# ---------------------------
# Tokens
# ---------------------------

def test_a_good_token_says_who_it_is(login):
    assert login.owner(token()) == ANN and login.owner(token(BEN)) == BEN
    assert login.asked == 1  # the keys are remembered


def test_bad_tokens_are_refused(login):
    pem = SECRET.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    shared = json.dumps(public(SECRET, "one")).encode()
    head, body, signature = token().split(".")
    bad = {
        "somebody else's key": token(key=OTHER), "unknown key": token(key=OTHER, kid="two"),
        "expired": token(exp=time.time() - 60), "another project": token(iss="https://evil.supabase.co/auth/v1"),
        "not a user": token(aud="anon"), "no end": token(drop=["exp"]), "no user": token(drop=["sub"]), "no project": token(drop=["iss"]),
        "no audience": token(drop=["aud"]), "not an id": token("../../etc"), "anonymous": token(is_anonymous=True),
        "unsigned": jwt.encode({"sub": ANN, "aud": "authenticated", "iss": f"{URL}/auth/v1", "exp": time.time() + 60}, None, algorithm="none", headers={"kid": "one"}),
        "signed with the public key": signed_with(pem, token()), "signed with the published key": signed_with(shared, token()),
        "changed": ".".join([head, token(BEN).split(".")[1], signature]), "no signature": f"{head}.{body}.", "nonsense": "abc", "empty": "..", "text": pem.decode(),
    }
    for what, one in bad.items():
        with pytest.raises(auth.HTTPException) as refused:
            login.owner(one)
        assert refused.value.status_code == 401, what


def test_new_keys_are_found_but_made_up_ones_do_not_flood_supabase(login, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: now[0])
    login.owner(token())
    for i in range(20):
        with pytest.raises(auth.HTTPException):
            login.owner(token(key=OTHER, kid=f"made up {i}"))
    assert login.asked == 1
    login.published = [public(OTHER, "two")]  # the project got a new key, and the old one was revoked
    now[0] += auth.ASK_AGAIN
    assert login.owner(token(key=OTHER, kid="two")) == ANN
    with pytest.raises(auth.HTTPException):
        login.owner(token())


def test_supabase_can_be_away(login, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: now[0])
    login.published = None
    with pytest.raises(auth.HTTPException) as refused:
        login.owner(token())
    assert refused.value.status_code == 503
    login.published = [public(SECRET, "one")]
    now[0] += auth.ASK_AGAIN
    assert login.owner(token()) == ANN
    login.published = None
    now[0] += auth.KEEP_KEYS + 1
    assert login.owner(token()) == ANN  # with the keys from before


def test_the_address_has_to_be_safe():
    for url in ("http://project.supabase.co", "project.supabase.co"):
        with pytest.raises(ValueError):
            Login(url)


# ---------------------------
# Routes
# ---------------------------

def routes():
    """(method, path) of the whole API."""
    for path, methods in main.app.openapi()["paths"].items():
        for method in methods:
            yield method.upper(), path


def test_nothing_works_without_a_login(api):
    todo = list(routes())
    assert len(todo) > 90 and ("GET", "/api/careers") in todo and ("POST", "/api/games") in todo
    for method, path in todo:
        for headers in ({}, {"Authorization": "Bearer nonsense"}, {"Authorization": token()}):
            r = api.request(method, path.replace("{", "").replace("}", ""), headers=headers)
            assert r.status_code == (200 if path == "/api/health" else 401), f"{method} {path}"


def test_the_app_may_send_its_token(monkeypatch):
    """The browser asks first whether it may."""
    allowed = next(m for m in main.app.user_middleware if m.cls.__name__ == "CORSMiddleware").kwargs["allow_headers"]
    assert "Authorization" in allowed


def test_nobody_gets_at_somebody_elses_things(api):
    ann, ben = user(api, ANN), user(api, BEN)
    body = {"name": "Mine", "team": "durham", "season": MINI_SEASON, "seed": 5}
    started = ann.post("/api/careers", json=body).json()
    assert ben.get(f"/api/jobs/{started['job']}").status_code == 404
    finish(ann, started)
    names = {"schema": "cbb.league_names/v1", "title": "Ann's names", "teams": {"durham": {"name": "Annville"}}}
    pack = ann.post("/api/names", content=json.dumps(names)).json()["key"]
    data = ann.post("/api/lab/datasets", json={"name": "Mine"}).json()["slug"]
    ann.post(f"/api/lab/datasets/{data}/files?name=g.csv", content=b"home,away,home score,away score\nA,B,70,60\n")
    live = ann.post("/api/live", json={"home": "durham", "away": "lawrence"})
    assert live.status_code == 201, live.text
    live = live.json()["id"]
    store = storage.career("mine", ANN)
    before = store.version(), ann.get(f"/api/lab/datasets/{data}").json(), ann.get(f"/api/live/{live}").json()

    tried = 0
    for method, path in routes():
        if "{slug}" not in path and "{game_id}" not in path:
            continue
        at = path.replace("{slug}", data if "/datasets/" in path else "mine").replace("{game_id}", live)
        for part, value in {"{team}": "durham", "{opponent}": "lawrence", "{index}": "0", "{stat}": "PTS", "{name}": "games", "{tab}": "overview",
                            "{who}": "lawrence", "{recruit}": "r1", "{year}": "2031", "{file_id}": "x"}.items():
            at = at.replace(part, value)
        r = ben.request(method, at, json=None if method in ("GET", "DELETE") else {})
        assert r.status_code == 404 or r.status_code == 422 and method not in ("GET", "DELETE"), f"{method} {at}: {r.status_code}"
        tried += r.status_code == 404
    assert tried > 45
    for method, path, change in (("POST", "/play", {"what": "next_date"}), ("PUT", "/strategy", {"pace": .9, "threes": .9}), ("DELETE", "", None)):
        assert ben.request(method, f"/api/careers/mine{path}", json=change).status_code == 404
    assert (store.version(), ann.get(f"/api/lab/datasets/{data}").json(), ann.get(f"/api/live/{live}").json()) == before

    assert ben.get("/api/careers").json() == [] == ben.get("/api/lab/datasets").json()
    assert pack in ann.get("/api/new-career").json()["names"] and pack not in ben.get("/api/new-career").json()["names"]
    assert ben.post("/api/careers", json={**body, "names": pack}).json()["error"]
    assert storage.list_careers() == []  # and nothing went to nobody


def test_two_people_can_use_the_same_name(api, monkeypatch):
    clients = {who: user(api, who) for who in (ANN, BEN)}
    for (who, client), team in zip(clients.items(), ("durham", "lawrence")):
        finish(client, client.post("/api/careers", json={"name": "Mine", "team": team, "season": MINI_SEASON, "seed": 5}).json())
    for who, team in ((ANN, "durham"), (BEN, "lawrence"), (ANN, "durham")):
        assert clients[who].get("/api/careers/mine").json()["team"]["id"] == team
        assert Career.load(storage.career("mine", who)).team_id == team

    # One career each, unless it is replaced or deleted
    ann = clients[ANN]
    other = {"name": "Second", "team": "durham", "season": MINI_SEASON, "seed": 5}
    assert ann.get("/api/new-career").json()["most"] == 1
    refused = ann.post("/api/careers", json=other)
    assert refused.status_code == 409 and "1 career" in refused.json()["detail"]
    assert ann.delete("/api/careers/mine").json() == [] and ann.get("/api/careers/mine").status_code == 404
    assert clients[BEN].get("/api/careers/mine").json()["team"]["id"] == "lawrence"
    assert finish(ann, ann.post("/api/careers", json=other).json())["slug"] == "second"
    finish(ann, ann.post("/api/careers", json={**other, "overwrite": True}).json())

    monkeypatch.setattr(career_routes, "CAREERS_PER_USER", 2)
    finish(ann, ann.post("/api/careers", json={**other, "name": "Third"}).json())
    assert {c["slug"] for c in ann.get("/api/careers").json()} == {"second", "third"}


def test_uploads_have_a_limit_for_each_user(api, monkeypatch):
    ann, ben = user(api, ANN), user(api, BEN)
    monkeypatch.setattr(career_routes, "UPLOADS_PER_USER", 10)
    game = b"home,away,home score,away score\nA,B,70,60\n"
    for client in (ann, ben):
        slug = client.post("/api/lab/datasets", json={"name": "Data"}).json()["slug"]
        assert client.post(f"/api/lab/datasets/{slug}/files?name=g.csv", content=game).status_code == 200
        full = client.post(f"/api/lab/datasets/{slug}/files?name=h.csv", content=game)
        assert full.status_code == 422 and "full" in full.json()["detail"]


def test_deleting_a_career_waits_for_its_job(api):
    from threading import Event
    ann, wait = user(api, ANN), Event()
    finish(ann, ann.post("/api/careers", json={"name": "Mine", "team": "durham", "season": MINI_SEASON, "seed": 5}).json())
    job = career_routes.careers.start(Key(ANN, "mine"), "Playing", lambda c, job: wait.wait(20))
    assert ann.delete("/api/careers/mine").status_code == 409
    wait.set()
    job.finished.wait(20)
    assert ann.delete("/api/careers/mine").status_code == 200


def test_without_a_login_everything_is_everybodys(isolated_data, monkeypatch):
    monkeypatch.setattr(auth, "login", None)
    api = TestClient(main.app)
    assert api.get("/api/careers").status_code == 200 and api.get("/api/new-career").json()["most"] == 0


def test_two_new_careers_at_once_are_still_one(api):
    from concurrent.futures import ThreadPoolExecutor
    ann = user(api, ANN)
    ann.get("/api/careers")
    with ThreadPoolExecutor(6) as pool:
        said = list(pool.map(lambda i: ann.post("/api/careers", json={"name": f"Career {i}", "team": "durham", "season": MINI_SEASON, "seed": 5}), range(6)))
    started = [r for r in said if r.status_code != 409]
    assert len(started) == 1, [r.text for r in said]
    finish(ann, started[0].json())
    assert len(ann.get("/api/careers").json()) == 1
