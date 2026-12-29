"""Player development: how good every program is at it, and the user's training plan."""
from basketball_sim.simulation.helpers import mean_rating
from basketball_sim.simulation.league.tiers import team_tiers
from basketball_sim.simulation.recruiting import development, offseason
from basketball_sim.simulation.recruiting.season_recruiting import full_name

DEVELOPMENT = ("simple", "auto", "manual")


class TrainingMixin:
    """Part of Career."""

    # -----------------------
    # Programs
    # -----------------------
    @property
    def program_development(self):
        """{team: 0-100}: how well every program develops players."""
        if not self._program_dev:
            self._program_dev = {}
        missing = [t for t in self.season.teams if t not in self._program_dev]
        if missing:
            self._program_dev.update(development.new_ratings(
                missing, team_tiers(self.season.membership, self.settings), self.settings["development"], f"{self.slug}|{self.seed}"))
        return self._program_dev

    def development_rows(self):
        """Every program, best at developing players first."""
        ratings, season = self.program_development, self.season
        drafted = {}
        for d in self.drafts or []:
            for p in d["picks"]:
                drafted[p["team"]] = drafted.get(p["team"], 0) + 1
        order = sorted(season.teams, key=lambda t: (-ratings[t], t))
        return [{"rank": i, "team": self.team_name(t), "team_id": t,
                 "conference": season.conferences[season.team_conf[t]]["short_name"], "rating": ratings[t],
                 "grade": development.grade(ratings[t]),
                 "growth": 100 * (development.multiplier(ratings[t], self.settings["development"]) - 1),
                 "drafted": drafted.get(t, 0), "you": t == self.team_id} for i, t in enumerate(order, start=1)]

    # -----------------------
    # The user's plan
    # -----------------------
    def training_plan(self):
        """What the user's team works on: {"programs": {player id: program}, "priority", "intensity"}.
        Whatever the user hasn't set is the staff's choice."""
        players = self.season.rosters[self.team_id]["players"]
        saved = (self.training or {}) if self.development == "manual" else {}
        ids = {p["id"] for p in players}
        priority = saved.get("priority")
        if priority is None:
            priority = development.staff_priority(players, self.program_development[self.team_id], self.settings)
        return {"programs": {p["id"]: saved.get("programs", {}).get(p["id"]) or development.staff_program(p) for p in players},
                "priority": [pid for pid in priority if pid in ids],
                "intensity": saved.get("intensity", "Normal")}

    def set_training(self, programs=None, priority=None, intensity=None):
        """programs: {player id: name from development.PROGRAMS}. priority: up to 3 player ids.
        No arguments: back to the staff's plan."""
        self._require("regular_season", "postseason", "season_complete")
        if self.development != "manual":
            raise ValueError("Set player development to manual in Settings to run training yourself.")
        ids = {p["id"] for p in self.season.rosters[self.team_id]["players"]}
        if (set(programs or ()) | set(priority or ())) - ids:
            raise ValueError("Training is for players on your roster.")
        if set((programs or {}).values()) - set(development.PROGRAMS):
            raise ValueError(f"The program must be one of {', '.join(development.PROGRAMS)}.")
        if len(set(priority or ())) > development.MAX_PRIORITY:
            raise ValueError(f"The staff has extra time for at most {development.MAX_PRIORITY} players.")
        if intensity is not None and intensity not in development.INTENSITY:
            raise ValueError(f"The intensity must be one of {', '.join(development.INTENSITY)}.")
        if programs is None and priority is None and intensity is None:
            self.training = None
        else:
            plan = dict(self.training or {})
            if programs is not None:
                plan["programs"] = {**plan.get("programs", {}), **programs}
            if priority is not None:
                plan["priority"] = list(dict.fromkeys(priority))
            if intensity is not None:
                plan["intensity"] = intensity
            self.training = plan
        self._link_training()
        self.save()

    def _link_training(self):
        """Practice shows in games: heavy or fresh legs, in points per game."""
        points = development.INTENSITY[self.training_plan()["intensity"]]["points"] if self.development != "simple" else 0.0
        self.season.practice = {self.team_id: points} if points else {}

    # -----------------------
    # Growing
    # -----------------------
    def _start_growth(self):
        """A new season: remember where the user's players start."""
        self._growth = {"week": self.week, "share": 0.0, "log": {}, "start": {
            p["id"]: dict(p["ratings"]) for p in self.season.rosters[self.team_id]["players"]}}
        self._link_training()

    def _train_until(self, week):
        """Season practice for every team, up to this week."""
        if self._growth is None:  # a save from before this
            self._start_growth()
        growth, season = self._growth, self.season
        weeks = max(0, week - growth["week"])
        growth["week"] = max(week, growth["week"])
        if self.development == "simple" or not weeks:
            return
        cfg, ratings, plan = self.settings["development"], self.program_development, self.training_plan()
        share = cfg["season_share"] / max(1, self._week_of(season.season_cfg["championship_game"]))
        share *= min(weeks, max(0.0, (cfg["season_share"] - growth["share"]) / share))
        if share <= 0:
            return
        growth["share"] += share
        totals = season.player_totals
        for t, roster in season.rosters.items():
            minutes = {p["id"]: s["MIN"] / s["GP"] for p in roster["players"] if (s := totals.get(p["id"])) and s.get("GP")}
            mine = plan if t == self.team_id else {}
            development.week(roster, ratings[t], self.settings, share, self.rng, minutes, **mine)
            by_id = {p["id"]: p["ratings"] for p in roster["players"]}
            for player in season.teams[t].roster:  # the ones who play the games
                player.ratings.update(by_id[player.id])
                player.ovr = player.calculate_ovr()
        for p in season.rosters[self.team_id]["players"]:
            growth["log"].setdefault(p["id"], []).append(round(mean_rating(p["ratings"]), 2))

    def _summer(self):
        """The function that develops a returning player in the offseason: (player, team, rng)."""
        off, ratings = self.settings["offseason"], self.program_development
        if self._growth is None:
            self._start_growth()
        left, simple = 1 - self._growth["share"], self.development == "simple"
        plan = self.training_plan()
        back = [p for p in self.season.rosters[self.team_id]["players"] if p.get("eligibility_remaining", 1) > 1]
        time = development.attention(back, plan["priority"], self.settings["development"]["priority_bonus"])
        self.growth_report = []

        def grow(p, team, rng):
            mine = team == self.team_id
            before = dict(p["ratings"])
            if simple:
                factor = left * development.multiplier(ratings[team], self.settings["development"])
                offseason.develop(p, {k: v * factor for k, v in off["class_progression"].items()}, off, rng)
            else:
                development.summer(p, ratings[team], self.settings, left, rng, plan["programs"].get(p["id"]) if mine else None,
                                   time.get(p["id"], 1.0) if mine else 1.0)
            if mine:
                start = self._growth["start"].get(p["id"], before)
                gains = {k: p["ratings"][k] - start[k] for k in start}
                self.growth_report.append({
                    "id": p["id"], "name": full_name(p), "position": p["position"], "class": p["class"],
                    "program": None if simple else plan["programs"][p["id"]], "start": round(mean_rating(start), 1),
                    "season": round(mean_rating(before) - mean_rating(start), 1),
                    "summer": round(mean_rating(p["ratings"]) - mean_rating(before), 1),
                    "now": round(mean_rating(p["ratings"]), 1), "gains": gains})
        return grow

    def training_rows(self):
        """The user's players: what they work on, how it's going, and how much room is left."""
        plan, growth = self.training_plan(), self._growth or {"start": {}, "log": {}}
        rows = []
        for p in self.season.rosters[self.team_id]["players"]:
            start = growth["start"].get(p["id"], p["ratings"])
            gains = {k: p["ratings"][k] - start[k] for k in start}
            ovr = mean_rating(p["ratings"])
            rows.append({
                "id": p["id"], "name": full_name(p), "position": p["position"], "class": p["class"], "archetype": p.get("archetype"),
                "height_in": p["measurables"]["height_in"], "weight_lb": p["measurables"]["weight_lb"],
                "program": plan["programs"][p["id"]], "priority": p["id"] in plan["priority"],
                "ovr": round(ovr, 1), "potential": p.get("potential"), "ethic": development.ethic_label(p["id"]),
                "last_year": p.get("eligibility_remaining", 1) <= 1,
                "gain": round(ovr - mean_rating(start), 1), "gains": gains,
                "trend": [round(mean_rating(start), 2)] + growth["log"].get(p["id"], [])})
        return sorted(rows, key=lambda r: r["name"] if self.hide_ratings else -r["ovr"])
