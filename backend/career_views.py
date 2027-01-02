"""What every page of a career shows, as plain data. Nothing here changes the career.

While a career hides ratings, everything that gives a player's quality away has to be left out here:
hide() for rows of players, and Career.recruit_ratings() for recruits.
"""
import csv
import io

from backend import games
from backend import auth
from backend.career_moments import ROUND_LABELS, moment, stakes, steps
from backend.common import NotFound
from basketball_sim.engine.boxscore import display_name
from basketball_sim.engine import designs, library, looks
from basketball_sim.simulation.career import MODES, RATING_KEYS
from basketball_sim.simulation.coaching.difficulty import LEVEL_PLANNING, LEVELS, MAX_RECRUITING, PLANNING, UPSETS
from basketball_sim.simulation.media import awards, ratings
from basketball_sim.simulation.media.experts import EXPERTS
from basketball_sim.simulation.recruiting.development import INTENSITY, MAX_PRIORITY, PROGRAMS

HIDDEN = {"ovr", "potential", "OVR", "POT", "peak_ovr", "archetype", "scouting", *RATING_KEYS}
STAT_SORTS = ("PPG", "RPG", "APG", "SPG", "BPG", "MPG", "TS_PCT", "3P_PCT", "ovr")
LEADER_STATS = ("PTS", "REB", "AST", "STL", "BLK", "3PM", "FTM")
TABLES = ("player_seasons", "team_seasons", "player_careers", "team_all_time", "games")
SHOWN = 300  # rows of the longest tables


def hide(c, rows):
    """Players without the columns the user isn't allowed to see. Rows, or one row."""
    if not c.hide_ratings:
        return rows
    if isinstance(rows, dict):
        return {k: v for k, v in rows.items() if k not in HIDDEN}
    return [hide(c, r) for r in rows]


def pick(row, *keys):
    return {k: row.get(k) for k in keys}


def check_team(c, team):
    if team not in c.season.teams:
        raise NotFound(f"There is no team called {team!r}.")
    return team


def check_conference(c, conference):
    if conference and conference not in c.season.membership:
        raise NotFound(f"There is no conference called {conference!r}.")
    return conference or c.conference


def label(c, team):
    meta = c.season.teams_meta[team]
    return {"id": team, **{k: meta[k] for k in ("name", "mascot", "abbreviation")}, "colors": meta.get("colors") or ["#444444", "#FFFFFF"]}


def player_name(p):
    return f"{p['first_name']} {p['last_name']}"


# ---------------------------
# Around every page
# ---------------------------

def shell(c):
    season = c.season
    live = c.live and {"home": c.live.game.home.name, "away": c.live.game.away.name, "score": c.live.game.score}
    return {
        "slug": c.slug, "name": c.name, "team": {**label(c, c.team_id), "conference": c.conference}, "phase": c.phase,
        "summary": c.summary(), "league": c.league_name, "tournament": c.tournament_name(), "options": c.options, "mode": c.mode, "hide_ratings": c.hide_ratings,
        "plays": c.engine_mode != "simple", "nil": bool(c.nil), "live": live or None, "has_games": bool(season.games),
        "conferences": sorted(({"id": i, "name": season.conferences[i]["name"], "short_name": season.conferences[i]["short_name"],
                                "tournament": c.tournament_name(i)}
                               for i in season.membership), key=lambda x: x["short_name"]),
        "teams": sorted(({**label(c, t), "conference": season.team_conf[t]} for t in season.teams), key=lambda t: t["name"]),
        "file": str(c.store) if auth.login is None else None,  # where it is on the server is nobody's business
        "steps": steps(c), "moment": moment(c), "announcements": c.announcements(),
    }


def schedule(c, team=None):
    return [{**r, "round": ROUND_LABELS.get(r["round"], r["round"])} for r in c.schedule_rows(check_team(c, team) if team else None)]


def postseason_state(c):
    season = c.season
    seed = season.ncaa.get("seeds", {}).get(c.team_id)
    return {"day": season.next_postseason_date, "field_selected": c.field_selected, "alive": c.still_alive,
            "seed": seed and pick(seed, "seed", "region")}


def signing(c):
    r = c.last_reports
    return r and {**{k: r[k] for k in ("season", "walk_ons", "class_rank")}, "missed": len(r["missed"]), "signed": hide(c, r["signed"])}


