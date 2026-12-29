"""Playing: the calendar, day by day games, the postseason and games coached live."""
from datetime import date

from basketball_sim.analytics import dynasty
from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.coaching.difficulty import swing
from basketball_sim.simulation.coaching.live_game import LiveGame
from basketball_sim.simulation.league import stats_export
from basketball_sim.simulation.league.league import history_entry
from basketball_sim.simulation.media import commentary
from basketball_sim.simulation.media.media import week_label
from basketball_sim.simulation.recruiting import offseason


class PlayMixin:
    """Part of Career."""

    # -----------------------
    # Playing
    # -----------------------
    def _require(self, *phases):
        if self.phase not in phases:
            raise RuntimeError(f"Not allowed in phase {self.phase!r} (needs {' / '.join(phases)}).")

    def _no_live_game(self):
        if self.live:
            raise RuntimeError("Finish the game you're coaching first.")

    def user_games(self, games):
        return [g for g in games if self.team_id in (g["home"], g["away"])]

    def _week_of(self, day):
        start = date.fromisoformat(self.season.season_cfg["start_date"])
        return (date.fromisoformat(day) - start).days // 7

    def _last_date(self):
        """Date of the last regular season games played."""
        rnd = self.season.round_ids[self.season.next_round - 1]
        return next(g["date"] for g in self.season.schedule if g["round"] == rnd)

    def _end_of_day(self, day):
        """After a date's games: when a new week starts, recruiting moves on and a poll comes out.
        In conference tournament week the bracket projections also change every day."""
        week = self._week_of(day)
        new_week = week > self.week
        if new_week:
            self.week = week
            self._train_until(week)
            self.season.compute_srs()
            if self.recruits:
                win_pct = {t: r.win_pct for t, r in self.season.records.items() if r.games}
                self._advance_recruiting(week, win_pct)
                self._staff_nil()
        if new_week or self.phase == "postseason":
            self.media.update(self.season, self.prestige, day, label=week_label(day, week) if new_week else None)

    def _play_round(self):
        self._no_live_game()
        before = commentary.snapshot(self)
        games = self.season.play_next_round()
        self._end_of_day(self._last_date())
        commentary.write(self, self._last_date(), games, before)
        if self.season.regular_season_done:
            self.season.compute_srs()
            self.season.start_postseason()
            self.media.pick_conference_tournaments(self.season)
            self.phase = "postseason"
        return games

    def play_next_round(self):
        """Play one date of the schedule. Returns this date's games for the user's team."""
        self._require("regular_season")
        games = self._play_round()
        self.season.compute_srs()
        self.save()
        return self.user_games(games)

    def play_until_next_game(self):
        """Play dates until the user's team has played (or the regular season ends)."""
        self._require("regular_season")
        while self.phase == "regular_season":
            mine = self.play_next_round()
            if mine:
                return mine
        return []

    def sim_regular_season(self):
        self._require("regular_season")
        while self.phase == "regular_season":
            self._play_round()
        self.save()

    def _play_postseason_day(self):
        self._no_live_game()
        before, day = commentary.snapshot(self), self.season.next_postseason_date
        games = self.season.play_next_postseason_day()
        self.season.compute_srs()
        if self.season.complete:
            self._complete_season()
        else:
            self._end_of_day(day)
        commentary.write(self, day, games, before)
        if self.phase == "season_complete":
            self.save()
        return games

    def play_next_postseason_day(self):
        """Play one date of the postseason. Returns every game played that day."""
        self._require("postseason")
        self.season.start_postseason()
        games = self._play_postseason_day()
        self.save()
        return games

    def play_until_next_postseason_game(self):
        """Play dates until the user's team has played, a stage ends (Selection Sunday), or
        the season is over. Returns the user's games."""
        self._require("postseason")
        selected = self.field_selected
        while self.phase == "postseason":
            mine = self.user_games(self.play_next_postseason_day())
            if mine or self.field_selected != selected:
                return mine
        return []

    def sim_to_selection_sunday(self):
        self._require("postseason")
        while not self.field_selected:
            self.play_next_postseason_day()

    def play_postseason(self):
        """Play everything that is left of the postseason."""
        self._require("postseason")
        self.season.start_postseason()
        while self.phase == "postseason":
            self._play_postseason_day()

    @property
    def field_selected(self):
        return bool(self.season.ncaa.get("seeds"))

    @property
    def still_alive(self):
        """The user's team has a postseason game coming (its opponent may be undecided)."""
        return any(g["winner"] is None and self.team_id in g["teams"] for g in self.season.postseason_games)

    def sim_rest_of_season(self):
        if self.phase == "regular_season":
            self.sim_regular_season()
        if self.phase == "postseason":
            self.play_postseason()

    # -----------------------
    # Coaching a game live
    # -----------------------
    def start_live_game(self):
        """Play up to the date of the user's next game and tip it off. Returns the LiveGame, or
        None if the phase or the user's season ended first."""
        self._require("regular_season", "postseason")
        self._no_live_game()
        phase, season = self.phase, self.season
        if phase == "postseason":
            season.start_postseason()
        while self.phase == phase and not (self.field_selected and not self.still_alive):
            m = season.next_matchup(self.team_id)
            if m:
                opp = m["away"] if m["home"] == self.team_id else m["home"]
                self.live = LiveGame(season.side(m["home"]), season.side(m["away"]), self.team_id, self.rules,
                                     self.settings["engine"], m["neutral"], seed=self.rng.random(),
                                     edge=self._expected_margin(m), info=m,
                                     game_class=season.game_class(m["home"], m["away"]),
                                     power_edge=season.edge(m["home"], m["away"]) + season.swing(), swing=swing(self.volatility),
                                     opp_plan=self._opponent_plan(opp, m), opp_adjusts=self.opponents.adjusts(opp))
                plan = self.gameplan(opp)
                if plan and self.live.game.model != "simple":
                    self.live.game.apply_gameplan(self.live.user, plan)
                self.save()
                return self.live
            if phase == "regular_season":
                self.play_next_round()
            else:
                self.play_next_postseason_day()
        return None

    def _opponent_plan(self, opp, matchup):
        """What the other coach brings to a live game. The simple engine has no gameplans."""
        plays = self.season.game_class(matchup["home"], matchup["away"]).model != "simple"
        return self.season.gameplan(opp, self.team_id) if plays else None

    @property
    def rules(self):
        return self.season.rules

    def _expected_margin(self, m):
        """Points the user's team should win by, from SRS once there are results."""
        opp = m["away"] if m["home"] == self.team_id else m["home"]
        games = min(1.0, self.games_played() / 10)
        talent = {t: sum(sorted((p.ovr for p in self.season.teams[t].roster), reverse=True)[:9]) / 9
                  for t in (self.team_id, opp)}
        srs = self.season.srs or {}
        edge = games * (srs.get(self.team_id, 0) - srs.get(opp, 0))
        edge += (1 - games) * (3.2 * (talent[self.team_id] - talent[opp]) - self.opponents.power(opp))
        return edge if m["neutral"] else edge + (3 if m["home"] == self.team_id else -3)

    def finish_live_game(self):
        """Record the finished live game and play the rest of that date. Returns the user's games."""
        live = self.live
        if not live:
            raise RuntimeError("You aren't coaching a game.")
        result = live.result()
        self.season.finished_games[(live.info["home"], live.info["away"])] = result
        self.live = None
        if self.phase == "regular_season":
            return self.play_next_round()
        return self.user_games(self.play_next_postseason_day())

    def _complete_season(self):
        season = self.season
        self._train_until(self._week_of(season.season_cfg["championship_game"]))
        if self.recruits:
            self._advance_recruiting(self.recruits.total_weeks, {t: r.win_pct for t, r in season.records.items()})
            self._staff_nil()
        self.media.update(season, self.prestige, season.season_cfg["championship_game"], label="Final")
        season.save()
        stats_export.record_season(season, self.root / "stats", self.prestige)
        dynasty.write_season(season, self.team_id, self.root, self.prestige)
        entry = history_entry(season, self.prestige)
        entry["user_team"] = self.team_id
        entry["user_record"] = self.summary()["record"]
        entry["user_ncaa"] = offseason.ncaa_furthest_round(season.ncaa).get(self.team_id)
        self.history = [e for e in self.history if e["season"] != season.season] + [entry]
        dl.write_json(self.root / "history.json", {"schema": "cbb.history/v1", "seasons": self.history})
        self.phase = "season_complete"
        self.save()
