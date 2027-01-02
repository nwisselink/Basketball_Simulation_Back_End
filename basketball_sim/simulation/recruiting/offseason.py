"""Between seasons: record stats, develop players, graduate / early entry,
update program prestige, recruit, and write next season's rosters."""
import copy

from basketball_sim.entities.player import PlayerGenerator
from basketball_sim.simulation.helpers import mean_rating, pick_position, position_for_height
from basketball_sim.simulation.league.tiers import team_tiers, tier_value
from basketball_sim.simulation.recruiting import recruiting, transfer_portal

NEXT_CLASS = {"FR": "SO", "SO": "JR", "JR": "SR", "SR": "GR", "GR": "GR"}
ROUND_ORDER = ["first_four", "r64", "r32", "s16", "e8", "f4", "final", "champion"]


# ---------------------------
# Prestige
# ---------------------------

def _clamp_prestige(value, cfg, tier=None, settings=None):
    floor = max(cfg["min"], tier_value(settings, "prestige_floor", tier, cfg["min"]))
    return round(max(floor, min(cfg["max"], value)), 1)


def initial_prestige(rosters, team_conf, conferences, cfg, tiers=None, settings=None):
    """tiers / settings (optional): program tiers set a prestige_floor."""
    c = cfg["initial_from_talent"]
    tiers = tiers or {}
    out = {}
    for t, roster in rosters.items():
        talent = roster.get("program_talent") or conferences[team_conf[t]]["talent_mean"]
        tier = tiers.get(t)
        # The tier edge is already in the talent; only the tier floor applies here.
        out[t] = _clamp_prestige(50 + (talent - c["center"]) * c["per_point"], cfg, tier, settings)
    return out


def ncaa_furthest_round(ncaa):
    best = {}

    def reach(team, rnd):
        if ROUND_ORDER.index(rnd) > ROUND_ORDER.index(best.get(team, "first_four")) or team not in best:
            best[team] = rnd

    for ff in ncaa.get("first_four", []):
        for t in ff["teams"]:
            reach(t, "first_four")
        reach(ff["winner"], "r64")
    for g in ncaa.get("games", []):
        for t in g["teams"]:
            reach(t, g["round"])
    if ncaa.get("champion"):
        reach(ncaa["champion"], "champion")
    return best


def update_prestige(prestige, season, cfg, tiers=None, settings=None):
    """Prestige moves toward this season's performance (SRS rank + NCAA run + tier bonus)."""
    tiers = tiers or {}
    ranked = sorted(season.teams, key=lambda t: -season.srs[t])
    n = len(ranked)
    furthest = ncaa_furthest_round(season.ncaa)
    bonus = cfg["ncaa_round_bonus"]
    new = {}
    for i, t in enumerate(ranked):
        tier = tiers.get(t)
        perf = 80 * (1 - i / n) + bonus.get(furthest.get(t), 0) + tier_value(settings, "prestige_bonus", tier)
        old = prestige.get(t, 50)
        val = cfg["carryover"] * old + (1 - cfg["carryover"]) * perf
        new[t] = _clamp_prestige(val, cfg, tier, settings)
    return new, furthest


# ---------------------------
# Players
# ---------------------------

def develop(player, class_progression, cfg, rng):
    """Ratings grow by class year, scaled by how far the player is from his potential."""
    ovr = mean_rating(player["ratings"])
    gap = (player.get("potential") or ovr) - ovr
    factor = max(0.0, min(1.25, gap / cfg["development_potential_scale"]))
    base = class_progression.get(player["class"], 0.5)
    for k, v in player["ratings"].items():
        gain = base * rng.uniform(0.5, 1.5) * factor + rng.gauss(0, cfg["development_noise"])
        player["ratings"][k] = round(max(1.0, min(99.0, v + gain)), 1)


def early_entry_prob(player, cfg):
    if player["class"] not in cfg["early_entry_classes"]:
        return 0.0
    ovr = mean_rating(player["ratings"])
    lo, hi = cfg["early_entry_min_ovr"], cfg["early_entry_full_ovr"]
    if ovr < lo:
        return 0.0
    return min(cfg["early_entry_max_prob"], cfg["early_entry_max_prob"] * (ovr - lo) / max(1e-9, hi - lo))


