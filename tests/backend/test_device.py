"""The zip for playing single games in the browser."""
import io
import json
import subprocess
import sys
import zipfile

import pytest
from fastapi.testclient import TestClient

from backend import league
from backend.main import app

RUN = """import json, sys
sys.path.insert(0, sys.argv[1])
from backend import device
for line in sys.stdin:
    print(device.play(line))
"""


@pytest.fixture(scope="module")
def unpacked(tmp_path_factory):
    folder = tmp_path_factory.mktemp("device")
    response = TestClient(app).get("/api/device")
    assert response.status_code == 200 and response.headers["content-type"] == "application/zip"
    zipfile.ZipFile(io.BytesIO(response.content)).extractall(folder)
    return folder


def test_it_plays_the_same_games_as_the_server_without_any_packages(unpacked):
    home, away = (t["id"] for t in league.overview()["teams"][:2])
    matchups = [{"home": home, "away": away, "engine": e, "seed": 7, "neutral": e == "simple"} for e in league.ENGINES]
    # -I -S: an empty Python, without FastAPI, numpy or this repository
    done = subprocess.run([sys.executable, "-I", "-S", "-c", RUN, str(unpacked)], input="\n".join(map(json.dumps, matchups)),
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    games = [json.loads(x) for x in done.stdout.splitlines()]
    assert games == [TestClient(app).post("/api/games", json=m).json() for m in matchups]


def test_only_what_it_needs_is_in_it(unpacked):
    files = {p.relative_to(unpacked).as_posix() for p in unpacked.rglob("*") if p.is_file() and p.suffix != ".pyc"}
    assert {f for f in files if f.startswith("backend/")} == {f"backend/{n}.py" for n in ("__init__", "common", "device", "games", "league")}
    assert not [f for f in files if "real" in f or "careers/" in f or ".env" in f]
