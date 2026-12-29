"""Three computer rating systems that look at the same games differently.

results   Wins, losses and strength of schedule, nothing else (Colley's method). A one-point
          win and a blowout count the same. 50 is average, and the best teams end up around 100.
victory   Strength of victory: who you beat and by how much. Every game is worth the
          opponent's rating plus credit for the margin. Winning at all matters most and extra
          points count for less and less, so running up the score hardly helps. In points.
power     Projected strength: how many points better than an average team this team should be
          in its next game on a neutral floor. Starts from the roster's talent and moves to
          pace-adjusted margins against the schedule as games are played.

The last two allow for home court. All are relative to the country, so a rating can move
when a team is idle because its opponents played.
"""
import math

HOME_EDGE = 3.0        # points
GHOST_GAMES = 2        # victory: games against an average team mixed in, so 3-0 isn't everything
WIN_CREDIT, MARGIN_CREDIT, MARGIN_SCALE = 5.0, 12.0, 11.0
POINTS_PER_OVR = 3.2   # power: points per point of rotation talent
PRIOR_GAMES = 6        # power: how many games the roster's talent counts as
AVERAGE_PACE = 68.0
ITERATIONS = 60

SYSTEMS = [
    {"id": "results", "name": "Results", "about": "Wins, losses and strength of schedule only. Margin doesn't count."},
    {"id": "victory", "name": "Strength of Victory", "about": "Who you beat and by how much, with less and less credit "
                                                              "for running up the score."},
    {"id": "power", "name": "Projected Power", "about": "Points better than an average team in the next game. Starts from "
                                                        "roster talent, then follows pace-adjusted margins."},
]


def _solve(base, games, weight):
    """Fixed point of r[t] = (base[t] + sum over games of (value + r[opponent])) / weight[t]."""
    fixed = {t: base[t] + sum(v for _, v in games[t]) for t in base}
    r = {t: fixed[t] / weight[t] for t in base}
    for _ in range(ITERATIONS):
        new = {t: (fixed[t] + sum(r[o] for o, _ in games[t])) / weight[t] for t in base}
        change = max(abs(new[t] - r[t]) for t in base)
        r = new
        if change < 0.002:
            break
    return r


def victory_credit(margin):
    """Points for winning (or losing) by this much."""
    if not margin:
        return 0.0
    return math.copysign(WIN_CREDIT + MARGIN_CREDIT * (1 - math.exp(-abs(margin) / MARGIN_SCALE)), margin)


def roster_power(season):
    """{team: points better than average}, from the ratings of the players who will play."""
    talent = {t: sum(p.ovr * p.minutes for p in team.roster) / max(1e-9, sum(p.minutes for p in team.roster))
              for t, team in season.teams.items()}
    mean = sum(talent.values()) / len(talent)
    opponents = getattr(season, "opponents", None)  # difficulty settings, in a career
    power = opponents.power if opponents else lambda t: 0.0
    return {t: POINTS_PER_OVR * (v - mean) + power(t) for t, v in talent.items()}


def _centered(r):
    mean = sum(r.values()) / len(r)
    return {t: round(v - mean, 2) for t, v in r.items()}


def compute(season):
    """{"results": {team: rating}, "victory": ..., "power": ..., "sos": ...}"""
    teams = list(season.teams)
    results, victory, power = ({t: [] for t in teams} for _ in range(3))
    wins = dict.fromkeys(teams, 0.0)
    for g in season.games:
        h, a = g["home"], g["away"]
        margin = g["home_score"] - g["away_score"]
        wins[h if margin > 0 else a] += 1
        edge = 0.0 if g["neutral_site"] else HOME_EDGE
        neutral = margin - edge
        # Winning still has to count as winning, even by less than home court is worth
        credit = victory_credit(max(neutral, 0.5) if margin > 0 else min(neutral, -0.5))
        pace = margin * AVERAGE_PACE / max(1, g["possessions"]) - edge
        for t, o, s in ((h, a, 1), (a, h, -1)):
            results[t].append((o, 0.0))
            victory[t].append((o, s * credit))
            power[t].append((o, s * pace))

    n = {t: len(results[t]) for t in teams}
    colley = _solve({t: 1 + wins[t] - n[t] / 2 for t in teams}, results, {t: 2 + n[t] for t in teams})
    sov = _solve(dict.fromkeys(teams, 0.0), victory, {t: GHOST_GAMES + n[t] for t in teams})
    prior = roster_power(season)
    pwr = _solve({t: PRIOR_GAMES * prior[t] for t in teams}, power, {t: PRIOR_GAMES + n[t] for t in teams})
    pwr = _centered(pwr)
    return {
        "results": {t: round(100 * v, 1) for t, v in colley.items()},
        "victory": _centered(sov), "power": pwr,
        "sos": {t: round(sum(pwr[o] for o, _ in power[t]) / n[t], 2) if n[t] else 0.0 for t in teams},
    }


def ranks(rating):
    """{team: 1 = best}. Ties are broken by team id so the order is stable."""
    return {t: i for i, t in enumerate(sorted(rating, key=lambda t: (-rating[t], t)), start=1)}