def _column(column):
    voices = {e["id"]: e for e in EXPERTS}
    return {"title": column["title"], "items": [pick(i, "headline", "text", "teams") for i in column["items"]],
            "quotes": [{"text": q["text"], "name": voices[q["expert"]]["name"], "outlet": voices[q["expert"]]["outlet"]}
                       for q in column["quotes"]]}


def home(c):
    out = {"recruiting": None, "postseason": None, "stakes": None, "finished": None, "open_spots": None, "signing": None}
    rec = c.recruits
    if rec and c.phase in ("regular_season", "postseason"):
        used = sum(sum(r.plan.values()) for r in c.classes)
        out["recruiting"] = {"committed": len(rec.user_commits()), "scholarships": rec.total_spots, "hours": used,
                             "total": rec.ic["weekly_hours"], "targets": sum(len(r.plan) for r in c.classes), "auto": c.auto_recruiting,
                             "idle": bool(not c.auto_recruiting and rec.spots and used < rec.ic["weekly_hours"] * 0.6)}
    if c.phase == "postseason":
        out["postseason"], out["stakes"] = postseason_state(c), stakes(c)
    if c.phase == "season_complete":
        result = c.history[-1].get("user_ncaa") if c.history else None
        out["finished"] = {
            "champion": c.team_name(c.season.ncaa["champion"]), "result": ROUND_LABELS.get(result),
            "awards": [pick(r, "name", "award") for r in c.award_rows(mine=True) if r["id"]],
            "open_deals": sum(r["deal"] < r["ask"] for r in c.retention_rows()) if c.nil_mode == "manual" else 0}
    if c.phase == "recruiting":
        out["open_spots"] = c.open_spots
    if c.last_reports and c.last_reports["season"] == c.season.season and c.phase == "regular_season" and not c.season.next_round:
        out["signing"] = signing(c)
    rows = schedule(c)
    return {**out, "column": _column(c.media.columns[-1]) if c.media.columns else None,
            "played": [r for r in rows if r["result"]][-6:][::-1], "upcoming": [r for r in rows if not r["result"]][:6],
            "news": c.recruiting_news(8)}


def news(c):
    return [_column(x) for x in (c.media.columns or [])[::-1]]


# ---------------------------
# Coaching
# ---------------------------

def live(c):
    game = c.live
    if not game:
        return None
    info, g = game.info, game.game
    out = games.live_view(game, {"home": label(c, g.home.id), "away": label(c, g.away.id)})
    for side in out["teams"].values():
        side["players"] = hide(c, side["players"])
    names = game.team.name, game.other.name
    event = (c.tournament_name() if info["type"] == "ncaa" else c.tournament_name(c.conference)
             if info["type"] == "conference_tournament" else info.get("event") or info["type"].replace("_", " ").capitalize())
    return {**out, "date": info["date"], "event": event, "round": ROUND_LABELS.get(info["round"], info["round"]),
            "compare": [[r["stat"], r[names[0]], r[names[1]]] for r in game.team_rows()]}


def roster(c):
    coach = c.team.coach
    return {"players": hide(c, c.roster_rows()), "pace": coach.get("pace", 0.5), "threes": coach.get("three_point_emphasis", 0.5),
            "scheme": c.scheme(), "calling": c.play_calling}


def plays(c):
    """The playbook: the plays the coach drew, what is good about each, and how often he calls what."""
    return {"plays": [{**p, "report": designs.report(p)} for p in c.plays()], "sheet": c.call_sheet(), "library": library.PLAYS,
            "defenses": [{**d, "report": looks.report(d)} for d in c.defenses()], "defense_library": library.DEFENSES,
            "calling": c.play_calling, "base": c.scheme()["play"], "jobs": looks.JOBS, "ball": looks.BALL, "picks": looks.PICKS,
            "then": designs.THEN, "off_ball_then": designs.OFF_BALL_THEN, "locked": bool(c.live),
            "most": {"plays": designs.MAX_PLAYS, "steps": designs.MAX_STEPS, "calls": designs.MAX_CALLS, "looks": designs.MAX_LOOKS,
                     "name": designs.MAX_NAME, "defenses": looks.MAX_DEFENSES, "traps": looks.MAX_TRAPS}}


