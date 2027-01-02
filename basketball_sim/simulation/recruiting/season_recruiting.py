"""Coach mode: high school recruiting during the season.

Next year's class is generated before the first game. Each week every program works its
recruits, and each recruit commits in their own week (some wait for the offseason).

User      splits weekly_hours between up to max_targets recruits. Being on the target
          list is a scholarship offer. The plan repeats every week until it is changed.
Lists     each recruit considers 10 to 20 schools (interest.py), out of the ones that rate him good
          enough to take (see _reach). Only they can sign him.
Rivals    the AI programs on his list recruit him every week too. About rivals_per_recruit of
          them, the ones he likes best, go hard after him.
Silence   a recruit the user doesn't work cools off a bit more every week, and never ranks the user's
          program higher than he did before. Weekly hours win him back.
Top lists before he decides he names his top schools one to three times, each list shorter than the
          last. The schools that aren't on it are out. Everybody knows when the next one is due.
Choosing  how much he likes the school + the work put in (diminishing returns) + how the team's
          season is going + luck.
Scouting  a recruit's ratings are hidden until the user's scouts look into him (scouts.py).

A program can only take as many commitments as it has players running out of
eligibility. Scholarships opened by early entry and the transfer portal are filled in
the offseason, together with the recruits who are still available. The last scholarships are
held for positions below their minimum (recruiting.has_room); a user who recruits without the
assistants can fill them any way they like.

Later classes (optional): years_out=1 or 2 is the class that arrives one or two years after
next year's. They work the same way with these differences:
    spots      scholarships of the players whose eligibility ends just before that class arrives
    effort     your weekly hours are shared by all classes; rivals mostly work the next class
    decisions  few commit this early (verbals), and those may still back out
    scouting   players keep growing or stall: every offseason the
               class gets new ratings and a new ranking. Part of the hours spent carry over.

Tuning: sim_settings.json -> recruiting.in_season (and in_season.future).
"""
import math
import random

from basketball_sim.entities.player import PlayerGenerator
from basketball_sim.simulation.coaching.difficulty import recruiting_effort, recruiting_points
from basketball_sim.simulation.helpers import mean_rating
from basketball_sim.simulation.league.tiers import team_tiers, tier_value
from basketball_sim.simulation.recruiting import interest, recruiting
from basketball_sim.simulation.recruiting.scouts import OVR, POTENTIAL, Scouts


def gumbel(rng):
    """Noise that turns an argmax into a softmax draw."""
    return -math.log(-math.log(rng.random() or 1e-12))


def full_name(p):
    return f"{p['first_name']} {p['last_name']}"


ANNOUNCE = {"times": [1, 2, 3], "sizes": {"1": [[3, 8]], "2": [[6, 12], [2, 5]], "3": [[10, 15], [5, 9], [2, 4]]}}
SILENCE = {"grace_weeks": 1, "weekly": 0.12, "most": 2.0, "won_back_per_hour": 0.05, "later_classes": 0.35, "carried": 0.5}
EVEN = 0.1  # points: two schools this close are about the same to a recruit


