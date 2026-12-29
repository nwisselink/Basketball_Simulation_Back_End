"""The user's scouts. Ratings of recruits are hidden until the scouts spend points on them.

Bigger programs get more points every week. A recruit's overall and his potential are looked
into separately. What isn't spent is kept until the season is over. Transfers have played college
games, so everybody knows how good they are now, but not how good they can get.

With the career's ratings hidden (fog), their overall has to be scouted as well, and scouting only
tells the user whether somebody is above or below the average for his class and stars (compare).

Tuning: sim_settings.json -> recruiting.in_season.scouting.
"""
from basketball_sim.simulation.helpers import mean_rating

OVR, POTENTIAL = "ovr", "potential"


def now_and_potential(player):
    ovr = mean_rating(player["ratings"])
    return ovr, player.get("potential") or ovr


def class_means(people):
    """Average (overall, potential) of these recruits."""
    pairs = [now_and_potential(p) for p in people]
    return [sum(x) / len(pairs) for x in zip(*pairs)]


class Scouts:
    fog = False  # the career hides ratings: transfers' overall has to be scouted too

    def __init__(self, tier, cfg, known=None):
        """cfg: in_season.scouting. known: {player id: set of what is known} from last season."""
        self.cfg = cfg
        self.weekly = cfg["weekly_points"].get(tier, cfg["weekly_points"]["low_major"])
        self.points = self.weekly * cfg["start_weeks"]
        self.known = known or {}

    def add_weeks(self, n=1):
        self.points += n * self.weekly

    def knows(self, player, what):
        return what in self.known.get(player["id"], ()) or (
            what == OVR and bool(player.get("portal")) and not self.fog)

    def cost(self, what):
        return self.cfg[f"{what}_cost"]

    def report(self, player):
        """(overall, potential), None for what isn't known."""
        ovr = round(mean_rating(player["ratings"]), 1)
        return (ovr if self.knows(player, OVR) else None,
                round(player.get("potential") or ovr, 1) if self.knows(player, POTENTIAL) else None)

    def compare(self, player, means):
        """report() against class_means(): "Above" or "Below", None for what isn't known."""
        return tuple(("Above" if mine > mean else "Below") if self.knows(player, what) else None
                     for what, mine, mean in zip((OVR, POTENTIAL), now_and_potential(player), means))

    def scout(self, jobs):
        """jobs: [(player, "ovr" or "potential")]. What is known already costs nothing. Returns the cost."""
        jobs = {(p["id"], what) for p, what in jobs if not self.knows(p, what)}
        total = sum(self.cost(what) for _, what in jobs)
        if total > self.points:
            raise ValueError(f"That takes {total} scouting points. You have {self.points}.")
        self.points -= total
        for pid, what in jobs:
            self.known.setdefault(pid, set()).add(what)
        return total
