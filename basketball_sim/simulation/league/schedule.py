"""Builds a season schedule (format: data/cbb/templates/schedule.example.json).

First who plays whom: conference games, the early-season events (events.py), games that were agreed on a year
ahead (slate.py) and the rest of the non-conference games. Then when: see _Calendar. Nearly every day from
opening night to the last Sunday has games, and a team rests at least a day between two of them, except in an
event. Some conferences play a few games in December (early_conference_games), the rest starts after Christmas.
"""
from collections import Counter
from datetime import date, timedelta

from basketball_sim.simulation.league import events as ev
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
    home, last = Counter(), {}  # more home than away games so far, and where the last one was

    def host(a, b):
        """Who has been on the road more plays at home, or else who was there last."""
        ka, kb = (home[a], last.get(a, 0)), (home[b], last.get(b, 0))
        h, v = (a, b) if ka < kb or (ka == kb and rng.random() < 0.5) else (b, a)
        home[h], home[v], last[h], last[v] = home[h] + 1, home[v] - 1, 1, -1
        return h, v

    out = [[host(a, b) for a, b in pairs] for pairs in single[:games]]
    if games > real_n - 1:
        # Full double round robin: repeat every round (odd sizes have one more round than
        # games per team because of the bye).
        extra = games - (real_n - 1)
        out += [[(v, h) for h, v in pairs] for pairs in out[:len(single) if extra >= real_n - 1 else extra]]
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


def _greedy_rounds(need, team_conf, talent, rng, tiers, cfg, played, max_rounds, neutral_rate=None,
                   ready=()):
    """ready: rounds with games that are already agreed on. They are taken from the list, and filled up."""
    weights = cfg["opponent_weights"]
    rounds = []
    for _ in range(max_rounds):
        avail = [t for t, n in need.items() if n > 0]
        if len(avail) < 2:
            break
        agreed = ready.pop(0) if ready else []
        rng.shuffle(avail)
        # Teams with the most games left go first so they are not stranded.
        avail.sort(key=lambda t: -need[t])
        paired, pairs = {t for h, a, _ in agreed for t in (h, a)}, list(agreed)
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


def nonconference_rounds(needs, team_conf, talent, rng, max_rounds=40, tiers=None, cfg=None, agreed=(),
                         avoid=(), marquee_done=None):
    """Greedy pairing of teams from different conferences until each has its quota.

    tiers: team id -> program tier; cfg: sim_settings nonconference_scheduling.
    1. Marquee games: power / high-major programs first play marquee_games[tier] games
       against each other (early-season tournaments, challenges; often neutral site).
    2. The rest: each team picks open opponents at random, weighted by
       opponent_weights[its tier][their tier], so big programs fill up with home games
       against mid and low majors (buy games).
    agreed: [(home, away, neutral)] games that are set already. They count toward the quotas.
    avoid: pairs that meet elsewhere. marquee_done: {team: marquee games it has elsewhere}."""
    cfg = {**DEFAULT_NC, **(cfg or {})}
    tiers = tiers or {}
    need = dict(needs)
    played = {frozenset((h, a)) for h, a, _ in agreed} | set(avoid)
    for t in (t for h, a, _ in agreed for t in (h, a)):
        need[t] -= 1
    ready = _rounds_of(agreed, rng) if agreed else []
    rounds = []
    marquee = cfg.get("marquee_games") or {}
    if tiers and marquee:
        have = Counter(t for h, a, _ in agreed if tiers.get(h) in marquee and tiers.get(a) in marquee for t in (h, a))
        have.update(marquee_done or {})
        m_need = {t: min(need[t], marquee.get(tiers.get(t), 0) - have[t]) for t in need}
        m_need = {t: n for t, n in m_need.items() if n > 0}
        before = dict(m_need)
        rounds = _greedy_rounds(m_need, team_conf, talent, rng, tiers, cfg, played, max_rounds,
                                neutral_rate=cfg.get("marquee_neutral_rate"), ready=ready)
        for t, n in before.items():
            need[t] -= n - m_need[t]
    rounds += _greedy_rounds(need, team_conf, talent, rng, tiers, cfg, played, max_rounds - len(rounds), ready=ready)
    return rounds + ready


def _rounds_of(games, rng):
    """Put games in rounds in which nobody plays twice."""
    rounds = []
    for game in rng.sample(games, len(games)):
        free = next((r for r in rounds if not r[1] & {game[0], game[1]}), None)
        if free is None:
            free = ([], set())
            rounds.append(free)
        free[0].append(game)
        free[1].update(game[:2])
    return [games for games, _ in rounds]


