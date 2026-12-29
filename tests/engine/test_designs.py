"""Plays a coach draws, call sheets, and getting used to what the other team does."""
import copy
import pickle
import random
from collections import Counter

import pytest

from basketball_sim.engine import designs, floor, library, looks
from basketball_sim.engine.advanced import AdvancedGame
from basketball_sim.engine.intermediate import IntermediateGame
from basketball_sim.engine.schemes import CALLED, DEFENSES, team_scheme
from basketball_sim.simulation.coaching import playcalling, scouting
from basketball_sim.simulation.coaching.live_game import LiveGame

PLAYS = [library.play(n) for n in ("Pick and slip", "Pick and pop", "Read the pick", "Backdoor", "Pin down", "Handoff")]
SLIP, BACKDOOR = "Pick and slip", "Backdoor"


@pytest.fixture(params=[IntermediateGame, AdvancedGame], ids=["intermediate", "advanced"])
def sim(request, rules, settings, team_factory):
    def _sim(n=30, home=None, away=None, learning=True, plays=PLAYS, cls=None):
        rng, out = random.Random(4), []
        for _ in range(n):
            a, b = team_factory(name="A", spread=8), team_factory(name="B", spread=8)
            a.coach = {**a.coach, "plays": plays}
            g = (cls or request.param)(a, b, rules=rules, engine=settings["engine"], neutral_site=True, rng=random.Random(rng.random()))
            g.tactics["home"].update(home or {})
            g.tactics["away"].update(away or {})
            g.track, g.learning = True, learning
            out.append(g.run())
        return out
    return _sim


def set_plays(results, side="home"):
    return [(p, p["detail"]) for r in results for p in r["possession_log"]
            if p["offense"] == side and p.get("detail", {}).get("play") not in (None, "Transition")]


def per_100(rows):
    points = [p["points"] + sum((3 if s[0] == "three" else 2) * x[7] - s[1] for s, x in zip(p["shots"], d["shots"])) for p, d in rows]
    return 100 * sum(points) / len(points)


@pytest.mark.parametrize("change, words", [
    ({"name": ""}, "name"), ({"name": "horns"}, "standard"), ({"spots": [[0, 25]]}, "five"), ({"steps": []}, "at least one"),
    ({"steps": [{"do": "cut", "by": 1, "at": [0, 1]}] * 9}, "at most"), ({"steps": [{"do": "dunk", "by": 1}]}, "Step 1"),
    ({"steps": [{"do": "pick", "by": 0, "then": "roll"}]}, "has the ball"), ({"steps": [{"do": "pass", "to": 0}]}, "already"),
    ({"steps": [{"do": "cut", "by": 7, "at": [0, 1]}]}, "player"), ({"steps": [{"do": "cut", "by": 1, "at": None}]}, "place"),
    ({"steps": [{"do": "cut", "by": 1, "at": [float("nan"), 1]}]}, "place"),
    ({"steps": [{"do": "screen", "by": 4, "for": 0, "at": [0, 1]}]}, "ball handler"),
    ({"steps": [{"do": "screen", "by": 4, "for": 1, "at": [0, 1], "then": "read"}]}, "screener"),
])
def test_plays_that_make_no_sense_are_refused(change, words):
    with pytest.raises(ValueError, match=words):
        designs.clean({**PLAYS[0], **change})


def test_every_play_ends_in_shots_its_players_can_take():
    for d in PLAYS:
        report = designs.report(d)
        assert sum(o["share"] for o in report["options"]) == pytest.approx(1)
        assert designs.clean(d) == d and .5 < report["wear"] <= 1.2 and not report["notes"]
    crowded = designs.clean({**PLAYS[0], "name": "Mess", "spots": [[0, 27], [2, 5], [-2, 6], [4, 8], [0, 10]]})
    assert designs.report(crowded)["notes"] and designs.build(crowded)["space"] < designs.build(PLAYS[0])["space"] - .5


