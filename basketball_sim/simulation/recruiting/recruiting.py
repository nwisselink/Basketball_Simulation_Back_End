"""High school recruiting: generate a recruit pool, then let each recruit choose a school.

Recruits decide in rank order (best first). Each one only considers 10 to 20 schools
(interest.py says which ones and how much he likes them). Of those that still have an open
scholarship he keeps his top few (his "offers"), then picks among them with random noise
(a softmax choice). If every school he considered is full, he opens up to the others.

Every program keeps enough open scholarships to reach position_minimums (has_room), so it
turns down a fourth center while it still needs a point guard.
    coach          head coach's recruiting skill
"""
import math

from basketball_sim.simulation.helpers import POSITIONS, mean_rating, missing_positions, pick_position, position_for_height
from basketball_sim.simulation.recruiting.interest import scorer, shortlist


def position_group(pos):
    return {"PG": "G", "SG": "G", "SF": "F", "PF": "F", "C": "C"}.get(pos, "F")


def stars_for_rank(rank, cutoffs):
    for stars in ("5", "4", "3"):
        if rank <= cutoffs[stars]:
            return int(stars)
    return 2


def prospect_value(p):
    """Scouting value used to order the recruiting board (recruits and transfers)."""
    ovr = mean_rating(p["ratings"])
    return 0.6 * ovr + 0.4 * (p.get("potential") or ovr)


def generate_pool(size, year, gen, cfg, home_states):
    """Recruits ranked best first. home_states: list to draw hometowns from (weighted by repeats)."""
    rng = gen.rng
    raw = []
    for _ in range(size):
        talent = rng.gauss(cfg["talent_mean"], cfg["talent_std"])
        p = gen.create_college_player(talent, "FR", spread=2.0, position=pick_position(rng, cfg.get("position_mix")))
        raw.append(p)
    # Scouts rank on a blend of current ability and potential. ranking_noise (optional)
    # makes them miss sometimes, so a player's ranking doesn't give away how good he is.
    noise = cfg.get("ranking_noise", 0.0)
    raw.sort(key=lambda p: -(prospect_value({"ratings": p.ratings, "potential": p.potential})
                             + (rng.gauss(0, noise) if noise else 0.0)))

    pool = []
    for rank, p in enumerate(raw, start=1):
        last, first = [x.strip() for x in p.name.split(",")]
        height = round(p.measurables["height"])
        state = rng.choice(home_states)
        pool.append({
            "id": f"r{year}_{rank:04d}",
            "first_name": first,
            "last_name": last,
            "position": position_for_height(height),
            "class": "FR",
            "redshirt": False,
            "eligibility_remaining": 4,
            "measurables": {"height_in": height, "weight_lb": round(p.measurables["weight"])},
            "archetype": p.archetype,
            "ratings": p.ratings,
            "potential": p.potential,
            "recruiting": {
                "stars": stars_for_rank(rank, cfg["star_cutoffs"]),
                "rank": rank,
                "hometown": state,
                "transfer_from": None,
            },
            "status": "active",
        })
    return pool


def team_needs(roster_players, roster_size, targets, minimums=None, center=False):
    """targets: {group: players wanted}. minimums: {position: fewest players}. center: this program wants a center who starts."""
    groups = {"G": 0, "F": 0, "C": 0}
    for p in roster_players:
        groups[position_group(p["position"])] += 1
    ovrs = sorted((mean_rating(p["ratings"]) for p in roster_players), reverse=True)
    ninth = ovrs[8] if len(ovrs) > 8 else (ovrs[-1] - 5 if ovrs else 40.0)
    best = [(mean_rating(p["ratings"]), p["position"]) for p in roster_players] if center else None
    return {
        "open": max(0, roster_size - len(roster_players)),
        "groups": groups,
        "short": {g: groups[g] < targets[g] for g in groups},
        "ninth_man": ninth,
        "players": best,
        "center_level": center_level(best),
        **count_positions(roster_players, minimums),
    }


