import copy
import random
import statistics

import pytest

from basketball_sim.entities.player import PlayerGenerator
from basketball_sim.simulation.helpers import mean_rating
from basketball_sim.simulation.recruiting import interest, recruiting


@pytest.fixture
def rec_cfg(settings):
    return copy.deepcopy(settings["recruiting"])


@pytest.fixture
def pool(rec_cfg):
    states = ["NC", "TX", "CA", "NY", "OH"]
    return recruiting.generate_pool(400, "2030", PlayerGenerator(seed=11), rec_cfg, states)


def make_schools(n, open_spots=4, prestige=None, state="KS"):
    return {
        f"s{i}": {
            "prestige": prestige[i] if prestige else 50,
            "state": state,
            "coach_recruiting": 0.5,
            "needs": {"open": open_spots, "groups": {"G": 3, "F": 3, "C": 3},
                      "short": {"G": True, "F": True, "C": True}, "ninth_man": 55.0},
        }
        for i in range(n)
    }


@pytest.mark.parametrize("rank,stars", [(1, 5), (25, 5), (26, 4), (150, 4), (151, 3), (700, 3), (701, 2)])
def test_stars_for_rank(rank, stars, rec_cfg):
    assert recruiting.stars_for_rank(rank, rec_cfg["star_cutoffs"]) == stars


def test_pool_is_ranked_and_starred(pool, rec_cfg):
    assert len(pool) == 400
    assert [r["recruiting"]["rank"] for r in pool] == list(range(1, 401))
    assert len({r["id"] for r in pool}) == 400
    stars = [r["recruiting"]["stars"] for r in pool]
    assert stars.count(5) == 25 and stars.count(4) == 125
    assert all(r["class"] == "FR" and r["eligibility_remaining"] == 4 for r in pool)
    values = [recruiting.prospect_value(r) for r in pool]
    assert values == sorted(values, reverse=True)


def test_five_stars_are_better_than_two_stars(rec_cfg):
    big = recruiting.generate_pool(900, "2030", PlayerGenerator(seed=12), rec_cfg, ["TX"])
    avg = lambda s: statistics.mean(mean_rating(r["ratings"]) for r in big if r["recruiting"]["stars"] == s)
    assert avg(5) > avg(2) + 5


def test_team_needs(player_factory):
    roster = [{"position": p, "ratings": {"a": 60.0 + i}} for i, p in enumerate(["PG", "SG", "SF", "PF", "C"] * 2)]
    needs = recruiting.team_needs(roster, 13, {"G": 5, "F": 5, "C": 3})
    assert needs["open"] == 3
    assert needs["groups"] == {"G": 4, "F": 4, "C": 2}
    assert needs["short"] == {"G": True, "F": True, "C": True}
    assert needs["ninth_man"] == pytest.approx(61.0)


def test_signings_never_exceed_open_spots(pool, rec_cfg):
    schools = make_schools(50, open_spots=3)
    commits = recruiting.run_recruiting(pool, schools, rec_cfg, random.Random(1))
    signed = [t for t in commits.values() if t]
    assert len(signed) == 150
    assert max(signed.count(s) for s in schools) <= 3
    assert all(s["needs"]["open"] == 0 for s in schools.values())
    assert sum(1 for t in commits.values() if t is None) == 250


def test_prestige_attracts_better_recruits(pool, rec_cfg):
    prestige = [95] * 10 + [15] * 40
    schools = make_schools(50, open_spots=3, prestige=prestige)
    commits = recruiting.run_recruiting(pool, schools, rec_cfg, random.Random(2))
    by_id = {r["id"]: r for r in pool}
    rank = lambda group: statistics.mean(by_id[r]["recruiting"]["rank"] for r, t in commits.items()
                                         if t in group)
    elite = {f"s{i}" for i in range(10)}
    rest = {f"s{i}" for i in range(10, 50)}
    assert rank(elite) < rank(rest) / 2


def test_shortlist_of_one_without_noise_is_deterministic(pool, rec_cfg):
    rec_cfg["shortlist_size"] = 1
    rec_cfg["decision_randomness"] = 0.0
    prestige = [10 + i for i in range(20)]
    schools = make_schools(20, open_spots=2, prestige=prestige)
    commits = recruiting.run_recruiting(pool[:2], schools, rec_cfg, random.Random(3))
    assert set(commits.values()) == {"s19"}


def test_home_state_pulls_recruits(rec_cfg):
    gen = PlayerGenerator(seed=13)
    texans = recruiting.generate_pool(200, "2030", gen, rec_cfg, ["TX"])
    schools = make_schools(20, open_spots=10)
    schools["s0"]["state"] = "TX"
    commits = recruiting.run_recruiting(texans, schools, rec_cfg, random.Random(4))
    counts = {s: list(commits.values()).count(s) for s in schools}
    assert counts["s0"] == 10


def test_transfers_never_return_to_origin(pool, rec_cfg):
    transfers = [dict(r, portal={"from": "s0", "reason": "playing_time"}) for r in pool[:30]]
    schools = make_schools(5, open_spots=10, prestige=[99, 10, 10, 10, 10])
    commits = recruiting.run_recruiting(transfers, schools, rec_cfg, random.Random(5))
    assert "s0" not in commits.values()


