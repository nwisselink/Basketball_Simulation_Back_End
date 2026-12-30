"""Playing games for the API: a finished game, a series, and live games that wait for the coach."""
import random
import uuid
from collections import OrderedDict
from threading import Lock

from backend import league
from backend.common import NotFound
from basketball_sim.engine.intermediate import own_calls
from basketball_sim.engine.schemes import ATTENTION, CALLED, CHOICES, COVERAGES, DEFENSES, MAX_DOUBLES, PLAYER_COVERAGES, SWITCHING
from basketball_sim.engine.tactics import SHOTS, TEMPO
from basketball_sim.simulation.coaching import playcalling
from basketball_sim.simulation.coaching.live_game import LiveGame

DEFENSE_NOTES = {
    "Man": "Everyone guards his own man. Matchups matter most.",
    "2-3 zone": "Protects the rim and hides weak defenders. Gives up threes and rebounds.",
    "Matchup zone": "A zone that guards the ball like man. In between, and hard work.",
    "1-2-1-1 press": "Full court. Forces turnovers, gives up fast breaks and wears your team out.",
}
MAX_LIVE_GAMES = 50  # the ones nobody touched for longest are dropped


class UnknownGame(NotFound):
    pass


def playbook():
    """What the engines' calls mean, and how one opponent can be guarded."""
    return {"tempo": list(TEMPO), "shots": list(SHOTS), "scheme": CHOICES,
            "calls": CALLED, "looks": list(DEFENSES), "covers": [*COVERAGES, "Switch"],
            "attention": {k: v["text"] for k, v in ATTENTION.items()},
            "player_coverages": PLAYER_COVERAGES, "max_doubles": MAX_DOUBLES,
            "help": {"defense": DEFENSE_NOTES, "switching": SWITCHING, "coverage": {k: v["text"] for k, v in COVERAGES.items()}}}


def options():
    """Every engine and the calls it knows."""
    home, away = (league.team(t["id"]) for t in league.overview()["teams"][:2])
    engines = {}
    for name, engine in league.ENGINES.items():
        game = engine(home, away, rules=league.rules(), engine=league.settings()["engine"])
        engines[name] = {"tactics": game.tactic_choices(), "player_plans": "players" in game.tactics["home"]}
    return {"engines": engines, **playbook()}


def _seed(matchup):
    return random.randrange(2**31) if matchup.seed is None else matchup.seed


def _pick_plays(team, scheme=None):
    """A team nobody picked an offense or a defense for uses the library, like the computer teams in a career."""
    if not scheme or not scheme.play:
        team.staff_calls = playcalling.staff_calls(team)
    if not scheme or not (scheme.defense or scheme.switching or scheme.coverage):
        team.staff_looks = playcalling.staff_looks(team)


def _game(matchup, home, away, seed):
    for team, scheme in ((home, matchup.home_scheme), (away, matchup.away_scheme)):
        _pick_plays(team, scheme)
    game = league.ENGINES[matchup.engine](
        home, away, rules=league.rules(), engine=league.settings()["engine"],
        neutral_site=matchup.neutral, rng=random.Random(seed))
    for side, scheme in (("home", matchup.home_scheme), ("away", matchup.away_scheme)):
        calls, choices = scheme.model_dump(exclude_none=True), game.tactic_choices()
        for key, value in calls.items():
            if value not in choices[key]:
                raise ValueError(f"{key} must be one of {', '.join(choices[key])}")
        game.tactics[side].update(calls)
    return game


def _labels(matchup):
    return {"home": league.label(matchup.home), "away": league.label(matchup.away)}


def simulate(matchup):
    """One game from start to finish."""
    seed = _seed(matchup)
    result = _game(matchup, league.team(matchup.home), league.team(matchup.away), seed).run()
    return {**result, "teams": _labels(matchup), "engine": matchup.engine, "seed": seed}


def series(matchup):
    """The same game many times over: how often each team wins it."""
    seed, home, away = _seed(matchup), league.team(matchup.home), league.team(matchup.away)
    finals = []
    for i in range(matchup.games):
        finals.append(_game(matchup, home, away, seed + i).run()["final"])
    n = len(finals)
    margins = [f["home"] - f["away"] for f in finals]
    wins = sum(m > 0 for m in margins)
    return {"teams": _labels(matchup), "engine": matchup.engine, "seed": seed, "games": n,
            "wins": {"home": wins, "away": n - wins},
            "average_score": {s: round(sum(f[s] for f in finals) / n, 1) for s in ("home", "away")},
            "overtime_games": sum(f["overtimes"] > 0 for f in finals), "margins": margins}


