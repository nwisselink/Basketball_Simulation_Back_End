"""Program tiers: talent, recruiting, prestige and non-conference scheduling bias."""
import random
from collections import Counter

from basketball_sim.simulation.league.cbb_rosters import generate_all
from basketball_sim.simulation.league.schedule import nonconference_rounds
from basketball_sim.simulation.league.tiers import conference_tier, team_tiers, tier_rank, tier_value
from basketball_sim.simulation.recruiting import offseason, recruiting


def test_conference_tiers(settings):
    assert conference_tier("sec", settings) == "power"
    assert conference_tier("wcc", settings) == "high_major"
    assert conference_tier("mvc", settings) == "mid_major"
    assert conference_tier("swac", settings) == "low_major"
    assert team_tiers({"sec": ["a"], "swac": ["b"]}, settings) == {"a": "power", "b": "low_major"}
    assert tier_rank("power") < tier_rank("high_major") < tier_rank("mid_major") < tier_rank("low_major")


def test_tier_values_favor_big_programs(settings):
    for key in ("roster_talent_bonus", "recruiting_bonus", "prestige_bonus", "prestige_floor"):
        vals = [tier_value(settings, key, t) for t in ("power", "high_major", "mid_major", "low_major")]
        assert vals == sorted(vals, reverse=True), key
        assert vals[0] > vals[-1], key
    assert tier_value(None, "roster_talent_bonus", "power") == 0.0


def test_roster_generation_talent_bonus(settings):
    conferences = {"sec": {"talent_mean": 60.0}, "swac": {"talent_mean": 60.0}}
    teams = [{"id": f"t{i}", "name": f"T{i}"} for i in range(40)]
    membership = {"sec": [f"t{i}" for i in range(20)], "swac": [f"t{i}" for i in range(20, 40)]}
    rosters = generate_all(teams, membership, conferences, "2030-31", settings["roster_generation"],
                           seed=1, settings=settings)
    power = sum(rosters[f"t{i}"]["program_talent"] for i in range(20)) / 20
    low = sum(rosters[f"t{i}"]["program_talent"] for i in range(20, 40)) / 20
    assert power > low + 0.5


def test_recruiting_tier_bonus_in_school_score(settings):
    cfg = settings["recruiting"]
    prospect = {"id": "x", "position": "SF", "ratings": {"a": 60.0}, "recruiting": {"hometown": "OH"}}
    base = {"prestige": 50, "state": "TX", "coach_recruiting": 0.5,
            "needs": {"ninth_man": 60.0, "short": {"G": False, "F": False, "C": False}, "open": 2}}
    big = dict(base, tier_bonus=tier_value(settings, "recruiting_bonus", "power"))
    small = dict(base, tier_bonus=tier_value(settings, "recruiting_bonus", "low_major"))
    assert recruiting.school_score(prospect, big, cfg) > recruiting.school_score(prospect, base, cfg) \
        > recruiting.school_score(prospect, small, cfg)


def test_prestige_floor(settings):
    rosters = {"a": {"program_talent": 40.0}, "b": {"program_talent": 40.0}}
    pr = offseason.initial_prestige(rosters, {"a": "sec", "b": "swac"}, {}, settings["prestige"],
                                    {"a": "power", "b": "low_major"}, settings)
    assert pr["a"] == tier_value(settings, "prestige_floor", "power")
    assert pr["b"] == settings["prestige"]["min"]


def _league(n_per=10):
    confs = {"p1": "power", "p2": "power", "h1": "high_major", "m1": "mid_major", "m2": "mid_major",
             "l1": "low_major", "l2": "low_major", "l3": "low_major"}
    team_conf, tiers = {}, {}
    for c, tier in confs.items():
        for i in range(n_per):
            team_conf[f"{c}_{i}"] = c
            tiers[f"{c}_{i}"] = tier
    return team_conf, tiers


def test_nonconference_power_schedules_and_hosts_smaller_schools(settings):
    team_conf, tiers = _league()
    needs = {t: 11 for t in team_conf}
    talent = {t: 0 for t in team_conf}
    rounds = nonconference_rounds(needs, team_conf, talent, random.Random(3), tiers=tiers,
                                  cfg=settings["nonconference_scheduling"])
    opp, hosted, vs_lower, games = Counter(), 0, 0, Counter()
    for pairs in rounds:
        for home, away, neutral in pairs:
            games[home] += 1
            games[away] += 1
            for me, them in ((home, away), (away, home)):
                if tiers[me] == "power":
                    opp[tiers[them]] += 1
                    if tiers[them] in ("mid_major", "low_major"):
                        vs_lower += 1
                        hosted += me == home and not neutral
    total = sum(opp.values())
    assert (opp["mid_major"] + opp["low_major"]) / total > 0.5
    assert opp["power"] > 0  # marquee games
    assert hosted / vs_lower > 0.75
    assert min(games.values()) >= 10


def test_nonconference_without_tiers_still_fills(settings):
    team_conf, _ = _league(6)
    needs = {t: 8 for t in team_conf}
    rounds = nonconference_rounds(needs, team_conf, {t: 0 for t in team_conf}, random.Random(1))
    games = Counter(t for pairs in rounds for h, a, _ in pairs for t in (h, a))
    assert min(games.values()) >= 7
