"""The intermediate and advanced engines: plays, coverages, shot spots and the options around it."""
import math
import pickle
import random
from collections import Counter

import pytest

from basketball_sim.analytics import dynasty, lab
from basketball_sim.engine.advanced import AdvancedGame
from basketball_sim.engine.game_engine import Game
from basketball_sim.engine.intermediate import IntermediateGame
from basketball_sim.engine.schemes import CHOICES, DEFENSES, PLAYS, holds, stopping, team_scheme
from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.career import PRESETS, Career
from basketball_sim.simulation.coaching.live_game import LiveGame
from tests.conftest import MINI_SEASON


@pytest.fixture(params=[IntermediateGame, AdvancedGame], ids=["intermediate", "advanced"])
def sim(request, rules, settings, team_factory):
    """Play n games between two alike teams, home running `home` and away `away`."""
    def _sim(n=40, home=None, away=None, cls=None, track=True):
        rng, results = random.Random(9), []
        for i in range(n):
            a, b = team_factory(name="A", spread=8), team_factory(name="B", spread=8)
            for t in (a, b):
                for j, p in enumerate(t.roster):
                    p.id = f"{t.name}{j}"
            g = (cls or request.param)(a, b, rules=rules, engine=settings["engine"], neutral_site=True, rng=rng)
            for side, scheme in (("home", home), ("away", away)):
                g.tactics[side].update(scheme or {})
            g.track = track
            results.append(g.run())
        return results
    return _sim


def details(results, side):
    return [(p, p["detail"]) for r in results for p in r["possession_log"] if p["offense"] == side and "detail" in p]


def test_box_score_and_log_agree(sim):
    for r in sim(12):
        assert r["final"]["home"] != r["final"]["away"]
        for side in ("home", "away"):
            mine = [p for p in r["possession_log"] if p["offense"] == side]
            stats, rows = r["team_stats"][side], r["box_score"][side]
            shots = [s for p in mine for s in p["shots"]]
            assert sum(p["points"] for p in mine) == stats["PTS"] == r["final"][side] == sum(x["PTS"] for x in rows)
            assert len(shots) == stats["FGA"] and sum(s[1] > 0 for s in shots) == stats["FGM"]
            assert sum(p["orebs"] for p in mine) == stats["OREB"]
            assert sum(p["end"] == "turnover" for p in mine) == stats["TOV"]
            assert all(x["AST"] >= 0 for x in rows) and stats["AST"] <= stats["FGM"]
            assert stats["MIN"] == pytest.approx(200 + 25 * r["final"]["overtimes"], abs=1)
            for p in mine:
                if "detail" in p:
                    assert len(p["detail"]["shots"]) == len(p["shots"])


def test_every_shot_has_a_place_that_fits_it(sim):
    results = sim(25)
    zones = Counter()
    for side in ("home", "away"):
        for p, d in details(results, side):
            assert d["play"] in PLAYS and d["passes"] >= 0
            assert d["defense"] in DEFENSES or d["play"] in ("Transition", "Second chance")
            assert (d["coverage"] is not None) == (PLAYS[d["play"]]["screen"] and d["defense"] in ("Man", "1-2-1-1 press"))
            for (zone, points, _), (x, y, space, chance, *_) in zip(p["shots"], d["shots"]):
                feet = math.hypot(x, y)
                zones[zone] += 1
                assert points in ((0, 3) if zone == "three" else (0, 2))
                assert abs(x) <= 25 and y >= -5 and space >= 0 and 0 < chance < 1
                assert feet >= 21.5 if zone == "three" else feet <= 4.2 if zone == "rim" else 4 < feet < 21.8
    assert min(zones.values()) > .1 * sum(zones.values())


def test_league_averages_match_the_simple_engine(sim):
    def rates(cls):
        t = Counter()
        for r in sim(110, cls=cls, track=False):
            for side in ("home", "away"):
                t.update(r["team_stats"][side])
            t["poss"] += 2 * r["possessions"]
        return {"points": t["PTS"] / t["poss"], "threes": t["3PA"] / t["FGA"], "turnovers": t["TOV"] / t["poss"],
                "boards": t["OREB"] / t["REB"], "poss": t["poss"] / 220}

    simple, advanced = rates(Game), rates(None)
    for key, close in (("points", .05), ("threes", .05), ("turnovers", .02), ("boards", .03), ("poss", 3)):
        assert advanced[key] == pytest.approx(simple[key], abs=close), key


