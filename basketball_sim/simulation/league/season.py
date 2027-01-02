"""Single college basketball season: rosters -> schedule -> regular season ->
conference tournaments -> NCAA Tournament."""
import random
import time
from collections import defaultdict
from datetime import date, timedelta

import numpy as np

from basketball_sim import storage
from basketball_sim.analytics import game_format
from basketball_sim.engine.advanced import AdvancedGame
from basketball_sim.engine.game_engine import Game
from basketball_sim.engine.intermediate import IntermediateGame
from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.coaching.difficulty import swing
from basketball_sim.simulation.coaching.playcalling import staff_calls, staff_looks
from basketball_sim.simulation.league import cbb_rosters, events
from basketball_sim.simulation.league import names as league_names
from basketball_sim.simulation.league.schedule import build_schedule
from basketball_sim.simulation.league.tiers import conference_tier, team_tiers
from basketball_sim.simulation.league.tournament import (
    advance, build_bracket, conference_round_names, seed_ncaa_field,
)
from basketball_sim.simulation.media import awards, ratings
from basketball_sim.simulation.league.success import apply_current_success

# Conference tournaments end this many days before conference_tournaments_end, by tier.
CONF_FINAL_DAYS_EARLY = {"power": 0, "high_major": 0, "mid_major": 1, "low_major": 2}


def _float_totals():
    return defaultdict(float)


class TeamRecord:
    def __init__(self):
        self.w = self.l = self.cw = self.cl = 0
        self.pf = self.pa = 0
        self.games = []  # (opponent, margin)

    @property
    def win_pct(self):
        return self.w / max(1, self.w + self.l)

    @property
    def conf_pct(self):
        return self.cw / max(1, self.cw + self.cl)


# Which engine plays which games: {mode: (engine, every game or only the tracked (user's) teams')}.
# The advanced modes are just "mine" and "all" because saved careers use those names.
ENGINES = {"simple": (Game, True), "mid_mine": (IntermediateGame, False), "mid_all": (IntermediateGame, True),
           "mine": (AdvancedGame, False), "all": (AdvancedGame, True)}


