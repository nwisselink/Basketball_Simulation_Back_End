"""Coach one game live: play it a bit at a time and make adjustments in between.

LiveGame wraps the normal engine (engine/game_engine.py) in its "live" mode, which adds
play-by-play, tactics, tired legs, and momentum for both teams. The other bench is run by
a simple AI that slows down, presses, fouls and calls timeouts when the score says so. On the
harder levels (difficulty.py) it also brings a gameplan and changes it during the game.

Everything pickles, so a career can be closed in the middle of a game and resumed.
"""
import math
import random
from statistics import NormalDist

from basketball_sim.engine.boxscore import display_name
from basketball_sim.engine.game_engine import Game
from basketball_sim.simulation.coaching import scouting

MARGIN_SD = 14.0  # spread of final margins around the expected one (measured), for win probability
TIMEOUT_REST = 0.15
STOPS = ("possession", "minute", "stoppage", "period", "end")


class LiveGame:
    # Defaults for games saved before these existed
    swing = 0.0       # what a surprising night is worth in points, see difficulty.swing
    opp_plan = None   # the other coach's gameplan
    opp_adjusts = ()  # when he changes it: "half", "media"

    def __init__(self, home, away, user_id, rules, engine, neutral, seed=None, edge=0.0, info=None,
                 game_class=Game, power_edge=0.0, opp_plan=None, opp_adjusts=(), swing=0.0):
        """edge: points the user's team is expected to win by. info: what game this is
        (date, type, ...), kept for the caller. game_class: one of the engines. power_edge:
        Game.edge. opp_plan, opp_adjusts: the other coach's gameplan, and when he changes it.
        swing: how far off `edge` may be, for the win probability."""
        self.info = info or {}
        self.edge, self.swing = edge, swing
        self.game = game_class(home, away, rules=rules, engine=engine, neutral_site=neutral, rng=random.Random(seed))
        self.game.edge = power_edge
        self.opp_plan, self.opp_adjusts = opp_plan, tuple(opp_adjusts)
        self.user = "home" if home.id == user_id else "away"
        self.opp = "away" if self.user == "home" else "home"
        to = rules.get("timeouts", {})
        self.timeouts = dict.fromkeys(("home", "away"), to.get("per_game", 4))
        self._carry, self._ot_timeouts = to.get("max_carry_to_second_half", 3), to.get("added_per_overtime", 1)
        self._media = to.get("media_timeouts_at_minutes_remaining", [16, 12, 8, 4])
        self.stop_reason = "Tip-off"
        self.margins = [(0.0, 0)]  # (minutes played, user's lead) after every possession

        self.team.manual_subs = self.other.manual_subs = False
        self.game.go_live()
        self.game.track = True
        self.game.start()
        self._opponent_adjusts()

    # -----------------------
    # State
    # -----------------------
    @property
    def team(self):
        return getattr(self.game, self.user)

    @property
    def other(self):
        return getattr(self.game, self.opp)

    @property
    def finished(self):
        return self.game.finished

    @property
    def margin(self):
        return self.game.score[self.user] - self.game.score[self.opp]

    @property
    def tactics(self):
        return self.game.tactics[self.user]

    def minutes_played(self):
        return self.game.minutes_gone()

    def seconds_left(self):
        """Until the end of regulation (or of this overtime)."""
        g = self.game
        return g.clock + max(0, g.periods - g.period) * g.period_seconds

    def win_probability(self):
        if self.finished:
            return 1.0 if self.margin > 0 else 0.0
        share = self.seconds_left() / (self.game.periods * self.game.period_seconds)
        sd = max(0.8, math.hypot(MARGIN_SD * share ** 0.5, self.swing * share))
        return NormalDist().cdf((self.margin + self.edge * share) / sd)

    # -----------------------
    # Time
    # -----------------------
    def advance(self, until="possession"):
        """Play on. until: possession, minute, stoppage (media timeout, period end, opponent
        timeout or one of your players fouling out), period, or end (your assistants call timeouts). Returns the new plays."""
        if until not in STOPS:
            raise ValueError(f"until must be one of {STOPS}")
        first, start = len(self.game.plays), self.minutes_played()
        while not self.finished:
            reason = self._possession()
            side, run = self.game.scoring_run
            if until == "end" and side == self.opp and run >= 8 and self.timeouts[self.user] and not self.finished:
                self.call_timeout()  # simming ahead: the assistants stop the bleeding
            if (until == "possession" or (until == "minute" and self.minutes_played() - start >= 1)
                    or (until == "stoppage" and reason) or (until in ("minute", "period") and reason == "period")):
                break
        return self.game.plays[first:]

    def _possession(self):
        """One possession. Returns why play would stop here, if it does."""
        g = self.game
        period, clock, first = g.period, g.clock, len(g.plays)
        self._opponent_adjusts()
        g.step()
        self.margins.append((round(self.minutes_played(), 2), self.margin))
        if self.finished:
            self.team.manual_subs = False
            self.stop_reason = "Final"
            return "period"
        if g.period != period:
            if g.overtimes:
                for side in self.timeouts:
                    self.timeouts[side] += self._ot_timeouts
            else:
                for side in self.timeouts:
                    self.timeouts[side] = min(self.timeouts[side], self._carry)
            self._opponent_rethinks("half")
            self.stop_reason = next(p["text"] for p in g.plays[::-1] if p["kind"] == "period")
            return "period"
        if any(p["kind"] == "foul_out" and p["side"] == self.user for p in g.plays[first:]):
            self.stop_reason = "One of your players fouled out"
            return "foul_out"
        if self._opponent_timeout():
            self.stop_reason = f"{self.other.name} timeout"
            return "timeout"
        if not g.overtimes and any(clock > m * 60 >= g.clock for m in self._media):
            self.stop_reason = "Media timeout"
            self._opponent_rethinks("media")
            for team in (self.team, self.other):
                self._rest(team, TIMEOUT_REST / 2)
            return "media"
        self.stop_reason = ""
        return None

    # -----------------------
    # The user's calls
    # -----------------------
    def _in_play(self):
        if self.finished:
            raise RuntimeError("The game is over.")

    def set_tactics(self, **changes):
        """tempo, shots, defense (see Game.tactic_choices), foul (True/False), go_to (player id or
        None). The engines with plays add play, switching, coverage, players (see
        schemes.check_players) and attack (an opposing defender's id or None)."""
        self._in_play()
        for key, table in self.game.tactic_choices().items():
            if key in changes and changes[key] not in table:
                raise ValueError(f"{key} must be one of {', '.join(table)}")
        unknown = set(changes) - set(self.game.default_tactics(self.user))
        if unknown:
            raise ValueError(f"Unknown tactics: {sorted(unknown)}")
        if changes.get("go_to") is not None and changes["go_to"] not in {p.id for p in self.team.roster}:
            raise ValueError("The go-to player must be on your roster.")
        self.game.check_tactics(self.user, changes)
        self.tactics.update(changes)

    def set_lineup(self, player_ids):
        """Your five. You make the substitutions from here on (see auto_subs)."""
        self._in_play()
        before = list(self.team.get_lineup())
        self.team.set_lineup(list(player_ids))
        self.team.manual_subs = True
        self.game.log_substitutions(self.team, before)

    def auto_subs(self, on=True):
        self._in_play()
        self.team.manual_subs = not on

    def call_timeout(self):
        self._in_play()
        if not self.timeouts[self.user]:
            raise ValueError("You're out of timeouts.")
        self._timeout(self.user)

    def _timeout(self, side):
        """Rests the five on the floor and ends any scoring run."""
        self.timeouts[side] -= 1
        team = getattr(self.game, side)
        self._rest(team, TIMEOUT_REST)
        self.game.scoring_run = (None, 0)
        self.game._event("timeout", side, f"{team.name} timeout ({self.timeouts[side]} left)")

    @staticmethod
    def _rest(team, amount):
        for p in team.get_lineup():
            p.fatigue = max(0.0, p.fatigue - amount)

    # -----------------------
    # The other bench
    # -----------------------
    def _opponent_adjusts(self):
        g, lead, left = self.game, -self.margin, self.seconds_left()
        late = g.period >= g.periods
        five = self.team.get_lineup()

        def average(key):
            return sum(p.ratings[key] for p in five) / max(1, len(five))

        calls = g.default_tactics(self.opp)
        planned = g.plan_tactics(self.opp, self.opp_plan) if self.opp_plan else {}
        calls.update(planned)
        if "defense" not in planned and average("finishing") - average("shooting") > 5:  # make a poor shooting team shoot
            calls["defense"] = g.zone_call
        if late and left < 480:
            if lead <= -8:
                calls.update(tempo="Push", defense=g.press_call, shots="Shoot threes")
            elif lead >= 8 and left < 300:
                calls["tempo"] = "Slow"
        if late and left <= 45 and -10 <= lead <= -1:
            calls["foul"] = True
        g.tactics[self.opp] = calls

    def _opponent_rethinks(self, when):
        if when not in self.opp_adjusts:
            return
        self.opp_plan, news = scouting.adjust(self.game, self.opp, self.opp_plan or {})
        if news:
            text = " and ".join([", ".join(news[:-1]), news[-1]] if len(news) > 1 else news)
            self.game._event("adjust", self.opp, f"{self.other.name} {text}")

    def _opponent_timeout(self):
        side, run = self.game.scoring_run
        if side == self.user and run >= 8 and self.timeouts[self.opp] > (0 if self.seconds_left() < 480 else 1):
            self._timeout(self.opp)
            return True
        return False

    # -----------------------
    # Views
    # -----------------------
    def player_rows(self, side):
        """Everyone's line so far, the five on the floor first."""
        team = getattr(self.game, side)
        floor = team.get_lineup()
        stats = self.game.data.player_stats
        rows = []
        for p in sorted(team.roster, key=lambda p: -p.minutes):
            s = stats[p] if p in stats else {}
            get = lambda k, s=s: s.get(k, 0)  # noqa: E731
            rows.append({
                "id": p.id, "on": p in floor, "name": display_name(p), "pos": p.position, "ovr": p.ovr,
                "height_in": round(p.measurables["height"]), "weight_lb": round(p.measurables["weight"]),
                "energy": round(100 * (1 - min(1.0, max(0.0, p.fatigue)))), "PF": p.fouls,
                "out": team.is_out(p), "MIN": round(get("MIN")), "PTS": get("PTS"),
                "FG": f"{get('FGM')}-{get('FGA')}", "3PT": f"{get('3PM')}-{get('3PA')}",
                "FT": f"{get('FTM')}-{get('FTA')}", "REB": get("REB"), "AST": get("AST"), "STL": get("STL"), "BLK": get("BLK"),
                "TOV": get("TOV")})
        return sorted(rows, key=lambda r: (not r["on"], -r["MIN"]))

    def team_rows(self):
        """Team comparison: one row per stat, the user's team first."""
        stats = self.game.result()["team_stats"]
        me, you = stats[self.user], stats[self.opp]

        def shots(s, made, tried):
            return f"{s[made]}-{s[tried]}" + (f" ({100 * s[made] / s[tried]:.0f}%)" if s[tried] else "")

        rows = [("Field goals", *(shots(s, "FGM", "FGA") for s in (me, you))),
                ("Threes", *(shots(s, "3PM", "3PA") for s in (me, you))),
                ("Free throws", *(shots(s, "FTM", "FTA") for s in (me, you)))]
        rows += [(label, str(me[k]), str(you[k])) for label, k in (
            ("Rebounds", "REB"), ("Offensive rebounds", "OREB"), ("Assists", "AST"), ("Steals", "STL"),
            ("Blocks", "BLK"), ("Turnovers", "TOV"), ("Fouls", "FOULS"), ("Flagrants", "FLAGRANT"))]
        return [{"stat": a, self.team.name: b, self.other.name: c} for a, b, c in rows]

    def result(self):
        """The finished game, in the engine's result format plus the play-by-play."""
        if not self.finished:
            raise RuntimeError("The game isn't over yet.")
        return {**self.game.result(), "plays": self.game.plays}