def test_the_call_sheet_decides_what_is_run(sim):
    rows = set_plays(sim(home={"calls": {SLIP: 3, "Horns": 1}}))
    runs = Counter(d["play"] for _, d in rows)
    assert runs[SLIP] / len(rows) == pytest.approx(.85 * .75, abs=.06) and runs["Horns"] / len(rows) > .15
    actions = Counter(x[4] for _, d in rows if d["play"] == SLIP for x in d["shots"][:1])
    assert set(actions) <= {"roll", "drive", "pullup", "spot", "putback"} and actions["roll"] > .2 * sum(actions.values())


def test_defenses_and_coverages_are_mixed(sim):
    rows = set_plays(sim(away={"looks": {"Man": 1, "2-3 zone": 1}, "covers": {"Blitz": 1}, "defense": "1-2-1-1 press"}))
    looks = Counter(d["defense"] for _, d in rows)
    assert set(looks) == {"Man", "2-3 zone"} and .4 < looks["Man"] / len(rows) < .6
    assert {d["coverage"] for _, d in rows} == {None, "Blitz"}


def test_running_one_play_all_night_backfires(sim):
    """A fresh play is as good as any; the same one again and again isn't, and neither is one defense."""
    one = {"calls": {SLIP: 1}}
    fresh, stale = (per_100(set_plays(sim(n=110, home=one, learning=x))) for x in (False, True))
    assert stale < fresh - 4
    lost = [sum(p["end"] == "turnover" for p, _ in rows) / len(rows) for rows in (set_plays(sim(n=60, home=one, learning=x)) for x in (False, True))]
    assert lost[1] > lost[0]


def test_memory_wants_variety():
    m = designs.Memory()
    for _ in range(25):
        m.note("home", "play", SLIP)
    assert m.known("home", "play", SLIP, 1.0) > .9 > .6 > m.known("home", "play", SLIP, .6)
    assert m.known("away", "play", SLIP, 1.0) == m.known("home", "play", BACKDOOR, 1.0) == 0
    for i in range(24):
        m.note("home", "play", ("A", "B", "C", SLIP)[i % 4])
    assert m.known("home", "play", SLIP, 1.0) < .15
    mixed, same = designs.Memory(), designs.Memory()
    for i in range(30):
        mixed.note("away", "look", ("Man", "2-3 zone")[i % 2])
        same.note("away", "look", "2-3 zone")
    zone = designs.wear("look", "2-3 zone")
    assert same.known("away", "look", "2-3 zone", zone) > 1.6 * mixed.known("away", "look", "2-3 zone", zone)
    assert designs.wear("look", "Man") < zone  # everybody plays man all the time


def test_only_plays_with_the_same_start_are_alike():
    slip, pop, backdoor = (designs.build(p) for p in (PLAYS[0], PLAYS[1], PLAYS[3]))
    assert designs.alike(slip, pop) and not designs.alike(slip, backdoor) and not designs.alike(slip, slip)


def test_drawn_plays_keep_their_places(rules, settings, sim):
    """The path of a drawn play has its own formation in it, so the lab can draw it later without the playbook."""
    seen = 0
    for p, d in set_plays(sim(n=6, home={"calls": {x["name"]: 1 for x in PLAYS}}, cls=AdvancedGame)):
        if d["play"] in CALLED:
            continue
        found = floor.frames(d["paths"][0], d["play"], d["defense"], d["coverage"])
        spots = next(x["spots"] for x in PLAYS if x["name"] == d["play"])
        start = found[0]
        assert all(len(f.offense) == len(f.defense) == 5 for f in found)
        assert all(min(abs(abs(x) - abs(a)) + abs(y - b) for x, y in start.offense) < 11 for a, b in spots)
        seen += 1
    assert seen > 100


def test_short_handed_teams_fall_back(rules, settings, team_factory):
    a, b = team_factory(name="A"), team_factory(name="B")
    a.coach = {**a.coach, "plays": PLAYS}
    a.roster = a.roster[:4]
    g = AdvancedGame(a, b, rules=rules, engine=settings["engine"], rng=random.Random(1))
    g.track = True
    g.tactics["home"]["calls"] = {SLIP: 1}
    assert all(d["play"] != SLIP for _, d in set_plays([g.run()]))


