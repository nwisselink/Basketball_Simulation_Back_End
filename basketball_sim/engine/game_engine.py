import math
import random

from basketball_sim.engine.boxscore import STAT_KEYS, DataManager, display_name, draw, likely_spot, shot_text, shot_zone
from basketball_sim.engine.possession import Possession
from basketball_sim.engine.tactics import (
    BLOCKS, DEFAULT_ENGINE, DEFAULT_TACTICS, DEFENSE, EDGE_MAKE_PROB, LIVE, NEUTRAL, SHOTS, TEMPO,
)
from basketball_sim.entities import data_loader


class Game:
    track = False     # keep a possession log (see _log_possession); changes nothing about the game
    _current = None   # the possession being played, while tracking
    # What the engines with plays (intermediate.py, advanced.py) do differently
    model = "simple"
    defenses = DEFENSE
    zone_call, press_call = "Zone", "Press"  # what the other bench goes to
    team_fatigue = LIVE["fatigue_make_prob"]
    _units = None  # {lineup: possession.Unit}, see units
    _flagrant = 0  # the last foul: 1 or 2 if it was a flagrant
    edge = 0.0  # points the home team is better by than its players, see simulation/coaching/difficulty.py

    def __init__(self, home_team, away_team, rules=None, engine=None,
                 neutral_site=False, rng=None, possessions_per_team=None):
        self.home = home_team
        self.away = away_team
        """rules / engine default to data/cbb/rules/ncaa_rules.json and sim_settings.json."""
        self.rules = rules or data_loader.load_cbb_rules()
        if engine is None:
            engine = data_loader.load_cbb_settings().get("engine", {})
        self.cfg = {**DEFAULT_ENGINE, **engine}
        self.neutral_site = neutral_site
        self.rng = rng or random.Random()
        self.data = DataManager()

        g = self.rules["game"]
        self.periods = g["periods"]
        self.period_seconds = g["period_length_minutes"] * 60
        self.ot_seconds = g["overtime_length_minutes"] * 60
        self.shot_clock_full = self.rules["shot_clock"]["full_seconds"]
        self.shot_clock_oreb = self.rules["shot_clock"]["offensive_rebound_reset_seconds"]
        f = self.rules["fouls"]
        self.one_and_one_at = f.get("one_and_one_at")
        self.double_bonus_at = f.get("double_bonus_at")

        self.score = {"home": 0, "away": 0}
        self.period_scores = []
        self.team_fouls = {"home": 0, "away": 0}
        self.possession_count = 0

        self.live = False
        self.plays = []
        self.possession_log = []
        self.tactics = {side: self.default_tactics(side) for side in ("home", "away")}
        self.scoring_run = (None, 0)  # side on a scoring run, unanswered points

        if possessions_per_team is None:
            possessions_per_team = self._pace()
        self.possessions_per_team = possessions_per_team

    def __getstate__(self):
        return {k: v for k, v in self.__dict__.items() if k != "_units"}

    @property
    def units(self):
        """The lineups that have played, with their totals. Never saved, because it is quick to make again."""
        if self._units is None:
            self._units = {}
        return self._units

    # -------------------
    # Setup helpers
    # -------------------
    def default_tactics(self, side):
        return dict(DEFAULT_TACTICS)

    def check_tactics(self, side, changes):
        """Raise ValueError for calls that make no sense (beyond tactic_choices)."""

    def plan_tactics(self, side, plan):
        """The tactics a gameplan (simulation/coaching/scouting.py) changes. This engine only knows tempo,
        shots, defense and a go-to player."""
        ours, choices = {p.id for p in getattr(self, side).roster}, self.tactic_choices()
        return {k: v for k, v in (plan.get("scheme") or {}).items()
                if v in choices.get(k, ()) or k == "go_to" and v in ours}

    def apply_gameplan(self, side, plan):
        self.tactics[side].update(self.plan_tactics(side, plan))

    def _guarding(self, team):
        """What the defense this team is in does (tactics.DEFENSE, or the engine's own table)."""
        return self.defenses[self.tactics[self._side(team)]["defense"]]

    def tactic_choices(self):
        """The options for every tactic picked from a list."""
        return {"tempo": list(TEMPO), "shots": list(SHOTS), "defense": list(self.defenses)}

    def _pace(self):
        base = self.cfg["possessions_per_team"]
        tempo = [t.coach.get("pace", 0.5) for t in (self.home, self.away)]
        adj = (sum(tempo) / 2 - 0.5) * 10
        return max(50, round(self.rng.gauss(base + adj, self.cfg["pace_std"])))

    @staticmethod
    def _three_point_mult(team):
        """Coach three_point_emphasis 0..1 -> 0.6x..1.4x three-point attempts (0.5 = neutral)."""
        emphasis = team.coach.get("three_point_emphasis", 0.5)
        return 0.6 + 0.8 * max(0.0, min(1.0, emphasis))

    def _side(self, team):
        return "home" if team is self.home else "away"

    # -------------------
    # Run Game
    # -------------------
    def run(self):
        self.start()
        while not self.finished:
            self.step()
        return self.result()

    def start(self):
        for team in (self.home, self.away):
            team.reset_for_game()
        self.offense, self.defense = ((self.home, self.away) if self.rng.random() < 0.5
                                      else (self.away, self.home))
        self.period = 1
        self.clock = self.period_seconds  # left in the period
        self.finished = False
        self._period_start = dict(self.score)

    @property
    def overtimes(self):
        return max(0, self.period - self.periods)

    def _possession_seconds(self):
        """Average possession length, so that both teams get possessions_per_team each."""
        if self.overtimes:
            per_team = self.possessions_per_team * self.ot_seconds / (self.periods * self.period_seconds)
            return self.ot_seconds / max(2, 2 * round(per_team))
        return self.periods * self.period_seconds / (2 * self.possessions_per_team)

    def step(self):
        """Play one possession, and close the period when its clock runs out."""
        if self.finished:
            return
        seconds = self._possession_seconds()
        if self.live:
            seconds = self._live_seconds(seconds)
        if self.clock - seconds < 0.5:
            seconds = self.clock
        self.clock -= seconds
        self._play_possession(self.offense, self.defense, seconds)
        self.offense, self.defense = self.defense, self.offense
        if self.clock <= 0:
            self._end_period()

    def _end_period(self):
        self._close_period(self._period_start)
        self._period_start = dict(self.score)
        if self.period >= self.periods and self.score["home"] != self.score["away"]:
            self.finished = True
            self._event("period", None, "Final")
            return
        if self.live:
            self._event("period", None, "Halftime" if self.period * 2 == self.periods
                        else f"End of {self.period_name()}")
            for p in self.home.roster + self.away.roster:
                p.fatigue = max(0, p.fatigue - (0.1 if self.period >= self.periods else 0.3))
        self.period += 1
        if self.overtimes:
            self.clock = self.ot_seconds
            if self.rules["fouls"].get("team_fouls_reset") == "per_period":
                self.team_fouls = {"home": 0, "away": 0}
        else:
            self.clock = self.period_seconds
            if self._fouls_reset_now(self.period):
                self.team_fouls = {"home": 0, "away": 0}

    # -------------------
    # Coached games (see simulation/coaching/live_game.py). None of this runs in ordinary sims.
    # -------------------
    def go_live(self):
        """Turn on play-by-play, tactics, fatigue and momentum. Call before start()."""
        self.live = True

    def minutes_gone(self):
        length = self.ot_seconds if self.overtimes else self.period_seconds
        before = min(self.period - 1, self.periods) * self.period_seconds + max(0, self.overtimes - 1) * self.ot_seconds
        return (before + length - self.clock) / 60

    def period_name(self):
        if self.overtimes:
            return "OT" if self.overtimes == 1 else f"{self.overtimes}OT"
        names = {1: "1st", 2: "2nd", 3: "3rd"}
        return f"{names.get(self.period, f'{self.period}th')} {'half' if self.periods == 2 else 'quarter'}"

    def _event(self, kind, side, text, **extra):
        """Add to the play-by-play. side: "home" / "away" / None."""
        if self.live:
            self.plays.append({"kind": kind, "side": side, "text": text, "period": self.period,
                               "period_name": self.period_name(), "clock": round(self.clock),
                               "home": self.score["home"], "away": self.score["away"], **extra})

    def _live_seconds(self, seconds):
        off, dfn = self.tactics[self._side(self.offense)], self.tactics[self._side(self.defense)]
        if dfn["foul"]:
            return 5.0
        return min(self.shot_clock_full, seconds * TEMPO[off["tempo"]]["seconds"]
                   * self._guarding(self.defense)["seconds"])

    def _live_modifiers(self, offense, defense):
        """What tactics, tired legs and momentum do to this possession."""
        off = self.tactics[self._side(offense)]
        mods = dict(NEUTRAL)
        for effects in (TEMPO[off["tempo"]], SHOTS[off["shots"]], self._guarding(defense)):
            for k, v in effects.items():
                if k in ("two", "three"):
                    mods[k] += v
                elif k in mods:
                    mods[k] *= v

        def tired(team):
            lineup = team.get_lineup()
            return sum(max(0.0, p.fatigue) for p in lineup) / max(1, len(lineup))

        legs = self.team_fatigue * (tired(defense) - tired(offense)) if self.team_fatigue else 0.0
        run_side, run_points = self.scoring_run
        heat = LIVE["momentum_make_prob"] if run_points >= LIVE["momentum_run"] else 0.0
        boost = legs + (heat if run_side == self._side(offense) else -heat)
        mods["two"] += boost
        mods["three"] += boost
        mods["go_to"] = off["go_to"]
        return mods

    def _modifiers(self, offense, defense):
        return self._live_modifiers(offense, defense) if self.live else NEUTRAL

    def _fouls_reset_now(self, period):
        mode = self.rules["fouls"].get("team_fouls_reset")
        if mode == "per_period":
            return True
        if mode == "per_half":
            return period == self.periods // 2 + 1
        return False

    def _close_period(self, start):
        self.period_scores.append({
            "period": len(self.period_scores) + 1,
            "home": self.score["home"] - start["home"],
            "away": self.score["away"] - start["away"],
        })

    # -------------------
    # One possession (may contain offensive rebounds)
    # -------------------
    def _play_possession(self, offense, defense, seconds):
        self.possession_count += 1
        cfg = self.cfg
        side = self._side(offense)
        if self.track:
            self._log_possession(side, seconds)
        bonus = 0.0
        if not self.neutral_site and offense is self.home:
            bonus = cfg["home_court_make_prob_bonus"]
        bonus += EDGE_MAKE_PROB * (self.edge if offense is self.home else -self.edge)
        mods = self._modifiers(offense, defense)
        other = self._side(defense)

        if self.live and self.tactics[other]["foul"]:
            self._foul_on_purpose(offense, defense, side)
            self._after_possession(offense, defense, seconds, mods)
            return

        shot_clock = self.shot_clock_full
        for _ in range(cfg["max_offensive_rebound_chain"] + 1):
            off_lineup = offense.get_lineup()
            def_lineup = defense.get_lineup()

            # Non-shooting foul before the play (reach-in, off-ball, etc.)
            if def_lineup and self.rng.random() < cfg["non_shooting_foul_rate"] * mods["fouls"]:
                fouls = self._commit_foul(defense)
                if self._flagrant:  # two free throws, and the offense starts over with the ball
                    self._free_throws(self._weighted(off_lineup, "ball_handling"), 2, side)
                    shot_clock = self.shot_clock_full
                    continue
                if self._in_bonus(fouls):
                    self._bonus_free_throws(off_lineup, fouls, side)
                    break

            result = self._run_possession(offense, off_lineup, def_lineup, shot_clock, bonus, mods)

            kind = result["type"]
            if self.track:
                self._log_play(result)

            if kind.startswith("turnover"):
                self.data.log(result["player"], "TOV")
                stolen = ""
                if kind == "turnover_live" and self.rng.random() < cfg["steal_share_of_live_turnovers"]:
                    thief = result.get("thief") or self._weighted(def_lineup, "perimeter_defense")
                    self.data.log(thief, "STL")
                    stolen = f", stolen by {display_name(thief)}"
                if self.live:
                    self._event("turnover", side, f"{display_name(result['player'])} turnover{stolen}{result.get('how', '')}")
                break

            if kind.endswith("_make") or kind == "free_throws":
                value = result.get("points") or result.get("value")
                shooter = result["shooter"]
                self._made_fg(shooter, value, side, off_lineup, result)
                if kind == "free_throws":  # and-one
                    self._commit_foul(defense, result.get("defender"))
                    self._free_throws(shooter, result["shots"], side)
                    if self._flagrant:
                        shot_clock = self.shot_clock_full
                        continue
                break

            # Missed shot
            shooter = result["shooter"]
            value = result["shot_type"]
            if self.rng.random() < cfg["shooting_foul_on_miss_rate"] * mods["fouls"] * result.get("fouls", 1.0):
                if self.track:
                    self._drop_shot()  # a fouled miss isn't a shot attempt
                self._commit_foul(defense, result.get("defender"))
                self._free_throws(shooter, value, side)
                if self._flagrant:
                    shot_clock = self.shot_clock_full
                    continue
                break

            self.data.log(shooter, "FGA")
            if value == 3:
                self.data.log(shooter, "3PA")
            blocker = self._blocker(result, def_lineup)
            if blocker:
                self.data.log(blocker, "BLK")

            if self.live:
                self._event("miss", side, f"{display_name(shooter)} misses {shot_text(value, result['distance'])}"
                                         f"{result.get('how', '')}"
                                         + (f", blocked by {display_name(blocker)}" if blocker else ""),
                            shot=self._shot_spot(shooter, value, False, result))
                off_board = kind.endswith("off_rebound")
                self._event("rebound", side if off_board else other,
                            f"{display_name(result['rebounder'])} {'offensive' if off_board else 'defensive'} rebound")
            if kind.endswith("off_rebound"):
                self.data.log(result["rebounder"], "OREB")
                if self.track:
                    self._current["orebs"] += 1
                shot_clock = self.shot_clock_oreb
                continue

            self.data.log(result["rebounder"], "DREB")
            break

        self._after_possession(offense, defense, seconds, mods)

    def _run_possession(self, offense, off_lineup, def_lineup, shot_clock, bonus, mods):
        """One trip up to a turnover, a make or a rebound. Besides what Possession returns, a
        result may name the "assist" (player or None), "thief" and "defender", scale the
        "fouls" on a miss, and say "how" it happened for the play-by-play."""
        cfg = self.cfg
        return Possession(
            off_lineup, def_lineup, rng=self.rng, units=self.units,
            shot_clock=shot_clock,
            base_turnover=cfg["base_turnover"] * mods["turnover"],
            def_reb_weight=cfg["def_reb_weight"] * mods["def_reb"],
            shot_bonus=bonus,
            three_point_mult=self._three_point_mult(offense) * mods["three_rate"],
            two_bonus=mods["two"], three_bonus=mods["three"],
            go_to=mods["go_to"], go_to_weight=LIVE["go_to_weight"], go_to_bonus=LIVE["go_to_make_prob"],
        ).run()

    # -------------------
    # Possession log (tracked teams' games, read by basketball_sim/analytics)
    # -------------------
    def _log_possession(self, side, seconds):
        self._current = {
            "offense": side, "home": [p.id for p in self.home.get_lineup()],
            "away": [p.id for p in self.away.get_lineup()], "points": 0, "end": None, "player": None,
            "orebs": 0, "period": self.period, "seconds": round(seconds, 1), "shots": []}
        self.possession_log.append(self._current)

    def _log_play(self, result):
        """end: rim / mid / three (the last shot), turnover or free_throws."""
        if result["type"].startswith("turnover"):
            self._current.update(end="turnover", player=result["player"].id)
            return
        value = result.get("points") or result.get("value") or result["shot_type"]
        zone, made = shot_zone(value, result["distance"]), "miss" not in result["type"]
        self._current["shots"].append([zone, value if made else 0, result["shooter"].id])
        self._current.update(end=zone, player=result["shooter"].id)

    def _drop_shot(self):
        self._current["shots"].pop()

    def _after_possession(self, offense, defense, seconds, mods):
        """Minutes, fatigue and substitutions."""
        cfg = self.cfg
        minutes = seconds / 60
        stats = self.data.player_stats
        for p in offense.get_lineup() + defense.get_lineup():
            stats[p]["MIN"] += minutes
        for team in (offense, defense):
            before = list(team.get_lineup()) if self.live else None
            legs = mods["legs"] if team is offense else mods["def_legs"]
            team.update_game_progress(
                seconds,
                fatigue_on=cfg["fatigue_per_possession"] * legs,
                recovery_off=cfg["bench_recovery_per_possession"],
            )
            if self.live:
                margin = abs(self.score["home"] - self.score["away"])
                closing = self.period >= self.periods and self.clock <= 240 and margin <= 15
                team.rotate(self.minutes_gone(), closing or bool(self.overtimes))
                self.log_substitutions(team, before)
            else:
                team.substitute()

    def log_substitutions(self, team, before):
        """Play-by-play for whoever changed since the lineup `before`."""
        now = team.get_lineup()
        came, left = [p for p in now if p not in before], [p for p in before if p not in now]
        for p in left:
            if team.is_out(p):
                self._event("foul_out", self._side(team), f"{display_name(p)} has "
                                                          f"{'been ejected' if p.ejected else 'fouled out'}")
        if came:
            self._event("sub", self._side(team), f"In: {', '.join(map(display_name, came))}. "
                                                 f"Out: {', '.join(map(display_name, left))}")

    def _foul_on_purpose(self, offense, defense, side):
        """The defense grabs someone right away, until it leads to free throws."""
        fouls = self._commit_foul(defense, careful=True)
        while not self._in_bonus(fouls):
            fouls = self._commit_foul(defense, careful=True)
        self._bonus_free_throws(offense.get_lineup(), fouls, side)

    def _bonus_free_throws(self, lineup, fouls, side):
        shooter = self._weighted(lineup, "ball_handling")
        if self.double_bonus_at and fouls >= self.double_bonus_at:
            self._free_throws(shooter, 2, side)
        elif self._free_throws(shooter, 1, side):  # one-and-one
            self._free_throws(shooter, 1, side)

    # -------------------
    # Scoring helpers
    # -------------------
    def _made_fg(self, shooter, value, side, lineup, result):
        self.data.log(shooter, "FGA")
        self.data.log(shooter, "FGM")
        self.data.log(shooter, "PTS", value)
        if value == 3:
            self.data.log(shooter, "3PA")
            self.data.log(shooter, "3PM")
        self._add_points(side, value)

        assist = ""
        teammates = [p for p in lineup if p is not shooter]
        if "assist" in result:
            passer = result["assist"]
        else:
            assisted = teammates and self.rng.random() < self.cfg["assist_rate_on_makes"]
            passer = self._weighted(teammates, "passing") if assisted else None
        if passer:
            self.data.log(passer, "AST")
            assist = f" (assist {display_name(passer)})"
        if self.live:
            self._event("score", side, f"{display_name(shooter)} makes {shot_text(value, result['distance'])}"
                                       f"{result.get('how', '')}{assist}", shot=self._shot_spot(shooter, value, True, result))

    def _shot_spot(self, shooter, value, made, result):
        """A shot for the live game's court: x and y in feet from the rim. The simple engine only knows
        how far away it was, so there the angle is a guess."""
        x, y = result.get("spot") or likely_spot(value, result["distance"], f"{self.possession_count} {shooter.id}")
        return {"player": shooter.id, "name": display_name(shooter), "value": value, "made": made,
                "x": round(x, 1), "y": round(y, 1), **({} if "spot" in result else {"guess": True})}

    def _add_points(self, side, points):
        self.score[side] += points
        if self.track:
            self._current["points"] += points
        if self.live:
            hot, run = self.scoring_run
            self.scoring_run = (side, run + points if hot == side else points)

    def _free_throws(self, shooter, attempts, side):
        """Returns True if the last attempt was made."""
        pct = self.cfg["ft_base"] + shooter.ratings["shooting"] * self.cfg["ft_per_rating"]
        pct = max(0.35, min(0.95, pct))
        made, total = False, 0
        if self.track and not (self._current["shots"] and self._current["shots"][-1][1]):  # not an and-one
            self._current.update(end="free_throws", player=shooter.id)
        for _ in range(attempts):
            self.data.log(shooter, "FTA")
            made = self.rng.random() < pct
            if made:
                self.data.log(shooter, "FTM")
                self.data.log(shooter, "PTS", 1)
                self._add_points(side, 1)
                total += 1
        if self.live:
            self._event("free_throw", side, f"{display_name(shooter)} makes {total} of {attempts} "
                                            f"free throw{'s' if attempts > 1 else ''}")
        return made

    # -----------------------
    # Foul Logic
    # -----------------------
    def _commit_foul(self, defense, defender=None, careful=False):
        """Charges a defender (anyone, unless given) and the team. Returns the team's foul count.
        Now and then it is a flagrant (self._flagrant: 1 or 2, else 0), unless they are careful: free
        throws, and the offense keeps the ball. A flagrant 2 or a second flagrant 1 is an ejection."""
        self._flagrant = 0
        lineup = defense.get_lineup()
        # A player who just fouled out stays on the floor until the end of the
        # possession; never charge him again.
        eligible = [p for p in lineup if not defense.is_out(p)] or lineup
        if eligible:
            if defender not in eligible:
                defender = self.rng.choice(eligible)
            defender.fouls += 1
            self.data.log(defender, "FOULS")
            if not careful and self.rng.random() < self._setting("flagrant_share_of_fouls"):
                self._flagrant = 2 if self.rng.random() < self._setting("flagrant_2_share") else 1
                self.data.log(defender, "FLAGRANT")
                defender.flagrants += 1
                defender.ejected = self._flagrant == 2 or defender.flagrants >= 2
        side = self._side(defense)
        self.team_fouls[side] += 1
        if self.live and eligible:
            self._event("foul", side, f"{f'Flagrant {self._flagrant} foul' if self._flagrant else 'Foul'} on {display_name(defender)} ({defender.fouls} personal, "
                                      f"{self.team_fouls[side]} team)")
        return self.team_fouls[side]

    def _setting(self, key):
        return self.cfg.get(key, DEFAULT_ENGINE[key])  # a live game saved before the setting existed

    def _blocker(self, result, defenders):
        """Who blocked this miss, if anybody. Blocks are misses that would have been misses anyway, so
        they don't change shooting: good rim protection is already in the chance to score."""
        if not defenders:
            return None
        roll = self.rng.random()
        if roll >= BLOCKS["most"]:  # no block, whoever defended it
            return None
        shooter, distance = result["shooter"], result["distance"]
        zone = "three" if result["shot_type"] == 3 else "rim" if distance <= 4 else "short" if distance <= 14 else "mid"
        guard, helping, rate = result.get("defender"), BLOCKS["help"][zone], self._setting("block_rates")[zone]
        anyone = (1 + helping * (len(defenders) - 1)) / len(defenders)  # nobody in particular guarded it
        chances = [rate * (anyone if guard is None else 1.0 if p is guard else helping) * math.exp(
            (p.measurables["height"] - BLOCKS["average_height"]) / BLOCKS["height"]
            + (p.ratings["interior_defense"] - shooter.ratings["finishing"]) / BLOCKS["skill"]) for p in defenders]
        if roll >= sum(chances):
            return None
        return self.rng.choices(defenders, weights=chances)[0]

    def _in_bonus(self, team_fouls):
        thresholds = [t for t in (self.one_and_one_at, self.double_bonus_at) if t]
        return bool(thresholds) and team_fouls >= min(thresholds)

    def _weighted(self, players, rating):
        return draw(self.rng, players, [max(1, p.ratings[rating]) for p in players])

    # -----------------------
    # Output
    # -----------------------
    def result(self):
        """Final result, or the box score so far."""
        box = self.data.box_score()

        def team_box(team):
            rows, totals = [], dict.fromkeys(STAT_KEYS, 0)
            for p in team.roster:
                if p not in box:
                    continue
                s = box[p]
                s["MIN"] = round(s["MIN"], 1)
                rows.append({"player_id": p.id, "name": p.name, **s})
                for k in STAT_KEYS:
                    totals[k] += s[k]
            totals["MIN"] = round(totals["MIN"])
            return rows, totals

        home_rows, home_tot = team_box(self.home)
        away_rows, away_tot = team_box(self.away)

        return {
            "home": self.home.id,
            "away": self.away.id,
            "neutral_site": self.neutral_site,
            "final": {"home": self.score["home"], "away": self.score["away"], "overtimes": self.overtimes},
            "winner": self.home.id if self.score["home"] > self.score["away"] else self.away.id,
            "periods": self.period_scores,
            "possessions": round(self.possession_count / 2),  # per team
            "team_stats": {"home": home_tot, "away": away_tot},
            "box_score": {"home": home_rows, "away": away_rows},
            **({"possession_log": self.possession_log} if self.track else {}),
        }
