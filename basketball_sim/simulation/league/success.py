"""Starting rosters that follow how good each program really is right now.

Prestige is about history and conference talent about the neighbors. This moves a team's players
up or down together, so the roster is as strong as its recent results: the real scoring margins
in data/cbb/teams/current_success.json. It only touches the first season's rosters. After
that, programs rise and fall on their own.

Tuning: sim_settings.json -> roster_generation.current_success.
"""
from basketball_sim.simulation.helpers import mean_rating


def margins(data, season_weights):
    """{team id: real margin per 100 possessions}, a weighted average of the seasons it has."""
    seasons = list(zip(data.get("seasons", {}).values(), season_weights))
    out = {}
    for t in {t for values, _ in seasons for t in values}:
        have = [(values[t], w) for values, w in seasons if t in values and w > 0]
        if have:
            out[t] = sum(v * w for v, w in have) / sum(w for _, w in have)
    return out


def roster_level(roster, minutes):
    """Average rating of a roster, weighted by the minutes its best players would get."""
    ovrs = sorted((mean_rating(p["ratings"]) for p in roster["players"]), reverse=True)
    pairs = list(zip(ovrs, minutes))
    return sum(o * m for o, m in pairs) / sum(m for _, m in pairs)


def apply_current_success(rosters, data, cfg, weight=None, only=None):
    """Move rosters toward the strength of their real results. The league average stays put.
    cfg: settings["roster_generation"]. weight: 0 to 1, None for the settings file.
    only: team ids to change (default all); the others still count for the average."""
    c = cfg.get("current_success") or {}
    weight = c.get("weight", 0.0) if weight is None else weight
    if not 0 <= weight <= 1:
        raise ValueError("current_success must be between 0 and 1")
    real = {t: m for t, m in margins(data, c.get("season_weights", [])).items() if t in rosters}
    if not weight or not real:
        return
    levels = {t: roster_level(rosters[t], cfg["rotation_minutes"]) for t in real}
    level, margin = sum(levels.values()) / len(real), sum(real.values()) / len(real)
    for t in real if only is None else set(real) & set(only):
        target = level + (real[t] - margin) / c["margin_per_rating"]
        shift = weight * (target - levels[t])
        for p in rosters[t]["players"]:
            p["ratings"] = {k: round(max(1.0, min(99.0, v + shift)), 1) for k, v in p["ratings"].items()}
            if p.get("potential"):
                p["potential"] = round(max(mean_rating(p["ratings"]), min(99.0, p["potential"] + shift)), 1)
        if rosters[t].get("program_talent"):
            rosters[t]["program_talent"] = round(rosters[t]["program_talent"] + shift, 1)