def season_line(totals, season_id, team):
    gp = int(totals.get("GP", 0))
    per = (lambda k: round(totals.get(k, 0) / gp, 1)) if gp else (lambda k: 0.0)
    return {"season": season_id, "team": team, "gp": gp, "min": per("MIN"), "pts": per("PTS"),
            "reb": per("REB"), "ast": per("AST"), "stl": per("STL"), "blk": per("BLK")}


# ---------------------------
# Main entry
# ---------------------------

def run_offseason(season, next_season_id, next_membership, prestige, settings, rng):
    """
    season: a finished CBBSeason. next_membership: conference -> teams for next season.
    Returns (rosters_next, reports, new_prestige) where reports has the keys
    "offseason", "recruiting" and "transfer_portal".
    """
    state = begin_offseason(season, next_season_id, next_membership, prestige, settings, rng)
    return finish_offseason(state, rng)


def begin_offseason(season, next_season_id, next_membership, prestige, settings, rng,
                    pool=None, early_commits=None, stay=None, leave=None, grow=None, lists=None, user=None):
    """Phase 1: stats, departures, development, portal entries, recruit pool.
    Returns a state dict; a user can inspect state["pool"] / state["entrants"] and make
    offers before finish_offseason runs the recruiting decisions.
    pool / early_commits: the recruits and {recruit id: team id} commitments from
    in-season recruiting (coach mode). Committed recruits join their team right away and
    only the rest go on the board. Without them a new pool is generated here.
    stay: {player id: multiplier} on a player's chance to leave early or transfer (NIL deals).
    leave: {player id: chance} to go pro, instead of early_entry_prob (the draft in coach mode).
    lists: {recruit id: schools he considered during the season}. user: the user's team.
    grow: function (player, team id, rng) that develops a returning player, instead of develop."""
    stay = stay or {}
    off_cfg = settings["offseason"]
    rec_cfg = settings["recruiting"]
    portal_cfg = settings.get("transfer_portal", {"enabled": False})
    roster_size = settings["roster_generation"]["roster_size"]
    class_prog = off_cfg["class_progression"]
    next_year = next_season_id.split("-")[0]
    gen = PlayerGenerator(seed=rng.random())

    tiers_next = team_tiers(next_membership, settings)
    tiers_now = {t: tiers_next.get(t) or team_tiers(season.membership, settings).get(t) for t in season.teams}
    new_prestige, furthest = update_prestige(prestige, season, settings["prestige"], tiers_now, settings)
    next_teams = [t for members in next_membership.values() for t in members]

    graduated, declared, entrants = [], [], []
    rosters_next = {}
    for t in next_teams:
        old = season.rosters.get(t)
        if old is None:
            continue  # new D1 program: CBBSeason generates its roster
        roster = copy.deepcopy(old)
        roster["season"] = next_season_id
        roster.pop("rotation", None)  # custom rotations refer to last year's players
        coach = roster.setdefault("coach", {}).setdefault("tendencies", {})
        coach.setdefault("recruiting", round(min(1.0, max(0.0, rng.gauss(0.5, 0.15))), 2))

        rotation_avg = transfer_portal.rotation_average(roster["players"])
        team_state = season.teams_meta[t]["location"]["state"]
        keep = []
        for p in roster["players"]:
            totals = season.player_totals.get(p["id"], {})
            p.setdefault("stats_history", []).append(season_line(totals, season.season, t))
            name = f"{p['first_name']} {p['last_name']}"
            ovr = round(mean_rating(p["ratings"]), 1)
            p["eligibility_remaining"] = p.get("eligibility_remaining", 1) - 1
            if p["eligibility_remaining"] <= 0:
                graduated.append({"id": p["id"], "name": name, "team": t, "ovr": ovr, "class": p["class"]})
                continue
            pro = early_entry_prob(p, off_cfg) if leave is None else leave.get(p["id"], 0.0)
            if rng.random() < pro * stay.get(p["id"], 1.0):
                declared.append({"id": p["id"], "name": name, "team": t, "ovr": ovr, "class": p["class"]})
                continue
            # Portal decision uses the class he just finished and last season's minutes
            enter, reason = False, None
            if portal_cfg.get("enabled"):
                gp = totals.get("GP", 0)
                mpg = totals.get("MIN", 0) / gp if gp else 0.0
                prob, reason = transfer_portal.entry_probability(
                    p, mpg, rotation_avg, prestige.get(t, 50), portal_cfg)
                enter = rng.random() < prob * stay.get(p["id"], 1.0)
            if grow:
                grow(p, t, rng)
            else:
                develop(p, class_prog, off_cfg, rng)
            p["class"] = NEXT_CLASS[p["class"]]
            if enter:
                entrants.append(transfer_portal.mark_entrant(p, t, team_state, reason))
            else:
                keep.append(p)
        roster["players"] = keep
        rosters_next[t] = roster

    # ---- Recruiting
    teams_meta = season.teams_meta
    early_commits = {rid: t for rid, t in (early_commits or {}).items() if t in rosters_next}
    for r in pool or []:
        if r["id"] in early_commits:
            rosters_next[early_commits[r["id"]]]["players"].append(r)
    schools = {}
    for t, roster in rosters_next.items():
        schools[t] = {
            "id": t,
            "prestige": new_prestige.get(t, 50),
            "state": teams_meta[t]["location"]["state"],
            "coach_recruiting": roster["coach"]["tendencies"].get("recruiting", 0.5),
            "tier": tiers_next.get(t),
            "tier_bonus": tier_value(settings, "recruiting_bonus", tiers_next.get(t)),
            "needs": recruiting.team_needs(roster["players"], roster_size, rec_cfg["position_targets"],
                                           rec_cfg.get("position_minimums"),
                                           center=tiers_next.get(t) in rec_cfg["starting_center"]["tiers"]),
        }
    if pool is None:
        open_spots = sum(s["needs"]["open"] for s in schools.values())
        pool_size = int(open_spots * (1 + rec_cfg["pool_surplus"]))
        home_states = [m["location"]["state"] for m in teams_meta.values()]
        pool = recruiting.generate_pool(pool_size, next_year, gen, rec_cfg, home_states)

    # One board: high school recruits and portal players, best first
    uncommitted = [r for r in pool if r["id"] not in early_commits]
    board = sorted(uncommitted + entrants, key=lambda r: -recruiting.prospect_value(r))
    considered = recruiting.find_lists(board, schools, rec_cfg, portal_cfg.get("playing_time_weight_multiplier", 1.0),
                                       lists, user)
    return {
        "lists": considered,
        "from_season": season.season, "next_season": next_season_id, "next_year": next_year,
        "teams_meta": teams_meta, "settings": settings, "gen": gen,
        "prestige_before": prestige, "prestige": new_prestige, "furthest": furthest,
        "graduated": graduated, "declared": declared, "entrants": entrants,
        "rosters_next": rosters_next, "schools": schools, "pool": pool, "board": board,
        "early_commits": early_commits,
    }


