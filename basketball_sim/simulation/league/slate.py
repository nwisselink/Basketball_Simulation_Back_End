"""Next season's non-conference games before the schedule comes out: what the other programs already have on
their schedules, and whether one of them wants to play you.

Conference games are never part of this. Every program has the room that its conference schedule leaves.
Tuning: sim_settings.json -> nonconference_scheduling.early.
"""
import random

from basketball_sim.simulation.league.schedule import nonconference_quotas, nonconference_rounds
from basketball_sim.simulation.league.tiers import tier_rank

SITES = ("H", "A", "N")  # for the one who asks: at home, away, neutral floor


def early_games(season_cfg, membership, talent, tiers, cfg, seed, without, reserved=None, avoid=()):
    """[(home, away, neutral)]: games between other programs that are agreed on a year ahead. Some programs are
    nearly done and others have hardly started. without: a team that makes its own schedule.
    reserved: {team: games kept free for events}. avoid: pairs that may meet in one."""
    rng = random.Random(seed)
    need = {t: max(0, n - (reserved or {}).get(t, 0)) for t, n in nonconference_quotas(season_cfg, membership).items()}
    need[without] = 0
    conf = {t: c for c, members in membership.items() for t in members}
    done = {t: rng.uniform(*cfg["early"]["done"]) for t in sorted(need)}
    rounds = nonconference_rounds(need, conf, talent, rng, tiers=tiers, cfg=cfg, avoid=avoid)
    return [g for pairs in rounds for g in pairs if rng.random() < (done[g[0]] * done[g[1]]) ** 0.5]


def opponents(games):
    """{team: [the teams it plays]}"""
    out = {}
    for home, away, _ in games:
        out.setdefault(home, []).append(away)
        out.setdefault(away, []).append(home)
    return out


def answer(them, us, site, theirs, room, tiers, power, cfg):
    """How likely a program says yes, and why: (chance, reasons).
    theirs: who it plays already. room: how many games it can have in all. site: one of SITES, for us."""
    early = cfg["early"]
    left = room - len(theirs)
    if left <= 0:
        return 0.0, ["Their schedule is full"]
    rank, mine = tier_rank(tiers.get(them)), tier_rank(tiers.get(us))
    kind = "bigger" if rank < mine else "smaller" if rank > mine else "peer"  # what they are, next to us
    chance, reasons = early["accept"][kind][site], []
    if kind == "bigger" and site != "A":
        reasons.append("Programs that size rarely leave home for a smaller one")
    if left >= early["open"] * room:
        reasons.append(f"They still need {left} games")
    else:
        chance *= 0.5 + 0.5 * left / (early["open"] * room)
        reasons.append(f"Only {left} open date{'s' if left > 1 else ''} left")
    # What they still need: a few tough games, and the rest at home against smaller programs
    easy = sum(tier_rank(tiers.get(t)) > rank for t in theirs)
    tough = sum(tier_rank(tiers.get(t)) < rank for t in theirs)
    even = len(theirs) - easy - tough
    have, most, what = {"bigger": (easy, early["most_easy"], "games against smaller programs"),
                        "smaller": (tough, early["most_tough"], "games against bigger programs"),
                        "peer": (even + tough, early["most_even"], "tough games")}[kind]
    if have >= most * room:
        chance *= early["enough"]
        reasons.append(f"They already have {have} {what}")
    if kind == "bigger" and power[us] > power[them] - early["danger"]:
        chance *= early["enough"]
        reasons.append("You're good enough to beat them, which they'd rather not risk")
    return min(early["most"], max(early["least"], chance)), reasons


def payment(host, guest, tiers, cfg):
    """What a bigger program pays a smaller one to come and play, in thousands of dollars."""
    steps = tier_rank(tiers.get(guest)) - tier_rank(tiers.get(host))
    return float(cfg["base"] + cfg["per_tier"] * steps) if steps > 0 else 0.0