def center_level(players):
    """How good a center has to be to start here: as good as the fifth best player. None if one already would,
    or if the program doesn't look for one. players: [(overall, position)] or None."""
    best = sorted(players or (), reverse=True)[:5]
    return best[-1][0] if best and all(position != "C" for _, position in best) else None


def count_positions(players, minimums):
    """The part of the needs that is about single positions."""
    positions = {p: 0 for p in POSITIONS}
    for p in players:
        positions[p["position"]] += 1
    return {"positions": positions, "missing": missing_positions(positions, minimums)}


def has_room(needs, position):
    """Is there a scholarship for this position, after holding some for the positions below their minimum?"""
    missing = needs.get("missing") or {}
    return needs["open"] > 0 and (position in missing or needs["open"] > sum(missing.values()))


def sign(needs, player, cfg, n=1):
    """Update a school's needs for a signee (n=-1: he is gone again)."""
    position = player["position"]
    if needs.get("players") is not None:
        line = (mean_rating(player["ratings"]), position)
        if n > 0:
            needs["players"].append(line)
        elif line in needs["players"]:
            needs["players"].remove(line)
        needs["center_level"] = center_level(needs["players"])
    group = position_group(position)
    needs["open"] -= n
    needs["groups"][group] += n
    needs["short"][group] = needs["groups"][group] < cfg["position_targets"][group]
    if "positions" in needs:
        needs["positions"][position] += n
        needs["missing"] = missing_positions(needs["positions"], cfg.get("position_minimums"))


def pick_for_need(candidates, needs, n, cfg):
    """The n recruits the assistants go after. candidates: [(worth, chance to sign, position, id)].
    Worth counts for more at positions of need. Each pick fills part of the need, so they
    don't chase four point guards for one opening."""
    weight, minimums = cfg["assistant_need"], cfg["position_minimums"]
    counts, groups = dict(needs["positions"]), dict(needs["groups"])

    def value(c):
        worth, _, position, _ = c
        if position == "C" and needs.get("center_level") is not None and not any(p[2] == "C" for p in picks):
            return worth * weight["minimum"]
        short = minimums[position] - counts[position]
        if short > 0:
            return worth * (1 + (weight["minimum"] - 1) * min(1.0, short))
        if short <= -2:
            return worth * weight["crowded"]
        group = position_group(position)
        return worth * (weight["thin"] if groups[group] < cfg["position_targets"][group] else 1.0)

    left, picks = [c for c in candidates if c[0] > 0], []
    while left and len(picks) < n:
        best = max(left, key=lambda c: (value(c), c[3]))
        left.remove(best)
        picks.append(best)
        counts[best[2]] += best[1]
        groups[position_group(best[2])] += best[1]
    return picks


def school_score(prospect, school, cfg, transfer_pt_multiplier=1.0):
    """How much a prospect likes one school (no luck, no offer bonus)."""
    return scorer(prospect, cfg, transfer_pt_multiplier)(school)


def interest_label(rank, cfg):
    if rank == 1:
        return "Favorite"
    if rank <= 3:
        return "Strong"
    return "In the mix" if rank <= cfg.get("shortlist_size", 6) else "Long shot"


def find_lists(board, schools, cfg, transfer_pt_multiplier=1.0, keep=None, always=None):
    """{prospect id: the schools he considers}, out of the ones with a scholarship for him.
    keep: {prospect id: schools that are on his list anyway}, e.g. from the season.
    always: a team (the user's) that recruits can consider with or without a scholarship."""
    out = {}
    for r in board:
        origin = r["portal"]["from"] if r.get("portal") else None
        score = scorer(r, cfg, transfer_pt_multiplier)
        scores = {t: score(s) for t, s in schools.items() if t != origin and (t == always or has_room(s["needs"], r["position"]))}
        out[r["id"]] = shortlist(r, scores, cfg, (keep or {}).get(r["id"], ()))
    return out


