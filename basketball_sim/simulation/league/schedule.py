"""Builds a season schedule (format: data/cbb/templates/schedule.example.json)."""
from datetime import date, timedelta

from basketball_sim.simulation.league.tiers import tier_rank


def round_robin_rounds(team_ids, rng):
    """Circle method. Returns n-1 rounds (n padded to even); each round is a list of pairs."""
    t = list(team_ids)
    rng.shuffle(t)
    if len(t) % 2:
        t.append(None)
    n = len(t)
    rounds = []
    for _ in range(n - 1):
        pairs = [(t[i], t[n - 1 - i]) for i in range(n // 2)]
        rounds.append([(a, b) for a, b in pairs if a is not None and b is not None])
        t = [t[0], t[-1]] + t[1:-1]
    return rounds


def conference_rounds(members, games_target, rng):
    """Rounds of (home, away) pairs giving each team about games_target conference games."""
    real_n = len(members)
    single = round_robin_rounds(members, rng)
    games = min(games_target, 2 * (real_n - 1))
    out = []
    if games <= real_n - 1:
        chosen = single[:games]
        for r, pairs in enumerate(chosen):
            out.append([(a, b) if (r + i) % 2 == 0 else (b, a) for i, (a, b) in enumerate(pairs)])
        return out

    for r, pairs in enumerate(single):
        out.append([(a, b) if (r + i) % 2 == 0 else (b, a) for i, (a, b) in enumerate(pairs)])
    extra = games - (real_n - 1)
    # Full double round robin: repeat every round (odd sizes have one more round than
    # games per team because of the bye).
    rematch_rounds = single if extra >= real_n - 1 else single[:extra]
    for r, pairs in enumerate(rematch_rounds):  # rematches with home reversed
        out.append([(b, a) if (r + i) % 2 == 0 else (a, b) for i, (a, b) in enumerate(pairs)])
    return out


DEFAULT_NC = {"opponent_weights": {}, "higher_tier_hosts": 0.75, "same_tier_stronger_hosts": 0.75,
              "neutral_rate": 0.10, "neutral_rate_same_tier": 0.10}


def _site(a, b, talent, tiers, cfg, rng):
    """(home, away, neutral). A higher-tier school usually hosts (buy games)."""
    ra, rb = tier_rank(tiers.get(a)), tier_rank(tiers.get(b))
    if ra != rb:
        higher, lower = (a, b) if ra < rb else (b, a)
        host_p, neutral_p = cfg["higher_tier_hosts"], cfg["neutral_rate"]
    else:
        higher, lower = (a, b) if talent[a] >= talent[b] else (b, a)
        host_p, neutral_p = cfg["same_tier_stronger_hosts"], cfg["neutral_rate_same_tier"]
    home, away = (higher, lower) if rng.random() < host_p else (lower, higher)
    return home, away, rng.random() < neutral_p


def _greedy_rounds(need, team_conf, talent, rng, tiers, cfg, played, max_rounds, neutral_rate=None):
    weights = cfg["opponent_weights"]
    rounds = []
    for _ in range(max_rounds):
        avail = [t for t, n in need.items() if n > 0]
        if len(avail) < 2:
            break
        rng.shuffle(avail)
        # Teams with the most games left go first so they are not stranded.
        avail.sort(key=lambda t: -need[t])
        paired, pairs = set(), []
        for i, a in enumerate(avail):
            if a in paired:
                continue
            options = [b for b in avail[i + 1:]
                       if b not in paired and team_conf[a] != team_conf[b] and frozenset((a, b)) not in played]
            if not options:
                continue
            row = weights.get(tiers.get(a), {})
            w = [row.get(tiers.get(b), 1.0) for b in options]
            b = rng.choices(options, weights=w)[0] if any(w) else options[0]
            home, away, neutral = _site(a, b, talent, tiers, cfg, rng)
            if neutral_rate is not None:
                neutral = rng.random() < neutral_rate
            pairs.append((home, away, neutral))
            paired.update((a, b))
            played.add(frozenset((a, b)))
            need[a] -= 1
            need[b] -= 1
        if not pairs:
            break
        rounds.append(pairs)
    return rounds


def nonconference_rounds(needs, team_conf, talent, rng, max_rounds=40, tiers=None, cfg=None):
    """Greedy pairing of teams from different conferences until each has its quota.

    tiers: team id -> program tier; cfg: sim_settings nonconference_scheduling.
    1. Marquee games: power / high-major programs first play marquee_games[tier] games
       against each other (early-season tournaments, challenges; often neutral site).
    2. The rest: each team picks open opponents at random, weighted by
       opponent_weights[its tier][their tier], so big programs fill up with home games
       against mid and low majors (buy games)."""
    cfg = {**DEFAULT_NC, **(cfg or {})}
    tiers = tiers or {}
    need = dict(needs)
    played = set()
    rounds = []
    marquee = cfg.get("marquee_games") or {}
    if tiers and marquee:
        m_need = {t: min(need[t], marquee.get(tiers.get(t), 0)) for t in need}
        m_need = {t: n for t, n in m_need.items() if n > 0}
        before = dict(m_need)
        rounds = _greedy_rounds(m_need, team_conf, talent, rng, tiers, cfg, played, max_rounds,
                                neutral_rate=cfg.get("marquee_neutral_rate"))
        for t, n in before.items():
            need[t] -= n - m_need[t]
    rounds += _greedy_rounds(need, team_conf, talent, rng, tiers, cfg, played, max_rounds - len(rounds))
    return rounds


def build_schedule(season_cfg, membership, talent, rng, tiers=None, nc_cfg=None):
    """talent: team id -> program talent; tiers: team id -> program tier;
    nc_cfg: sim_settings nonconference_scheduling."""
    team_conf = {t: c for c, members in membership.items() for t in members}
    sched = season_cfg["schedule"]
    conf_target = sched["conference_games"]
    overrides = conf_target.get("overrides", {})

    conf_rounds = {c: conference_rounds(m, overrides.get(c, conf_target["default"]), rng)
                   for c, m in membership.items()}

    conf_games_per_team = {t: 0 for t in team_conf}
    for rounds in conf_rounds.values():
        for pairs in rounds:
            for h, a in pairs:
                conf_games_per_team[h] += 1
                conf_games_per_team[a] += 1

    needs = {t: max(0, sched["games_per_team"] - conf_games_per_team[t]) for t in team_conf}
    nc_rounds = nonconference_rounds(needs, team_conf, talent, rng, tiers=tiers, cfg=nc_cfg)

    # Conference rounds are played together: round k of every conference on the same date.
    max_conf_rounds = max(len(r) for r in conf_rounds.values())
    total_rounds = len(nc_rounds) + max_conf_rounds
    start = date.fromisoformat(season_cfg["start_date"])
    end = date.fromisoformat(season_cfg["regular_season_end"])
    step = (end - start).days / max(1, total_rounds - 1)

    def day(i):
        return (start + timedelta(days=round(i * step))).isoformat()

    games = []
    for r, pairs in enumerate(nc_rounds):
        for home, away, neutral in pairs:
            games.append({"game_id": f"{day(r)}_{away}_at_{home}", "date": day(r), "round": r,
                          "home": home, "away": away, "neutral_site": neutral, "type": "non_conference"})
    for k in range(max_conf_rounds):
        r = len(nc_rounds) + k
        for conf, rounds in conf_rounds.items():
            if k < len(rounds):
                for home, away in rounds[k]:
                    games.append({"game_id": f"{day(r)}_{away}_at_{home}", "date": day(r), "round": r,
                                  "home": home, "away": away, "neutral_site": False,
                                  "type": "conference", "conference": conf})
    return games
