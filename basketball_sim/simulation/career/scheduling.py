"""Next season's non-conference schedule: the user asks other programs for a game, and they say yes or no."""
import random

from basketball_sim.simulation.league import events, slate
from basketball_sim.simulation.league.league import next_season_id, next_season_start
from basketball_sim.simulation.league.schedule import nonconference_quotas
from basketball_sim.simulation.league.tiers import team_tiers

WHERE = {"H": "at home", "A": "on their floor", "N": "on a neutral floor"}


class SchedulingMixin:
    """Part of Career."""
    # Defaults for saves from before these existed
    next_games = None  # {team: {"site": one of slate.SITES, "pay": NIL money}}: next season's agreed games
    turned_down = None  # {team: site} who said no for next season
    guarantees = None  # {team: NIL money} what this season's games pay, in the budget already
    _slate = None  # [(home, away, neutral)] the other programs' agreed games
    next_events = None  # {event id: True or False}: the user's answers to next season's invitations
    _fields = None  # {event id: [teams]} next season's events, before the user's answers

    @property
    def _next_membership(self):
        nxt = next_season_id(self.season.season)
        return self.store.membership(nxt) if self.store.has(nxt, "conferences") else self.season.membership

    @property
    def _next_rooms(self):
        return nonconference_quotas(self.season.season_cfg, self._next_membership)

    # -----------------------
    # Early-season events (league/events.py)
    # -----------------------
    @property
    def _events(self):
        return self.settings["nonconference_scheduling"].get("events") or []

    def _plan_events(self, membership, games, seed):
        """Who is in which event, with the user only where his program always is. games: the ones that are agreed on."""
        conf = {t: c for c, members in membership.items() for t in members}
        room = nonconference_quotas(self.season.season_cfg, membership)
        for t in (t for h, a, _ in games for t in (h, a)):
            if t in room:
                room[t] -= 1
        return events.plan(self._events, membership, {t: self.prestige.get(t, 0) for t in conf}, room, random.Random(seed),
                           taken={events.pair(h, a) for h, a, _ in games}, without=self.team_id)

    def next_fields(self):
        if self._fields is None:
            self._fields = self._plan_events(self._next_membership, self._slate or [], f"{self.season.seed}|{self.season.season}|events")
        return self._fields

    def _join(self, event, fields, membership, others, met):
        """An event's field with the user in it. Teams he may meet in another event (met) make room for one of
        their conference, if one is free. others: [(home, away, neutral)] games between other programs."""
        conf = {t: c for c, members in membership.items() for t in members}
        field = events.join(fields[event["id"]], self.team_id, conf, self.prestige)
        plays, rooms = slate.opponents(others), nonconference_quotas(self.season.season_cfg, membership)
        reserved = events.reserved(self._events, fields, membership)
        for t in met & set(field) - {self.team_id}:
            rest = [x for x in field if x != t]
            free = [x for x in membership[conf[t]] if not any(x in f for f in fields.values()) and x not in met
                    and not set(plays.get(x, ())) & set(rest)
                    and rooms[x] - reserved[x] - len(plays.get(x, ())) >= events.GAMES[event["kind"]]]
            if free:
                field = [max(free, key=lambda x: (self.prestige.get(x, 0), x)) if x == t else x for x in field]
        return field

    def _answers(self, fields, membership, games, others, room, defaults=False):
        """The user's invitations: [{"event", "field" with the user in it, "answer": True, False or None, "blocked": why he can't say yes}].
        games: teams he plays already. others: games between other programs. room: games he can still add. defaults: the staff answers what he left open."""
        tiers, answers, rows = team_tiers(membership, self.settings), self.next_events or {}, []
        invited = [e for e in events.invitations(self._events, self.prestige, tiers, self.team_id) if e["id"] in fields]
        invited.sort(key=lambda e: answers.get(e["id"]) is not True)  # what he said yes to counts first
        conference = next(c for c, members in membership.items() if self.team_id in members)
        count = events.set_events(self._events, fields, conference, self.team_id)
        if count >= events.MAX_EVENTS:
            return []
        taken, met = {}, {t for f in fields.values() if self.team_id in f for t in f}
        for e in invited:
            field, answer = self._join(e, fields, membership, others, met), answers.get(e["id"])
            playing, n = next((t for t in field if t in games or t in met and t != self.team_id), None), events.GAMES[e["kind"]]
            blocked = (f"You're in the {taken[e['kind']]}" if e["kind"] in taken else
                       f"You're in {events.MAX_EVENTS} events already" if count >= events.MAX_EVENTS else
                       f"You already play {self.team_name_or_id(playing)}, who is in it" if playing in games else
                       f"You may meet {self.team_name_or_id(playing)} in another event" if playing else
                       "Your schedule is full" if room < n else None)
            if answer is None and defaults and not blocked:
                answer = True
            if answer and not blocked:
                taken[e["kind"]] = e["name"]
                room -= n
                count += 1
                met |= set(field)
            rows.append({"event": e, "field": field, "answer": answer and not blocked, "blocked": None if answer and not blocked else blocked})
        order = {e["id"]: i for i, e in enumerate(self._events)}
        return sorted(rows, key=lambda r: order[r["event"]["id"]])

    def _event_fields(self, agreed):
        """Everybody in this season's events, for its schedule. The staff takes the best invitation the user didn't answer."""
        season = self.season
        membership = season.membership
        fields = self._fields or self._plan_events(membership, agreed, f"{season.seed}|{season.season}|events")
        mine = {a if h == self.team_id else h for h, a, _ in agreed if self.team_id in (h, a)}
        others = [g for g in agreed if self.team_id not in g[:2]]
        room = nonconference_quotas(season.season_cfg, membership)[self.team_id] - len(mine) - events.reserved(
            self._events, fields, membership)[self.team_id]
        joined = {r["event"]["id"]: r["field"] for r in self._answers(fields, membership, mine, others, room, defaults=True) if r["answer"]}
        self.next_events, self._fields = {}, None
        return {**fields, **joined}

    def _my_events(self):
        """(rows of _answers(), {team: games next season's events take}, {team: event he may meet it in})."""
        membership, fields = self._next_membership, self.next_fields()
        reserved = events.reserved(self._events, fields, membership)
        games = self.next_games or {}
        rows = self._answers(fields, membership, games, self.next_slate(), self._next_rooms[self.team_id] - reserved[self.team_id] - len(games))
        mine = {r["event"]["id"]: r["field"] for r in rows if r["answer"]}
        mine.update({e: f for e, f in fields.items() if self.team_id in f})
        names = {e["id"]: e["name"] for e in self._events}
        reserved[self.team_id] += sum(events.GAMES[r["event"]["kind"]] for r in rows if r["answer"])
        return rows, reserved, {t: names[e] for e, f in mine.items() for t in f if t != self.team_id}

    def _next_event_rows(self, rows):
        """What the page shows: the events the program is in anyway ("set"), then the invitations."""
        start = next_season_start(self.season.season_cfg["start_date"])
        conf = self.season.team_conf[self.team_id]
        found = [(e, self.next_fields().get(e["id"], []), True, None, True) for e in
                 (events.always(self._events, self.team_id), events.challenge_of(self._events, conf)) if e]
        found += [(r["event"], r["field"], r["answer"], r["blocked"], False) for r in rows]
        return [{**{k: e.get(k) for k in ("id", "name", "kind", "about", "conferences")}, "games": events.GAMES[e["kind"]],
                 "dates": [d.isoformat() for d in events.days(e, start)], "field": field, "answer": answer, "blocked": blocked, "set": fixed}
                for e, field, answer, blocked, fixed in found if e["kind"] != events.SHOWCASE or field]

    def answer_invitation(self, event, yes):
        """Say yes or no to an event next season. Can be changed until signing day."""
        row = next((r for r in self._my_events()[0] if r["event"]["id"] == event), None)
        if not row:
            raise ValueError("You aren't invited to that.")
        if yes and not row["answer"] and row["blocked"]:
            raise ValueError(f"{row['blocked']}.")
        self.next_events = {**(self.next_events or {}), event: bool(yes)}
        self.save()

    def next_slate(self):
        """The games of the other programs for next season that are set already. The same all year."""
        if self._slate is None:
            membership = self._next_membership
            fields = self.next_fields()
            talent = {t: r.get("program_talent", 0) for t, r in self.season.rosters.items()}
            self._slate = slate.early_games(
                self.season.season_cfg, membership, {t: talent.get(t, 0) for m in membership.values() for t in m},
                team_tiers(membership, self.settings), self.settings["nonconference_scheduling"],
                f"{self.season.seed}|{self.season.season}|slate", self.team_id,
                reserved=events.reserved(self._events, fields, membership), avoid=events.pairs(fields))
        return self._slate

    def _guarantee(self, team, site, tiers):
        """NIL money for playing there next season. All of it together is at most a share of the budget."""
        if site != "A" or not self.nil:
            return 0.0
        cfg = self.settings["nil"]["guarantee"]
        most = cfg["most_of_budget"] * (self.nil_budget - sum((self.guarantees or {}).values()))
        left = most - sum(g["pay"] for t, g in (self.next_games or {}).items() if t != team)
        return max(0.0, min(slate.payment(team, self.team_id, tiers, cfg), left // 5 * 5))

    def _may_ask(self, team, mine, room, met):
        if team in (self.next_games or {}):
            return "You play them already"
        if team in met:
            return f"You may meet them in the {met[team]}"
        if team in (self.turned_down or {}):
            return "They said no for next season"
        return "Your schedule is full" if mine >= room else None

    def next_schedule(self):
        """What the user's page about next season shows."""
        membership, rooms, tiers = self._next_membership, self._next_rooms, team_tiers(self._next_membership, self.settings)
        conf = {t: c for c, members in membership.items() for t in members}
        cfg, power = self.settings["nonconference_scheduling"], self.season.computer_ratings()["power"]
        plays = slate.opponents(self.next_slate())
        for t in self.next_games or {}:
            plays.setdefault(t, []).append(self.team_id)
        invitations, reserved, met = self._my_events()
        conference_games = self.season.season_cfg["schedule"]["games_per_team"] - rooms[self.team_id]
        rooms = {t: n - reserved[t] for t, n in rooms.items()}
        room, rows = rooms[self.team_id], []
        rank = {t: i for i, t in enumerate(sorted(power, key=lambda t: -power[t]), start=1)}
        for t in conf:
            if conf[t] == conf[self.team_id] or t not in power:
                continue
            theirs, agreed = plays.get(t, []), (self.next_games or {}).get(t)
            offers = {}
            for site in slate.SITES:
                chance, why = slate.answer(t, self.team_id, site, theirs, rooms[t], tiers, power, cfg)
                offers[site] = {"chance": chance, "why": why, "pay": self._guarantee(t, site, tiers)}
            rows.append({"team": t, "conference": conf[t], "tier": tiers[t], "rank": rank[t], "open": rooms[t] - len(theirs),
                         "room": rooms[t], "offers": offers, "agreed": agreed,
                         "closed": self._may_ask(t, len(self.next_games or {}), room, met) or (None if rooms[t] > len(theirs) else "Their schedule is full")})
        return {"season": next_season_id(self.season.season), "room": room, "tier": tiers[self.team_id],
                "conference_games": conference_games, "event_games": reserved[self.team_id],
                "events": self._next_event_rows(invitations),
                "rows": sorted(rows, key=lambda r: r["rank"])}

    def next_opponents(self, team):
        """Who another program plays next season, as far as it is set: [(opponent, its site)]."""
        out = [(a if h == team else h, "N" if n else "H" if h == team else "A") for h, a, n in self.next_slate() if team in (h, a)]
        mine = (self.next_games or {}).get(team)
        return out + ([(self.team_id, {"H": "A", "A": "H", "N": "N"}[mine["site"]])] if mine else [])

    def ask_for_game(self, team, site):
        """Ask a program for a game next season. Returns whether it said yes. Everybody answers once a season."""
        if site not in slate.SITES:
            raise ValueError(f"The site must be one of {', '.join(slate.SITES)}.")
        page = self.next_schedule()
        row = next((r for r in page["rows"] if r["team"] == team), None)
        if not row:
            raise ValueError("You only schedule teams outside your conference. Conference games are set by the league.")
        if row["closed"]:
            raise ValueError(f"{row['closed']}.")
        offer = row["offers"][site]
        said = random.Random(f"{self.season.seed}|{self.season.season}|{team}|{site}|game").random() < offer["chance"]
        if said:
            self.next_games = {**(self.next_games or {}), team: {"site": site, "pay": offer["pay"]}}
        else:
            self.turned_down = {**(self.turned_down or {}), team: site}
        self.save()
        return said

    def call_off_game(self, team):
        if team not in (self.next_games or {}):
            raise ValueError("You have no game with them next season.")
        self.next_games = {t: g for t, g in self.next_games.items() if t != team}
        self.turned_down = {**(self.turned_down or {}), team: None}  # they won't be asked twice
        self.save()

    def _agreed_games(self):
        """Next season has come: everything that was agreed on, for its schedule. The guarantees go into its NIL budget."""
        mine, games = self.next_games or {}, list(self._slate or [])
        for t, g in mine.items():
            games.append((t, self.team_id, False) if g["site"] == "A" else (self.team_id, t, g["site"] == "N"))
        self.guarantees = {t: g["pay"] for t, g in mine.items() if g["pay"]}
        self.next_games, self.turned_down, self._slate = {}, {}, None
        return games
