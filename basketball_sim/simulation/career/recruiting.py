"""Recruiting during the season."""
from basketball_sim.simulation.recruiting.interest import cares_about
from basketball_sim.simulation.recruiting.scouts import OVR, POTENTIAL, class_means
from basketball_sim.simulation.recruiting.season_recruiting import full_name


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
            label, _ = rec.interest(pid)
            if interest and label not in interest:
                continue
            ovr, pot = ratings(r)
            rivals = rec.rival_scores(pid)
            rows.append({
                "id": pid, "hours": rec.plan.get(pid, 0.0), "name": full_name(r), "position": r["position"],
                "stars": info["stars"], "rank": info["rank"], "hometown": info["hometown"],
                "height_in": r["measurables"]["height_in"], "weight_lb": r["measurables"]["weight_lb"], "ovr": ovr, "potential": pot,
                "cares_about": cares_about(r, rec.cfg), "schools": len(rec.lists[pid]),
                "interest": label, "stage": rec.stage(pid), "invested": rec.invested.get(pid, 0.0),
                "rivals": ", ".join(self.team_name(t) for t in sorted(rivals, key=lambda t: -rivals[t])[:3]),
                **({"nil_offer": rec.nil_offers.get(pid, 0.0), "nil_market": rec.nil.market(r)} if rec.nil else {}),
            })
            if limit and len(rows) >= limit:
                break
        return rows

    def recruiting_news(self, n=None, mine_only=False):
        """Commitments, newest first."""
        if not self.recruits:
            return []
        rows = [x for x in self.recruits.news[::-1] if not mine_only or x["kind"] != "other"]
        return [{**x, "team": self.team_name(x["team"])} for x in rows[:n]]