def test_the_scheme_shapes_the_game(sim):
    man = sim(45, away={"defense": "Man", "switching": "Never", "coverage": "Drop"}, home={"play": "High pick and roll"})
    plays = Counter(d["play"] for _, d in details(man, "home"))
    assert plays["High pick and roll"] > .45 * sum(plays.values())
    assert {d["coverage"] for _, d in details(man, "home")} == {None, "Drop"}

    def rate(results, stat, over="FGA"):
        return sum(r["team_stats"]["home"][stat] for r in results) / sum(r["team_stats"]["home"][over] for r in results)

    # Turnovers swing a lot from game to game, so they take more games to compare
    many = sim(200, away={"defense": "Man", "switching": "Never", "coverage": "Drop"}, home={"play": "High pick and roll"}, track=False)
    zone = sim(45, away={"defense": "2-3 zone"})
    assert rate(zone, "3PA") > rate(man, "3PA") + .03
    screens = {"play": "High pick and roll"}
    blitz = sim(200, home=screens, away={"defense": "Man", "switching": "Never", "coverage": "Blitz"}, track=False)
    assert rate(blitz, "TOV") > 1.08 * rate(many, "TOV")
    switch = sim(10, home=screens, away={"defense": "Man", "switching": "Everything"})
    assert {d["coverage"] for _, d in details(switch, "home")} == {None, "Switch"}
    press = sim(45, away={"defense": "1-2-1-1 press"})
    breaks = [sum(d["play"] == "Transition" for _, d in details(x, "home")) / len(details(x, "home")) for x in (press, man)]
    assert breaks[0] > breaks[1] + .1
    pressed = sim(200, away={"defense": "1-2-1-1 press"}, track=False)
    assert rate(pressed, "TOV") > 1.08 * rate(many, "TOV")