def development(c):
    plan = c.training_plan()
    rows = [{**r, "trend": [x - r["trend"][0] for x in r["trend"]]} for r in c.training_rows()]
    report = [{**r, "total": r["season"] + r["summer"]} for r in c.growth_report or []]
    if c.hide_ratings:
        report = [{k: v for k, v in r.items() if k not in ("start", "now")} for r in report]
    return {"mode": c.development, "editable": c.development == "manual" and c.phase != "recruiting",
            "programs": {k: {"text": p["text"], "focus": list(p["focus"])} for k, p in PROGRAMS.items()}, "intensities": INTENSITY,
            "max_priority": MAX_PRIORITY, "intensity": plan["intensity"], "players": hide(c, rows),
            "report": sorted(report, key=lambda r: -r["total"]), "schools": c.development_rows()}


def _plan(c, opponent):
    return (c.season.gameplans or {}).get(c.team_id, {}).get(opponent) or {}


def gameplan_opponents(c):
    dates, plans = dict(c.upcoming_opponents()), (c.season.gameplans or {}).get(c.team_id, {})
    others = sorted((t for t in c.season.teams if t not in dates and t != c.team_id), key=c.team_name)
    return [{"id": t, "name": c.team_name(t), "date": dates.get(t), "planned": t in plans} for t in [*dates, *others]]


def runs(c, team_id):
    """What a team runs. plays, defenses: the ones its assistants call, the most used first."""
    return {**c.scheme(team_id), "plays": c.their_plays(team_id), "defenses": c.their_defenses(team_id)}


def gameplan(c, opponent):
    if check_team(c, opponent) == c.team_id:
        raise ValueError("Pick another team.")
    rec = c.season.records[opponent]
    ours = [{"id": p.id, "name": display_name(p), "pos": p.position, "height_in": round(p.measurables["height"]), "ovr": p.ovr}
            for p in sorted(c.team.roster, key=lambda p: -p.minutes)]
    theirs = [{**r, "height_in": round(r["height"]), "pos": r["position"]} for r in c.scouting_report(opponent)]
    return {"team": label(c, opponent), "record": f"{rec.w}-{rec.l}",
            "conference": c.season.conferences[c.season.team_conf[opponent]]["name"], "scheme": runs(c, opponent), "calling": c.play_calling,
            "usual": c.scheme(), "sheet": c.call_sheet(), "plays": [p["name"] for p in c.plays()], "defenses": [d["name"] for d in c.defenses()], "plan": _plan(c, opponent), "ours": hide(c, ours), "theirs": hide(c, theirs), "locked": bool(c.live)}


# ---------------------------
# The league
# ---------------------------

def box(c, index):
    found = c.box_score(index)
    if not found:
        raise NotFound("There is no box score for that game.")
    res = c.season.box_scores[index]
    return {**found, "winner": res["winner"], "teams": {s: label(c, res[s]) for s in ("home", "away")}}


def team(c, team_id):
    p, meta = c.team_profile(check_team(c, team_id)), c.season.teams_meta[team_id]
    return {
        "team": label(c, team_id), "city": meta["location"]["city"], "state": meta["location"]["state"],
        "conference": c.season.conferences[p["conference"]]["name"], "conference_size": len(c.season.membership[p["conference"]]),
        **{k: p[k] for k in ("record", "conf_record", "conf_place", "poll_rank", "prestige", "stats", "all_time")},
        "ratings": pick(p["ratings"], "rank", "power", "power_rank"), "scheme": runs(c, team_id) if c.engine_mode != "simple" else None,
        "margin": None if team_id == c.team_id else c.projected_margin(team_id),
        "boost": {"power": c.opponents.power(team_id), "recruiting": c.opponents.recruiting(team_id)},
        "prepares": PLANNING[c.opponents.planning(team_id)]["text"] if team_id != c.team_id and c.engine_mode != "simple" else None,
        "players": hide(c, c.roster_rows(team_id)), "schedule": schedule(c, team_id),
        "commits": [{"id": r["id"], "name": player_name(r), "position": r["position"], **pick(r["recruiting"], "stars", "rank", "hometown")}
                    for r in p["commits"]],
        "awards": [pick(r, "award", "name") for r in c.award_rows() if r["team_id"] == team_id]}


def standings(c, conference=None):
    return c.standings(check_conference(c, conference))