def run_recruiting(pool, schools, cfg, rng, transfer_pt_multiplier=1.0, offers=None, controlled=None,
                   bonuses=None, extra_points=None, flexible=(), lists=None):
    """
    pool: prospects in board order. A prospect with a "portal" key is a transfer:
    he skips the school he left and weighs playing time by transfer_pt_multiplier.
    schools: team id -> {"prestige", "state", "coach_recruiting", "needs" (from team_needs)}
    offers: {team id: set of prospect ids}. An offer adds cfg["offer_bonus"] to that
    school's score and always puts it on the prospect's shortlist.
    controlled: teams (e.g. the user's) that can only sign prospects they offered.
    bonuses: {prospect id: {team id: points}} added to a school's score, for the
    recruiting work done during the season (see season_recruiting).
    extra_points: function (team id, prospect) -> points, e.g. NIL offers.
    flexible: teams that may ignore the position minimums (a user who recruits himself).
    lists: {prospect id: the teams he considers}, see find_lists. None: every team.
    Mutates needs as players sign. Returns {prospect id: team id or None}.
    """
    temp = cfg["decision_randomness"]
    shortlist = cfg.get("shortlist_size", 6)
    offers = {t: set(ids) for t, ids in (offers or {}).items()}
    controlled = set(controlled or ())
    bonus = cfg.get("offer_bonus", 0.0)
    commits = {}

    for r in pool:
        origin = r["portal"]["from"] if r.get("portal") else None
        offered_by = {t for t, ids in offers.items() if r["id"] in ids}
        open_schools = [t for t, s in schools.items()
                        if (s["needs"]["open"] > 0 if t in flexible else has_room(s["needs"], r["position"]))
                        and t != origin
                        and (t not in controlled or t in offered_by)]
        if lists is not None:  # when all of them are full he opens up to everyone
            considered = set(lists.get(r["id"], ())) | offered_by
            open_schools = [t for t in open_schools if t in considered] or open_schools
        if not open_schools:
            commits[r["id"]] = None
            continue
        score_of = scorer(r, cfg, transfer_pt_multiplier)
        extra = (bonuses or {}).get(r["id"], {})

        scored = sorted(((score_of(schools[t]) + extra.get(t, 0.0)
                          + (extra_points(t, r) if extra_points else 0.0)
                          + (bonus if t in offered_by else 0.0), t) for t in open_schools), reverse=True)
        candidates = scored[:shortlist] + [x for x in scored[shortlist:] if x[1] in offered_by]

        best, best_score = None, -math.inf
        for score, t in candidates:
            # Gumbel noise turns argmax into a softmax draw
            score += temp * -math.log(-math.log(rng.random() or 1e-12))
            if score > best_score:
                best, best_score = t, score

        commits[r["id"]] = best
        sign(schools[best]["needs"], r, cfg)
    return commits


def class_rankings(pool, commits, walk_ons, cfg):
    pts = cfg["class_points"]
    classes = {}
    for r in pool:
        t = commits.get(r["id"])
        if t is None:
            continue
        c = classes.setdefault(t, {"team": t, "points": 0, "commits": []})
        stars = r["recruiting"]["stars"]
        c["points"] += pts[str(stars)]
        c["commits"].append({"id": r["id"], "name": f"{r['first_name']} {r['last_name']}",
                             "stars": stars, "rank": r["recruiting"]["rank"], "position": r["position"]})
    for t, players in walk_ons.items():
        c = classes.setdefault(t, {"team": t, "points": 0, "commits": []})
        for p in players:
            c["commits"].append({"id": p["id"], "name": f"{p['first_name']} {p['last_name']}",
                                 "stars": None, "rank": None, "position": p["position"], "walk_on": True})
    ranked = sorted(classes.values(), key=lambda c: -c["points"])
    for i, c in enumerate(ranked, start=1):
        c["rank"] = i
    return ranked
