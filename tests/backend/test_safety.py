"""What a server online must and must not do."""
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from backend import auth, device, main

REMOTE = "postgresql://u:p@db.example.com:5432/postgres"


@pytest.fixture
def no_login(monkeypatch):
    monkeypatch.setattr(auth, "login", None)
    for name in (*auth.HOSTS, "DATABASE_URL"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


@pytest.mark.parametrize("name, value", [("DATABASE_URL", REMOTE), ("DATABASE_URL", "host=db.example.com"), ("RAILWAY_ENVIRONMENT_NAME", "production"),
                                         ("RENDER", "true")])
def test_no_server_online_without_a_login(no_login, name, value):
    no_login.setenv(name, value)
    with pytest.raises(RuntimeError, match="SUPABASE_URL"), TestClient(main.app):
        pass
    no_login.setattr(auth, "login", auth.Login("https://abcd.supabase.co"))
    auth.check()


@pytest.mark.parametrize("database", [None, "postgresql://postgres:postgres@127.0.0.1:54329/postgres", "postgresql://u@localhost/x"])
def test_your_own_computer_needs_no_login(no_login, database):
    if database:
        no_login.setenv("DATABASE_URL", database)
    auth.check()


def test_security_headers():
    client = TestClient(main.app)
    other = {"sec-fetch-site": "cross-site", "origin": "https://evil.example"}
    for response in (client.get("/api/health"), client.get("/api/nothing"), client.post("/api/games", headers=other, json={})):
        assert all(response.headers[name] == value for name, value in main.HEADERS.items())
        assert response.headers["cache-control"] == "no-store"


def test_an_api_alone_is_not_for_search_engines(monkeypatch, tmp_path):
    client = TestClient(main.app)
    monkeypatch.setattr(main, "DIST", tmp_path)
    assert client.get("/robots.txt").text == "User-agent: *\nDisallow: /\n"
    (tmp_path / "robots.txt").write_text("the app's")
    assert client.get("/robots.txt").text == "the app's"


def test_the_code_for_the_browser_has_no_real_names():
    files = zipfile.ZipFile(io.BytesIO(device.bundle()))
    data = b"".join(files.read(n) for n in files.namelist() if n.startswith("data/"))
    assert b"Durham" in data and not [x for x in (b"\"Duke\"", b"\"duke\"", b"Duke University", b"Gonzaga", b"Atlantic Coast Conference") if x in data]


def test_the_code_for_the_browser_is_without_the_database():
    names = zipfile.ZipFile(io.BytesIO(device.bundle())).namelist()
    assert "basketball_sim/storage/__init__.py" in names and not [n for n in names if "postgres" in n or n.endswith((".sql", ".env"))]