def nonconference_quotas(season_cfg, membership):
    """{team: how many games outside its conference it has room for}. Conference games come first and never move."""
    sched = season_cfg["schedule"]
    target = sched["conference_games"]
    return {t: max(0, sched["games_per_team"] - min(target.get("overrides", {}).get(c, target["default"]), 2 * (len(members) - 1)))
            for c, members in membership.items() for t in members}


DEFAULT_CALENDAR = {
    "holiday": ["12-24", "12-26"], "early_conference_games": {}, "opening_day": 4.0,
    "nonconference_days": [3, 4, 4, 2, 4, 5, 3], "conference_days": [1, 3, 4, 2, 1, 8, 2],
}
REST = 2  # days from one game to the next


class _Calendar:
    """Which days everybody plays."""

    def __init__(self, start, end, cfg, rng):
        self.cfg, self.rng, self.busy = {**DEFAULT_CALENDAR, **(cfg or {})}, rng, {}
        off = self.cfg["holiday"]
        self.days = [d for d in (start + timedelta(days=n) for n in range((end - start).days + 1))
                     if not off[0] <= d.isoformat()[5:] <= off[1]]
        self.start = start
        # Conferences start on the first Monday after the holiday
        monday = date(start.year, *map(int, off[1].split("-"))) + timedelta(days=1)
        self.conference_start = monday + timedelta(days=-monday.weekday() % 7)

    def gap(self, day, *teams):
        """Days to the nearest game of any of them."""
        n = day.toordinal()
        return min([abs(n - d) for t in teams for d in self.busy.get(t, ())], default=99)

    def book(self, day, *teams):
        for t in teams:
            self.busy.setdefault(t, set()).add(day.toordinal())

    def _pick(self, a, b, days, weight, room):
        """One of these days, or None: more likely a popular one, as far from their other games as a schedule this full allows."""
        free = [(d, gap) for d in days if (gap := self.gap(d, a, b)) >= REST]
        if not free:
            return None
        return self.rng.choices([d for d, _ in free], weights=[weight(d) * min(1.0, gap / room) ** 3 for d, gap in free])[0]

    def place(self, a, b, days, weight, room=REST):
        """Book a day for a game. If none of them works, the nearest day of the season does."""
        day = self._pick(a, b, days, weight, room)
        if day is None:
            others = sorted(self.days, key=lambda d: min(abs((d - x).days) for x in days))
            day = next((d for need in (REST, 1) for d in others if self.gap(d, a, b) >= need), None)
        if day is None:
            raise ValueError("The season is too short for this many games.")
        self.book(day, a, b)
        return day

    def _halves(self, first, last):
        """Half weeks, Monday to Thursday and Friday to Sunday: a conference plays one round in each."""
        out = {}
        for d in self.days:
            if first <= d <= last:
                out.setdefault(((d - first).days // 7, d.weekday() > 3), []).append(d)
        return [half for half in out.values() if len(half) > 1]

    def conference(self, conf, rounds):
        """Dates of a conference's rounds: [(day, home, away)]."""
        late = self._halves(self.conference_start, self.days[-1])
        december = ev.first_monday(self.start.isoformat()) + timedelta(days=28)
        early = self._halves(december, self.conference_start - timedelta(days=3))
        early = [h for h in early if h[0].weekday() > 3] + [h for h in early if h[0].weekday() <= 3][1:]  # weekends first
        if not late:
            late = self._halves(self.start, self.days[-1]) or [self.days]
        n = min(len(early), len(rounds), max(self.cfg["early_conference_games"].get(conf, 0), len(rounds) - len(late)))
        rest = len(rounds) - n
        when = sorted(early[:n]) + [late[round(k * (len(late) - 1) / max(1, rest - 1))] for k in range(rest)]
        popular = self.cfg["conference_days"]
        return [(self.place(h, a, days, lambda d: popular[d.weekday()]), h, a) for pairs, days in zip(rounds, when) for h, a in pairs]

    def nonconference(self, games):
        """Dates of the other games: [(day, home, away, neutral)]. The busiest teams choose first."""
        days = [d for d in self.days if d < self.conference_start] or self.days
        popular = self.cfg["nonconference_days"]
        count = Counter(t for h, a, _ in games for t in (h, a))
        for t in count:
            count[t] += sum(d <= days[-1].toordinal() for d in self.busy.get(t, ()))

        def weight(d):
            return popular[d.weekday()] * (self.cfg["opening_day"] if d == days[0] else 1)

        out = []
        for h, a, neutral in sorted(games, key=lambda g: -max(count[g[0]], count[g[1]])):
            room = max(REST, 0.8 * len(days) / max(count[h], count[a]))
            out.append((self.place(h, a, days, weight, room), h, a, neutral))
        return out


def build_schedule(season_cfg, membership, talent, rng, tiers=None, nc_cfg=None, agreed=(), strength=None, fields=None,
                   calendar=None):
    """talent: team id -> program talent; tiers: team id -> program tier;
    nc_cfg: sim_settings nonconference_scheduling; calendar: sim_settings calendar.
    agreed: [(home, away, neutral)] non-conference games that are set already (slate.py).
    strength: team id -> how big a name it is, for the events (default: talent). fields: {event id: [teams]}
    that are set already (default: events.plan())."""
    team_conf = {t: c for c, members in membership.items() for t in members}
    agreed = [(h, a, n) for h, a, n in agreed if h in team_conf and a in team_conf and team_conf[h] != team_conf[a]]
    sched = season_cfg["schedule"]
    conf_target = sched["conference_games"]
    conf_rounds = {c: conference_rounds(m, conf_target.get("overrides", {}).get(c, conf_target["default"]), rng)
                   for c, m in membership.items()}
    conf_count = Counter(t for rounds in conf_rounds.values() for pairs in rounds for p in pairs for t in p)
    most = min(sched["games_per_team"], sched.get("max_games_per_team", sched["games_per_team"]))
    needs = {t: max(0, most - conf_count[t]) for t in team_conf}

    events = (nc_cfg or {}).get("events") or []
    strength = strength or talent
    meet = {ev.pair(h, a) for h, a, _ in agreed}
    with_agreed = Counter(t for h, a, _ in agreed for t in (h, a))
    room = {t: needs[t] - with_agreed[t] for t in needs}
    if fields is None:
        fields = ev.plan(events, membership, strength, room, rng, taken=meet)
    fields = {e: f for e, f in fields.items() if all(t in team_conf for t in f)}
    playing = Counter(t for e in events for t in fields.get(e["id"], ()) for _ in range(ev.GAMES[e["kind"]]))
    event_games = ev.games(events, fields, membership, strength, season_cfg["start_date"],
                           {t: room[t] - playing[t] for t in room}, rng, taken=meet)
    challenges = [g for g in event_games if g["event_kind"] == ev.CHALLENGE]
    meet |= {ev.pair(g["home"], g["away"]) for g in challenges}
    meet |= ev.pairs(fields)
    playing.update(t for g in challenges for t in (g["home"], g["away"]))
    needs = {t: max(0, needs[t] - playing[t]) for t in needs}
    nc_games = [g for pairs in nonconference_rounds(needs, team_conf, talent, rng, tiers=tiers, cfg=nc_cfg, agreed=agreed,
                                                    avoid=meet, marquee_done=playing) for g in pairs]

    when = _Calendar(date.fromisoformat(season_cfg["start_date"]), date.fromisoformat(season_cfg["regular_season_end"]), calendar, rng)
    for e in events:
        for t in fields.get(e["id"], ()):
            for day in ev.days(e, season_cfg["start_date"]):
                when.book(day, t)
    for g in challenges:
        when.book(date.fromisoformat(g["date"]), g["home"], g["away"])

    games = [{**g, "type": "non_conference"} for g in event_games]
    for conf, rounds in conf_rounds.items():
        games += [{"date": day.isoformat(), "home": h, "away": a, "neutral_site": False, "type": "conference", "conference": conf}
                  for day, h, a in when.conference(conf, rounds)]
    games += [{"date": day.isoformat(), "home": h, "away": a, "neutral_site": neutral, "type": "non_conference"}
              for day, h, a, neutral in when.nonconference(nc_games)]
    games.sort(key=lambda g: g["date"])
    place = {d: i for i, d in enumerate(sorted({g["date"] for g in games}))}
    return [{"game_id": f"{g['date']}_{g['away']}_at_{g['home']}" if g["home"] else f"{g['date']}_{g['key']}", "round": place[g["date"]], **g}
            for g in games]