def events(c):
    """This season's tournaments, showcases and challenges between conferences."""
    season, out = c.season, {}
    about = {e["id"]: e["about"] for e in season.events()}
    seeds = {}  # {event: {team: its seed in the bracket}}
    for n, g in enumerate(season.schedule or []):
        if not g.get("event"):
            continue
        e = out.setdefault(g["event"], {"id": g["event"], "name": g["event_name"], "kind": g["event_kind"], "about": about.get(g["event"]),
                                        "dates": [], "games": [], "you": False, "score": {}, "champion": None})
        if g["date"] not in e["dates"]:
            e["dates"].append(g["date"])
        won = g.get("winner")
        if e["kind"] == "bracket" and not g["feeders"]:
            first = sum(x["round"] == "First round" for x in e["games"])
            seeds.setdefault(g["event"], {}).update(zip((g["home"], g["away"]), ((1, 8), (4, 5), (2, 7), (3, 6))[first]))
        teams = []
        for i, t in enumerate((g["home"], g["away"])):
            e["you"] = e["you"] or t == c.team_id
            teams.append({"id": t, "name": c.team_name(t), "short": season.teams_meta[t]["abbreviation"], "you": t == c.team_id,
                          "seed": seeds.get(g["event"], {}).get(t), "score": g["score"][i] if won else None, "won": won == t,
                          "conference": season.conferences[season.team_conf[t]]["short_name"]} if t else
                         {"name": "TBD", "short": "TBD", "seed": None, "score": None, "won": False})
            if t and e["kind"] == "challenge":
                e["score"].setdefault(teams[-1]["conference"], 0)
                e["score"][teams[-1]["conference"]] += won == t
        e["games"].append({"id": g["key"], "date": g["date"], "round": g["event_round"], "neutral": g["neutral_site"], "teams": teams, "next": None, "slot": 0})
        if g["event_round"] == "Championship" and won:
            e["champion"] = c.team_name(won)
    for e in out.values():
        ids = {g["id"]: g for g in e["games"]}
        for g in season.schedule:
            if g.get("event") == e["id"] and g["event_round"] in ("Semifinal", "Championship"):
                for slot, (key, _) in enumerate(g["feeders"]):
                    ids[key].update(next=g["key"], slot=slot)
    return sorted(out.values(), key=lambda e: (not e["you"], e["dates"][0]))


def next_schedule(c):
    """Who could be on next season's schedule, and what they would say."""
    page, conferences = c.next_schedule(), c.season.conferences
    out = {**page, "rows": [{**r, "team": c.team_name(r["team"]), "team_id": r["team"], "conference": conferences[r["conference"]]["short_name"]}
                            for r in page["rows"]], "nil": bool(c.nil), "league": c.league_name}
    out["events"] = [{**e, "field": [{"team_id": t, "team": c.team_name(t)} for t in e["field"] if t != c.team_id],
                      "conferences": [conferences[x]["short_name"] for x in e["conferences"] or []]} for e in page["events"]]
    out["games"] = [r for r in out["rows"] if r["agreed"]]
    out["asked"] = len(c.turned_down or {}) + len(out["games"])
    out["pay"] = sum(r["agreed"]["pay"] for r in out["games"])
    return out


def next_opponents(c, team):
    """What another program has on its schedule for next season."""
    return [{"team_id": t, "team": c.team_name_or_id(t), "site": site} for t, site in c.next_opponents(check_team(c, team))]


def polls(c):
    out = []
    for p in c.media.polls[::-1]:
        out.append({"label": p["label"], "others": [{"team": c.team_name(o["team"]), "points": o["points"]} for o in p["others"]],
                    "rows": [{**pick(r, "rank", "previous", "record", "points", "first_place"), "team": c.team_name(r["team"]),
                              "team_id": r["team"], "ballots": r["ballots"], "you": r["team"] == c.team_id} for r in p["rows"]]})
    out[-1]["first"] = True  # nothing to compare the oldest one with
    return {"experts": [pick(e, "id", "name", "outlet", "style", "bio") for e in EXPERTS], "polls": out}


def conference_polls(c, conference=None):
    conf = check_conference(c, conference)
    found = [p for p in c.media.polls if p.get("conferences")]
    if not found:
        return []
    place = {r["team_id"]: r for r in c.standings(conf)}
    preseason = {r["team"]: r["rank"] for r in found[0]["conferences"][conf]}
    return [{"label": p["label"], "rows": [
        {**pick(r, "rank", "points", "first_place"), "team": c.team_name(r["team"]), "team_id": r["team"],
         "preseason": preseason[r["team"]], "standing": place[r["team"]]["place"], "conf": place[r["team"]]["conf"],
         "you": r["team"] == c.team_id} for r in p["conferences"][conf]]} for p in found[::-1]]