def test_tired_players_shoot_worse(sim, monkeypatch):
    def gap():
        shots = [(d["tired"], s[1] > 0) for side in ("home", "away") for p, d in details(sim(60), side)
                 for s in p["shots"]]
        cut = sorted(t for t, _ in shots)[len(shots) // 2]
        fresh, tired = [m for t, m in shots if t <= cut], [m for t, m in shots if t > cut]
        return sum(fresh) / len(fresh) - sum(tired) / len(tired)

    monkeypatch.setitem(AdvancedGame.start.__globals__["TUNING"], "tired_shooter", 3.0)  # far beyond luck
    monkeypatch.setitem(AdvancedGame.start.__globals__["TUNING"], "tired_defender", 0.0)
    assert gap() > .05


def test_team_scheme_is_stable_and_the_coach_wins(team_factory):
    team = team_factory(name="A", spread=8)
    team.id = "a"
    first = team_scheme(team)
    assert first == team_scheme(team) and all(first[k] in v for k, v in CHOICES.items())
    team.coach = {"scheme": {"play": "Triangle", "defense": "gone"}}
    assert team_scheme(team) == {**first, "play": "Triangle"}  # an unknown choice is ignored


def test_live_game_with_the_advanced_engine(rules, settings, team_factory):
    home, away = team_factory(name="Home", spread=8), team_factory(name="Away", spread=8)
    live = LiveGame(home, away, "away", rules, settings["engine"], neutral=True, seed=3, game_class=AdvancedGame)
    live.set_tactics(play="Spanish pick and roll", defense="Matchup zone", switching="Everything", coverage="Blitz")
    for bad in ({"play": "Warp"}, {"coverage": "Zone"}, {"defense": "Zone"}):
        with pytest.raises(ValueError):
            live.set_tactics(**bad)
    live.advance("stoppage")
    copy = pickle.loads(pickle.dumps(live))
    for g in (live, copy):
        g.advance("end")
    assert copy.result() == live.result()
    assert any("Spanish pick and roll" in p["text"] for p in live.game.plays)
    guarded = {d["defense"] for p, d in details([live.result()], "home")}
    assert guarded == {"Matchup zone", None}
    simple = LiveGame(home, away, "away", rules, settings["engine"], neutral=True, seed=3)
    with pytest.raises(ValueError):
        simple.set_tactics(play="Horns")


def test_the_intermediate_engine_in_a_career(isolated_data):
    _, membership = isolated_data
    c = Career("Middle", membership["acc"][0], start_season=MINI_SEASON, seed=4, auto_recruiting=True, engine="mid_mine")
    other = [t for t in c.season.teams if t != c.team_id]
    assert c.season.game_class(c.team_id, other[0]) is IntermediateGame and c.season.game_class(*other[:2]) is Game
    opp = c.upcoming_opponents()[0][0]
    c.set_gameplan(opp, c.suggest_gameplan(opp)[0])
    assert set(c.test_gameplans(opp, {"plan": c.gameplan(opp)}, games=2)) == {"plan"}
    live = c.start_live_game()
    assert live.game.model == "intermediate"
    live.advance("end")
    c.finish_live_game()
    c.play_until_next_game()
    seasons = dynasty.parse(dynasty.export(dynasty.from_career(c)))["seasons"]
    assert len({id(g) for _, g, _, _ in lab.detailed(seasons)}) == 2
    assert lab.playbook(seasons, "play") and lab.shot_rows(seasons)
    assert len(lab.Movement(seasons)) == 0  # passes are only counted
    c.set_options(engine="mid_all")
    assert c.season.game_class(*other[:2]) is IntermediateGame


def test_career_engine_option_and_playbook(isolated_data):
    _, membership = isolated_data
    c = Career("Engine", membership["acc"][0], start_season=MINI_SEASON, seed=4, auto_recruiting=True)
    assert c.options["engine"] == "simple"
    c.play_until_next_game()
    c.set_options(engine="mine")
    other = [t for t in c.season.teams if t != c.team_id]
    assert c.season.game_class(c.team_id, other[0]) is AdvancedGame and c.season.game_class(*other[:2]) is Game
    c.set_scheme(play="Horns", defense="2-3 zone")
    assert c.scheme()["play"] == "Horns"
    with pytest.raises(ValueError):
        c.set_scheme(play="Nope")
    live = c.start_live_game()
    assert live.game.model == "advanced" and live.tactics["play"] == "Horns"
    live.advance("end")
    c.finish_live_game()
    c = Career.load(c.save_path)
    c.sim_regular_season()

    d = dynasty.parse(dynasty.export(dynasty.from_career(c)))  # simple and advanced games side by side
    seasons = d["seasons"]
    games = lab.tracked(seasons)
    n = len(list(lab.detailed(seasons)))
    assert 0 < n < sum(len(g["possessions"]) for _, g in games)
    plays = lab.playbook(seasons, "play")
    assert {"Horns", "Transition"} <= {r["name"] for r in plays}
    assert sum(r["share"] for r in lab.playbook(seasons, "play", min_possessions=1)) == pytest.approx(1)
    assert "2-3 zone" in {r["name"] for r in lab.playbook(seasons, "defense", ours=False)}
    rows = lab.shot_rows(seasons)
    assert lab.shooters(rows) and {r["name"] for r in lab.shooters(rows)} <= {p["name"] for p in seasons[0]["players"].values()}
    assert .7 < sum(r["quality"] for r in rows) / len(rows) < 1.3
    assert lab.matchup_grid(seasons) and lab.splits(seasons, "passes", [("all", 0, 99)])[0]["possessions"] > 0

    c.set_options(engine="all")
    assert c.season.game_class(*other[:2]) is AdvancedGame
    c.sim_rest_of_season()
    c.begin_offseason()
    c.finish_offseason()
    assert c.season.engine_mode == "all" and c.scheme()["play"] == "Horns"  # both carry over
    c.set_scheme()
    assert "scheme" not in c.team.coach
    with pytest.raises(ValueError):
        c.set_options(engine="turbo")
    assert PRESETS["Simple"]["engine"] == "simple" and PRESETS["Advanced"]["engine"] == "mine"


# ---------------------------
# Gameplans
# ---------------------------

def test_attention_changes_who_shoots(sim, team_factory):
    star = "A0"  # home's first player; the same roster every game

    def shots(plan):
        results = sim(40, home={"play": "Balanced"}, away={"players": {star: plan} if plan else {}, "defense": "Man"})
        mine = [s for p, d in details(results, "home") if d["defense"] for s in p["shots"]]
        threes = [s for s in mine if s[2] == star and s[0] == "three"]
        focus = {d["focus"] for _, d in details(results, "home") if d["defense"]}
        return sum(s[2] == star for s in mine) / len(mine), len(threes), focus

    share, threes, focus = shots(None)
    assert focus == {"Normal"}
    for attention in ("Double", "Deny"):
        less, _, seen = shots({"attention": attention})
        assert less < .75 * share and attention in seen
    assert shots({"attention": "Tight"})[1] < threes < shots({"attention": "Sag off"})[1]


def test_player_coverage_and_assigned_defender(sim):
    base = {"defense": "Man", "switching": "Never", "coverage": "Drop"}
    plans = {f"A{i}": {"coverage": "Blitz"} for i in range(13)}
    seen = {d["coverage"] for _, d in details(sim(4, away={**base, "players": plans}), "home")}
    assert seen == {None, "Blitz"}
    plans = {"A0": {"defender": "B0"}}
    faced = Counter()
    for p, d in details(sim(15, away={**base, "players": plans}), "home"):
        if d["defense"] and {"A0"} <= set(p["home"]) and "B0" in p["away"]:
            for shot, spot in zip(p["shots"][:1], d["shots"]):
                if shot[2] == "A0" and spot[4] != "putback":
                    faced[spot[5]] += 1
    assert faced["B0"] > .9 * sum(faced.values()) > 0


@pytest.mark.parametrize("engine", [IntermediateGame, AdvancedGame])
def test_who_guards_the_star_matters(engine, team_factory, rules, settings):
    """A stopper keeps the ball away from him and makes his shots harder, a weak defender does the
    opposite, and it shows on the scoreboard. A much smaller man is no stopper."""
    def points(defender):
        star_points = team_points = 0.0
        for i in range(90):
            a, b = team_factory(name="A"), team_factory(name="B")
            for t in (a, b):
                for j, p in enumerate(t.roster):
                    p.id = f"{t.name}{j}"
            a.roster[0].ratings.update(shooting=82, finishing=82)
            for j, level in ((1, 85), (2, 40)):
                b.roster[j].ratings.update(perimeter_defense=level, interior_defense=level)
            g = engine(a, b, rules=rules, engine=settings["engine"], neutral_site=True, rng=random.Random(i))
            g.tactics["home"]["play"] = "Balanced"
            g.tactics["away"].update(defense="Man", switching="Never", players={"A0": {"defender": defender}})
            g.track = True
            for p, d in details([g.run()], "home"):
                for shot, spot in zip(p["shots"], d["shots"]):
                    value = (3 if shot[0] == "three" else 2) * spot[7]
                    team_points += value
                    star_points += value * (shot[2] == "A0")
        return star_points, team_points

    stopper, weak = points("B1"), points("B2")
    assert stopper[0] < .8 * weak[0] and stopper[1] < weak[1]
    small, star = team_factory().roster[:2]
    small.measurables = {**small.measurables, "height": star.measurables["height"] - 8}
    assert holds(small, star) < stopping(small)


def test_logged_chances_are_honest(sim):
    """Over many shots, points scored match the chances written down."""
    pairs = [(s[1], (3 if s[0] == "three" else 2) * spot[7]) for side in ("home", "away")
             for p, d in details(sim(60), side) for s, spot in zip(p["shots"], d["shots"])]
    assert sum(a for a, _ in pairs) / len(pairs) == pytest.approx(sum(b for _, b in pairs) / len(pairs), abs=.04)


def test_attacking_a_defender(sim):
    def share(attack):
        shots = [s for _, d in details(sim(30, home={"attack": attack}, away={"defense": "Man"}), "home")
                 if d["defense"] for s in d["shots"]]
        return sum(s[5] == "B0" for s in shots) / len(shots)

    assert share("B0") > 1.2 * share(None)


def test_gameplans_in_a_career(isolated_data):
    from basketball_sim.simulation.coaching import scouting

    _, membership = isolated_data
    c = Career("Plan", membership["acc"][0], start_season=MINI_SEASON, seed=4, auto_recruiting=True, engine="mine")
    opp = c.upcoming_opponents()[0][0]
    report = c.scouting_report(opp)
    a, b, x = (r["id"] for r in report[:3])
    me = c.team.roster[0].id
    plan = {"scheme": {"defense": "Man", "tempo": "Slow", "go_to": me}, "attack": b,
            "players": {a: {"attention": "Double", "coverage": "Drop", "defender": me}}}
    for bad in ({"players": {"nobody": {}}}, {"players": {a: {"attention": "Tackle"}}}, {"attack": "nobody"},
                {"scheme": {"tempo": "Warp"}}, {"extra": 1}, {"players": {i: {"attention": "Double"} for i in (a, b, x)}},
                {"players": {i: {"defender": me} for i in (a, b)}}):
        with pytest.raises(ValueError):
            c.set_gameplan(opp, bad)
    with pytest.raises(ValueError):
        c.set_gameplan(c.team_id, plan)
    c.set_gameplan(opp, plan)
    c = Career.load(c.save_path)
    assert c.gameplan(opp) == plan
    copy = Career.load(c.save_path)

    c.play_until_next_game()  # simmed with the plan
    entry = dynasty.from_career(c)["seasons"]
    assert "Double" in {d["focus"] for _, _, p, d in lab.detailed(entry) if not p[0]}
    live = copy.start_live_game()  # and coached with it
    assert live.tactics["players"] == plan["players"] and live.tactics["tempo"] == "Slow" and live.tactics["attack"] == b
    with pytest.raises(ValueError):
        live.set_tactics(players={"nobody": {"attention": "Deny"}})
    live.set_tactics(players={b: {"attention": "Sag off"}}, attack=None)
    live.advance("end")
    copy.finish_live_game()

    c.set_gameplan(opp, None)
    assert c.gameplan(opp) is None
    for t in list(c.season.teams)[:20]:
        if t != c.team_id:
            made, why = c.suggest_gameplan(t)
            theirs = c.season.teams[t]  # a defense for what they run is part of it
            play = scouting.known_scheme(theirs)["play"]
            assert play == c.their_plays(t)[0]
            changes, _ = scouting.best_defense(play, team_scheme(c.team), scouting._drawn(theirs, play))
            assert changes.items() <= made["scheme"].items()
            c.set_gameplan(t, made)  # always a legal plan
            assert why and scouting.rotation(c.season.teams[t])


def test_advanced_stats(isolated_data):
    _, membership = isolated_data
    c = Career("Stats", membership["acc"][0], start_season=MINI_SEASON, seed=6, auto_recruiting=True, engine="mine")
    c.sim_regular_season()
    seasons = dynasty.parse(dynasty.export(dynasty.from_career(c)))["seasons"]
    assert len(lab.boxed(seasons)) == len(seasons[0]["games"])
    players = lab.player_stats(seasons, 0)
    minutes = sum(r["minutes"] * r["games"] for r in players)
    assert sum(r["usage"] * r["minutes"] * r["games"] for r in players) / minutes == pytest.approx(20, abs=.6)
    us, them = lab.four_factors(seasons)
    assert 35 < us["efg"] < 70 and 5 < them["tov"] < 30
    impact = lab.impact(seasons)
    assert impact and all(r["total"] == pytest.approx(r["offense"] + r["defense"]) and r["error"] > 0 for r in impact)
    luck = lab.luck(seasons)
    assert luck["wins"] == c.season.records[c.team_id].w and 0 <= luck["expected"] <= luck["games"]
    assert lab.clutch(seasons)["games"] <= luck["games"]
    games = lab.deserved(seasons)
    assert len(games) == len(seasons[0]["games"])
    assert abs(sum(g["deserved_us"] - g["us"] for g in games)) / len(games) < 5  # luck mostly evens out
    names = {p["name"] for p in seasons[0]["players"].values()}
    assert {r["name"] for r in lab.defenders(lab.shot_rows(seasons, False))} <= names
    rows = lab.shot_rows(seasons)
    pairs = lab.assist_pairs(rows, 999)
    assert pairs and {n for a, b, *_ in pairs for n in (a, b)} <= names and all(a != b for a, b, *_ in pairs)
    # A file from before gameplans and box scores still works
    for g in seasons[0]["games"]:
        del g["box"]
        for p in g["possessions"]:
            if len(p) > 9 and p[-1]:
                p[-1] = [*p[-1][:6], [s[:5] for s in p[-1][6]]]
    assert lab.boxed(seasons) == [] and lab.playbook(seasons, "play") and lab.playbook(seasons, "focus", False) == []
    assert lab.defenders(lab.shot_rows(seasons, False)) == [] and lab.assist_pairs(lab.shot_rows(seasons)) == []


def test_impact_finds_the_good_player():
    from tests.analytics.test_analytics import fake_dynasty

    best = lab.impact(fake_dynasty(0.3))[0]
    assert best["name"] == "A" and best["offense"] > best["defense"]


def test_opponent_prep_numbers(isolated_data):
    c = Career("Prep", dl.load_cbb_season_conferences(MINI_SEASON)["acc"][0], start_season=MINI_SEASON, seed=5, engine="mine")
    for _ in range(4):
        c.play_until_next_game()
    d = dynasty.from_career(c)
    seasons, opp = d["seasons"], d["seasons"][-1]["games"][0]["opponent"]
    met = lab.meetings(seasons, opp)
    game = next(g for g in seasons[-1]["games"] if g["opponent"] == opp)
    assert met and met[-1]["us"] == game["us"] and met[-1]["offense"] > 0
    seen = lab.seen(seasons, opp)
    assert all(sum(s for _, s in x) == pytest.approx(1) for x in seen.values() if x)
    top = seen["defense"][0][0]
    rows = lab.versus(seasons, "play", min_possessions=1, defense=top)
    n = sum(1 for _, _, p, x in lab.detailed(seasons) if p[0] and x["defense"] == top)
    assert sum(r["possessions"] for r in rows) == n > 0
    habits = lab.habits(seasons[-1], opp)
    assert habits and all(1 <= r["rank"] <= r["teams"] for r in habits)
