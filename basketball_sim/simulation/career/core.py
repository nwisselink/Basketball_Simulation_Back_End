"""Coach mode: one user-controlled program across seasons.

A career has a store of its own (basketball_sim/storage), so playing it never touches the
batch-sim data in data/cbb/seasons/. The whole career (season in progress included) is
pickled into it after every action, so it can be closed and resumed.

Phases
    regular_season   play rounds one date at a time (or sim to the end)
    postseason       conference tournaments, then the NCAA Tournament, one date at a time
    season_complete  results saved; the offseason can start
    recruiting       departures/portal done; the user makes offers, then signs

High school recruiting for next year runs week by week during the first two phases
(season_recruiting.py). The media poll and bracket projections (media.py) follow the
same weeks.

How much of the job the user does is up to them (set_options, PRESETS):
    auto_recruiting  the assistants handle all recruiting
    nil              off, auto (the staff spends the budget) or manual (nil.py)
    future_classes   also recruit the classes 2 (1) and 3 (2) years out (self.future)
    development      how players improve: simple (once a year), or detailed with training programs, run by
                     the staff (auto) or the user (manual), see recruiting/development.py
    engine           simple, intermediate or advanced, for the user's games or all of them (season.ENGINES)

How good the other programs are is set apart from that (set_opponents, difficulty.py): a level for
how well they prepare, plus team power and recruiting for all of them, a conference or one team.
Every program has a development rating, and players leave for the Pro Basketball Draft (recruiting/draft.py).
After every day of games the media writes a column (commentary.py).

Career is put together from one class per topic (the Mixin files next to this one).
"""
import pickle
import random

from basketball_sim import storage
from basketball_sim.analytics import game_format
from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.career.classes import ClassesMixin
from basketball_sim.simulation.career.draft import DraftMixin
from basketball_sim.simulation.career.money import NilMixin
from basketball_sim.simulation.career.offseason import OffseasonMixin
from basketball_sim.simulation.career.options import OptionsMixin
from basketball_sim.simulation.career.play import PlayMixin
from basketball_sim.simulation.career.recruiting import RecruitingMixin
from basketball_sim.simulation.career.saves import (
    _add_missing, read_pickle, slugify,
)
from basketball_sim.simulation.career.scheduling import SchedulingMixin
from basketball_sim.simulation.career.team import CALLING, TeamMixin
from basketball_sim.simulation.career.training import TrainingMixin
from basketball_sim.simulation.career.views import ViewsMixin
from basketball_sim.simulation.coaching.difficulty import Opponents
from basketball_sim.simulation.league import cbb_rosters
from basketball_sim.simulation.league import names as league_names
from basketball_sim.simulation.league import old_ids
from basketball_sim.simulation.league.league import load_or_init_prestige
from basketball_sim.simulation.league.season import CBBSeason
from basketball_sim.simulation.league.success import apply_current_success
from basketball_sim.simulation.media import commentary
from basketball_sim.simulation.media.media import Media
from basketball_sim.simulation.league.tiers import team_tiers
from basketball_sim.simulation.recruiting import recruiting
from basketball_sim.simulation.recruiting.scouts import Scouts
from basketball_sim.simulation.recruiting.season_recruiting import SeasonRecruiting



def _with_new_ids(old, raw, store):
    """A career from before teams got their made-up ids, and everything its store has, with the new ones."""
    new = read_pickle(old_ids.convert_pickle(raw))
    new.name, new.slug = old.name, old.slug  # what people typed themselves stays, also when it looks like an id
    if old.names:
        new.names = {**old.names, "teams": {old_ids.rename(t): v for t, v in old.names["teams"].items()}}
    new.season.day_logs = [(place, old_ids.rename(home), old_ids.rename(away), game_format.rename(data, old_ids.rename), paths)
                           for place, home, away, data, paths in getattr(old.season, "day_logs", None) or []]
    try:
        store.convert(old_ids.rename, old_ids.convert)
        store.write_save(pickle.dumps(new))  # last: until it is there, the career counts as an old one
    except BaseException:
        store.rollback()
        raise
    return new


