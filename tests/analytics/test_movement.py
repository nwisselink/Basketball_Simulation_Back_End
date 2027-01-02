"""Floor maps, and studying other teams."""
import pytest

from backend.lab_views import Lab, build
from backend.schemas import LabQuery
from basketball_sim.analytics import dynasty, lab
from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.career import Career
from tests.conftest import MINI_SEASON, _build_data_dir


@pytest.fixture(scope="module")
def played(tmp_path_factory):
    root = tmp_path_factory.mktemp("maps") / "cbb"
    root.mkdir()
    membership = _build_data_dir(root)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(dl, "CBB_DIR", root)
        c = Career("Maps", membership["acc"][0], start_season=MINI_SEASON, seed=8, auto_recruiting=True, engine="all")
        for _ in range(4):
            c.play_until_next_game()
        yield c


def test_heat_maps(played):
    seasons = dynasty.parse(dynasty.export(dynasty.from_career(played)))["seasons"]
    for ours in (True, False):
        m = lab.Movement(seasons, ours)
        everything = m.select()
        assert m.possessions(everything) == sum(1 for _, _, p, d in lab.detailed(seasons) if p[0] == int(ours) and d["paths"])
        for what in ("ball", "offense", "defense"):
            points = lab.places(m, everything, what)
            assert len(points) == len(m) * (1 if what == "ball" else 5)
            assert sum(r["share"] for r in lab.heat(points)) == pytest.approx(100, abs=.5)
        # Every touch belongs to exactly one player, one set, one defense
        one = m.players()
        assert sum(len(lab.places(m, everything, "ball", p)) for p in one) == len(m)
        assert sum(len(lab.places(m, everything, "offense" if ours else "defense", p)) for p in one) == 5 * len(m)
        for key in ("play", "defense", "lineup"):
            assert sum(int(m.select(**{key: v}).sum()) for v, _ in m.options(key)) == len(m)
        lineup, n = m.options("lineup")[0]
        assert m.possessions(m.select(lineup=lineup)) == n and len(lineup) == 5
        assert lab.heat(lab.places(m, m.select(play="nothing"))) == []
    assert len(lab.Movement([])) == 0


def test_attacks(played):
    seasons = dynasty.parse(dynasty.export(dynasty.from_career(played)))["seasons"]
    for ours in (True, False):
        rows = lab.attacks(seasons, ours)
        assert len(rows) == len(lab.shot_rows(seasons, ours)) > 50
        assert {r[0] for r in rows} <= set(seasons[0]["players"])  # the program's own players, also on defense
        areas = lab.attack_areas(rows, rows)
        assert sum(a["attacks"] for a in areas) == len(rows) and all(a["share"] == a["team"] for a in areas)
        assert sum(a["attacks"] * a["points"] for a in areas) == pytest.approx(sum(r[3] for r in rows))
        his = [r for r in rows if r[0] == rows[0][0]]
        assert sum(a["share"] for a in lab.attack_areas(his, rows)) == pytest.approx(100)
    assert lab.attacks([]) == [] == lab.attack_areas([], [])


def test_gravity_view(played):
    source = Lab("key", dynasty.open_career(played))
    everybody = build("gravity", source, LabQuery())
    for side in ("offense", "defense"):
        assert sum(p[side] for p in everybody["players"]) == everybody[side]["attacks"] > 0
        star = max(everybody["players"], key=lambda p: p[side])
        his = build("gravity", source, LabQuery(player=star["id"]))
        assert his["players"] == everybody["players"] and his[side]["attacks"] == star[side]
        assert sum(r["share"] for r in his[side]["heat"]) == pytest.approx(100, abs=.5)
    nobody = build("gravity", source, LabQuery(player="nobody"))
    assert nobody["offense"] == {"attacks": 0, "points": None, "heat": [], "areas": []}


def test_passing_network(played):
    seasons = dynasty.from_career(played)["seasons"]
    m = lab.Movement(seasons)
    mask = m.select(lineup=m.options("lineup")[0][0])
    nodes, edges = lab.network(m, mask)
    assert len(nodes) == 5 and all(e["passer"] != e["receiver"] for e in edges)
    assert sum(e["share"] for e in edges) == pytest.approx(100)
    total = sum(e["passes"] for e in edges)
    assert total == sum(n["given"] for n in nodes) == sum(n["received"] for n in nodes) == int((mask & (m.kind == "p")).sum())
    assert sum(r["passes"] for r in lab.pass_areas(m, mask)) == total
    for i, a in enumerate(nodes):  # nobody hides behind a teammate
        assert all((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2 > 36 for b in nodes[:i])
    theirs, _ = lab.network(lab.Movement(seasons, False), lab.Movement(seasons, False).select())
    assert {n["name"] for n in theirs} <= {"Smallest", "2nd smallest", "Middle", "2nd biggest", "Biggest"}


def test_any_team_can_be_studied(played):
    c = Career.load(played.store)
    source = dynasty.open_career(c)
    assert source.own == c.team_id and set(source.teams) == set(c.season.teams)
    for team in [t for t, r in c.season.records.items() if r.games][5:8]:
        d = source.dynasty(team)
        games = d["seasons"][0]["games"]
        assert d["team"] == team and len(games) == len(c.season.records[team].games) == len(lab.tracked(d["seasons"]))
        for g in games:
            assert sum(p[2] for p in g["possessions"] if p[0]) == g["us"]
        assert {i for g in games for ids in g["lineups"] for i in ids} <= set(d["seasons"][0]["players"])
        assert len(lab.Movement(d["seasons"])) and lab.player_stats(d["seasons"], 0)
    assert dynasty.open_file(dynasty.export(source.dynasty())).teams == {c.team_id: c.team_name(c.team_id)}


def test_a_locked_league_file_loses_nothing(played, monkeypatch):
    c = Career.load(played.store)
    monkeypatch.setattr(type(c.store), "add_games", lambda *a, **k: False)
    c.play_next_round()
    waiting = len(c.season.day_logs)
    assert waiting > 0
    c = Career.load(c.store)
    team = c.season.games[-1]["home"]
    assert len(lab.tracked(dynasty.from_career(c, team=team)["seasons"])) == len(c.season.records[team].games)
    monkeypatch.undo()
    c.save()
    assert not c.season.day_logs
    assert len(c.store.team_games(c.season.season, team)) == len(c.season.records[team].games)