def test_class_rankings_sorted(pool, rec_cfg):
    schools = make_schools(40, open_spots=4, prestige=[i * 2 for i in range(40)])
    commits = recruiting.run_recruiting(pool, schools, rec_cfg, random.Random(6))
    ranks = recruiting.class_rankings(pool, commits, {}, rec_cfg)
    points = [c["points"] for c in ranks]
    assert points == sorted(points, reverse=True)
    assert [c["rank"] for c in ranks] == list(range(1, len(ranks) + 1))
    assert sum(len(c["commits"]) for c in ranks) == sum(1 for t in commits.values() if t)


def test_every_team_state_is_on_the_map():
    from basketball_sim.entities.data_loader import load_cbb_teams
    states = {t["location"]["state"] for t in load_cbb_teams()}
    assert states <= set(interest.STATE_CENTER)
    assert interest.closeness("NC", "NC") == 1 > interest.closeness("NC", "VA") > interest.closeness("NC", "TX") \
        > interest.closeness("NC", "CA") > 0


# ---------------------------
# What recruits want, and their lists
# ---------------------------

def test_recruits_differ_but_never_change_their_minds(pool, rec_cfg):
    likes = [interest.priorities(r, rec_cfg) for r in pool]
    assert likes == [interest.priorities(r, rec_cfg) for r in pool]
    assert len({max(x, key=x.get) for x in likes}) == len(interest.PRIORITIES)
    assert all(interest.cares_about(r, rec_cfg) for r in pool)


def test_lists_have_10_to_20_schools(pool, rec_cfg):
    schools = {t: dict(s, id=t) for t, s in make_schools(80, prestige=[20 + i for i in range(80)]).items()}
    lists = recruiting.find_lists(pool, schools, rec_cfg, keep={pool[0]["id"]: ["s0"]})
    sizes = {len(v) for v in lists.values()}
    assert min(sizes) >= 10 and max(sizes) <= 20 and len(sizes) > 5
    assert "s0" in lists[pool[0]["id"]]
    on = [sum(t in v for v in lists.values()) for t in ("s0", "s79")]
    assert 0 < on[0] < on[1] < len(pool)  # good programs are on more lists, not on all of them
    commits = recruiting.run_recruiting(pool[:60], schools, rec_cfg, random.Random(1), lists=lists)
    assert all(t in lists[pid] for pid, t in commits.items())


def test_recruit_opens_up_when_his_schools_are_full(pool, rec_cfg):
    schools = make_schools(30, open_spots=1)
    schools["s0"]["needs"]["open"] = 0
    pid = pool[0]["id"]
    assert recruiting.run_recruiting(pool[:1], schools, rec_cfg, random.Random(1), lists={pid: ["s0"]})[pid] not in (None, "s0")


# ---------------------------
# Position minimums
# ---------------------------

def test_last_scholarships_are_held_for_positions_of_need(rec_cfg):
    players = [{"position": p, "ratings": {"a": 60.0}} for p in ["SG"] * 3 + ["SF"] * 3 + ["PF"] * 2 + ["C"] * 2]
    needs = recruiting.team_needs(players, 13, rec_cfg["position_targets"], {p: 2 for p in ("PG", "SG", "SF", "PF", "C")})
    assert needs["missing"] == {"PG": 2} and needs["open"] == 3
    assert recruiting.has_room(needs, "C")
    recruiting.sign(needs, "C", rec_cfg)
    assert not recruiting.has_room(needs, "C") and recruiting.has_room(needs, "PG")
    recruiting.sign(needs, "PG", rec_cfg)
    recruiting.sign(needs, "PG", rec_cfg)
    assert not needs["missing"] and needs["open"] == 0


def test_assistants_pick_for_need_without_piling_up(rec_cfg):
    players = [{"position": p, "ratings": {"a": 60.0}} for p in ["PG"] + ["SG"] * 2 + ["SF"] * 2 + ["PF"] * 2 + ["C"] * 4]
    needs = recruiting.team_needs(players, 13, rec_cfg["position_targets"], rec_cfg["position_minimums"])
    board = [(5.0, 0.9, "PG", "pg1"), (4.9, 0.9, "PG", "pg2"), (6.0, 0.9, "C", "c1"), (4.8, 0.9, "SG", "sg1")]
    assert [c[3] for c in recruiting.pick_for_need(board, needs, 2, rec_cfg)] == ["pg1", "sg1"]


def test_pool_positions_follow_the_mix(rec_cfg):
    pool = recruiting.generate_pool(1500, "2030", PlayerGenerator(seed=3), rec_cfg, ["TX"])
    for position, share in rec_cfg["position_mix"].items():
        assert sum(r["position"] == position for r in pool) / 1500 == pytest.approx(share, abs=0.04)


def test_fill_positions(settings):
    from basketball_sim.simulation.league.cbb_rosters import fill_positions
    heights = {"SG": 76, "SF": 78, "C": 84}
    roster = {"players": [{"id": f"{p}{i}", "position": p, "measurables": {"height_in": h, "weight_lb": 200}}
                          for p, h in heights.items() for i in range(4)]}
    minimums = settings["recruiting"]["position_minimums"]
    assert fill_positions(roster, minimums) == 4
    counts = [p["position"] for p in roster["players"]]
    assert all(counts.count(p) >= 2 for p in ("PG", "SG", "SF", "PF", "C"))
    assert fill_positions(roster, minimums) == 0
