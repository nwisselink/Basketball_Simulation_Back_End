"""What is at stake in a conference tournament: how a win or a loss changes a team's chance to make the NCAA
Tournament, and its seed.

The rest of every conference tournament is played many times over with Projected Power, and the field is picked each time
the way the committee does it: a bid for every champion, the best SRS for the others, and the seeds by SRS.
"""
import math
import random

from basketball_sim.simulation.league.tournament import seed_lines

MISS = 14.5  # how far real margins are from the forecast, in points (also predict.js in the app)
WORLDS = 150  # times everything is played
LIKELY = 0.8  # the seeds shown cover this share of the cases


def _chance(gap):
    return 0.5 * (1 + math.erf(gap / MISS / math.sqrt(2)))


def _count(srs, played, team, other, margin):
    """One more game in both teams' SRS: the average of margins, each with the rating of the opponent."""
    a, b = srs[team], srs[other]
    srs[team] = (played[team] * a + margin + b) / (played[team] + 1)
    srs[other] = (played[other] * b - margin + a) / (played[other] + 1)


def _margin(rng, gap, wins=None):
    """Points a team wins by. wins: whether it has to win or lose, None: either."""
    for _ in range(60):
        m = rng.gauss(gap, MISS)
        if m and (wins is None or (m > 0) == wins):
            return m
    return 1.0 if wins else -1.0


def _play(games, left, power, played, srs, rng, team=None, script=()):
    """Play what is left of some brackets, and count it in srs. script: whether team wins its next games, in order.
    Returns ({last game of a bracket: winner}, the chance that the script happens)."""
    sides, script, chance, champions = {i: list(games[i]["teams"]) for i in left}, list(script), 1.0, {}
    for i in left:
        a, b = sides[i]
        if b == team:
            a, b = b, a
        gap, wins = power[a] - power[b], None
        if a == team and script:
            wins = script.pop(0)
            chance *= _chance(gap) if wins else 1 - _chance(gap)
        margin = _margin(rng, gap, wins)
        _count(srs, played, a, b, margin)
        winner, g = a if margin > 0 else b, games[i]
        if g["next"] is None:
            champions[i] = winner
        else:
            sides[g["next"]][g["slot"]] = winner
    return champions, chance


def _sum_up(cases):
    """cases: [(how likely, seed or None)]. Returns {"bid": chance of a bid, "seeds": [best, worst] or None}."""
    total = sum(w for w, _ in cases)
    seeds = sorted((s, w) for w, s in cases if s)
    bid = sum(w for _, w in seeds) / total if total else 0.0
    if not seeds:
        return {"bid": 0.0, "seeds": None}

    def reach(share):
        so_far, need = 0.0, share * sum(w for _, w in seeds)
        for s, w in seeds:
            so_far += w
            if so_far >= need:
                return s
        return seeds[-1][0]

    return {"bid": bid, "seeds": [reach((1 - LIKELY) / 2), reach((1 + LIKELY) / 2)]}


def outlook(season, team):
    """None unless the conference tournaments are on. Otherwise
    {"now": {"bid", "seeds"}, "next": {"round", "opponent"} or None, "win", "lose": the same as now after the next game,
     "finishes": [{"round": lost in, None: champion, "chance", "bid", "seeds"}]}."""
    if not season.conf_tourney or season.ncaa.get("seeds"):
        return None
    cached = season.__dict__.get("_stakes")
    if not cached or cached[:2] != (len(season.games), team):
        cached = season._stakes = (len(season.games), team, _outlook(season, team))
    return cached[2]


def _outlook(season, team):
    season.compute_srs()
    games, power = season.postseason_games, season.computer_ratings()["power"]
    played = {t: len(r.games) for t, r in season.records.items()}
    conf = season.team_conf[team]
    left = [i for i, g in enumerate(games) if g["winner"] is None]
    mine, others = [i for i in left if games[i]["conference"] == conf], [i for i in left if games[i]["conference"] != conf]
    path = [next((i for i in mine if team in games[i]["teams"]), None)]
    while path[-1] is not None:
        path.append(games[path[-1]]["next"])
    path.pop()

    decided = {c: t["champion"] for c, t in season.conf_tourney.items() if t["champion"]}
    size = season.ncaa_cfg["field_size"]
    finishes = [[True] * n + [False] * (n < len(path)) for n in range(len(path) + 1)] if path else [[]]
    cases = [[] for _ in finishes]
    for n in range(WORLDS):
        rng = random.Random(f"{season.seed}|{len(season.games)}|{n}")
        world = dict(season.srs)
        elsewhere, _ = _play(games, others, power, played, world, rng)
        here = rng.random()
        for script, found in zip(finishes, cases):
            srs = dict(world)
            champions, chance = _play(games, mine, power, played, srs, random.Random(here), team, script)
            autos = [*decided.values(), *elsewhere.values(), *champions.values()]
            taken = set(autos)
            pool = sorted((t for t in srs if t not in taken), key=lambda t: -srs[t])[:size - len(autos)]
            found.append((chance, seed_lines(autos, pool, srs).get(team)))
    everything = [x for found in cases for x in found]
    out = {"now": _sum_up(everything), "next": None, "win": None, "lose": None, "finishes": []}
    if path:
        g = games[path[0]]
        out["next"] = {"round": g["round"], "opponent": next((t for t in g["teams"] if t and t != team), None)}
        out["win"], out["lose"] = _sum_up([x for found in cases[1:] for x in found]), _sum_up(cases[0])
        out["finishes"] = [{"round": games[path[i]]["round"] if i < len(path) else None,
                            "chance": sum(w for w, _ in found) / WORLDS, **_sum_up(found)} for i, found in enumerate(cases)]
    return out
