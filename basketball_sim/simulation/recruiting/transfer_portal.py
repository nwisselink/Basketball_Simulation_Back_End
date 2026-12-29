"""Transfer portal.

Entering: after the season, each returning player may enter the portal.
    base_rate                     everyone
    + low_minutes_rate            averaged under low_minutes_mpg
    + move_up_rate                clearly better than his team's rotation at a
                                  low-prestige program (wants a bigger stage)
Landing: portal players join the high school recruits on one recruiting board
(see recruiting.run_recruiting). They cannot return to the school they left
and weigh playing time more. Anyone left unsigned leaves Division I.
"""

from basketball_sim.simulation.helpers import mean_rating


def rotation_average(players, size=8):
    ovrs = sorted((mean_rating(p["ratings"]) for p in players), reverse=True)[:size]
    return sum(ovrs) / len(ovrs) if ovrs else 0.0


def entry_probability(player, mpg, team_rotation_avg, prestige, cfg):
    """Returns (probability, reason). Uses the class the player just finished."""
    if player["class"] not in cfg["eligible_classes"]:
        return 0.0, None
    prob, reason = cfg["base_rate"], "fresh_start"
    if mpg < cfg["low_minutes_mpg"]:
        prob += cfg["low_minutes_rate"]
        reason = "playing_time"
    if (prestige <= cfg["move_up_max_prestige"]
            and mean_rating(player["ratings"]) - team_rotation_avg >= cfg["move_up_margin"]):
        prob += cfg["move_up_rate"]
        reason = "move_up"
    return min(cfg["max_rate"], prob), reason


def mark_entrant(player, origin, origin_state, reason):
    rec = player.setdefault("recruiting", {})
    if not rec.get("hometown"):
        rec["hometown"] = origin_state
    rec["transfer_from"] = origin
    rec.setdefault("transfers", []).append(origin)
    player["portal"] = {"from": origin, "reason": reason}
    return player


def transfer_rankings(entrants, commits):
    """Rank schools by the talent they added through the portal."""
    gains = {}
    for p in entrants:
        t = commits.get(p["id"])
        if t is None:
            continue
        g = gains.setdefault(t, {"team": t, "transfers": 0, "talent_added": 0.0, "players": []})
        ovr = mean_rating(p["ratings"])
        g["transfers"] += 1
        g["talent_added"] += max(0.0, ovr - 55)
        g["players"].append({"id": p["id"], "name": f"{p['first_name']} {p['last_name']}",
                             "from": p["portal"]["from"], "ovr": round(ovr, 1)})
    ranked = sorted(gains.values(), key=lambda g: -g["talent_added"])
    for i, g in enumerate(ranked, start=1):
        g["rank"] = i
        g["talent_added"] = round(g["talent_added"], 1)
    return ranked
