"""Early-season events and the calendar."""
import random
from collections import Counter, defaultdict
from datetime import date

import pytest

from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.career import Career
from basketball_sim.simulation.league import events as ev
from basketball_sim.simulation.league.schedule import build_schedule
from basketball_sim.simulation.league.tiers import team_tiers
from tests.conftest import MINI_SEASON

OLD_GUARD = {"durham", "lawrence", "lexington", "lansing_state"}
LEVEL = {"power": 70, "high_major": 55, "mid_major": 40, "low_major": 30}


@pytest.fixture(scope="module", params=["2025", "2027"])
def full(request, settings):
    """The real league's schedule, in years that start on different weekdays."""
    cfg, membership = dl.load_cbb_season("2025-26"), dl.load_cbb_season_conferences("2025-26")
    shift = int(request.param) - 2025
    cfg = {**cfg, **{k: f"{int(cfg[k][:4]) + shift}{cfg[k][4:]}" for k in ("start_date", "regular_season_end")}}
    tiers, rng = team_tiers(membership, settings), random.Random(3)
    strength = {t: LEVEL[tiers[t]] + rng.gauss(0, 8) for t in tiers}
    games = build_schedule(cfg, membership, strength, rng, tiers=tiers, nc_cfg=settings["nonconference_scheduling"], calendar=settings["calendar"])
    return cfg, membership, games


def play_events(games, rng):
    for g in games:
        if g.get("event"):
            assert g["home"] and g["away"]
            ev.advance(games, g, rng.choice([g["home"], g["away"]]), [70, 60])


def test_a_season_has_games_nearly_every_day(full):
    cfg, _, games = full
    assert 115 <= len({g["date"] for g in games}) <= 127
    assert min(g["date"] for g in games) == cfg["start_date"] and max(g["date"] for g in games) <= cfg["regular_season_end"]
    assert not {"12-24", "12-25", "12-26"} & {g["date"][5:] for g in games}
    assert [g["round"] for g in games] == sorted(g["round"] for g in games)


def test_nobody_plays_too_much_or_without_rest(full):
    cfg, membership, games = full
    conf = {t: c for c, m in membership.items() for t in m}
    games = [dict(g) for g in games]
    play_events(games, random.Random(1))
    days, met = defaultdict(list), Counter()
    for g in games:
        for t in (g["home"], g["away"]):
            days[t].append((date.fromisoformat(g["date"]), g.get("event")))
        if g["type"] == "non_conference":
            met[ev.pair(g["home"], g["away"])] += 1
            assert conf[g["home"]] != conf[g["away"]]
    assert max(met.values()) == 1
    counts = [len(d) for d in days.values()]
    assert max(counts) <= cfg["schedule"]["games_per_team"] <= 32 and sum(counts) / 365 > cfg["schedule"]["games_per_team"] - .2
    for played in days.values():
        played.sort(key=lambda d: d[0])
        for (a, e), (b, f) in zip(played, played[1:]):
            assert (b - a).days >= 2 or (e and e == f and (b - a).days == 1)
    assert len({g["game_id"] for g in games}) == len(games)


def test_who_plays_in_the_events(full, settings):
    _, membership, games = full
    conf = {t: c for c, m in membership.items() for t in m}
    first = defaultdict(set)
    for g in games:
        if g.get("event") and g["home"]:
            first[g["event"]] |= {g["home"], g["away"]}
    assert first["old_guard_classic"] == OLD_GUARD
    brackets = [e["id"] for e in settings["nonconference_scheduling"]["events"] if e["kind"] == "bracket"]
    assert all(len(first[e]) == 8 == len({conf[t] for t in first[e]}) for e in brackets)
    assert max(Counter(t for e in brackets for t in first[e]).values()) == 1
    assert max(Counter(t for teams in first.values() for t in teams).values()) == ev.MAX_EVENTS == 2
    assert first["shore_lakes_challenge"] == set(membership["acc"]) | set(membership["big_ten"])
    for e in brackets:
        assert Counter(g["event_round"] for g in games if g.get("event") == e)["First round"] == 4
        assert sum(g.get("event") == e for g in games) == 12


def test_some_conferences_start_in_december(full, settings):
    _, membership, games = full
    early = Counter(t for g in games if g["type"] == "conference" and g["date"][5:] < "12-27" and g["date"][5:7] == "12" for t in (g["home"], g["away"]))
    assert {early[t] for t in membership["big_ten"]} == {2} and {early[t] for t in membership["acc"]} == {1}
    assert not any(early[t] for t in membership["sec"])
    assert all(g["date"][5:7] not in ("10", "11") for g in games if g["type"] == "conference")