def picks(c, conference=None):
    media, season, conf = c.media, c.season, check_conference(c, conference)
    if not media.picks:
        return None

    def mark(team, winners):
        return {"team": c.team_name(team), "right": team in winners}

    champion, final_four = {season.ncaa.get("champion")}, set((season.ncaa.get("region_champions") or {}).values())
    national = {when: [{"expert": e["name"], "champion": mark(p[e["id"]]["champion"], champion),
                        "final_four": [mark(t, final_four) for t in p[e["id"]]["final_four"]]} for e in EXPERTS]
                for when, p in media.picks["national"].items()}
    chosen, tourney = media.picks["conference"][conf], season.conf_tourney.get(conf, {})
    regular, winner = {tourney.get("regular_season_champion")}, {tourney.get("champion")}
    return {"national": national, "conference": [
        {"expert": e["name"], "regular": mark(chosen["preseason"]["regular"][e["id"]], regular),
         "tournament": mark(chosen["preseason"]["tournament"][e["id"]], winner),
         "bracket": mark(chosen["bracket"]["tournament"][e["id"]], winner) if "bracket" in chosen else None} for e in EXPERTS]}


def _projected_games(c, proj, autos):
    """An expert's whole bracket, in the same form as the games of postseason(). The team the expert rates higher wins
    every game. Projections in older saves don't have those ratings, and only fill the first round."""
    cfg, rating, games = c.season.ncaa_cfg, proj.get("ratings") or {}, []

    def side(seed, teams):
        return {"id": teams[0] if len(teams) == 1 else None, "name": " / ".join(c.team_name(t) for t in teams), "seed": seed,
                "short": " / ".join(c.season.teams_meta[t]["abbreviation"] for t in teams), "auto": teams[0] in autos,
                "you": c.team_id in teams, "teams": teams}

    def add(rnd, region, sides, feeders=()):
        games.append({"id": len(games), "round": ROUND_LABELS[rnd], "region": region, "next": None, "slot": None, "teams": sides})
        for slot, f in enumerate(feeders):
            games[f]["next"], games[f]["slot"] = len(games) - 1, slot
        known = all(sides) and rating
        win = max(sides, key=lambda s: max(rating[t] for t in s["teams"])) if known else None
        for s in sides if known else ():
            s["won"] = s is win
        return len(games) - 1, win and {k: v for k, v in win.items() if k != "won"}

    def play(rnd, region, pair):
        return add(rnd, region, [pair[0][1], pair[1][1]], [pair[0][0], pair[1][0]])

    winners = {}
    for region, seeds in proj["bracket"].items():
        now = [add("r64", region, [side(a, seeds[a]), side(b, seeds[b])]) for a, b in cfg["first_round_matchups"]]
        for rnd in ("r32", "s16", "e8"):
            now = [play(rnd, region, pair) for pair in zip(now[0::2], now[1::2])]
        winners[region] = now[0]
    play("final", "Final Four", [play("f4", "Final Four", (winners[a], winners[b])) for a, b in cfg["final_four_pairings"]])
    return games


def brackets(c):
    media, season = c.media, c.season
    projections = {}
    for e in EXPERTS:
        proj = media.projections[e["id"]]
        autos = set(proj["auto_bids"])

        projections[e["id"]] = {
            "seed": proj["seeds"].get(c.team_id),
            "games": _projected_games(c, proj, autos),
            **{k: [c.team_name(t) for t in proj[k]] for k in ("last_four_in", "first_four_out", "next_four_out")}}
    return {"date": media.projections_date, "projections": projections, "selected": c.field_selected,
            "scorecard": media.scorecard(season) if c.field_selected else [],
            "consensus": [{**pick(r, "brackets", "average_seed", "seeds"), "team": c.team_name(r["team"]), "team_id": r["team"],
                           "conference": season.conferences[season.team_conf[r["team"]]]["short_name"],
                           "record": f"{season.records[r['team']].w}-{season.records[r['team']].l}", "you": r["team"] == c.team_id}
                          for r in media.consensus()]}


def computer(c, conference=None):
    return {"systems": ratings.SYSTEMS, "rows": c.computer_rating_rows(check_conference(c, conference) if conference else None)}