class SeasonRecruiting:
    # Defaults for saves from before these existed
    announced = None  # {recruit id: [{"week", "teams"}]}: his top lists so far
    silence = None  # {recruit id: points of interest lost without hours}
    quiet = None  # {recruit id: weeks in a row without hours}
    lowest = None  # {recruit id: the worst place the user has had with him since he cooled off}
    out = frozenset()  # recruits who left the user's program off a list
    before = None  # {recruit id: the chance the user had a week ago}, for the trend
    boost = None  # {team id: how hard the difficulty settings make it recruit}, see difficulty.py

    def __init__(self, season, prestige, settings, user_team, next_year, total_weeks, rng,
                 years_out=0, week=0, carry=None, news=None, boost=None, auto=False, scouts=None):
        """next_year: the year the class arrives. years_out: 0 for next year's class.
        carry: the same class's SeasonRecruiting from last season. news: list shared by all classes.
        auto: the assistants recruit for the user. scouts: the user's Scouts, shared by all classes."""
        self.cfg = settings["recruiting"]
        self.ic = self.cfg["in_season"]
        self.fc = self.ic.get("future") or {}
        self.years_out = years_out
        self.class_year = int(next_year)
        self.user_team = user_team
        self.rng = rng
        self.boost = boost or {}
        self.week = week
        self.total_weeks = max(total_weeks, self.ic["first_decision_week"])
        self.siblings = []      # the other classes being recruited this season, nearest first
        self.nil = None         # NilMarket when NIL is on (next year's class only)
        self.nil_auto = True    # the staff decides the offers
        self.nil_budget = 0.0   # what the staff may spend on this class
        self.nil_offers = {}    # recruit id -> offer still on the table
        self.nil_deals = {}     # recruit id -> what he signed for
        self.nil_fixed = {}     # recruit id -> offer the user set himself while the staff does the rest
        self.auto = auto
        self.plan = {}          # recruit id -> user hours per week
        self.invested = {}      # recruit id -> user hours so far
        self.commits = {}       # recruit id -> team id
        self.commit_week = {}
        self.news = [] if news is None else news  # oldest first
        self._start_lists()

        self.scouts = scouts or Scouts(team_tiers(season.membership, settings).get(user_team), self.ic["scouting"])

        self.schools = self._schools(season, prestige, settings)
        self.pool = self._carry_pool(carry, season, next_year) if carry else self._pool(season, next_year)
        self.by_id = {r["id"]: r for r in self.pool}
        self.typical_value = self._typical_values()
        self.reach = self._reach()
        self.lists, self.rivals, self.user_base = {}, {}, {}  # by recruit id, see _open_list
        for r in self.pool:
            self._open_list(r, carry.lists.get(r["id"], ()) if carry else ())
        self.decision_week = {r["id"]: self._pick_decision_week(r) for r in self.pool}
        if carry:
            self._carry_over(carry)

    def __setstate__(self, state):
        """Saves from before later classes and NIL."""
        self.__dict__.update({"fc": {}, "years_out": 0, "class_year": None, "siblings": [], "nil": None,
                              "nil_auto": True, "nil_budget": 0.0, "nil_offers": {}, "nil_deals": {}, "nil_fixed": {}, "scouts": None})
        self.__dict__.update(state)

    def _start_lists(self):
        for name in ("announced", "silence", "quiet", "lowest", "before"):
            if getattr(self, name) is None:
                setattr(self, name, {})
        self.out = set(self.out)

    # -----------------------
    # Setup
    # -----------------------
    def _schools(self, season, prestige, settings):
        size = settings["roster_generation"]["roster_size"]
        tiers = team_tiers(season.membership, settings)
        out = {}
        for t, roster in season.rosters.items():
            coach = roster.setdefault("coach", {}).setdefault("tendencies", {})
            coach.setdefault("recruiting", round(min(1.0, max(0.0, self.rng.gauss(0.5, 0.15))), 2))
            staying = [p for p in roster["players"] if p.get("eligibility_remaining", 1) > 1 + self.years_out]
            needs = recruiting.team_needs(staying, size, self.cfg["position_targets"],
                                          self.cfg.get("position_minimums"),
                                          center=not self.years_out and tiers.get(t) in self.cfg["starting_center"]["tiers"])
            if self.years_out:  # classes in between take the other scholarships
                needs["open"] = sum(1 for p in roster["players"]
                                    if p.get("eligibility_remaining", 1) == 1 + self.years_out)
                needs["ninth_man"] = recruiting.team_needs(
                    roster["players"], size, self.cfg["position_targets"])["ninth_man"]
            out[t] = {
                "id": t,
                "prestige": prestige.get(t, 50),
                "state": season.teams_meta[t]["location"]["state"],
                "coach_recruiting": coach["recruiting"],
                "tier_bonus": tier_value(settings, "recruiting_bonus", tiers.get(t)),
                "needs": needs,
                "spots": needs["open"],
            }
        return out

    def upgrade_interest(self, scouts):
        """Saves from before recruits had lists and ratings were hidden. Work already done counts."""
        self.scouts = scouts
        self._start_lists()
        if "lists" in self.__dict__:
            return
        for t, school in self.schools.items():
            school["id"] = t
        self.lists, self.user_base = {}, {}
        self.typical_value = self._typical_values()
        self.reach = self._reach()
        for r in self.pool:
            pid = r["id"]
            if pid in self.commits:
                self.lists[pid] = [self.commits[pid]]
                continue
            mine = [self.user_team] if pid in self.plan or self.invested.get(pid) else []
            self._open_list(r, mine, full_too=True)  # as if it were made before the season
            if self.invested.get(pid, 0) >= 30:
                scouts.known.setdefault(pid, set()).update((OVR, POTENTIAL))

    def count_positions(self, season):
        """Saves from before the position minimums."""
        for t, school in self.schools.items():
            if "positions" not in school["needs"]:
                players = [p for p in season.rosters[t]["players"] if p.get("eligibility_remaining", 1) > 1 + self.years_out]
                players += [self.by_id[pid] for pid, team in self.commits.items() if team == t]
                school["needs"].update(recruiting.count_positions(players, self.cfg.get("position_minimums")))

    def _takes(self, team, position):
        """Does this program have a scholarship for this position? Later classes don't hold any,
        because the classes in between change what a team needs."""
        needs = self.schools[team]["needs"]
        if self.years_out or (team == self.user_team and not self.auto):
            return needs["open"] > 0
        return recruiting.has_room(needs, position)

    def _pool_size(self):
        openings = sum(s["spots"] for s in self.schools.values())
        openings += self.ic["attrition_per_team"] * len(self.schools)
        return int(openings * (1 + self.cfg["pool_surplus"]))

    def _pool(self, season, next_year, size=None):
        home_states = [m["location"]["state"] for m in season.teams_meta.values()]
        return recruiting.generate_pool(size or self._pool_size(), next_year, PlayerGenerator(seed=self.rng.random()),
                                        {**self.cfg, "ranking_noise": self.ic["ranking_noise"]}, home_states)

    def _carry_pool(self, carry, season, next_year):
        """Last season's class a year later: some players grew more than others, and the
        rankings are redone. The overall level and spread of the class stay the same."""
        pool, std = carry.pool, self.fc["growth_std"]
        ovrs = [mean_rating(r["ratings"]) for r in pool]
        mean = sum(ovrs) / len(ovrs)
        var = sum((o - mean) ** 2 for o in ovrs) / len(ovrs)
        shrink = math.sqrt(max(0.0, 1 - std ** 2 / var)) if var else 1.0
        for r, ovr in zip(pool, ovrs):
            shift = (shrink - 1) * (ovr - mean) + self.rng.gauss(0, std)
            r["ratings"] = {k: round(max(1.0, min(99.0, v + shift)), 1) for k, v in r["ratings"].items()}
            r["potential"] = round(min(99.0, max(mean_rating(r["ratings"]), r["potential"] + shift)), 1)
        size = self._pool_size()
        if size > len(pool):  # late bloomers nobody had heard of
            extra = self._pool(season, next_year, size - len(pool))
            taken = len(pool)
            for i, r in enumerate(extra, start=1):
                r["id"] = f"r{next_year}_{taken + i:04d}"
            pool = pool + extra
        noise = self.ic["ranking_noise"]
        pool = sorted(pool, key=lambda r: -(recruiting.prospect_value(r) + self.rng.gauss(0, noise)))
        pool = pool[:size] + [r for r in pool[size:] if r["id"] in carry.commits or r["id"] in carry.invested]
        for rank, r in enumerate(pool, start=1):
            r["recruiting"].update(rank=rank, stars=recruiting.stars_for_rank(rank, self.cfg["star_cutoffs"]))
        return pool

    def _carry_over(self, carry):
        """Relationships, scouting and verbal commitments from last season."""
        keep = self.fc["hours_carried"]
        for r in self.pool:
            pid = r["id"]
            if pid not in carry.by_id:
                continue
            if carry.invested.get(pid):
                self.invested[pid] = round(keep * carry.invested[pid], 1)
            if (carry.silence or {}).get(pid):
                self.silence[pid] = self._silence_cfg["carried"] * carry.silence[pid]
            for t, v in self.rivals[pid].items():
                if t in carry.rivals[pid]:
                    v["invested"] += keep * carry.rivals[pid][t]["invested"]
        for r in self.pool:  # best first
            pid = r["id"]
            team = carry.commits.get(pid)
            if team is None:
                continue
            backs_out = self.rng.random() < self.fc["decommit_rate"]
            if team not in self.schools or not self._takes(team, r["position"]) or backs_out:
                if team == self.user_team or r["recruiting"]["rank"] <= 25:
                    self._report(r, team, "decommit", team == self.user_team)
                continue
            self._commit(r, team)

    def _boost_points(self, team):
        return recruiting_points((self.boost or {}).get(team, 0))

    def _reach(self):
        """Lowest-ranked recruit each AI program wants. Programs are lined up by pull, and
        each looks a bit past the point where the programs ahead of it have filled up."""
        w = self.cfg["interest"]
        pull = {t: w["history"] * s["prestige"] / 100 + w["program_size"] * s["tier_bonus"] + self._boost_points(t) for t, s in self.schools.items()}
        reach, taken = {}, 0
        for t in sorted(pull, key=lambda t: -pull[t]):
            taken += self.schools[t]["spots"]
            reach[t] = self.ic["reach_base"] + taken * self.ic["reach_factor"]
            if t == self.user_team:
                reach[t] *= self.ic["user_reach"]
            if t == self.user_team:  # talent level a program like the user's usually signs
                self.level = self.typical_value[self.pool[min(taken, len(self.pool)) - 1]["id"]]
        return reach

    def _typical_values(self):
        """Average prospect value of the 50 or so recruits ranked around each one."""
        values = [recruiting.prospect_value(r) for r in self.pool]
        out = {}
        for i, r in enumerate(self.pool):
            window = values[max(0, i - 25):i + 26]
            out[r["id"]] = sum(window) / len(window)
        gaps = [(r.get("potential") or 0) - mean_rating(r["ratings"]) for r in self.pool]
        self.typical_gap = sum(gaps) / len(gaps)  # how much better than now a recruit usually can get
        return out

    def _pick_decision_week(self, r):
        """Top recruits tend to commit first, while the biggest programs still have room.
        None: waits for the offseason (or, for later classes, at least until next season)."""
        if self.years_out:
            if self.rng.random() >= self.fc["early_commit_rate"].get(str(self.years_out), 0.0):
                return None
            week = self.rng.randint(self.ic["first_decision_week"], self.total_weeks)
            return week if week > self.week else None
        if self.rng.random() < self.ic["undecided_rate"]:
            return None
        first, last = self.ic["first_decision_week"], self.total_weeks
        middle = first + (last - first) * (r["recruiting"]["rank"] / len(self.pool)) ** 0.6
        return max(first, min(last, round(self.rng.gauss(middle, self.ic["decision_week_spread"]))))

    def _open_list(self, r, keep=(), full_too=False):
        """Decide which schools he considers, and which of them work how hard on him.
        keep: schools that are on the list anyway. full_too: also schools without a scholarship left.
        When he looks around again during the season, the user's program isn't one of the new ones."""
        pid, rank, old = r["id"], r["recruiting"]["rank"], self.rivals.get(r["id"], {})
        off = pid in self.out or pid in self.lists
        score = interest.scorer(r, self.cfg)
        self.user_base.setdefault(pid, score(self.schools[self.user_team]))
        scores = {t: self.user_base[pid] if t == self.user_team else score(s) for t, s in self.schools.items()
                  if t in keep or (rank <= self.reach[t] and not off if t == self.user_team
                                   else rank <= self.reach[t] and (full_too or self._takes(t, r["position"])))}
        wanted = {t: s + self._boost_points(t) for t, s in scores.items()}
        self.lists[pid] = interest.shortlist(r, wanted, self.cfg, keep)
        rivals = sorted((t for t in self.lists[pid] if t != self.user_team), key=lambda t: -wanted[t])
        self.rivals[pid] = {}
        for i, t in enumerate(rivals):  # {team id: {"base", "hours" (per week), "invested"}}
            hours = self.ic["ai_weekly_hours"] * self.rng.uniform(0.3, 1.7) * (0.5 + self.schools[t]["coach_recruiting"])
            if i >= self.ic["rivals_per_recruit"]:
                hours *= 0.3
            if self.years_out:
                hours *= self.fc["ai_hours_factor"]
            self.rivals[pid][t] = old.get(t) or {
                "base": scores[t], "hours": hours,
                "invested": hours * self.week * recruiting_effort((self.boost or {}).get(t, 0))}

    def considers_user(self, pid):
        return self.user_team in self.lists.get(pid, ())

    # -----------------------
    # Scores
    # -----------------------
    def effort_bonus(self, hours):
        return self.ic["effort_max_bonus"] * (1 - math.exp(-hours / self.ic["effort_scale_hours"]))

    def user_score(self, pid, extra_hours=0.0):
        score = self.user_base[pid] + self.effort_bonus(self.invested.get(pid, 0.0) + extra_hours) - self._silence_points(pid, extra_hours)
        if self.nil and self.nil_offers.get(pid):
            score += self.nil.points(self.nil_offers[pid], self.nil.market(self.by_id[pid]))
        return score

    @property
    def _silence_cfg(self):
        return {**SILENCE, **(self.ic.get("silence") or {})}

    def _silence_points(self, pid, extra_hours=0.0):
        return max(0.0, self.silence.get(pid, 0.0) - self._silence_cfg["won_back_per_hour"] * extra_hours)

    def cold(self, pid):
        """Is he losing interest because nobody from the user's program talks to him?"""
        return pid not in self.plan and self.silence.get(pid, 0.0) > 0

    def rival_scores(self, pid, full_too=False):
        """{team id: score} for rivals that still have a scholarship. full_too: for the others as well."""
        r = self.by_id[pid]
        return {t: v["base"] + self._boost_points(t) + self.effort_bonus(v["invested"]) + (self.nil.rival_points(t, r) if self.nil else 0.0)
                for t, v in self.rivals[pid].items() if full_too or self._takes(t, r["position"])}

    def place(self, pid):
        """The user's place on his list. For a program he doesn't hear from, the ones that filled up still count,
        so it never climbs just because the others are done."""
        mine, cold = self.user_score(pid), self.cold(pid)
        rank = 1 + sum(1 for s in self.rival_scores(pid, full_too=cold).values() if s > mine)
        return max(rank, self.lowest.get(pid, 1)) if cold else rank

    def interest(self, pid):
        """(label, rank) of the user's program among the schools after this recruit."""
        if not self.considers_user(pid):
            return "Not interested", None
        rank = self.place(pid)
        return recruiting.interest_label(rank, self.cfg), rank

    def win_probability(self, pid, extra_hours=0.0):
        """Chance he picks the user's program, given everyone's work so far. Like place(), it doesn't rise for a
        program he doesn't hear from just because others are full."""
        if not self.considers_user(pid):
            return 0.0
        temp = self.cfg["decision_randomness"]
        mine = self.user_score(pid, extra_hours)
        return 1 / (1 + sum(math.exp((s - mine) / temp) for s in self.rival_scores(pid, full_too=not extra_hours and self.cold(pid)).values()))

    def chances(self, pid):
        """{team id: chance he picks it if he decided now}, best first. 0 for a school without a scholarship left. The
        user's program is in it as if it had made an offer."""
        scores = self.rival_scores(pid)
        if self.considers_user(pid) and self._takes(self.user_team, self.by_id[pid]["position"]):
            scores[self.user_team] = self.user_score(pid)
        out = dict.fromkeys(self.lists[pid], 0.0)
        if scores:
            top, temp = max(scores.values()), self.cfg["decision_randomness"]
            weights = {t: math.exp((s - top) / temp) for t, s in scores.items()}
            total = sum(weights.values())
            out.update({t: w / total for t, w in weights.items()})
            if self.cold(pid) and self.user_team in scores:
                mine = self.win_probability(pid)
                rest = sum(x for t, x in out.items() if t != self.user_team) or 1.0
                out = {t: mine if t == self.user_team else x * (1 - mine) / rest for t, x in out.items()}
        return dict(sorted(out.items(), key=lambda x: -x[1]))

    def reasons(self, pid, rival=None):
        """Why the user's program is where it is: (the rival compared with, {factor: user's points minus the rival's}).
        Without a rival given it is the best other school, and (None, {}) if there is none. Besides interest.FACTORS:
        work (a rival's includes the difficulty settings) and nil."""
        r, rivals = self.by_id[pid], self.rival_scores(pid)
        rival = rival or (max(rivals, key=rivals.get) if rivals else None)
        if not rival or rival not in self.rivals[pid]:
            return None, {}

        def parts(team, base):
            out = interest.parts(r, self.schools[team], self.cfg)
            out["position_need"] += base - sum(out.values())  # the team was this thin when he made up his mind
            return out

        other = self.rivals[pid][rival]
        mine, theirs = parts(self.user_team, self.user_base[pid]), parts(rival, other["base"])
        mine["work"] = self.effort_bonus(self.invested.get(pid, 0.0)) - self._silence_points(pid)
        theirs["work"] = self.effort_bonus(other["invested"]) + self._boost_points(rival)
        if self.nil:
            offer = self.nil_offers.get(pid)
            mine["nil"] = self.nil.points(offer, self.nil.market(r)) if offer else 0.0
            theirs["nil"] = self.nil.rival_points(rival, r)
        return rival, {k: v - theirs[k] for k, v in mine.items()}

    def outlook(self, pid, hours, weeks):
        """The user's chance after so many weeks of so many hours each, while the rivals go on as they do now."""
        if not self.considers_user(pid):
            return 0.0
        cfg, temp = self._silence_cfg, self.cfg["decision_randomness"]
        quiet = self.silence.get(pid, 0.0) + cfg["weekly"] * (cfg["later_classes"] if self.years_out else 1) * weeks
        mine = self.user_score(pid, hours * weeks) - (0.0 if hours else min(cfg["most"], quiet) - self._silence_points(pid))
        total = 1.0
        for t, s in self.rival_scores(pid, full_too=not hours).items():
            v = self.rivals[pid][t]
            more = v["hours"] * weeks * recruiting_effort((self.boost or {}).get(t, 0))
            total += math.exp((s + self.effort_bonus(v["invested"] + more) - self.effort_bonus(v["invested"]) - mine) / temp)
        return 1 / total

    def bonuses(self):
        """{recruit id: {team id: points}} carried into the offseason for uncommitted recruits."""
        out = {}
        for r in self.pool:
            pid = r["id"]
            if pid in self.commits:
                continue
            out[pid] = {t: self.effort_bonus(v["invested"]) for t, v in self.rivals[pid].items()}
            if self.invested.get(pid) or self.silence.get(pid):
                out[pid][self.user_team] = self.effort_bonus(self.invested.get(pid, 0.0)) - self._silence_cfg["carried"] * self.silence.get(pid, 0.0)
        return out

    # -----------------------
    # Scouting
    # -----------------------
    def scouting_report(self, pid):
        """(overall, potential), None for what the scouts haven't uncovered."""
        return self.scouts.report(self.by_id[pid])

    def estimated_value(self, pid):
        """recruiting.prospect_value as the user's staff sees it: by his ranking until he is scouted."""
        ovr, pot = self.scouting_report(pid)
        if ovr is None:
            return self.typical_value[pid]
        return 0.6 * ovr + 0.4 * (ovr + self.typical_gap if pot is None else pot)

    def auto_scout(self, limit=15):
        """The assistants spend the points on the recruits they like best for the team."""
        for _, _, _, pid in recruiting.pick_for_need(self._candidates(), self._my_needs, limit, self.cfg):
            for what in (OVR, POTENTIAL):
                if self.scouts.points >= self.scouts.cost(what) and self.estimated_value(pid) > self._floor():
                    self.scouts.scout([(self.by_id[pid], what)])

    # -----------------------
    # The user's plan
    # -----------------------
    @property
    def spots(self):
        """Commitments the user can still take this season."""
        return self.schools[self.user_team]["needs"]["open"]

    @property
    def total_spots(self):
        return self.schools[self.user_team]["spots"]

    @property
    def hours_elsewhere(self):
        """Weekly hours planned for the other classes."""
        return sum(sum(s.plan.values()) for s in self.siblings)

    @property
    def max_targets(self):
        return self.fc["max_targets"] if self.years_out else self.ic["max_targets"]

    @property
    def tracked(self):
        """The recruits on the board: everyone, or the best known of a later class."""
        return self.pool[:self.fc["tracked"]] if self.years_out else self.pool

    def user_commits(self):
        return [self.by_id[pid] for pid, t in self.commits.items() if t == self.user_team]

    def set_plan(self, plan):
        plan = {pid: float(h) for pid, h in plan.items() if h and float(h) > 0}
        unknown = set(plan) - set(self.by_id)
        if unknown:
            raise ValueError(f"Not in this recruiting class: {sorted(unknown)[:5]}")
        gone = [full_name(self.by_id[pid]) for pid in plan if pid in self.commits]
        if gone:
            raise ValueError(f"Already committed: {', '.join(gone[:5])}")
        cold = [full_name(self.by_id[pid]) for pid in plan if not self.considers_user(pid)]
        if cold:
            raise ValueError(f"Not considering your program: {', '.join(cold[:5])}")
        if len(plan) > self.max_targets:
            raise ValueError(f"At most {self.max_targets} targets at a time (you have {len(plan)}).")
        if any(h > self.ic["max_hours_per_recruit"] for h in plan.values()):
            raise ValueError(f"At most {self.ic['max_hours_per_recruit']} hours a week on one recruit.")
        left = self.ic["weekly_hours"] - self.hours_elsewhere
        if sum(plan.values()) > left + 1e-6:
            raise ValueError(f"That plan needs {sum(plan.values()):.0f} hours a week. You have {left:.0f}"
                             + (f" ({self.hours_elsewhere:.0f} go to other classes)." if self.hours_elsewhere else "."))
        self.plan = plan
        self.nil_offers = {pid: a for pid, a in self.nil_offers.items() if pid in plan}
        self.nil_fixed = {pid: a for pid, a in self.nil_fixed.items() if pid in plan}
        self.staff_nil()

    def release(self, pid):
        """Drop a verbal commitment to the user's program (later classes only)."""
        if not self.years_out or self.commits.get(pid) != self.user_team:
            raise ValueError("Only verbal commitments from later classes can be dropped.")
        del self.commits[pid], self.commit_week[pid]
        recruiting.sign(self.schools[self.user_team]["needs"], self.by_id[pid], self.cfg, -1)

    def staff_nil(self):
        """The staff's NIL offers for the recruits on the plan. Offers the user set stay as they are."""
        if self.nil and self.nil_auto:
            fixed = {pid: a for pid, a in self.nil_fixed.items() if pid in self.plan}
            targets = [self.by_id[pid] for pid in self.plan if pid not in fixed]
            left = self.nil_budget - sum(self.nil_deals.values()) - sum(fixed.values())
            self.nil_offers = {**self.nil.spread(targets, left, self.spots - len(fixed)), **fixed}

    @property
    def _my_needs(self):
        return self.schools[self.user_team]["needs"]

    def _floor(self):
        """The least the assistants settle for. They start out picky and get realistic."""
        walk_on, patience = self.cfg["walk_on_talent"], 0.8 * (1 - self.week / self.total_weeks)
        return walk_on + patience * max(0.0, self.level - walk_on)

    @property
    def _target_hours(self):
        n = min(self.ic["max_targets"], self.ic["auto_targets"])
        return min(self.ic["max_hours_per_recruit"], self.ic["weekly_hours"] // n)

    def _candidates(self):
        """[(worth, chance to sign, position, recruit id)] of the recruits the assistants could go after."""
        out, floor, hours = [], self._floor(), self._target_hours
        for r in self.tracked:
            pid = r["id"]
            if pid in self.commits or not self.considers_user(pid):
                continue
            if not self.years_out and not recruiting.has_room(self._my_needs, r["position"]):
                continue
            gain = max(0.0, self.estimated_value(pid) - floor)
            if not self.years_out and self._far(pid) and not self._list_soon(pid):  # the ones about to decide come first
                gain *= 0.4
            if pid in self.plan:  # finish what they started
                gain *= 1.3
            if gain:
                chance = self.win_probability(pid, 4 * hours)
                out.append((chance * gain, chance, r["position"], pid))
        return out

    def auto_plan(self):
        """What the assistants would do: go hard after the best few recruits who are close to
        a decision, might really come and play where the team is thin. They know no more than the
        user sees. Recruits the user made an NIL offer himself always stay on the plan."""
        # When the staff runs everything, the nearest class comes first and later ones get the rest
        elsewhere = (sum(sum(s.plan.values()) for s in self.siblings if s.years_out < self.years_out)
                     if self.auto else self.hours_elsewhere)
        left = self.ic["weekly_hours"] - elsewhere
        if not self.spots or left < 1:
            return {}
        fixed = [pid for pid in self.nil_fixed if pid in self.by_id and pid not in self.commits]
        hours = self._target_hours
        n = max(1, min(self.ic["auto_targets"], int(left // hours)))
        if len(fixed) >= n:
            return {pid: min(hours, left / len(fixed)) for pid in fixed}
        others = [c for c in self._candidates() if c[3] not in fixed]
        picks = fixed + [c[3] for c in recruiting.pick_for_need(others, self._my_needs, n - len(fixed), self.cfg)]
        return {pid: min(hours, left) for pid in picks}

    # -----------------------
    # Time
    # -----------------------
    def advance_to(self, week, win_pct=None):
        """Run every week up to `week`. win_pct: {team id: this season's winning percentage}."""
        while self.week < min(week, self.total_weeks):
            self._run_week(win_pct or {})

    def _run_week(self, win_pct):
        if not self.years_out:  # one budget for all classes
            self.scouts.add_weeks()
        if self.auto:
            self.auto_scout()
            self.plan = self.auto_plan()
        self.staff_nil()
        self.before = {r["id"]: self.win_probability(r["id"]) for r in self.pool if r["id"] not in self.commits and self.considers_user(r["id"])}
        self.week += 1
        for pid, rivals in self.rivals.items():
            if pid not in self.commits:
                for t, v in rivals.items():
                    v["invested"] += v["hours"] * recruiting_effort((self.boost or {}).get(t, 0))
        for pid, hours in self.plan.items():
            self.invested[pid] = self.invested.get(pid, 0.0) + hours
        self._cool_off()
        for r in self.pool:  # best first
            pid = r["id"]
            if self.decision_week[pid] == self.week or self._ready_early(pid):
                self._decide(r, win_pct)
            elif pid not in self.commits:
                size = self._lists_due(pid).get(self.week)
                if size:
                    self._announce(r, size)

    def _cool_off(self):
        """Recruits the user doesn't work lose interest, the others are won back."""
        cfg = self._silence_cfg
        weekly = cfg["weekly"] * (cfg["later_classes"] if self.years_out else 1)
        for r in self.pool:
            pid = r["id"]
            if pid in self.commits or not self.considers_user(pid):
                continue
            if self.plan.get(pid):
                self.quiet.pop(pid, None)
                self.lowest.pop(pid, None)
                left = self.silence.get(pid, 0.0) - cfg["won_back_per_hour"] * self.plan[pid]
                if left > 0:
                    self.silence[pid] = left
                else:
                    self.silence.pop(pid, None)
                continue
            self.lowest[pid] = self.place(pid)
            self.quiet[pid] = self.quiet.get(pid, 0) + 1
            if self.quiet[pid] > cfg["grace_weeks"]:
                self.silence[pid] = min(cfg["most"], self.silence.get(pid, 0.0) + weekly)

    # -----------------------
    # Top lists
    # -----------------------
    def _lists_due(self, pid):
        """{week: how many schools he names}. It follows from his id and the week he decides, so it is never saved."""
        last = self.decision_week[pid]
        if last is None and self.years_out:
            return {}
        cfg, rng = {**ANNOUNCE, **(self.ic.get("top_lists") or {})}, random.Random(f"{pid}|{self.class_year}|{self.years_out}|lists")
        weeks = range(1, last) if last else range(max(1, self.total_weeks // 3), self.total_weeks)
        n = min(rng.choice(cfg["times"]), (len(weeks) + 1) // 2)  # early deciders name fewer, not one every week
        if not n:
            return {}
        return dict(zip(sorted(rng.sample(weeks, n)), (rng.randint(*size) for size in cfg["sizes"][str(n)])))

    def _list_soon(self, pid, weeks=4):
        """Does he cut his list within so many weeks?"""
        return any(0 < w - self.week <= weeks for w in self._lists_due(pid))

    def next_step(self, pid):
        """What he does next: {"what": list, decision or spring, "week", "size"}."""
        due = [(w, n) for w, n in sorted(self._lists_due(pid).items()) if w > self.week]
        if due and len(self.lists[pid]) > 2:
            return {"what": "list", "week": due[0][0], "size": min(due[0][1], len(self.lists[pid]) - 1)}
        last = self.decision_week[pid]
        return {"what": "decision", "week": last, "size": None} if last and last > self.week else {"what": "spring", "week": None, "size": None}

    def _still_recruited(self, r):
        """Most of his suitors may be full by now. Others step in then. Returns whether he had to look around again."""
        pid = r["id"]
        mine = self.user_team in self.lists[pid] and self._takes(self.user_team, r["position"])
        finalists = bool(self.announced.get(pid))
        if len(self.rival_scores(pid)) + (finalists and mine and pid in self.plan) >= (1 if finalists else 3):
            return False
        self._open_list(r, [t for t in self.lists[pid] if t == self.user_team or self._takes(t, r["position"])])
        return finalists

    def _announce(self, r, size):
        """He names his top schools. The rest is out."""
        pid = r["id"]
        targeted, place = pid in self.plan, self.place(pid) if self.considers_user(pid) else None
        could = [t for t in self.chances(pid) if t != self.user_team and self._takes(t, r["position"])]
        if place and self._takes(self.user_team, r["position"]):
            could.insert(min(place - 1, len(could)), self.user_team)
        teams = could[:min(size, len(self.lists[pid]) - 1)]
        if len(teams) < 2:
            return
        if place and self.user_team not in teams:
            self.out.add(pid)
        was = len(self.lists[pid])
        self.lists[pid] = teams
        self.rivals[pid] = {t: v for t, v in self.rivals[pid].items() if t in teams}
        self.announced.setdefault(pid, []).append({"week": self.week, "teams": teams})
        if targeted or r["recruiting"]["rank"] <= (10 if self.years_out else 25):
            self._report(r, None, "list", targeted, teams=teams, was=was, place=place,
                         chances=self.chances(pid), next=self.next_step(pid), why=self._why(pid))
        if self.user_team not in teams:
            for of in (self.plan, self.nil_offers, self.nil_fixed):
                of.pop(pid, None)

    def _ready_early(self, pid):
        """Later classes: a recruit you have worked hard may give a verbal before he planned to."""
        return (self.years_out and pid in self.plan and pid not in self.commits and self.spots > 0
                and self.invested.get(pid, 0.0) >= self.fc["push_hours"]
                and self.rng.random() < self.fc["push_weekly_chance"])

    def _decide(self, r, win_pct):
        pid = r["id"]
        surprise = self._still_recruited(r)
        scores = self.rival_scores(pid)
        targeted = pid in self.plan
        if targeted and self._takes(self.user_team, r["position"]):
            scores[self.user_team] = self.user_score(pid)
        if not scores:
            self.decision_week[pid] = None
            return
        temp, momentum = self.cfg["decision_randomness"], self.ic["momentum_weight"]
        team = max(scores, key=lambda t: scores[t] + momentum * (2 * win_pct.get(t, 0.5) - 1)
                   + temp * gumbel(self.rng))
        place, chances = self.place(pid) if self.considers_user(pid) else None, self.chances(pid)
        why = self._why(pid, None if team == self.user_team else team) if targeted else None

        self._commit(r, team)
        kind = "signed" if team == self.user_team else "lost" if targeted else "other"
        if kind != "other" or r["recruiting"]["rank"] <= (10 if self.years_out else 25):
            self._report(r, team, kind, targeted, place=place, chances=chances, surprise=surprise, why=why)

    def _commit(self, r, team):
        pid = r["id"]
        self.commits[pid] = team
        self.commit_week[pid] = self.week
        self.plan.pop(pid, None)
        self.nil_fixed.pop(pid, None)
        offer = self.nil_offers.pop(pid, None)
        if offer and team == self.user_team:
            self.nil_deals[pid] = offer
        recruiting.sign(self.schools[team]["needs"], r, self.cfg)

    def _why(self, pid, rival=None):
        """(rival, [(factor, user's lead in points)]): what made the biggest difference between the two, for the news."""
        rival, diff = self.reasons(pid, rival)
        return rival, [(k, round(v, 2)) for k, v in sorted(diff.items(), key=lambda x: -abs(x[1])) if abs(v) >= EVEN][:4]

    def _report(self, r, team, kind, target=False, chances=None, **more):
        """kind: signed (with the user), lost (a target went elsewhere), other, decommit or list (his top schools,
        team is None). target: the user was after him, so he hears about it. chances: just before, see chances()."""
        if target:
            more.update(chances=[(t, round(x, 3)) for t, x in list((chances or {}).items())[:15]], hours=self.invested.get(r["id"], 0.0))
        self.news.append({"week": self.week, "kind": kind, "id": r["id"], "name": full_name(r), "team": team,
                          "position": r["position"], "stars": r["recruiting"]["stars"],
                          "rank": r["recruiting"]["rank"], "class": self.class_year, "target": target, **more})

    # -----------------------
    # Views
    # -----------------------
    def _far(self, pid):
        """Is his decision more than two months away?"""
        week = self.decision_week[pid]
        return week is None or not 0 <= week - self.week <= 8

    def stage(self, pid):
        if pid in self.commits:
            return "Committed"
        week = self.decision_week[pid]
        if week is not None and 0 <= week - self.week <= 2:
            return "Deciding soon"
        return f"Named his top {len(self.lists[pid])}" if self.announced.get(pid) else "Open"

    def trend(self, pid):
        """Change of the user's chance since last week, None without one to compare with."""
        before = self.before.get(pid)
        return None if before is None else self.win_probability(pid) - before

    def class_rankings(self):
        return recruiting.class_rankings(self.pool, self.commits, {}, self.cfg)