def test_invitations_follow_prestige(settings):
    events = settings["nonconference_scheduling"]["events"]
    strength = {f"t{i}": 200 - i for i in range(200)}
    tiers = {t: "power" if int(t[1:]) < 80 or t == "t199" else "low_major" for t in strength}
    count = [len(ev.invitations(events, strength, tiers, t)) for t in ("t0", "t35", "t70", "t198")]
    assert count == sorted(count, reverse=True) and count[0] == 7 and count[2] >= 2 and count[3] == 0
    assert ev.invitations(events, strength, tiers, "t199")  # every power program gets something


def career(isolated_data, conference="big_12", **kw):
    _, membership = isolated_data
    team = next(t for t in membership[conference] if t not in OLD_GUARD)
    return Career("Events", team, start_season=MINI_SEASON, seed=4, **kw)


def test_events_in_a_career(isolated_data):
    c = career(isolated_data)
    mine = [r for r in c.schedule_rows() if r["event"]]
    bracket = [r for r in mine if r["opponent"] == "TBD"]
    assert len(mine) == 4 and len(bracket) == 2  # a challenge, and a tournament whose later opponents are open
    while c.phase == "regular_season" and not any(r["event"] and r["result"] for r in c.schedule_rows()):
        c.play_until_next_game()
    c.sim_regular_season()
    rows = [r for r in c.schedule_rows() if r["event"] and r["result"]]
    assert len(rows) == 4 and any("place" in (r["round"] or "") or r["round"] == "Championship" for r in rows)
    assert all(len(c.season.records[t].games) <= 14 for t in c.season.teams)
    assert any(" wins the " in i["headline"] for col in c.media.columns for i in col["items"])


def test_the_old_guard_has_its_two_events(isolated_data, settings):
    names = OLD_GUARD & {t for m in isolated_data[1].values() for t in m}
    if not names:
        pytest.skip("not in the small league")
    c = Career("Old guard", min(names), start_season=MINI_SEASON, seed=4)
    page = c.next_schedule()["events"]
    assert len(page) == 2 and all(e["set"] for e in page) and len(page[0]["field"]) == 4
    assert len({r["event"] for r in c.schedule_rows() if r["event"]}) == 2
    with pytest.raises(ValueError):
        c.ask_for_game(next(t for t in page[0]["field"] if t != c.team_id), "A")


def test_answering_invitations(isolated_data):
    c = career(isolated_data)
    page = c.next_schedule()
    fixed, asked = [e for e in page["events"] if e["set"]], [e for e in page["events"] if not e["set"]]
    assert [e["kind"] for e in fixed] == ["challenge"] and len(asked) > 1 and all(c.team_id in e["field"] for e in asked)
    first, second = [e["id"] for e in asked if e["kind"] == "bracket"][:2]
    c.answer_invitation(first, True)
    now = {e["id"]: e for e in c.next_schedule()["events"]}
    assert now[first]["answer"] and now[second]["blocked"] and c.next_schedule()["room"] == page["room"] - 3
    with pytest.raises(ValueError):
        c.answer_invitation(second, True)
    with pytest.raises(ValueError):
        c.answer_invitation("nothing", True)
    assert all(e["blocked"] for e in now.values() if not e["set"] and not e["answer"])  # with the challenge that makes two
    other = next(t for t in now[first]["field"] if t != c.team_id)
    with pytest.raises(ValueError):
        c.ask_for_game(other, "A")
    c.answer_invitation(first, False)
    c.answer_invitation(second, True)
    c = Career.load(c.store)
    field = next(e["field"] for e in c.next_schedule()["events"] if e["id"] == second)
    c.sim_rest_of_season()
    c.begin_offseason()
    c.finish_offseason()
    found = {t for g in c.season.schedule if g.get("event") == second and g["home"] for t in (g["home"], g["away"])}
    assert found == set(field)
    assert c.next_events == {} and {r["event"] for r in c.schedule_rows() if r["event"]} >= {now[second]["name"]}


def test_old_saves_have_no_events_yet(isolated_data):
    c = career(isolated_data)
    for g in c.season.schedule:  # as they were
        for k in ("event", "event_name", "event_kind", "event_round", "key", "feeders"):
            g.pop(k, None)
    c.season.schedule = [g for g in c.season.schedule if g["home"]]
    c.season.round_ids = sorted({g["round"] for g in c.season.schedule})
    c.next_slate()
    c._fields = None
    c.settings.pop("calendar")
    c.settings["nonconference_scheduling"].pop("events")
    c.save()
    c = Career.load(c.store)
    assert c.next_schedule()["events"] and not any(r["event"] for r in c.schedule_rows())
    c.sim_rest_of_season()
    c.begin_offseason()
    c.finish_offseason()
    c.sim_regular_season()
    assert all(len(r.games) <= 14 for r in c.season.records.values())