def postseason(c):
    season = c.season
    if not season.conf_tourney:
        return None
    seeds, n = season.ncaa.get("seeds", {}), season.ncaa
    games, feeds = season.postseason_games, {(g["next"], g["slot"]): g for g in season.postseason_games if g["next"] is not None}
    scores = {(g["date"], frozenset((g["home"], g["away"]))): {g["home"]: g["home_score"], g["away"]: g["away_score"]}
              for g in season.games if g["type"] in ("ncaa", "conference_tournament")}

    def side(i, g, slot):
        t = g["teams"][slot]
        if t is None:  # the winner of a First Four game is one of two teams
            before = feeds.get((i, slot))
            two = before["teams"] if before and before["round"] == "first_four" else None
            return {"name": " / ".join(c.team_name(x) for x in two) if two else "TBD", "score": None, "won": False,
                    "short": " / ".join(season.teams_meta[x]["abbreviation"] for x in two) if two else "TBD", "seed": before["seed"] if two else None}
        score = scores.get((g["date"], frozenset(g["teams"]))) if g["winner"] else None
        return {"id": t, "name": c.team_name(t), "short": season.teams_meta[t]["abbreviation"],
                "seed": seeds[t]["seed"] if g["stage"] == "ncaa" else season.conf_tourney[g["conference"]]["field"].index(t) + 1,
                "you": t == c.team_id, "score": score and score[t], "won": g["winner"] == t}

    return {
        "state": postseason_state(c) if c.phase == "postseason" else None, "selected": c.field_selected,
        "champion": c.team_name(n["champion"]) if n.get("champion") else None,
        "seed": seeds.get(c.team_id) and pick(seeds[c.team_id], "seed", "region"), "regions": season.ncaa_cfg["regions"] + ["Final Four"],
        "stakes": stakes(c),
        "games": [{"id": i, "next": g["next"], "slot": g["slot"], "date": g["date"], "stage": g["stage"], "region": g["region"],
                   "conference": g["conference"], "round": ROUND_LABELS.get(g["round"], g["round"]), "teams": [side(i, g, slot) for slot in (0, 1)],
                   "played": bool(g["winner"]), "you": c.team_id in g["teams"]} for i, g in enumerate(games)],
        "conferences": [{"id": k, "conference": season.conferences[k]["short_name"],
                         "champion": c.team_name(v["champion"]) if v["champion"] else None,
                         "regular": c.team_name(v["regular_season_champion"]), "field": len(v["field"])}
                        for k, v in season.conf_tourney.items()]}


def _minimum(c):
    return max(1, round(0.6 * c.games_played()))


def player_stats(c, team=None, conference=None, positions=(), min_games=None, sort="PPG"):
    if sort not in STAT_SORTS or (sort == "ovr" and c.hide_ratings):
        raise ValueError(f"Players can't be sorted by {sort}.")
    if not c.season.games:
        return {"count": 0, "min_games": 0, "rows": []}
    least = min_games if min_games is not None else 0 if team else _minimum(c)
    rows = [r for r in c.live_stats("players") if (not team or r["team"] == team) and r["GP"] >= least
            and (not conference or r["conference"] == conference) and (not positions or r["position"] in positions)]
    rows.sort(key=lambda r: -(r[sort] or 0))
    return {"count": len(rows), "min_games": least,
            "rows": hide(c, [{**r, "team_id": r["team"], "team": c.team_name(r["team"]), "you": r["team"] == c.team_id} for r in rows[:SHOWN]])}


def team_stats(c):
    if not c.season.games:
        return []
    return [{**r, "team_id": r["team"], "conference": c.season.conferences[r["conference"]]["short_name"], "you": r["team"] == c.team_id}
            for r in c.live_stats("teams")]


def leaders(c, stat):
    if stat not in LEADER_STATS:
        raise ValueError(f"The stat must be one of {', '.join(LEADER_STATS)}.")
    return {"min_games": _minimum(c), "rows": hide(c, c.leaders(stat, n=25)) if c.season.games else []}


def _table(c, name, mine):
    if name not in TABLES:
        raise NotFound(f"There is no table called {name!r}.")

    def ours(r):  # by id, which never changes
        if "team" in r:
            return r["team"] == c.team_id
        return c.team_id in (r["teams"].split("|") if "teams" in r else (r["home"], r["away"]))

    rows = [r for r in c.stats_table(name) if not mine or ours(r)]
    return [{k.replace("NCAA_", f"{c.league_name}_"): v for k, v in r.items()} for r in hide(c, c.with_names(rows))]


def table(c, name, mine=True):
    rows = _table(c, name, mine)
    return {"count": len(rows), "rows": rows[-SHOWN:]}