class CBBSeason:
    gameplans = None  # {team: {opponent: gameplan}} for the engines with plays, see scouting.py
    opponents = None  # difficulty.Opponents in a career: how good and how well prepared the computer's teams are
    volatility = 0  # 0 to 100: how often an underdog wins (difficulty.swing)
    practice = None  # {team: points per game} from hard or light practice in a career
    day_lines = None  # the best stat line of every team in the latest day's games, for the media
    keep_logs = False  # log every game for the Analytics Lab (careers), into day_logs until the career saves
    day_logs = None  # [(place in games, home, away, *game_format.pack())]
    league_name = "NCAA"  # for saves from before it could be changed, see names.py
    event_names = None  # {event id: {"name", "about"}}, see names.event()
    _srs_games = None  # how many games self.srs knows about, counted once for each team
    engine_mode = None  # one of ENGINES, or None for the settings file ("engine": {"model": ...})

    def __init__(self, season="2025-26", seed=None, regenerate_rosters=False, log=print, store=None, current_success=None,
                 names=None):
        """names: what everybody is called, from names.load() (None: the default names).
        current_success: 0 to 1, how much new rosters follow real results (None: settings file).
        store: a career's, see basketball_sim/storage. Default data/cbb."""
        self.season = season
        self.store = store = store or storage.base()
        self.seed = seed
        self.rng = random.Random(seed)
        self.log = log or (lambda *a, **k: None)

        self.conferences = dl.load_cbb_conferences()
        self.membership = store.membership(season)
        in_season = {t for m in self.membership.values() for t in m}
        all_teams = {t["id"]: t for t in dl.load_cbb_teams()}
        unknown = in_season - set(all_teams)
        if unknown:
            raise ValueError(f"{season}/conferences.json has team ids missing from teams.json: {sorted(unknown)}")
        self.teams_meta = {t: all_teams[t] for t in all_teams if t in in_season}
        league_names.apply(self, names or league_names.load())
        self.season_cfg = store.read(season, "season")
        self.rules = dl.load_cbb_rules()
        self.settings = dl.load_cbb_settings()
        self.ncaa_cfg = dl.load_ncaa_tournament()
        self.team_conf = {t: c for c, m in self.membership.items() for t in m}

        self.rosters = self._rosters(regenerate_rosters, current_success)
        cfg = self.settings["roster_generation"]
        self.teams = {tid: cbb_rosters.build_team(self.teams_meta[tid], self.rosters[tid], self.rules, cfg,
                                                  conference_tier(self.team_conf.get(tid), self.settings))
                      for tid in self.teams_meta}

        self.records = {tid: TeamRecord() for tid in self.teams}
        self.player_totals = defaultdict(_float_totals)
        self.player_info = {}
        self.games = []
        self.conf_tourney = {}
        self.ncaa = {"first_four": [], "games": []}
        self.srs = {}
        # Every postseason game, played or not (conference tournaments, then the NCAA bracket)
        self.postseason_games = []
        self.finished_games = {}  # (home, away) -> result, see play()
        self.awards = {}  # "conference", "national", "tournament", see awards.py
        self.final_four_lines = []  # box score rows from the last weekend

        # Round-by-round play
        self.schedule = None
        self.round_ids = []
        self.next_round = 0
        # Full box scores are kept only for these teams (e.g. the user's team)
        self.tracked_teams = set()
        self.box_scores = {}  # index into self.games -> full game result

    # Pickling (career saves): the log callable may be a lambda, and Career.load knows the store
    def __getstate__(self):
        state = self.__dict__.copy()
        state["log"] = state["store"] = None
        return state

    def __setstate__(self, state):
        self.__dict__.update(state)
        self.__dict__.setdefault("postseason_games", [])  # saves from older versions
        self.__dict__.setdefault("finished_games", {})
        self.__dict__.setdefault("awards", {})
        self.__dict__.setdefault("final_four_lines", [])
        self.log = lambda *a, **k: None

    # -----------------------
    # Setup
    # -----------------------
    def _rosters(self, regenerate, current_success=None):
        ids = list(self.teams_meta)
        rosters = {} if regenerate else self._saved_rosters(ids)
        missing = [t for t in ids if t not in rosters]
        if rosters:
            self.log(f"Loaded {len(rosters)} rosters from {self.store}")
        if missing:
            self.log(f"Generating rosters for {len(missing)} teams...")
            new = cbb_rosters.generate_all(
                [self.teams_meta[t] for t in missing], self.membership, self.conferences,
                self.season, self.settings["roster_generation"], seed=self.rng.random(),
                settings=self.settings,
            )
            rosters.update(new)
            apply_current_success(rosters, dl.load_current_success(), self.settings["roster_generation"],
                                  current_success, only=new)
            cbb_rosters.set_sizes(new, self.membership, self.settings)
            self.store.write_rosters(self.season, new)
        return rosters

    def _saved_rosters(self, ids):
        saved = self.store.rosters(self.season)
        return {t: saved[t] for t in ids if t in saved}

    # -----------------------
    # Playing games
    # -----------------------
    def game_class(self, home, away):
        """The engine for this matchup (see ENGINES)."""
        mode = self.engine_mode or self.settings["engine"].get("model", "simple")
        engine, every_game = ENGINES[mode]
        return engine if every_game or home in self.tracked_teams or away in self.tracked_teams else Game

    def side(self, team):
        """The Team, ready for a game: the assistants of a computer team have picked its plays and defenses (playcalling.py)."""
        squad = self.teams[team]
        user = self.opponents.user_team if self.opponents else None
        squad.staff_calls, squad.staff_looks = (None, None) if team == user else (staff_calls(squad), staff_looks(squad))
        return squad

    def gameplan(self, team, opponent):
        """The plan saved for this matchup, or one the computer's coach comes up with."""
        plan = (self.gameplans or {}).get(team, {}).get(opponent)
        if not plan and self.opponents and team != self.opponents.user_team:
            plan = self.opponents.plan(self.side(team), self.side(opponent),
                                       (self.gameplans or {}).get(opponent, {}).get(team))
        return plan

    def edge(self, home, away):
        """Points the home team gets from the difficulty settings and from how hard teams practice."""
        power = self.opponents.power(home) - self.opponents.power(away) if self.opponents else 0.0
        return power + self.practice.get(home, 0.0) - self.practice.get(away, 0.0) if self.practice else power

    def swing(self):
        """Points the home team is better by tonight, for no reason (difficulty.swing)."""
        return self.rng.gauss(0, swing(self.volatility)) if self.volatility else 0.0

    def play(self, home, away, neutral, kind, **meta):
        """Play and record a game. A result waiting in self.finished_games (a game the
        user coached live) is recorded instead of simulating that matchup."""
        res = self.finished_games.pop((home, away), None)
        if res is None:
            engine = self.game_class(home, away)
            squads = [self.side(t) if engine.model != "simple" else self.teams[t] for t in (home, away)]
            game = engine(
                *squads, rules=self.rules,
                engine=self.settings["engine"], neutral_site=neutral, rng=self.rng)
            game.track = self.keep_logs or home in self.tracked_teams or away in self.tracked_teams
            game.edge = self.edge(home, away) + self.swing()
            if game.model != "simple":
                for side, team, opponent in (("home", home, away), ("away", away, home)):
                    plan = self.gameplan(team, opponent)
                    if plan:
                        game.apply_gameplan(side, plan)
            res = game.run()
        hs, as_ = res["final"]["home"], res["final"]["away"]

        for tid, pts, opp_pts, opp in ((home, hs, as_, away), (away, as_, hs, home)):
            rec = self.records[tid]
            won = pts > opp_pts
            rec.w += won
            rec.l += not won
            if kind == "conference":
                rec.cw += won
                rec.cl += not won
            rec.pf += pts
            rec.pa += opp_pts
            rec.games.append((opp, pts - opp_pts, kind))

        for side, tid in (("home", home), ("away", away)):
            if self.day_lines is not None and res["box_score"][side]:
                best = max(res["box_score"][side], key=lambda r: (
                    r["PTS"] + 1.2 * r["REB"] + 1.5 * r["AST"] + 2 * r["STL"] + 1.5 * r.get("BLK", 0) - r["TOV"], r["player_id"]))
                self.day_lines.append({**best, "team": tid, "opponent": away if side == "home" else home,
                                       "won": res["winner"] == tid})
            for row in res["box_score"][side]:
                tot = self.player_totals[row["player_id"]]
                if row["MIN"] > 0:
                    tot["GP"] += 1
                for k, v in row.items():
                    if k not in ("player_id", "name"):
                        tot[k] += v
                self.player_info[row["player_id"]] = (row["name"], tid)
                if kind == "ncaa" and meta.get("round") in ("f4", "final") and row["MIN"] > 0:
                    self.final_four_lines.append({"team": tid, **{k: v for k, v in row.items() if k != "name"}})

        self.games.append({
            "type": kind, "home": home, "away": away, "neutral_site": neutral,
            "home_score": hs, "away_score": as_, "overtimes": res["final"]["overtimes"],
            "possessions": res["possessions"], "team_stats": res["team_stats"], **meta,
        })
        if home in self.tracked_teams or away in self.tracked_teams:
            self.box_scores[len(self.games) - 1] = res
        if self.keep_logs:
            if self.day_logs is None:
                self.day_logs = []
            self.day_logs.append((len(self.games) - 1, home, away, *game_format.pack(res)))
        return res["winner"]

    def run(self):
        t0 = time.time()
        self.run_regular_season()
        self.run_postseason()
        self.log(f"Season simulated in {time.time() - t0:.1f}s ({len(self.games)} games)")
        return self

    # -----------------------
    # Regular season, round by round
    # -----------------------
    def events(self):
        """The early-season events from the settings, with what they are called here."""
        return [{**e, **league_names.event(self, e["id"])} for e in
                (self.settings.get("nonconference_scheduling") or {}).get("events") or []]

    def build_schedule(self, agreed=(), strength=None, fields=None):
        """Builds the schedule (once). agreed, strength, fields: see schedule.build_schedule."""
        if self.schedule is None:
            talent = {t: r.get("program_talent", 0) for t, r in self.rosters.items()}
            cfg = self.settings.get("nonconference_scheduling") or {}
            self.schedule = build_schedule(self.season_cfg, self.membership, talent, self.rng,
                                           tiers=team_tiers(self.membership, self.settings),
                                           nc_cfg={**cfg, "events": self.events()}, agreed=agreed,
                                           strength=strength, fields=fields, calendar=self.settings.get("calendar"))
            self.round_ids = sorted({g["round"] for g in self.schedule})
            self.next_round = 0
            self.log(f"Regular season: {len(self.schedule)} games")
        return self.schedule

    @property
    def regular_season_done(self):
        return self.schedule is not None and self.next_round >= len(self.round_ids)

    def play_next_round(self):
        """Plays one date of the schedule. Returns the games played (may be empty at the end)."""
        self.build_schedule()
        if self.regular_season_done:
            return []
        rnd = self.round_ids[self.next_round]
        start = len(self.games)
        if self.day_lines is not None:
            self.day_lines = []
        for g in self.schedule:
            if g["round"] == rnd:
                event = {k: g[k] for k in ("event", "event_name", "event_kind", "event_round", "key")} if g.get("event") else {}
                winner = self.play(g["home"], g["away"], g["neutral_site"], g["type"],
                                   game_id=g["game_id"], date=g["date"], **event)
                if event:
                    events.advance(self.schedule, g, winner, [self.games[-1]["home_score"], self.games[-1]["away_score"]])
        self.next_round += 1
        return self.games[start:]

    def run_regular_season(self):
        self.build_schedule()
        while not self.regular_season_done:
            self.play_next_round()
            if self.next_round % 10 == 0:
                self.log(f"  round {self.next_round}/{len(self.round_ids)}")

    def run_postseason(self):
        while not self.complete:
            self.play_next_postseason_day()

    @property
    def complete(self):
        return bool(self.ncaa.get("champion"))

    # -----------------------
    # Ratings
    # -----------------------
    def compute_srs(self):
        """Simple Rating System: average margin + average opponent rating. Does nothing if no game was played since the last time."""
        recs = self.records
        played = sum(len(r.games) for r in recs.values())
        if self.srs and played == self._srs_games:
            return
        place = {t: i for i, t in enumerate(recs)}
        margin, schedule = np.zeros(len(recs)), np.zeros((len(recs), len(recs)))  # schedule: the share of a team's games against each other team
        for i, r in enumerate(recs.values()):
            if r.games:
                margin[i] = sum(m for _, m, _ in r.games) / len(r.games)
                for opponent, _, _ in r.games:
                    schedule[i, place[opponent]] += 1 / len(r.games)
        srs = margin
        for _ in range(self.settings["ratings"]["srs_iterations"]):
            srs = margin + schedule @ srs
            srs -= srs.mean()
        self.srs, self._srs_games = dict(zip(recs, srs.tolist())), played

    def computer_ratings(self):
        """The three computer rating systems (ratings.py), up to date with the games played."""
        cached = self.__dict__.get("_computer")
        if not cached or cached[0] != len(self.games):
            cached = self._computer = (len(self.games), ratings.compute(self))
        return cached[1]

    def _seed_key(self, t):
        r = self.records[t]
        return (-r.conf_pct, -r.win_pct, -self.srs.get(t, 0))

    # -----------------------
    # Postseason
    # -----------------------
    def start_postseason(self):
        """Seed every conference tournament and put its games on the calendar."""
        if self.conf_tourney:
            return
        self.log("Conference tournaments...")
        self.compute_srs()
        awards.award_stage(self, "conference")
        first_day = date.fromisoformat(self.season_cfg["regular_season_end"]) + timedelta(days=1)
        last_day = date.fromisoformat(self.season_cfg["conference_tournaments_end"])
        for conf, members in self.membership.items():
            setting = self.conferences[conf]["tournament"]["teams"]
            ranked = sorted(members, key=self._seed_key)
            n = len(ranked) if setting == "all" else min(setting, len(ranked))
            field = ranked[:n]
            games = build_bracket(field, conference_round_names(n))
            self.conf_tourney[conf] = {"regular_season_champion": ranked[0], "field": field,
                                       "champion": None if games else ranked[0]}
            if not games:
                continue
            rounds = games[-1]["round_index"] + 1
            slack = max(0, (last_day - first_day).days + 1 - rounds)
            early = min(slack, CONF_FINAL_DAYS_EARLY[conference_tier(conf, self.settings)])
            for g in games:
                day = last_day - timedelta(days=early + rounds - 1 - g["round_index"])
                g.update(stage="conference_tournament", conference=conf, region=None, date=day.isoformat())
            self._add_postseason_games(games)
        if not self.next_postseason_date:
            self._select_ncaa_field()

    def _add_postseason_games(self, games):
        offset = len(self.postseason_games)
        for g in games:
            if g["next"] is not None:
                g["next"] += offset
        self.postseason_games += games

    @property
    def next_postseason_date(self):
        """Date of the next unplayed postseason games, or None."""
        return min((g["date"] for g in self.postseason_games if g["winner"] is None), default=None)

    def play_next_postseason_day(self):
        """Plays one date of the postseason (starting it if needed). Returns the games played.
        When the last conference tournament ends, the NCAA field is picked."""
        if self.complete:
            return []
        self.start_postseason()
        day = self.next_postseason_date
        start = len(self.games)
        if self.day_lines is not None:
            self.day_lines = []
        for g in [g for g in self.postseason_games if g["date"] == day and g["winner"] is None]:
            if g["stage"] == "ncaa":
                self._play_ncaa_game(g)
            else:
                self._play_conference_tournament_game(g)
        if not self.ncaa.get("seeds") and not self.next_postseason_date:
            self._select_ncaa_field()
        return self.games[start:]

    def higher_seed_first(self, g):
        """A postseason game's teams, in the order they are passed to play()."""
        a, b = g["teams"]
        if g["stage"] == "ncaa":
            seeds = self.ncaa["seeds"]
            return (a, b) if seeds[a]["seed"] <= seeds[b]["seed"] else (b, a)
        order = self.conf_tourney[g["conference"]]["field"].index
        return (a, b) if order(a) < order(b) else (b, a)

    def next_matchup(self, team):
        """The team's game on the next date to be played: {"home", "away", "neutral", "date",
        "type", "round"}, or None if it is off that day."""
        if not self.regular_season_done:
            rnd = self.round_ids[self.next_round]
            for g in self.schedule:
                if g["round"] == rnd and team in (g["home"], g["away"]):
                    return {"home": g["home"], "away": g["away"], "neutral": g["neutral_site"], "date": g["date"],
                            "type": g["type"], "round": g.get("event_round"), "event": g.get("event_name")}
            return None
        day = self.next_postseason_date
        for g in self.postseason_games:
            if g["date"] == day and g["winner"] is None and team in g["teams"]:
                home, away = self.higher_seed_first(g)
                return {"home": home, "away": away, "neutral": True, "date": day, "type": g["stage"],
                        "round": g["round"]}
        return None

    def _play_conference_tournament_game(self, g):
        tourney = self.conf_tourney[g["conference"]]
        hi, lo = self.higher_seed_first(g)
        winner = self.play(hi, lo, True, g["stage"], conference=g["conference"], round=g["round"], date=g["date"])
        advance(self.postseason_games, g, winner)
        if g["next"] is None:
            tourney["champion"] = winner

    def _select_ncaa_field(self):
        """Selection Sunday: pick and seed the field, and put the bracket on the calendar."""
        self.compute_srs()  # include conference tournament games
        awards.award_stage(self, "national")
        cfg = self.ncaa_cfg
        regions = cfg["regions"]
        autos = [v["champion"] for v in self.conf_tourney.values()]
        pool = sorted((t for t in self.teams if t not in autos), key=lambda t: -self.srs[t])
        at_large = pool[:cfg["field_size"] - len(autos)]
        bracket, first_four = seed_ncaa_field(autos, at_large, self.srs, regions, self.team_conf, cfg["first_round_matchups"])

        self.ncaa["field"] = {"auto_bids": autos, "at_large": at_large}
        seeds = self.ncaa["seeds"] = {}
        for region, by_seed in bracket.items():
            for s, t in by_seed.items():
                if isinstance(t, str):
                    seeds[t] = {"region": region, "seed": s}
        for ff in first_four:
            for t in ff["teams"]:
                seeds[t] = {"region": ff["region"], "seed": ff["seed"]}

        sunday = date.fromisoformat(self.season_cfg["selection_sunday"])
        offsets = {r["id"]: r["days_after_selection"] for r in cfg["rounds"]}
        round_ids = [r["id"] for r in cfg["rounds"] if r["id"] != "first_four"]
        games = []

        def add(rnd, region, half, teams=(None, None), feeders=(), seed=None):
            """half (0/1): which of the round's days the game is on."""
            days = offsets[rnd]
            idx = len(games)
            games.append({"stage": "ncaa", "round": rnd, "region": region, "conference": None, "seed": seed,
                          "date": (sunday + timedelta(days=days[half % len(days)])).isoformat(),
                          "teams": list(teams), "next": None, "slot": None, "winner": None})
            for slot, f in enumerate(feeders):
                games[f]["next"], games[f]["slot"] = idx, slot
            return idx

        ff_games = [add("first_four", ff["region"], i // 2, ff["teams"], seed=ff["seed"])
                    for i, ff in enumerate(first_four)]
        region_finals = {}
        for r, region in enumerate(regions):
            current = []
            for pod, pair in enumerate(cfg["first_round_matchups"]):
                sides = [bracket[region][s] for s in pair]
                idx = add("r64", region, pod // 2 + r, [t if isinstance(t, str) else None for t in sides])
                for slot, t in enumerate(sides):
                    if not isinstance(t, str):
                        feeder = games[ff_games[t[1]]]
                        feeder["next"], feeder["slot"] = idx, slot
                current.append(idx)
            rnd = 1
            while len(current) > 1:
                # A pod plays its two games two days apart; later rounds split by region.
                current = [add(round_ids[rnd], region, (k if rnd == 1 else 0) + r, feeders=pair)
                           for k, pair in enumerate(zip(current[0::2], current[1::2]))]
                rnd += 1
            region_finals[region] = current[0]
        f4 = round_ids.index("f4")
        semis = [add("f4", "Final Four", 0, feeders=(region_finals[a], region_finals[b]))
                 for a, b in cfg["final_four_pairings"]]
        add(round_ids[f4 + 1], "Final Four", 0, feeders=semis)
        self._add_postseason_games(games)

    def _play_ncaa_game(self, g):
        a, b = g["teams"]
        hi, lo = self.higher_seed_first(g)
        meta = {"seed": g["seed"]} if g["round"] == "first_four" else {}
        winner = self.play(hi, lo, True, "ncaa", round=g["round"], region=g["region"], date=g["date"], **meta)
        advance(self.postseason_games, g, winner)
        if g["round"] == "first_four":
            self.ncaa["first_four"].append({"seed": g["seed"], "region": g["region"], "teams": [a, b],
                                            "winner": winner})
            return
        self.ncaa["games"].append({"round": g["round"], "region": g["region"], "winner": winner,
                                   "teams": [hi, lo], "score": self.games[-1]["home_score"],
                                   "opp_score": self.games[-1]["away_score"]})
        if g["next"] is None:
            region_champs = {e["region"]: e["winner"] for e in self.ncaa["games"] if e["round"] == "e8"}
            self.ncaa.update({
                "region_champions": {r: region_champs[r] for r in self.ncaa_cfg["regions"]},
                "finalists": list(g["teams"]), "champion": winner})
            awards.award_stage(self, "tournament")

    # -----------------------
    # Output
    # -----------------------
    def league_averages(self):
        tot = defaultdict(float)
        home_games = home_wins = 0
        for g in self.games:
            for side, opp in (("home", "away"), ("away", "home")):
                s, o = g["team_stats"][side], g["team_stats"][opp]
                tot["poss"] += g["possessions"]
                for k in ("PTS", "FGA", "3PA", "FTA", "TOV", "OREB"):
                    tot[k] += s[k]
                tot["opp_DREB"] += o["DREB"]
            if not g["neutral_site"]:
                home_games += 1
                home_wins += g["home_score"] > g["away_score"]
        n = 2 * len(self.games)
        return {
            "possessions_per_40": round(tot["poss"] / n, 1),
            "points_per_game": round(tot["PTS"] / n, 1),
            "points_per_100_possessions": round(100 * tot["PTS"] / tot["poss"], 1),
            "three_point_attempt_rate": round(tot["3PA"] / tot["FGA"], 3),
            "free_throw_rate": round(tot["FTA"] / tot["FGA"], 3),
            "turnover_rate": round(tot["TOV"] / tot["poss"], 3),
            "offensive_rebound_rate": round(tot["OREB"] / (tot["OREB"] + tot["opp_DREB"]), 3),
            "home_win_pct": round(home_wins / max(1, home_games), 3),
        }

    def standings(self):
        out = {}
        for conf, members in self.membership.items():
            out[conf] = [
                {"team": t, "conf": f"{self.records[t].cw}-{self.records[t].cl}",
                 "overall": f"{self.records[t].w}-{self.records[t].l}",
                 "srs": round(self.srs[t], 2)}
                for t in sorted(members, key=self._seed_key)
            ]
        return out

    def leaders(self, stat, n=10, min_gp=15):
        rows = []
        for pid, s in self.player_totals.items():
            if s["GP"] >= min_gp:
                name, tid = self.player_info[pid]
                rows.append({"player_id": pid, "name": name, "team": tid,
                             "gp": int(s["GP"]), "per_game": round(s[stat] / s["GP"], 1)})
        return sorted(rows, key=lambda r: -r["per_game"])[:n]

    def summary(self):
        top25 = sorted(self.teams, key=lambda t: -self.srs[t])[:25]
        return {
            "schema": "cbb.season_summary/v1",
            "season": self.season,
            "seed": self.seed,
            "league_averages": self.league_averages(),
            "league_averages_target": self.settings.get("league_averages_target"),
            "top_25_srs": [{"rank": i + 1, "team": t, "record": f"{self.records[t].w}-{self.records[t].l}",
                            "srs": round(self.srs[t], 2)} for i, t in enumerate(top25)],
            "standings": self.standings(),
            "conference_tournaments": self.conf_tourney,
            "ncaa_tournament": self.ncaa,
            "leaders": {k: self.leaders(k) for k in ("PTS", "REB", "AST", "STL", "BLK")},
        }

    def save(self):
        """The schedule and the results, for whoever wants to read them. The simulation never does, so careers don't have them."""
        def write(name, data):
            self.store.write(self.season, name, data)

        write("schedule", {"schema": "cbb.schedule/v1", "season": self.season, "games": self.schedule})
        write("results/season_summary", self.summary())
        write("results/awards", {"schema": "cbb.awards/v1", "season": self.season, **self.awards})
        games = [{k: v for k, v in g.items() if k != "team_stats"} for g in self.games]
        write("results/games", {"schema": "cbb.games/v1", "season": self.season, "games": games})
        stats = []
        for pid, s in self.player_totals.items():
            name, tid = self.player_info[pid]
            stats.append({"player_id": pid, "name": name, "team": tid,
                          **{k: (round(v, 1) if k == "MIN" else int(v)) for k, v in s.items()}})
        write("results/player_stats", {"schema": "cbb.player_stats/v1", "season": self.season,
                                       "players": sorted(stats, key=lambda r: r["player_id"])})