class Career(OptionsMixin, PlayMixin, TeamMixin, TrainingMixin, RecruitingMixin, ClassesMixin, NilMixin, OffseasonMixin, DraftMixin,
             SchedulingMixin, ViewsMixin):
    store = None  # where it is kept. Not part of the save
    # Defaults for saves from before these existed
    live = None  # LiveGame in progress
    opponents = None  # difficulty.Opponents
    volatility = 0  # Cinderella volatility, 0 to 100, see set_volatility
    engine_mode = "simple"  # one of season.ENGINES
    nil_mode = "off"
    nil = None  # NilMarket while NIL is on
    future_classes = 0
    future = None  # {years out: SeasonRecruiting} for the later classes
    retention = None  # NIL deals to keep current players: {player id: amount}
    nil_offers = None  # offseason NIL offers: {prospect id: amount}
    development = "simple"  # or "auto" / "manual": detailed, with training programs
    training = None  # the user's training plan, see training.py
    _program_dev = None  # {team: development rating}
    _growth = None  # this season's progress of the user's players
    growth_report = None  # last offseason's
    hide_ratings = False  # the user only sees measurables and stats, on every team
    scouts = None  # scouts.Scouts: what is known about recruits, and the points to learn more
    nil_fixed = None  # offseason NIL offers the user set himself while the staff does the rest
    drafts = None  # [{"season", "year", "picks"}]
    names = None  # what every school and conference is called (names.py); None: the real names of older saves
    payroll = None  # what this season's players were paid: {player id: amount}

    def __init__(self, name, team_id, start_season="2025-26", seed=None,
                 regenerate_rosters=False, overwrite=False, auto_recruiting=False, nil="off", future_classes=0,
                 engine="simple", level="Easy", power=None, cpu_recruiting=None, development="simple",
                 current_success=None, hide_ratings=False, names=None, play_calling="simple", volatility=0,
                 planning=None, owner=storage.EVERYBODY):
        """owner: the user it belongs to.
        names: what every school is called, from names.load() (None: the default names).
        hide_ratings: show measurables instead of ratings, see set_hide_ratings.
        current_success: 0 to 1, how much the starting rosters follow each program's real results
        (None: settings file). level, power, cpu_recruiting, planning: the other programs, see set_opponents."""
        self.opponents = Opponents(team_id, level, power, cpu_recruiting, planning)
        self._check_options(nil, future_classes, engine, development)
        if play_calling not in CALLING:
            raise ValueError(f"play_calling must be one of {', '.join(CALLING)}")
        self.volatility = self._check_volatility(volatility)
        self.name = name
        self.slug = slugify(name)
        self.team_id = team_id
        self.seed = seed
        self.rng = random.Random(seed)
        self.settings = dl.load_cbb_settings()
        self.store = storage.career(self.slug, owner)
        if self.store.exists() and not overwrite:
            raise FileExistsError(f"A career named {self.slug!r} already exists.")
        try:
            self.store.clear()
            self._copy_base_season(start_season, regenerate_rosters, current_success)
            self.history = []
            self.last_reports = None
            self.auto_recruiting = auto_recruiting
            self.hide_ratings = bool(hide_ratings)
            self.names = names or league_names.load()
            self.nil_mode = nil
            self.engine_mode = engine
            self.development = development
            self.future_classes = future_classes
            self._start_season(start_season, reset_prestige=regenerate_rosters, current_success=current_success)
            self.set_play_calling(play_calling)
        except BaseException:
            self.store.rollback()
            raise

    # -----------------------
    # Setup
    # -----------------------
    def _copy_base_season(self, season_id, regenerate, current_success=None):
        base = storage.base()
        for name in ("season", "conferences"):
            self.store.write(season_id, name, base.read(season_id, name))
        if not regenerate:
            rosters = base.rosters(season_id)
            success = dl.load_current_success()
            if rosters and success.get("season") == season_id:  # later seasons have a history of their own
                apply_current_success(rosters, success, self.settings["roster_generation"], current_success)
            cbb_rosters.set_sizes(rosters, dl.load_cbb_season_conferences(season_id), self.settings)
            self.store.write_rosters(season_id, rosters)
            if base.has(season_id, "programs"):
                self.store.write(season_id, "programs", base.read(season_id, "programs"))

    def _start_season(self, season_id, reset_prestige=False, current_success=None):
        self.season = CBBSeason(season_id, seed=self.rng.randrange(2**31), log=None, store=self.store,
                                current_success=current_success, names=self.names)
        if self.team_id not in self.season.teams:
            raise ValueError(f"{self.team_id} is not a Division I team in {season_id}.")
        self.season.tracked_teams = {self.team_id}
        self.season.engine_mode = self.engine_mode
        self.season.volatility = self.volatility
        self.season.keep_logs = True
        self._link_opponents()
        self.prestige = load_or_init_prestige(self.season, self.settings, reset=reset_prestige)
        agreed = self._agreed_games()
        self.season.build_schedule(agreed, strength=self.prestige, fields=self._event_fields(agreed))
        self.phase = "regular_season"
        self.live = None
        self.offseason_state = None
        self.offers = set()
        self._interest_cache = {}
        self._start_weekly()
        self._start_growth()
        self.save()

    def _start_weekly(self):
        """Set up what runs week by week: recruiting, the poll and bracket projections."""
        season = self.season
        self.week = 0
        last_season = self.future or {}
        self._hire_scouts()
        self.recruits = self._new_class(0, last_season.get(1), news=[])
        self.future = {k: self._new_class(k, last_season.get(k + 1)) for k in range(1, self.future_classes + 1)}
        self._link_classes()
        self.nil, self.retention, self.nil_offers, self.nil_fixed = None, {}, {}, {}
        if self.nil_mode != "off":
            self._open_nil_market()
        self.media = Media()
        self.media.update(season, self.prestige, season.season_cfg["start_date"], label="Preseason")
        if not season.games:  # not for an older save in the middle of a season
            commentary.write_preseason(self)

    def _hire_scouts(self):
        """This season's scouting points. What they know about the later classes stays known."""
        tier = team_tiers(self.season.membership, self.settings).get(self.team_id)
        self.scouts = Scouts(tier, self.settings["recruiting"]["in_season"]["scouting"],
                             self.scouts.known if self.scouts else None)
        self.scouts.fog = self.hide_ratings

    def _link_opponents(self):
        self.opponents.team_conf = dict(self.season.team_conf)
        self.season.opponents = self.opponents
        self.season.day_lines = []

    def _new_class(self, years_out, carry=None, news=None):
        season = self.season
        return SeasonRecruiting(season, self.prestige, self.settings, self.team_id,
                                int(season.season.split("-")[0]) + 1 + years_out,
                                self._week_of(season.season_cfg["championship_game"]), self.rng,
                                years_out=years_out, week=self.week, carry=carry,
                                news=self.recruits.news if news is None else news,
                                boost=self.opponents.recruiting_values(season.teams), auto=self.auto_recruiting,
                                scouts=self.scouts)

    @property
    def classes(self):
        """Every class being recruited, nearest first."""
        return ([self.recruits] if self.recruits else []) + [self.future[k] for k in sorted(self.future or {})]

    def _link_classes(self):
        for rec in self.classes:
            rec.auto = self.auto_recruiting
            rec.siblings = [other for other in self.classes if other is not rec]

    def _advance_recruiting(self, week, win_pct):
        for w in range(self.recruits.week + 1, week + 1):
            for rec in self.classes:
                rec.advance_to(w, win_pct)

    # -----------------------
    # Save / load
    # -----------------------
    def __getstate__(self):
        return {k: v for k, v in self.__dict__.items() if k != "store"}

    def save(self):
        waiting = self.season.day_logs
        self.keep_games()
        try:
            self.store.write_save(pickle.dumps(self))
        except BaseException:
            self.season.day_logs = waiting
            raise

    def keep_games(self):
        """Hand the games since the last save to the store. If it can't take them now, they wait for the next one."""
        season = self.season
        if season.day_logs and self.store.add_games(season.season, season.day_logs):
            season.day_logs = []

    @staticmethod
    def load(store):
        """store: from storage.career(). Loading a pickle can run code, so never load one that somebody else made."""
        raw = store.read_save()
        career = read_pickle(raw)
        if old_ids.is_old(career.team_id):
            career = _with_new_ids(career, raw, store)
        career.store = career.season.store = store
        if career.opponents is None:
            career.opponents = Opponents(career.team_id)
            career._link_opponents()
        if not hasattr(career, "recruits"):
            career._upgrade()
        career.season.keep_logs = True
        if career.names is None:
            career.names = league_names.load(league_names.REAL)
        _add_missing(career.settings, dl.load_cbb_settings())
        for rec in career.classes:
            rec.fc = rec.ic["future"]
            rec.count_positions(career.season)
        if career.scouts is None:
            career._hire_scouts()
            career.nil_fixed = {}
        for rec in career.classes:
            rec.upgrade_interest(career.scouts)
        state = career.offseason_state
        for t, school in (state["schools"] if state else {}).items():
            if "positions" not in school["needs"]:
                school["needs"].update(recruiting.count_positions(
                    state["rosters_next"][t]["players"], career.settings["recruiting"]["position_minimums"]))
        if state and "lists" not in state:
            for t, school in state["schools"].items():
                school["id"] = t
            state["lists"] = recruiting.find_lists(state["board"], state["schools"], career.settings["recruiting"],
                                                   keep={pid: [career.team_id] for pid in career.offers},
                                                   always=career.team_id)
            career._interest_cache = {}
        return career

    def _upgrade(self):
        """Saves from before in-season recruiting and the media."""
        self.settings = dl.load_cbb_settings()
        self.season.settings, self.season.ncaa_cfg = self.settings, dl.load_ncaa_tournament()
        self.auto_recruiting = False
        self._interest_cache = {}
        self._start_weekly()
        if self.phase == "regular_season":
            if self.season.next_round:
                self._end_of_day(self._last_date())
        elif self.phase == "postseason":
            self.season.start_postseason()
            self._end_of_day(self.season.season_cfg["regular_season_end"])
        else:  # that year's recruiting already works the old way
            self.recruits = None

    # -----------------------
    # Info
    # -----------------------
    @property
    def team(self):
        return self.season.teams[self.team_id]

    @property
    def team_meta(self):
        return self.season.teams_meta[self.team_id]

    @property
    def conference(self):
        return self.season.team_conf[self.team_id]

    @property
    def league_name(self):
        return self.season.league_name

    def tournament_name(self, conference=None):
        """What the tournament of a conference is called, or the national one."""
        return league_names.tournament(self.season.conferences[conference] if conference else self.names["league"])

    def team_name(self, team_id):
        return self.season.teams_meta[team_id]["name"]

    def summary(self):
        rec = self.season.records[self.team_id]
        srs = self.season.srs or {}
        rank = None
        if srs:
            rank = sorted(srs, key=lambda t: -srs[t]).index(self.team_id) + 1
        conf_members = sorted(self.season.membership[self.conference], key=self.season._seed_key)
        return {
            "season": self.season.season, "phase": self.phase,
            "record": f"{rec.w}-{rec.l}", "conf_record": f"{rec.cw}-{rec.cl}",
            "conf_place": conf_members.index(self.team_id) + 1, "conf_size": len(conf_members),
            "srs": round(srs.get(self.team_id, 0.0), 1), "srs_rank": rank,
            "prestige": self.prestige.get(self.team_id), "poll_rank": self.media.rank(self.team_id),
            "rounds_played": self.season.next_round, "rounds_total": len(self.season.round_ids),
        }