class _Live:
    def __init__(self, matchup):
        self.seed, self.engine, self.teams = _seed(matchup), matchup.engine, _labels(matchup)
        self.lock = Lock()  # one call at a time in each game
        home, away = league.team(matchup.home), league.team(matchup.away)
        _pick_plays(away if matchup.coach == "home" else home)
        edge = league.expected_margin(home, away, matchup.neutral)
        self.live = LiveGame(
            home, away, getattr(matchup, matchup.coach), league.rules(), league.settings()["engine"], matchup.neutral,
            seed=self.seed, edge=edge if matchup.coach == "home" else -edge, game_class=league.ENGINES[matchup.engine])


class LiveGames:
    """Live games by owner and id, in memory: they are gone when the server stops."""

    def __init__(self, most=MAX_LIVE_GAMES):
        self._games, self._lock, self.most = OrderedDict(), Lock(), most

    def create(self, owner, matchup):
        entry, game_id = _Live(matchup), uuid.uuid4().hex
        with self._lock:
            self._games[owner, game_id] = entry
            while len(self._games) > self.most:
                self._games.popitem(last=False)
        return view(game_id, entry)

    def _get(self, owner, game_id):
        with self._lock:
            if (owner, game_id) not in self._games:
                raise UnknownGame("That game is over and gone, or the server was restarted. Start a new one.")
            self._games.move_to_end((owner, game_id))
            return self._games[owner, game_id]

    def view(self, owner, game_id):
        return self.change(owner, game_id, lambda live: None)

    def change(self, owner, game_id, action):
        """Run action(live) and return the game after it."""
        entry = self._get(owner, game_id)
        with entry.lock:
            action(entry.live)
            return view(game_id, entry)

    def remove(self, owner, game_id):
        self._get(owner, game_id)
        with self._lock:
            self._games.pop((owner, game_id), None)


def view(game_id, entry):
    """Everything the live page shows."""
    return {"id": game_id, "engine": entry.engine, "seed": entry.seed, **live_view(entry.live, entry.teams)}


def live_view(live, teams):
    """teams: {"home" / "away": label()}."""
    g = live.game

    def side(which):
        other = "away" if which == "home" else "home"
        fouls = g.team_fouls[other]
        bonus = "double" if g.double_bonus_at and fouls >= g.double_bonus_at else "single" if g._in_bonus(fouls) else None
        return {**teams[which], "score": g.score[which], "fouls": g.team_fouls[which], "bonus": bonus,
                "timeouts": live.timeouts[which], "players": live.player_rows(which)}

    own = own_calls(live.team)  # advanced play calling: no base offense and defense to pick
    called, looks = (g.tactics[live.opp].get(k) or {} for k in ("calls", "looks"))
    shown = ("play", "defense", "switching", "coverage", "tempo", "shots")
    return {
        "neutral": g.neutral_site, "choices": {k: v for k, v in g.tactic_choices().items() if not own or k not in CHOICES},
        "player_plans": "players" in live.tactics, "calling": "advanced" if own else "simple",
        "coach": live.user, "teams": {"home": side("home"), "away": side("away")},
        "period": g.period_name(), "clock": round(g.clock), "overtimes": g.overtimes,
        "ball": None if live.finished else g._side(g.offense),
        "minutes": {"regulation": g.periods * g.period_seconds / 60, "overtime": g.ot_seconds / 60},
        "finished": live.finished, "stop_reason": live.stop_reason,
        "win_probability": round(live.win_probability(), 3), "margins": live.margins, "plays": g.plays,
        "tactics": live.tactics, "opponent_tactics": {k: g.tactics[live.opp][k] for k in shown if k in g.tactics[live.opp]},
        "opponent_plays": sorted(called, key=called.get, reverse=True), "opponent_defenses": sorted(looks, key=looks.get, reverse=True),
        "drawn": list(g.designs(live.user)) if g.model != "simple" else [], "defenses": list(g.looks(live.user)) if g.model != "simple" else [],
        "habits": {"us": g.habits(live.user), "them": g.habits(live.opp)} if g.model != "simple" else None,
        "automatic_subs": not live.team.manual_subs, "result": g.result() if live.finished else None,
    }
