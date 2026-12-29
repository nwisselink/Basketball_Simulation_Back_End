"""NIL money (coach mode, optional). All amounts are in thousands of dollars.

Budget    each program has one NIL budget a season, set by its tier and prestige. It pays
          for next season's roster: high school signees, transfers and deals that keep
          current players from leaving. What isn't spent is gone.
Market    what a player is worth: by rating for college players (more with awards), by
          ranking for high school recruits.
Interest  an offer adds weight * offer / market value (up to `cap`) to a player's interest.
          The other programs offer a share of their budgets the same way.
Keeping   a returning player expects keep_share of his market value. Less makes him likelier
          to enter the portal or the draft, and a full deal makes him much likelier to stay.

Tuning: sim_settings.json -> nil.
"""
import math
import zlib

from basketball_sim.simulation.helpers import mean_rating
from basketball_sim.simulation.league.tiers import team_tiers

MODES = ("off", "auto", "manual")


def money(k):
    """1250 -> $1.25M, 300 -> $300K."""
    if not k:
        return "$0"
    return f"${k / 1000:.2f}M" if abs(k) >= 1000 else f"${k:.0f}K"


class NilMarket:
    def __init__(self, membership, prestige, settings, seed=0):
        self.cfg = settings["nil"]
        self.seed = seed
        tiers = team_tiers(membership, settings)
        self.budgets = {}
        for members in membership.values():
            for t in members:
                base = self.cfg["budget"].get(tiers.get(t), 300)
                self.budgets[t] = float(round(base * (0.4 + 1.2 * prestige.get(t, 50) / 100), -1))
        self.recruit_market = {}  # high school recruit id -> market value

    def add_class(self, values):
        """values: {recruit id: typical prospect value at his ranking}."""
        for pid, v in values.items():
            self.recruit_market[pid] = self._price(v + self.cfg["recruit_premium"])

    def _price(self, rating):
        c = self.cfg
        price = min(c["market_max"], c["market_base"] * math.exp(c["market_growth"] * (rating - c["market_rating"])))
        return float(max(c["market_min"], round(price, -1 if price < 1000 else -2)))

    def market(self, player):
        """Market value of a recruit, transfer or roster player."""
        if player["id"] in self.recruit_market and not player.get("stats_history"):
            return self.recruit_market[player["id"]]
        return self._price(mean_rating(player["ratings"]) + self._honors(player))

    def _honors(self, player):
        """Awards from his latest season make a player pricier (in rating points)."""
        honors = player.get("honors") or []
        latest = max((h["season"] for h in honors), default=None)
        names = [h["award"] for h in honors if h["season"] == latest]
        if any(n.startswith("All-America") or n.startswith("National Player") for n in names):
            return self.cfg["all_america_bump"]
        return self.cfg["honors_bump"] if names else 0.0

    def ask(self, player):
        """What a returning player wants to stay."""
        return max(self.cfg["market_min"], float(round(self.cfg["keep_share"] * self.market(player), -1)))

    def points(self, amount, market):
        """Interest points an offer is worth."""
        return self.cfg["weight"] * min(self.cfg["cap"], max(0.0, amount) / market)

    def rival_points(self, team, player):
        """Interest points from an AI program's offer. The same every time it is asked."""
        market = self.market(player)
        mood = zlib.crc32(f"{self.seed}|{player['id']}|{team}".encode()) / 2**32
        offer = self.budgets.get(team, 200.0) * self.cfg["rival_share"] * (0.5 + mood)
        return self.points(offer, market)

    def leave_multiplier(self, deal, ask):
        """Scales a returning player's chance to leave."""
        hi, lo = self.cfg["leave_without_deal"], self.cfg["leave_with_full_deal"]
        return hi - (hi - lo) * min(1.0, max(0.0, deal) / ask)

    def spread(self, players, budget, slots):
        """What the staff offers: {id: amount}. Splits the budget over the slots, never paying
        past the point where more money stops helping."""
        if slots <= 0 or budget <= 0:
            return {}
        share = budget / slots
        out = {p["id"]: float(math.floor(min(self.cfg["cap"] * self.market(p), share) / 5) * 5) for p in players}
        return {pid: a for pid, a in out.items() if a > 0}


def largest(amounts, n):
    """Most money that can be owed if at most n of these offers are accepted."""
    return sum(sorted(amounts, reverse=True)[:max(0, n)])
