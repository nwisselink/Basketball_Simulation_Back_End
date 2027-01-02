"""Recruiting during the season."""
import math

from basketball_sim.simulation.recruiting import interest, recruiting
from basketball_sim.simulation.recruiting.interest import cares_about
from basketball_sim.simulation.recruiting.scouts import OVR, POTENTIAL, class_means
from basketball_sim.simulation.recruiting.season_recruiting import EVEN, full_name

WORDS = {**interest.FACTORS, "work": "Time spent on him", "nil": "NIL money", "offer": "Your scholarship offer"}


def edges(diff):
    """{factor: the user's lead in points} -> rows from the biggest difference to the smallest. edge: -3 (far behind) to
    3 (far ahead). It is coarse on purpose: the points would give hidden ratings away."""
    rows = [{"factor": WORDS[k], "edge": (v > 0) - (v < 0) if abs(v) < 0.5 else (2 if abs(v) < 1.2 else 3) * (1 if v > 0 else -1), "by": abs(v)}
            for k, v in diff.items()]
    for row in rows:
        if row["by"] < EVEN:
            row["edge"] = 0
    return [{k: row[k] for k in ("factor", "edge")} for row in sorted(rows, key=lambda row: -row["by"])]


class RecruitingMixin:
    """Part of Career."""

    # -----------------------
    # Recruiting during the season
    # -----------------------
    def set_auto_recruiting(self, on):
        """Let the assistants handle recruiting, in season and in the offseason."""
        self.auto_recruiting = bool(on)
        self._link_classes()
        self._staff_nil()
        if self.auto_recruiting:
            if self.phase == "recruiting":
                self._staff_offers()
            elif self.recruits:
                for rec in self.classes:
                    rec.plan = {}
                for rec in self.classes:
                    rec.auto_scout()
                    rec.plan = rec.auto_plan()
                    rec.staff_nil()
        elif self.phase == "recruiting" and self.nil and self.nil_mode == "auto":
            self._staff_spring_nil()
        self.save()

    def _require_season_recruiting(self):
        self._require("regular_season", "postseason")
        if not self.recruits:
            raise RuntimeError("In-season recruiting starts next season for this career.")

    def recruiting_class(self, years_out=0):
        """0: next year's class. 1 and 2: the classes after that, if they are turned on."""
        if years_out and years_out not in (self.future or {}):
            raise ValueError(f"You aren't recruiting the class {years_out + 1} years out.")
        return self.future[years_out] if years_out else self.recruits

    def set_recruiting_plan(self, plan, years_out=0, nil=None):
        """plan: {recruit id: hours per week}. Everyone on it has a scholarship offer.
        nil: {recruit id: NIL offer} with manual NIL (next year's class only); None keeps the
        current offers."""
        self._require_season_recruiting()
        if self.auto_recruiting:
            raise ValueError("Turn off automatic recruiting to set your own plan.")
        rec = self.recruiting_class(years_out)
        offers = None
        if nil is not None and not years_out and self.manual_nil_offers:
            offers = self._clean_amounts(nil)
            offers = {pid: a for pid, a in offers.items() if plan.get(pid)}
            self._check_nil_budget(self.retention, rec.nil_deals, offers, rec.spots)
        rec.set_plan(plan)
        if offers is not None:
            rec.nil_offers = offers
        self.save()

    def suggest_recruiting_plan(self, years_out=0):
        """Fill in the plan once with what the assistants would do."""
        self._require_season_recruiting()
        rec = self.recruiting_class(years_out)
        rec.plan = rec.auto_plan()
        rec.nil_offers = {pid: a for pid, a in rec.nil_offers.items() if pid in rec.plan}
        rec.staff_nil()
        self.save()

    def scout(self, ovr=(), potential=(), years_out=0):
        """Spend scouting points to uncover the overall and/or potential of these recruits.
        In the offseason they come from the offseason board. Returns the points spent."""
        if self.phase == "recruiting":
            people = {r["id"]: r for r in self.offseason_state["board"]}
        else:
            self._require_season_recruiting()
            people = self.recruiting_class(years_out).by_id
        unknown = (set(ovr) | set(potential)) - set(people)
        if unknown:
            raise ValueError(f"Not in this recruiting class: {sorted(unknown)[:5]}")
        spent = self.scouts.scout([(people[i], OVR) for i in ovr] + [(people[i], POTENTIAL) for i in potential])
        self.save()
        return spent

    def recruit_ratings(self, years_out=0):
        """What the user gets to see of recruits: a function from one to his (overall, potential), None
        for what isn't scouted. While ratings are hidden it is "Above" or "Below" the average of the
        recruits in his class with as many stars instead of a number. Transfers are compared with the
        other transfers."""
        if not self.hide_ratings:
            return self.scouts.report
        if self.phase == "recruiting":
            board = self.offseason_state["board"]
            transfers = [r for r in board if r.get("portal")]
            people = self.recruits.pool if self.recruits else [r for r in board if not r.get("portal")]
        else:
            transfers, people = [], self.recruiting_class(years_out).pool
        group = lambda r: "transfer" if r.get("portal") else r["recruiting"]["stars"]  # noqa: E731
        groups = {}
        for r in [*transfers, *people]:
            groups.setdefault(group(r), []).append(r)
        # Somebody alone at his star level is compared with the whole class
        means = {k: class_means(rows if len(rows) > 1 or k == "transfer" else people) for k, rows in groups.items()}
        return lambda r: self.scouts.compare(r, means[group(r)])

    def ask_scouts(self, years_out=0):
        """Let the assistants spend the points on whoever suits the team."""
        if self.phase == "recruiting":
            self._staff_scouting()
        else:
            self._require_season_recruiting()
            self.recruiting_class(years_out).auto_scout(limit=40)
        self.save()

    def drop_verbal(self, pid, years_out):
        """Take back the scholarship from a later class's verbal commitment."""
        self._require_season_recruiting()
        self.recruiting_class(years_out).release(pid)
        self.save()

    def season_recruit_rows(self, limit=None, stars=None, positions=None, interest=None, targets_only=False,
                            years_out=0, considering_only=True):
        """Uncommitted recruits for the in-season board, best ranked first. considering_only: just the
        ones who have the user's program on their list."""
        self._require_season_recruiting()
        rec = self.recruiting_class(years_out)
        rows, ratings = [], self.recruit_ratings(years_out)
        for r in rec.tracked:
            pid, info = r["id"], r["recruiting"]
            if pid in rec.commits or (targets_only and pid not in rec.plan):
                continue
            if considering_only and not rec.considers_user(pid):
                continue
            if (stars and info["stars"] not in stars) or (positions and r["position"] not in positions):
                continue
            label, place = rec.interest(pid)
            if interest and label not in interest:
                continue
            ovr, pot = ratings(r)
            rivals = rec.rival_scores(pid)
            considered = rec.considers_user(pid)
            rows.append({
                "id": pid, "hours": rec.plan.get(pid, 0.0), "name": full_name(r), "position": r["position"],
                "stars": info["stars"], "rank": info["rank"], "hometown": info["hometown"],
                "height_in": r["measurables"]["height_in"], "weight_lb": r["measurables"]["weight_lb"], "ovr": ovr, "potential": pot,
                "cares_about": cares_about(r, rec.cfg), "schools": len(rec.lists[pid]),
                "place": place, "chance": round(rec.win_probability(pid), 3), "trend": rec.trend(pid) if considered else None,
                "cold": considered and rec.cold(pid), "quiet": rec.quiet.get(pid, 0), "next": self._next_step(rec, pid),
                "interest": label, "stage": rec.stage(pid), "invested": rec.invested.get(pid, 0.0),
                "rivals": ", ".join(self.team_name(t) for t in sorted(rivals, key=lambda t: -rivals[t])[:3]),
                **({"nil_offer": rec.nil_offers.get(pid, 0.0), "nil_market": rec.nil.market(r)} if rec.nil else {}),
            })
            if limit and len(rows) >= limit:
                break
        return rows

    @staticmethod
    def _next_step(rec, pid, week=None, step=None):
        """What he does next, and in how many weeks."""
        step = step or rec.next_step(pid)
        return {"what": step["what"], "size": step["size"], "weeks": step["week"] and step["week"] - (rec.week if week is None else week)}

    def recruiting_news(self, n=None, mine_only=False):
        """Top lists and decisions, newest first."""
        if not self.recruits:
            return []
        rows = [x for x in self.recruits.news[::-1] if not mine_only or x.get("target") or x["kind"] in ("signed", "lost")]
        keys = ("week", "kind", "id", "name", "position", "stars", "rank", "class")
        return [{**{k: x[k] for k in keys}, "target": bool(x.get("target")), "team": x["team"] and self.team_name(x["team"]), "team_id": x["team"],
                 "teams": [self.team_name(t) for t in x.get("teams", ())], "listed": self.team_id in x.get("teams", ())} for x in rows[:n]]

    def announcements(self, n=40):
        """What recruits the user was after announced this season, oldest first, with everything it takes to explain it."""
        out = []
        for i, x in enumerate(self.recruits.news if self.recruits else ()):
            if not x.get("target"):
                continue
            chances, (rival, why) = dict(x.get("chances") or ()), x.get("why") or (None, [])
            shown = x.get("teams") or sorted(chances, key=lambda t: -chances[t])
            out.append({
                **{k: x[k] for k in ("kind", "week", "name", "position", "stars", "rank", "class")}, "id": f"{self.season.season}:{i}", "recruit": x["id"],
                "years_out": x["class"] - self.recruits.class_year, "team": x["team"] and self.team_name(x["team"]), "team_id": x["team"],
                "listed": self.team_id in x.get("teams", ()), "place": x.get("place"), "was": x.get("was"), "hours": x.get("hours", 0.0),
                "surprise": bool(x.get("surprise")), "rival": rival and self.team_name(rival), "why": edges(dict(why)),
                "next": self._next_step(None, None, x["week"], x["next"]) if x.get("next") else None,
                "schools": [{"id": t, "team": self.team_name(t), "chance": chances.get(t), "you": t == self.team_id} for t in shown]})
        return out[-n:]

    def recruit_detail(self, pid, years_out=0):
        """Everything there is to know about how one recruit's decision is going."""
        spring = self.phase == "recruiting" and not years_out
        if spring:
            people = self._board
        else:
            self._require_season_recruiting()
            people = self.recruiting_class(years_out).by_id
        rec = self.recruiting_class(years_out) if self.recruits else None
        if pid not in people:
            raise ValueError("He isn't in this recruiting class any more.")
        r, info = people[pid], people[pid]["recruiting"]
        ovr, potential = self.recruit_ratings(years_out)(r)
        named = (rec.announced.get(pid) if rec else None) or []
        out = {
            "id": pid, "name": full_name(r), "position": r["position"], "stars": info.get("stars"), "rank": info.get("rank"), "hometown": info.get("hometown"),
            "height_in": r["measurables"]["height_in"], "weight_lb": r["measurables"]["weight_lb"], "ovr": ovr, "potential": potential,
            "from": self.team_name_or_id(r["portal"]["from"]) if r.get("portal") else None, "spring": spring,
            "likes": [{"what": WORDS[k], "much": round(v, 2)} for k, v in sorted(interest.priorities(r, self.settings["recruiting"]).items(), key=lambda x: -x[1])],
            "lists": [{"week": x["week"], "teams": [{"id": t, "team": self.team_name(t), "you": t == self.team_id} for t in x["teams"]]} for x in named]}
        detail = self._spring_detail(r) if spring else self._season_detail(rec, pid)
        rival, diff = detail.pop("reasons")
        return {**out, **detail, "versus": {"id": rival, "team": self.team_name(rival), "rows": edges(diff)} if rival else None}

    def _standings(self, chances, full=()):
        return [{"id": t, "team": self.team_name(t), "chance": round(x, 3), "you": t == self.team_id, "full": t in full} for t, x in chances.items()]

    def _season_detail(self, rec, pid):
        team, considered, chances = rec.commits.get(pid), rec.considers_user(pid), rec.chances(pid)
        label, place = rec.interest(pid)
        out = {"stage": rec.stage(pid), "class_year": rec.class_year, "week": rec.week, "interest": label, "place": place, "considered": considered,
               "left_out": pid in rec.out, "committed_to": team and {"id": team, "team": self.team_name(team), "you": team == self.team_id, "week": rec.commit_week[pid]}}
        if team:
            return {**out, "standings": [], "reasons": (None, {})}
        step, most = self._next_step(rec, pid), rec.ic["max_hours_per_recruit"]
        weeks = step["weeks"] or max(1, rec.total_weeks - rec.week)
        full = {t for t in chances if not rec._takes(t, rec.by_id[pid]["position"])}
        return {**out, "chance": round(chances.get(self.team_id, 0.0), 3), "full": self.team_id in full, "trend": rec.trend(pid) if considered else None,
                "cold": considered and rec.cold(pid), "quiet": rec.quiet.get(pid, 0), "hours": rec.plan.get(pid, 0.0), "invested": rec.invested.get(pid, 0.0),
                "next": step, "standings": self._standings(chances, full), "reasons": rec.reasons(pid) if considered else (None, {}),
                "outlook": {"weeks": weeks, "rows": [{"hours": h, "chance": round(rec.outlook(pid, h, weeks), 3)} for h in (0, most // 4, most // 2, most)]}
                if considered else None}

    def _spring_detail(self, r):
        st, cfg, pid = self.offseason_state, self.settings["recruiting"], r["id"]
        mult, effort = self.settings.get("transfer_portal", {}).get("playing_time_weight_multiplier", 1.0), self._effort.get(r["id"], {})
        origin = r["portal"]["from"] if r.get("portal") else None
        label, place = self.interest_label(r)
        considered, parts = place is not None, {}
        for t in st["lists"][pid]:
            if t != origin and (t == self.team_id or recruiting.has_room(st["schools"][t]["needs"], r["position"])):
                parts[t] = {**interest.parts(r, st["schools"][t], cfg, mult), "work": effort.get(t, 0.0) + self._extra_points(t, r)}
                if self.nil:
                    parts[t]["nil"] = self._nil_points(t, r)
                    parts[t]["work"] -= parts[t]["nil"]
                parts[t]["offer"] = cfg.get("offer_bonus", 0.0) if t == self.team_id else 0.0
        scores = {t: sum(v.values()) for t, v in parts.items()}
        weights = {t: math.exp((s - max(scores.values())) / cfg["decision_randomness"]) for t, s in scores.items()}
        total = sum(weights.values()) or 1.0
        chances = dict(sorted(((t, w / total) for t, w in weights.items()), key=lambda x: -x[1]))
        rival = next((t for t in chances if t != self.team_id), None)
        return {"stage": "Decides on signing day", "interest": label, "place": place, "considered": considered, "committed_to": None, "left_out": False,
                "chance": round(chances.get(self.team_id, 0.0), 3), "offered": pid in self.offers, "standings": self._standings(chances), "outlook": None,
                "next": {"what": "signing", "weeks": None, "size": None},
                "reasons": (rival, {k: v - parts[rival][k] for k, v in parts[self.team_id].items()}) if rival and considered and self.team_id in parts else (None, {})}