def test_live_calls_habits_and_pickling(rules, settings, team_factory):
    a, b = team_factory(name="A"), team_factory(name="B")
    a.coach = {**a.coach, "plays": PLAYS, "sheet": {"calls": {SLIP: 1}}}
    live = LiveGame(a, b, a.id, rules, settings["engine"], True, seed=3, game_class=AdvancedGame)
    assert live.tactics["calls"] == {SLIP: 1}
    for bad in ({"calls": {"Nope": 1}}, {"calls": {SLIP: 0}}, {"looks": {"Zone": 1}}, {"covers": {"Chase": 1}}):
        with pytest.raises(ValueError):
            live.set_tactics(**bad)
    live.advance("period")
    top = next(h for h in live.game.habits("home") if h["kind"] == "play")
    assert top["name"] == SLIP and top["known"] > .6
    assert sum("knows Pick and slip is coming" in p["text"] for p in live.game.plays if p["kind"] == "known") == 1
    assert any("out of Pick and slip" in p["text"] for p in live.game.plays)
    live = pickle.loads(pickle.dumps(live))
    live.set_tactics(calls={BACKDOOR: 1, "Motion": 1})
    live.advance("end")
    assert next(h for h in live.game.habits("home") if h["name"] == BACKDOOR)["share"] > .2 and live.finished


def test_good_coaches_defend_the_play_you_drew(team_factory):
    us, them = team_factory(name="US"), team_factory(name="THEM")
    them.coach = {**them.coach, "plays": PLAYS}
    usual = {**team_scheme(us), "defense": "Man", "switching": "Everything", "coverage": "Drop"}
    changes, gain = scouting.best_defense(SLIP, usual, scouting._drawn(them, SLIP))
    assert gain > .2 and {**usual, **changes} != usual
    assert {**usual, **changes}["switching"] != "Everything" or {**usual, **changes}["defense"] in set(DEFENSES) - {"Man"}


def test_teams_without_a_sheet_are_untouched(rules, settings, team_factory):
    """Having plays in the drawer changes nothing until they are called."""
    a, b = team_factory(name="A", spread=8), team_factory(name="B", spread=8)
    c = copy.deepcopy(a)
    c.coach = {**c.coach, "plays": PLAYS}
    finals = [AdvancedGame(t, copy.deepcopy(b), rules=rules, engine=settings["engine"], rng=random.Random(8)).run()["final"] for t in (a, c)]
    assert finals[0] == finals[1]


# ---------------------------
# Defenses
# ---------------------------
LOOKS = [library.defense(d["name"]) for d in library.DEFENSES]
MAN, ZONE, TRAP, BOX = (library.defense(n) for n in ("Man, big drops", "2-3 base", "1-3-1 trap", "Box and one"))


@pytest.mark.parametrize("change, words", [
    ({"name": ""}, "name"), ({"name": "2-3 ZONE"}, "standard"), ({"spots": [[0, 1]]}, "five"), ({"jobs": ["man"] * 4}, "five"),
    ({"jobs": ["man"] * 4 + ["sleep"]}, "job"), ({"jobs": ["trap"] * 3 + ["man"] * 2}, "At most 2"), ({"ball": "Far"}, "ball"),
    ({"pick": "Chase"}, "pick"), ({"jobs": [["man"], "man", "man", "man", "man"]}, "job"),
])
def test_defenses_that_make_no_sense_are_refused(change, words):
    with pytest.raises(ValueError, match=words):
        looks.clean({**MAN, **change})


def test_the_library_is_ready_to_use():
    assert {p["set"] for p in library.PLAYS} == set(designs.SETS) and all(sum(p["set"] == s for p in library.PLAYS) >= 4 for s in designs.SETS)
    for p in library.PLAYS:
        report = designs.report(designs.clean(p))
        assert not report["notes"], p["name"]
        assert sum(o["share"] for o in report["options"]) == pytest.approx(1)
    names = [d["name"] for d in library.PLAYS + library.DEFENSES]
    assert len(names) == len({n.lower() for n in names})
    for d in LOOKS:
        assert looks.clean(d) == d and .3 <= looks.build(d)["wear"] <= 1


