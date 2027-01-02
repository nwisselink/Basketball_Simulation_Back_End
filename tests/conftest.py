import copy
import json
import os
import random
import shutil

import pytest

from basketball_sim.entities import data_loader as dl
from basketball_sim.entities.player import Player, PlayerGenerator
from basketball_sim.entities.team import Team

RATING_KEYS = ["shooting", "finishing", "ball_handling", "passing", "perimeter_defense",
               "interior_defense", "rebounding", "speed", "strength", "stamina"]

MINI_CONFERENCES = ["acc", "big_ten", "big_12", "sec", "big_east", "wcc", "mwc", "aac"]
MINI_SEASON = "2030-31"
REAL_DATA = dl.CBB_DIR  # before any test points it somewhere else


# ---------------------------
# Real config
# ---------------------------

@pytest.fixture(scope="session")
def rules():
    return dl.load_cbb_rules()


@pytest.fixture(scope="session")
def settings():
    return dl.load_cbb_settings()


@pytest.fixture
def rng():
    return random.Random(12345)


# ---------------------------
# Factories
# ---------------------------

_counter = {"n": 0}


def make_player(level=60.0, overrides=None, pid=None, cls="SO", pos="SF"):
    _counter["n"] += 1
    ratings = {k: float(level) for k in RATING_KEYS}
    ratings.update(overrides or {})
    return Player(
        name=f"Player, Test{_counter['n']}", age=20, archetype="Test",
        measurables={"height": 78, "weight": 210}, ratings=ratings, potential=level + 8,
        class_year=cls, eligibility_remaining=2,
        player_id=pid or f"test_{_counter['n']}", position=pos,
    )


def make_team(rules, settings, level=60.0, n=13, name="Test U", team_id=None, spread=0.0):
    roster = [make_player(level + spread * (n / 2 - i) / n) for i in range(n)]
    return Team(
        name, roster=roster,
        total_minutes=rules["game"]["players_on_court"] * rules["game"]["periods"] * rules["game"]["period_length_minutes"],
        foul_limit=rules["fouls"]["personal_foul_limit"],
        minutes_template=settings["roster_generation"]["rotation_minutes"],
        team_id=team_id or name.lower().replace(" ", "_"),
    )


@pytest.fixture
def player_factory():
    return make_player


@pytest.fixture
def team_factory(rules, settings):
    def _make(**kw):
        return make_team(rules, settings, **kw)
    return _make


@pytest.fixture
def generator():
    return PlayerGenerator(seed=7)


# ---------------------------
# Careers in Postgres instead of files: pytest --postgres
# ---------------------------

LOCAL_POSTGRES = "postgresql://postgres:postgres@127.0.0.1:54329/postgres"  # compose.yaml


def pytest_addoption(parser):
    parser.addoption("--postgres", action="store_true", help="keep careers in the Postgres of compose.yaml")


@pytest.fixture(scope="session")
def postgres(request):
    """The address of an empty database for this process, or None without --postgres. Never anything but the local server:
    the tests delete everything in it."""
    if not request.config.getoption("--postgres"):
        yield None
        return
    import psycopg

    from basketball_sim.storage import postgres as store
    name = f"sim_test_{os.environ.get('PYTEST_XDIST_WORKER', 'main')}"
    with psycopg.connect(LOCAL_POSTGRES, autocommit=True) as db:
        db.execute(f"drop database if exists {name} with (force)")
        db.execute(f"create database {name}")
    url = LOCAL_POSTGRES.rsplit("/", 1)[0] + "/" + name
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("DATABASE_URL", url)
        store.migrate()
    yield url
    store.close()


@pytest.fixture
def only_files(postgres):
    if postgres:
        pytest.skip("about files")


# ---------------------------
# Isolated data directory
# ---------------------------

def _build_data_dir(root):
    """Copy static CBB data into root and add a small 72-team season."""
    real = REAL_DATA
    for sub in ("teams", "league_names", "conferences", "rules", "postseason", "schema"):
        shutil.copytree(real / sub, root / sub)
    for upload in {p.name for p in (root / "league_names").iterdir()} - {"default.json", "real.json"}:
        (root / "league_names" / upload).unlink()  # whatever was uploaded on this computer
    shutil.copy(real / "names.json", root / "names.json")

    full = json.loads((real / "seasons" / "2025-26" / "conferences.json").read_text(encoding="utf-8"))
    membership = {c: sorted(full["conferences"][c])[:9] for c in MINI_CONFERENCES}
    season_cfg = json.loads((real / "seasons" / "2025-26" / "season.json").read_text(encoding="utf-8"))
    season_cfg = copy.deepcopy(season_cfg)
    season_cfg["season"] = MINI_SEASON
    for k in ("start_date", "conference_play_start", "regular_season_end",
              "conference_tournaments_end", "selection_sunday", "championship_game"):
        y, rest = season_cfg[k][:4], season_cfg[k][4:]
        season_cfg[k] = f"{int(y) + 5}{rest}"
    season_cfg["schedule"] = {"games_per_team": 14, "max_games_per_team": 14,
                              "conference_games": {"default": 8, "overrides": {}}}

    folder = root / "seasons" / MINI_SEASON
    folder.mkdir(parents=True)
    (folder / "season.json").write_text(json.dumps(season_cfg, indent=2), encoding="utf-8")
    (folder / "conferences.json").write_text(json.dumps({
        "schema": "cbb.season_conferences/v1", "season": MINI_SEASON,
        "team_count": sum(len(m) for m in membership.values()), "conferences": membership,
    }, indent=2), encoding="utf-8")
    return membership


@pytest.fixture
def isolated_data(tmp_path, monkeypatch, postgres):
    """Function-scoped copy of the data dir with the mini season. Yields (root, membership)."""
    root = tmp_path / "cbb"
    root.mkdir()
    membership = _build_data_dir(root)
    monkeypatch.setattr(dl, "CBB_DIR", root)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    if postgres:
        import psycopg
        monkeypatch.setenv("DATABASE_URL", postgres)
        with psycopg.connect(postgres) as db:
            db.execute("select pg_terminate_backend(pid) from pg_stat_activity where datname = current_database() and pid <> pg_backend_pid() "
                       "and state like 'idle in transaction%'")  # left by a test that failed or never saved
            db.execute("set lock_timeout = '20s'")
            db.execute("truncate sim.careers, sim.lab_datasets, sim.league_names cascade")
    yield root, membership


@pytest.fixture(scope="session")
def mini_league(tmp_path_factory):
    """Two seasons of a 72-team league with an offseason in between (run once per session)."""
    from basketball_sim.simulation.league.league import League

    root = tmp_path_factory.mktemp("league") / "cbb"
    root.mkdir()
    membership = _build_data_dir(root)
    mp = pytest.MonkeyPatch()
    mp.setattr(dl, "CBB_DIR", root)
    try:
        seasons = []
        league = League(MINI_SEASON, seed=2024, log=None)
        history = league.run(2, on_season=lambda s, e: seasons.append(s))
    finally:
        mp.undo()  # later tests must see the real data dir; league tests read files from root
    yield {"root": root, "membership": membership, "seasons": seasons, "history": history,
           "settings": league.settings}
