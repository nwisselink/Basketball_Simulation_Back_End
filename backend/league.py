"""The teams the API plays with: the starting season's rosters, read once and never written.

Games change their Team objects (fatigue, fouls, minutes), so every game gets its own from
teams(). Requests can then run at the same time.
"""
from functools import lru_cache

from backend.common import NotFound
from basketball_sim.engine.advanced import AdvancedGame
from basketball_sim.engine.game_engine import Game
from basketball_sim.engine.intermediate import IntermediateGame
from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.league import cbb_rosters
from basketball_sim.simulation.league import names as league_names
from basketball_sim.simulation.league.tiers import conference_tier

SEASON = "2025-26"
ENGINES = {g.model: g for g in (Game, IntermediateGame, AdvancedGame)}
HOME_EDGE = 3.0          # points, as in simulation/media/ratings.py
MARGIN_PER_OVR = 3.2     # points per point of the top nine's rating, as in simulation/career/play.py
ROTATION = 9


class UnknownTeam(NotFound):
    pass


@lru_cache(maxsize=1)
def rules():
    return dl.load_cbb_rules()


@lru_cache(maxsize=1)
def settings():
    return dl.load_cbb_settings()


@lru_cache(maxsize=1)
def _league():
    """(league name, {conference id: conference}, {team id: team}, {team id: roster file})"""
    names = league_names.load()
    membership = dl.load_cbb_season_conferences(SEASON)
    ids = [t for members in membership.values() for t in members]
    rosters = cbb_rosters.load_existing(dl.cbb_season_dir(SEASON) / "rosters", ids)
    cbb_rosters.set_sizes(rosters, membership, settings())
    conferences = {c: {"id": c, **names["conferences"][c]} for c in membership}
    metas = {}
    for conf, members in membership.items():
        for t in members:
            if t in rosters:  # a team without a roster can't play
                metas[t] = {"id": t, **names["teams"][t], "conference": conf}
    return names["league"], conferences, metas, rosters


def _meta(team_id):
    metas = _league()[2]
    if team_id not in metas:
        raise UnknownTeam(f"There is no team called {team_id!r}.")
    return metas[team_id]


def team(team_id):
    """A new Team, ready for one game."""
    meta = _meta(team_id)
    return cbb_rosters.build_team(meta, _league()[3][team_id], rules(), settings()["roster_generation"], conference_tier(meta["conference"], settings()))


def strength(t):
    """The average rating of the players who play."""
    best = sorted((p.ovr for p in t.roster), reverse=True)[:ROTATION]
    return sum(best) / max(1, len(best))


def expected_margin(home, away, neutral):
    """Points the home team should win by."""
    return MARGIN_PER_OVR * (strength(home) - strength(away)) + (0 if neutral else HOME_EDGE)


def label(team_id):
    """What a scoreboard needs to know about a team."""
    return {k: _meta(team_id)[k] for k in ("id", "name", "mascot", "abbreviation", "colors")}


@lru_cache(maxsize=1)
def overview():
    """The league with every team and its rating, best team first."""
    league, conferences, metas, _ = _league()
    teams = [{**m, "overall": round(strength(team(t)), 1)} for t, m in metas.items()]
    return {"league": league, "season": SEASON,
            "conferences": sorted(conferences.values(), key=lambda c: c["name"]),
            "teams": sorted(teams, key=lambda t: (-t["overall"], t["name"]))}


def roster(team_id):
    """One team with its players, the ones who play most first."""
    built, info = team(team_id), next(t for t in overview()["teams"] if t["id"] == team_id)
    return {**info, "conference_name": _league()[1][info["conference"]]["name"], "players": [
        {"id": p.id, "name": " ".join(reversed(p.name.split(", ", 1))), "position": p.position, "class": p.class_year,
         "height_in": round(p.measurables["height"]), "weight_lb": round(p.measurables["weight"]),
         "overall": p.ovr, "potential": p.potential, "minutes": p.minutes, "ratings": p.ratings}
        for p in sorted(built.roster, key=lambda p: (-p.minutes, -p.ovr))]}