def test_where_a_zone_stands_decides_who_is_open():
    base, trap, box = (looks.build(d) for d in (ZONE, TRAP, BOX))
    packed = looks.build({**ZONE, "spots": [[-4, 12], [4, 12], [-7, 5], [7, 5], [0, 4]]})
    assert packed["open"]["drive"] < base["open"]["drive"] and packed["open"]["spot"] > base["open"]["spot"]
    assert looks.gap(trap["area"], 22, 1) > 12 > 8 > looks.gap(trap["area"], 19, 16)
    assert trap["turnover"] > base["turnover"] and not base["man"] and looks.build(MAN)["man"]
    assert box["chase"] == ["deny"] and "chases" in " ".join(looks.report(BOX)["notes"])
    assert any("rim" in n for n in looks.report({**ZONE, "spots": [[-6, 25], [6, 25], [-15, 16], [15, 16], [0, 17]]})["notes"])


def test_drawn_defenses_are_played_and_look_like_it(sim):
    """Every one of them runs in both engines, and the lab can draw it from the log alone."""
    for d in LOOKS:
        class Theirs(AdvancedGame):
            def looks(self, side, d=d):
                return {d["name"]: looks.build(d)}
        rows = set_plays(sim(n=2, away={"looks": {d["name"]: 1}}, cls=Theirs))
        assert {x["defense"] for _, x in rows} == {d["name"]}
        assert {x["coverage"] for _, x in rows} <= {None, d["pick"], *({"Switch", "Drop"} if d["pick"] == "Switch like sizes" else ())}
        for _, x in rows[:20]:
            found = floor.frames(x["paths"][0], x["play"], x["defense"], x["coverage"])
            assert all(len(f.defense) == 5 for f in found)
            if d is ZONE and len(found) > 1:
                low = sorted(f[1] for f in found[0].defense)
                assert low[0] < 10  # somebody at the rim


def test_a_call_sheet_with_both(rules, settings, team_factory):
    for cls in (IntermediateGame, AdvancedGame):
        a, b = team_factory(name="A"), team_factory(name="B")
        a.coach = {**a.coach, "calling": "advanced", "plays": PLAYS, "defenses": LOOKS,
                   "sheet": {"calls": {SLIP: 2, BACKDOOR: 1, "Horns": 5}, "looks": {ZONE["name"]: 1, MAN["name"]: 1}}}
        seen = Counter()
        for seed in range(4):
            g = cls(a, b, rules=rules, engine=settings["engine"], rng=random.Random(seed))
            g.track = True
            log = [g.run()]
            seen.update(d["play"] for _, d in set_plays(log))
            assert {d["defense"] for _, d in set_plays(log, "away")} == {ZONE["name"], MAN["name"]}
        assert set(seen) == {SLIP, BACKDOOR}  # nothing but his own plays, also not in broken ones
        with pytest.raises(ValueError):
            g.check_tactics("home", {"calls": {"Horns": 1}})
        with pytest.raises(ValueError):
            g.check_tactics("home", {"looks": {}})
        assert "play" not in g.plan_tactics("home", {"scheme": {"play": "Horns", "looks": {"Man": 1}}})
        assert "looks" not in g.plan_tactics("home", {"scheme": {"looks": {"Man": 1}}})


def test_copies_are_no_variety(rules, settings, team_factory):
    copies = [{**library.play(SLIP), "name": f"Copy {i}"} for i in range(4)]
    zones = [{**ZONE, "name": f"Zone {i}"} for i in range(4)]
    a, b = team_factory(name="A"), team_factory(name="B")
    a.coach = {**a.coach, "plays": copies, "defenses": zones,
               "sheet": {"calls": {p["name"]: 1 for p in copies}, "looks": {z["name"]: 1 for z in zones}}}
    g = AdvancedGame(a, b, rules=rules, engine=settings["engine"], rng=random.Random(2))
    g.run()
    top = {h["kind"]: h for h in g.habits("home")[::-1]}
    assert top["play"]["name"] == "Copy 0" and top["play"]["share"] > .5 and top["look"]["name"] == "Zone 0" and top["look"]["share"] > .8