def table_csv(c, name):
    rows, out = _table(c, name, False), io.StringIO()
    if rows:
        writer = csv.DictWriter(out, list(rows[0]), extrasaction="ignore", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return out.getvalue().encode("utf-8-sig")


def _award(r):
    return pick(r, "scope", "award", "name", "team", "team_id", "class", "position", "PPG", "RPG", "APG", "SPG", "BPG", "record",
                "last_season", "you")


def award_page(c, conference=None):
    conf, pre = check_conference(c, conference), c.media.preseason_awards
    names = {k: v["short_name"] for k, v in c.season.conferences.items()}

    def preseason(chosen):
        return [_award({**r, "award": f"Preseason {r['award']}", "team_id": r["team"], "team": c.team_name(r["team"]),
                        "you": r["team"] == c.team_id}) for r in awards.rows(chosen, names)]

    decided, labels = bool(c.season.awards.get("national")), dict(awards.NATIONAL)
    race = c.award_race() if c.season.games and not decided else {}
    return {
        "decided": decided, "national": [_award(r) for r in c.award_rows() if r["scope"] != "conference"],
        "conference": [_award(r) for r in c.award_rows("conference", conf)],
        "race": [{"award": labels[k], "rows": [{**_award(r), "rank": i} for i, r in enumerate(race[k], start=1)]} for k in labels if race.get(k)],
        "preseason": pre and {"national": preseason({"national": pre["national"]}),
                              "conference": preseason({"conference": {conf: pre["conference"][conf]}})},
        "mine": [_award(r) for r in c.award_rows(mine=True)],
        "past": [pick(r, "season", "award", "name", "class", "PPG", "RPG", "APG", "record") for r in c.award_history()[::-1]
                 if r["season"] != c.season.season]}


def draft(c):
    keys = ("name", "class", "position", "height_in", "ovr", "potential", "ppg", "rpg", "apg", "projected")
    board = []
    if c.phase != "recruiting":
        board = [{**pick(r, "id", *keys, "school", "you", "chance"), "team_id": r["team"]} for r in c.draft_board(100)]
    drafts = [{"year": d["year"], "picks": hide(c, [
        {**pick(p, "pick", "round", "pro_team", *keys), "school": c.team_name_or_id(p["team"]), "you": p["team"] == c.team_id}
        for p in d["picks"]])} for d in sorted(c.drafts or [], key=lambda d: -d["year"])]
    return {"projecting": c.phase != "recruiting", "board": hide(c, board), "drafts": drafts, "programs": c.draft_table()}


def history(c):
    mine = [r for r in c.stats_table("team_all_time") if r["team"] == c.team_id]
    return {"seasons": [{"season": e["season"], "record": e.get("user_record"), "result": ROUND_LABELS.get(e.get("user_ncaa")),
                         "champion": c.team_name_or_id(e["champion"]), "runner_up": c.team_name_or_id(e["runner_up"]),
                         "final": e["final_score"], "poy": (e.get("awards", {}).get("poy") or {}).get("name")} for e in c.history],
            "all_time": {k: v for k, v in c.with_names(mine)[0].items() if k not in ("team", "name")} if mine else None,
            "teams": [r for r in c.stats_table("team_seasons") if r["team"] == c.team_id]}


# ---------------------------
# Recruiting and NIL
# ---------------------------

def _nil(c):
    return {"mode": c.nil_mode, "mine": c.manual_nil_offers, **c.nil_summary()} if c.nil else None


def _recruiting(c, needs):
    return {"auto": c.auto_recruiting, "nil": _nil(c), "minimums": c.settings["recruiting"]["position_minimums"],
            "positions": needs["positions"], "missing": needs["missing"],
            "scouts": {"points": c.scouts.points, "weekly": c.scouts.weekly, "ovr": c.scouts.cost("ovr"), "potential": c.scouts.cost("potential")}}


def recruiting(c, years_out=0, stars=(), positions=(), interest=(), limit=150, mine=False, kinds=("HS", "Transfer")):
    if c.phase == "recruiting":
        return {"stage": "offseason", **_offseason(c, stars, positions, limit, kinds)}
    if c.phase in ("regular_season", "postseason") and c.recruits:
        return {"stage": "season", **_season(c, years_out, stars, positions, interest, limit, mine)}
    return {"stage": "waiting", "signing": signing(c)}


def _season(c, years_out, stars, positions, interest, limit, mine):
    rec, shown = c.recruiting_class(years_out), c.recruit_ratings(years_out)

    def committed(p):
        ovr, potential = shown(p)
        return {"id": p["id"], "name": player_name(p), "position": p["position"], **pick(p["recruiting"], "stars", "rank"),
                "ovr": ovr, "potential": potential, "week": rec.commit_week[p["id"]], **({"nil": rec.nil_deals.get(p["id"], 0.0)} if rec.nil else {})}

    grades = {0: "seniors", 1: "juniors", 2: "sophomores"}
    out = _recruiting(c, rec.schools[c.team_id]["needs"])
    return {**out, "nil": out["nil"] if rec.nil else None, "years_out": years_out, "class_year": rec.class_year,
            "classes": [{"years_out": k, "label": f"{c.recruiting_class(k).class_year} ({grades[k]})"} for k in [0, *sorted(c.future or {})]],
            "spots": rec.spots, "committed": len(rec.user_commits()), "hours": sum(rec.plan.values()) + rec.hours_elsewhere,
            "weekly_hours": rec.ic["weekly_hours"], "max_hours": rec.ic["max_hours_per_recruit"], "targets": len(rec.plan),
            "max_targets": rec.max_targets, "week": rec.week, "total_weeks": rec.total_weeks,
            "rows": c.season_recruit_rows(limit=limit, stars=stars or None, positions=positions or None, interest=interest or None,
                                          targets_only=mine, years_out=years_out),
            "mine": [committed(p) for p in rec.user_commits()], "news": c.recruiting_news(100),
            "forgotten": None if c.auto_recruiting else sum(rec.cold(r["id"]) for r in rec.tracked if r["id"] not in rec.commits and rec.considers_user(r["id"]))}


def recruit(c, recruit_id, years_out=0):
    return c.recruit_detail(recruit_id, years_out)


def classes(c, year=None):
    return c.recruiting_class_table(year)


def team_class(c, year, team_id):
    return {"team": label(c, check_team(c, team_id)), **c.recruiting_class_of(team_id, year)}


def _offseason(c, stars, positions, limit, kinds):
    state = c.offseason_state

    def board(**kw):
        rows = c.recruiting_board(**kw)
        return [{k: v for k, v in r.items() if k not in RATING_KEYS} for r in rows] if c.hide_ratings else rows

    return {**_recruiting(c, state["schools"][c.team_id]["needs"]), "next_season": state["next_season"],
            "departures": hide(c, [pick(p, "id", "name", "ovr", "reason") for p in c.departures()]),
            "open_spots": c.open_spots, "offers": len(c.offers), "max_offers": c.max_offers,
            "prestige": state["prestige"][c.team_id], "prestige_before": state["prestige_before"][c.team_id],
            "early": sum(t == c.team_id for t in state.get("early_commits", {}).values()),
            "rows": board(limit=limit, stars=stars or None, positions=positions or None, include_high_school="HS" in kinds,
                          include_transfers="Transfer" in kinds),
            "offered": [r for r in board() if r["offered"]] if c.offers else []}


def nil(c):
    if not c.nil:
        raise ValueError("NIL is off. Turn it on in Settings.")
    out = {"summary": _nil(c), "kept": None, "players": None,
           "payroll": sorted(hide(c, [pick(r, "id", "name", "class", "position", "ovr", "height_in", "weight_lb", "nil")
                                      for r in c.roster_rows() if r.get("nil")]), key=lambda r: -r["nil"])}
    if c.phase == "recruiting":
        players = {p["id"]: p for p in c.offseason_state["rosters_next"][c.team_id]["players"]}
        out["kept"] = [{"id": i, "name": player_name(players[i]), "deal": a} for i, a in c.retention.items() if i in players]
    else:
        out["players"] = hide(c, c.retention_rows())
    return out


# ---------------------------
# Settings
# ---------------------------

def choices():
    """What can be set, for a new career and in the settings."""
    return {"modes": MODES, "levels": {k: {"planning": LEVEL_PLANNING[k], "recruiting": v["recruiting"]} for k, v in LEVELS.items()},
            "planning": [pick(p, "name", "text") for p in PLANNING], "max_recruiting": MAX_RECRUITING, "upsets": UPSETS}


def settings(c):
    cpu = c.opponents
    return {**choices(), "options": c.options, "hide_ratings": c.hide_ratings, "names": c.names["title"], "volatility": c.volatility, "level": cpu.level, "now": cpu.base,
            "extra": [{"id": who, "name": c.season.conferences[who]["short_name"] + " (conference)" if who in c.season.membership
                       else c.team_name_or_id(who), "planning": 0, **v} for who, v in cpu.extra.items()]}
