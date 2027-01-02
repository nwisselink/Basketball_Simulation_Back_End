"""Next season's non-conference schedule: the user asks other programs for a game, and they say yes or no."""
import random

from basketball_sim.simulation.league import slate
from basketball_sim.simulation.league.league import next_season_id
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

    @property
    def _next_membership(self):
        nxt = next_season_id(self.season.season)
        return self.store.membership(nxt) if self.store.has(nxt, "conferences") else self.season.membership

    @property
    def _next_rooms(self):
        return nonconference_quotas(self.season.season_cfg, self._next_membership)

    def next_slate(self):
        """The games of the other programs for next season that are set already. The same all year."""
        if self._slate is None:
            membership = self._next_membership
            talent = {t: r.get("program_talent", 0) for t, r in self.season.rosters.items()}
            self._slate = slate.early_games(
                self.season.season_cfg, membership, {t: talent.get(t, 0) for m in membership.values() for t in m},
                team_tiers(membership, self.settings), self.settings["nonconference_scheduling"],
                f"{self.season.seed}|{self.season.season}|slate", self.team_id)
        return self._slate

    def _guarantee(self, team, site, tiers):
        """NIL money for playing there next season. All of it together is at most a share of the budget."""
        if site != "A" or not self.nil:
            return 0.0
        cfg = self.settings["nil"]["guarantee"]
        most = cfg["most_of_budget"] * (self.nil_budget - sum((self.guarantees or {}).values()))
        left = most - sum(g["pay"] for t, g in (self.next_games or {}).items() if t != team)
        return max(0.0, min(slate.payment(team, self.team_id, tiers, cfg), left // 5 * 5))

    def _may_ask(self, team, mine, room):
        if team in (self.next_games or {}):
            return "You play them already"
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
                         "closed": self._may_ask(t, len(self.next_games or {}), room) or (None if rooms[t] > len(theirs) else "Their schedule is full")})
        return {"season": next_season_id(self.season.season), "room": room, "tier": tiers[self.team_id],
                "conference_games": self.season.season_cfg["schedule"]["games_per_team"] - room,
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