def test_computer_teams_call_plays_from_the_library(rules, settings, team_factory):
    us, them = team_factory(team_id="us", name="US"), team_factory(team_id="them", name="THEM")
    them.coach = {**them.coach, "scheme": {"play": "Horns", "defense": "Man", "switching": "Never", "coverage": "Drop"}}
    them.staff_calls, them.staff_looks = playcalling.staff_calls(them), playcalling.staff_looks(them)
    assert max(them.staff_looks, key=them.staff_looks.get) == "Man, big drops" and playcalling.staff_looks(them) == them.staff_looks
    assert sum(library.play(n)["set"] == "Horns" for n in them.staff_calls) >= 3
    lead = next(iter(them.staff_calls))
    assert scouting.known_scheme(them)["play"] == lead and scouting._drawn(them, lead) == library.built(lead)
    assert "play" in scouting.suggest(us, them, "deep")[0]["scheme"]  # your assistants in simple play calling

    zone = {**team_scheme(us), "defense": "2-3 zone"}
    plan = scouting.suggest(them, us, "full", zone)[0]
    assert "play" not in plan["scheme"] and set(plan["scheme"]["calls"]) <= library.NAMES
    live = LiveGame(us, them, "us", rules, settings["engine"], True, seed=2, game_class=AdvancedGame, opp_plan=plan, opp_adjusts=("half", "media"))
    assert live.game.tactics["away"]["calls"] == plan["scheme"]["calls"] and not live.game.tactics["home"]["calls"]
    while not live.finished:
        live.set_tactics(defense="2-3 zone" if live.minutes_played() < 15 else "Man", switching="Everything")
        live.advance("minute")
        live = pickle.loads(pickle.dumps(live))
    faced = {p["detail"]["defense"] for p in live.game.possession_log if p["offense"] == "home" and p.get("detail")} - {None}
    assert len(faced) >= 4 and faced <= library.GUARDS and set(live.opp_plan["scheme"]["looks"]) <= library.GUARDS
    ran = {p["detail"]["play"] for p in live.game.possession_log if p["offense"] == "away" and p.get("detail")} - {"Transition", "Second chance"}
    assert len(ran) >= 5 and ran <= library.NAMES
    assert not live.other.coach.get("plays") and live.opp_plan["scheme"]["calls"]


def test_assistants_pick_what_the_team_runs(team_factory):
    team = team_factory(name="US")
    team.coach = {**team.coach, "scheme": {"play": "Horns", "defense": "Man", "switching": "Never", "coverage": "Hedge"}}
    plays, defenses = playcalling.pick_plays(team), playcalling.pick_defenses(team)
    assert sum(p["set"] == "Horns" for p, _ in plays) >= 3 and any(p["set"] == "Against a zone" for p, _ in plays)
    assert len({p["set"] for p, _ in plays}) >= 3 and defenses[0][0]["name"] == "Man, hard hedge" and len(defenses) == 4
    mine = {**library.play("Horns roll"), "first": None}
    chosen = dict((p["name"], p) for p, _ in playcalling.pick_plays(team, [mine], only_own=True))
    assert chosen == {"Horns roll": mine}

    them = team_factory(name="THEM")
    team.coach = {**team.coach, "calling": "advanced", "plays": [p for p, _ in plays], "defenses": [d for d, _ in defenses],
                  "sheet": {"calls": {p["name"]: w for p, w in plays}, "looks": {d["name"]: w for d, w in defenses}}}
    plan, why = scouting.suggest(team, them, "deep")
    assert set(plan["scheme"]) == {"calls", "looks"} and why
    scouting.check_plan({**plan, "players": {}, "attack": None}, set(), set(), [p["name"] for p, _ in plays], [d["name"] for d, _ in defenses], True)
    known = scouting.known_scheme(team)  # and a good coach on the other side knows what he will see
    assert known["defense"] == "Man" and known["coverage"] == "Hedge" and known["play"] == plays[0][0]["name"]
    assert scouting.suggest(them, team, "deep", known)[0]["scheme"]["play"] == scouting.BEATS["Hedge"]