def finish_offseason(state, rng, offers=None, controlled=None, bonuses=None, extra_points=None, flexible=()):
    """Phase 2: recruits and transfers choose schools, walk-ons fill the rest.
    offers: {team id: set of prospect ids} made by user-controlled teams.
    controlled: team ids that only sign prospects they offered.
    bonuses: {prospect id: {team id: points}} from in-season recruiting work.
    extra_points: function (team id, prospect) -> points, e.g. NIL offers.
    flexible: teams that may ignore the position minimums. Walk-ons still go where they are short.
    Returns (rosters_next, reports, new_prestige)."""
    settings = state["settings"]
    rec_cfg = settings["recruiting"]
    portal_cfg = settings.get("transfer_portal", {"enabled": False})
    roster_size = settings["roster_generation"]["roster_size"]
    next_season_id, next_year, gen = state["next_season"], state["next_year"], state["gen"]
    rosters_next, schools = state["rosters_next"], state["schools"]
    pool, board, entrants = state["pool"], state["board"], state["entrants"]
    graduated, declared = state["graduated"], state["declared"]
    new_prestige, furthest, prestige = state["prestige"], state["furthest"], state["prestige_before"]

    commits = recruiting.run_recruiting(
        board, schools, rec_cfg, rng,
        transfer_pt_multiplier=portal_cfg.get("playing_time_weight_multiplier", 1.0),
        offers=offers, controlled=controlled, bonuses=bonuses, extra_points=extra_points, flexible=flexible,
        lists=state.get("lists"))

    by_id = {r["id"]: r for r in board}
    for rid, t in commits.items():
        if t is not None:
            rosters_next[t]["players"].append(by_id[rid])
    commits = {**commits, **state.get("early_commits", {})}
    portal_moves = [{"id": p["id"], "name": f"{p['first_name']} {p['last_name']}",
                     "from": p["portal"]["from"], "to": commits.get(p["id"]),
                     "reason": p["portal"]["reason"], "class": p["class"],
                     "ovr": round(mean_rating(p["ratings"]), 1)} for p in entrants]
    transfer_ranks = transfer_portal.transfer_rankings(entrants, commits)
    for p in entrants:
        p.pop("portal", None)

    # Walk-ons fill anything left, first at the positions below their minimum
    walk_ons = {}
    for t, roster in rosters_next.items():
        k = 0
        while len(roster["players"]) < roster_size:
            k += 1
            positions = recruiting.count_positions(roster["players"], rec_cfg.get("position_minimums"))
            position = next(iter(positions["missing"]), None) or pick_position(gen.rng, rec_cfg.get("position_mix"))
            p = gen.create_college_player(rec_cfg["walk_on_talent"], "FR", spread=3.0, position=position)
            last, first = [x.strip() for x in p.name.split(",")]
            height = round(p.measurables["height"])
            wo = {
                "id": f"w{next_year}_{t}_{k}", "first_name": first, "last_name": last,
                "position": position_for_height(height), "class": "FR", "redshirt": False, "eligibility_remaining": 4,
                "measurables": {"height_in": height, "weight_lb": round(p.measurables["weight"])},
                "archetype": p.archetype, "ratings": p.ratings, "potential": p.potential,
                "recruiting": {"stars": None, "rank": None, "hometown": None, "transfer_from": None, "walk_on": True},
                "status": "active",
            }
            roster["players"].append(wo)
            walk_ons.setdefault(t, []).append(wo)

    # Jerseys and team strength summary
    for t, roster in rosters_next.items():
        used = {p.get("jersey") for p in roster["players"] if p.get("jersey") is not None}
        for p in roster["players"]:
            if p.get("jersey") is None:
                free = [n for n in list(range(0, 6)) + list(range(10, 35)) + list(range(40, 56)) if n not in used]
                p["jersey"] = rng.choice(free)
                used.add(p["jersey"])
        top9 = sorted((mean_rating(p["ratings"]) for p in roster["players"]), reverse=True)[:9]
        roster["program_talent"] = round(sum(top9) / len(top9), 1)
        roster["players"].sort(key=lambda p: -mean_rating(p["ratings"]))

    rankings = recruiting.class_rankings(pool, commits, walk_ons, rec_cfg)
    portal_report = {
        "schema": "cbb.transfer_portal/v1",
        "season": next_season_id,
        "entries": len(entrants),
        "signed": sum(1 for m in portal_moves if m["to"]),
        "unsigned": sum(1 for m in portal_moves if not m["to"]),
        "rankings": transfer_ranks,
        "players": sorted(portal_moves, key=lambda m: -m["ovr"]),
    }
    recruiting_report = {
        "schema": "cbb.recruiting/v1",
        "season": next_season_id,
        "pool_size": len(pool),
        "class_rankings": rankings,
        "recruits": [
            {"id": r["id"], "name": f"{r['first_name']} {r['last_name']}", "rank": r["recruiting"]["rank"],
             "stars": r["recruiting"]["stars"], "position": r["position"], "hometown": r["recruiting"]["hometown"],
             "ovr": round(mean_rating(r["ratings"]), 1), "potential": r["potential"], "committed_to": commits[r["id"]]}
            for r in pool
        ],
    }
    report = {
        "schema": "cbb.offseason/v1",
        "from_season": state["from_season"],
        "to_season": next_season_id,
        "graduated": graduated,
        "early_entry": sorted(declared, key=lambda d: -d["ovr"]),
        "ncaa_furthest_round": furthest,
        "prestige_before": prestige,
        "prestige_after": new_prestige,
    }
    reports = {"offseason": report, "recruiting": recruiting_report, "transfer_portal": portal_report}
    return rosters_next, reports, new_prestige
