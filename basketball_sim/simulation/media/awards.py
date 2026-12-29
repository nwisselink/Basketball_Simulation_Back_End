"""Season awards, picked from the numbers.

Conference awards are voted on when the regular season ends, national awards on Selection
Sunday, and the NCAA Tournament's Most Outstanding Player after the title game. All of it is
stored on CBBSeason.awards and, as short strings, in each winner's roster entry ("honors").

value     Game score per game (scoring, efficiency, rebounds, assists, steals, turnovers)
          plus some credit for winning against a good schedule. Players of the year,
          All-America, All-Conference, freshman, sixth man and transfer awards.
offense   points created per game, adjusted for efficiency
defense   steals, defensive rebounds, defensive ratings and how good the team's defense is
coach     how far the team finished above what its talent predicts

No randomness: awards never change how a season plays out.
"""
from collections import defaultdict

from basketball_sim.simulation.helpers import mean_rating
from basketball_sim.simulation.media import ratings

MIN_GAMES_SHARE = 0.6   # of the team's games
MIN_MINUTES = 15.0      # per game
THIRD_TEAM_SIZE = 12    # conferences this big also name a third team

NATIONAL = [("poy", "National Player of the Year"), ("opoy", "Offensive Player of the Year"),
            ("dpoy", "Defensive Player of the Year"), ("foy", "Freshman of the Year"),
            ("sixth", "Sixth Man of the Year"), ("transfer", "Transfer of the Year"),
            ("mip", "Most Improved Player"), ("coy", "Coach of the Year")]
CONFERENCE = [("poy", "Player of the Year"), ("opoy", "Offensive Player of the Year"),
              ("dpoy", "Defensive Player of the Year"), ("foy", "Freshman of the Year"),
              ("sixth", "Sixth Man of the Year"), ("coy", "Coach of the Year")]
TEAMS = [("first", "1st Team"), ("second", "2nd Team"), ("third", "3rd Team")]


def game_score(t):
    """Hollinger's game score."""
    g = lambda k: t.get(k, 0)
    return (g("PTS") + 0.4 * g("FGM") - 0.7 * g("FGA") - 0.4 * (g("FTA") - g("FTM")) + 0.7 * g("OREB")
            + 0.3 * g("DREB") + g("STL") + 0.7 * g("BLK") + 0.7 * g("AST") - 0.4 * g("FOULS") - g("TOV"))


def _starters(team):
    chosen = [p.id for p in team.roster if p.id in team.starters][:5]
    rest = [p.id for p in sorted(team.roster, key=lambda p: -p.minutes) if p.id not in chosen]
    return set(chosen + rest[:5 - len(chosen)])


def _defense_strength(season):
    """{team: points per 100 possessions its defense saves against an average schedule}."""
    allowed, poss = defaultdict(float), defaultdict(float)
    for g in season.games:
        for side, opp in (("home", "away"), ("away", "home")):
            allowed[g[side]] += g[f"{opp}_score"]
            poss[g[side]] += g["possessions"]
    average = 100 * sum(allowed.values()) / max(1, sum(poss.values()))
    out = {}
    for t, r in season.records.items():
        if poss[t]:
            margin = (r.pf - r.pa) / max(1, len(r.games))
            out[t] = average - 100 * allowed[t] / poss[t] + (season.srs.get(t, 0) - margin) / 2
    return out


def candidates(season):
    """A scored row for every player with enough games and minutes, plus the coach rows."""
    defense = _defense_strength(season)
    players = []
    for team, roster in season.rosters.items():
        rec = season.records.get(team)
        games = len(rec.games) if rec else 0
        if not games:
            continue
        starters = _starters(season.teams[team])
        srs = season.srs.get(team, 0.0)
        for p in roster["players"]:
            t = season.player_totals.get(p["id"])
            gp = t.get("GP", 0) if t else 0
            if not gp or gp < MIN_GAMES_SHARE * games or t["MIN"] / gp < MIN_MINUTES:
                continue
            per = lambda k: t.get(k, 0) / gp
            shots = t.get("FGA", 0) + 0.44 * t.get("FTA", 0)
            ts = t["PTS"] / (2 * shots) if shots else 0.0
            ratings = p["ratings"]
            skill = max(ratings["perimeter_defense"], ratings["interior_defense"])
            past = p.get("stats_history") or []
            last = past[-1] if past else None
            players.append({
                "id": p["id"], "name": f"{p['first_name']} {p['last_name']}", "team": team,
                "conference": season.team_conf[team], "class": p["class"], "position": p.get("position"),
                "PPG": round(per("PTS"), 1), "RPG": round(per("REB"), 1), "APG": round(per("AST"), 1),
                "SPG": round(per("STL"), 1), "BPG": round(per("BLK"), 1), "TS_PCT": round(ts, 3),
                "starter": p["id"] in starters,
                "transfer": bool(last and last["team"] != team),
                "improved": (per("PTS") + per("REB") + per("AST") - last["pts"] - last["reb"] - last["ast"]
                             if last and last["gp"] >= 10 else None),
                "value": game_score(t) / gp + 0.18 * srs + 3 * rec.win_pct,
                "conf_value": game_score(t) / gp + 0.10 * srs + 3 * rec.conf_pct,
                "offense": per("PTS") + 1.2 * per("AST") - per("TOV") + 25 * (ts - 0.53) + 0.10 * srs,
                "defense": (3.0 * per("STL") + 1.8 * per("BLK") + 0.6 * per("DREB") + 0.12 * (skill - 60)
                            + 0.35 * defense.get(team, 0.0)),
            })
    return players


def coaches(season):
    """Teams ranked by how far they beat the rating their talent predicts."""
    played = [t for t, r in season.records.items() if r.games]
    talent = {t: sum(sorted((mean_rating(p["ratings"]) for p in season.rosters[t]["players"]), reverse=True)[:9]) / 9
              for t in played}
    if len(played) < 2:
        return []
    mx = sum(talent.values()) / len(played)
    my = sum(season.srs.get(t, 0) for t in played) / len(played)
    var = sum((x - mx) ** 2 for x in talent.values())
    slope = sum((talent[t] - mx) * (season.srs.get(t, 0) - my) for t in played) / var if var else 0.0
    rows = []
    for t in played:
        r = season.records[t]
        above = season.srs.get(t, 0) - my - slope * (talent[t] - mx)
        rows.append({
            "id": None, "name": (season.rosters[t].get("coach") or {}).get("name") or "Head Coach", "team": t,
            "conference": season.team_conf[t], "record": f"{r.w}-{r.l}", "above_expected": round(above, 1),
            # Coaches of winners get the votes, and nationally only winners of note do
            "conf_value": above + 8 * r.conf_pct + 4 * r.win_pct,
            "value": above + 0.35 * season.srs.get(t, 0) + 12 * r.win_pct,
        })
    return rows


def _ranked(rows, key):
    return sorted(rows, key=lambda r: (-r[key], r["team"], r["id"] or ""))


def _public(row):
    keep = ("id", "name", "team", "conference", "class", "position", "PPG", "RPG", "APG", "SPG", "BPG", "TS_PCT",
            "record", "above_expected", "last_season")
    return {k: row[k] for k in keep if k in row}


def _individual(players, coach_rows, value):
    """{award: candidates best first} for one conference or the whole country."""
    out = {
        "poy": _ranked(players, value),
        "opoy": _ranked(players, "offense"),
        "dpoy": _ranked(players, "defense"),
        "foy": _ranked([p for p in players if p["class"] == "FR"], value),
        "sixth": _ranked([p for p in players if not p["starter"]], value),
        "transfer": _ranked([p for p in players if p["transfer"]], value),
        "mip": _ranked([p for p in players if p["improved"] is not None and p["improved"] > 0], "improved"),
        "coy": _ranked(coach_rows, value),
    }
    return out


def _teams(players, value, n_teams):
    best = _ranked(players, value)
    return {key: [_public(p) for p in best[i * 5:i * 5 + 5]] for i, (key, _) in enumerate(TEAMS[:n_teams])}


def national_awards(season, rows=None, coach_rows=None):
    players = candidates(season) if rows is None else rows
    coach_rows = coaches(season) if coach_rows is None else coach_rows
    ranked = _individual(players, coach_rows, "value")
    out = {key: _public(ranked[key][0]) for key, _ in NATIONAL if ranked[key]}
    out.update(_teams(players, "value", 3))
    out["freshmen"] = [_public(p) for p in ranked["foy"][:5]]
    out["defense"] = [_public(p) for p in ranked["dpoy"][:5]]
    return out


def conference_awards(season):
    players, coach_rows = candidates(season), coaches(season)
    out = {}
    for conf, members in season.membership.items():
        mine = [p for p in players if p["conference"] == conf]
        ranked = _individual(mine, [c for c in coach_rows if c["conference"] == conf], "conf_value")
        a = {key: _public(ranked[key][0]) for key, _ in CONFERENCE if ranked[key]}
        a.update(_teams(mine, "conf_value", 3 if len(members) >= THIRD_TEAM_SIZE else 2))
        a["freshmen"] = [_public(p) for p in ranked["foy"][:5]]
        a["defense"] = [_public(p) for p in ranked["dpoy"][:5]]
        out[conf] = a
    return out


def race(season, n=5):
    """Who would win the national awards today: {award: top n candidates}."""
    if not season.srs:
        season.compute_srs()
    ranked = _individual(candidates(season), coaches(season), "value")
    return {key: [_public(p) for p in ranked[key][:n]] for key, _ in NATIONAL}


def preseason_awards(season):
    """The same awards predicted before the first game, from talent, last season's numbers and
    honors, and how good the team looks. {"national": {...}, "conference": {conf: {...}}}"""
    power = ratings.roster_power(season)
    players = []
    for team, roster in season.rosters.items():
        starters = _starters(season.teams[team])
        for p in roster["players"]:
            if p["id"] not in starters:
                continue
            last = (p.get("stats_history") or [None])[-1]
            ovr, r = mean_rating(p["ratings"]), p["ratings"]
            played = last and last["gp"] >= 10
            production = 0.12 * (last["pts"] + 0.5 * last["reb"] + 0.7 * last["ast"]) if played else 0.0
            known = min(1.5, 0.5 * len(p.get("honors") or []))
            row = {
                "id": p["id"], "name": f"{p['first_name']} {p['last_name']}", "team": team,
                "conference": season.team_conf[team], "class": p["class"], "position": p.get("position"),
                "transfer": bool(last and last["team"] != team),
                "value": ovr + production + known + 0.10 * power[team],
                "offense": (r["shooting"] + r["finishing"] + r["ball_handling"] + r["passing"]) / 4 + production
                + 0.05 * power[team],
                "defense": max(r["perimeter_defense"], r["interior_defense"]) + 0.3 * r["rebounding"]
                + 0.05 * power[team],
            }
            if played:
                row["last_season"] = f"{last['pts']:.1f} pts, {last['reb']:.1f} reb, {last['ast']:.1f} ast"
            players.append(row)

    def pick(rows, n_teams):
        fields = [("poy", rows, "value"), ("opoy", rows, "offense"), ("dpoy", rows, "defense"),
                  ("foy", [p for p in rows if p["class"] == "FR"], "value"),
                  ("transfer", [p for p in rows if p["transfer"]], "value")]
        out = {key: _public(_ranked(pool, by)[0]) for key, pool, by in fields if pool}
        out.update(_teams(rows, "value", n_teams))
        return out

    return {"national": pick(players, 3),
            "conference": {c: pick([p for p in players if p["conference"] == c], 2) for c in season.membership}}


def tournament_awards(season):
    """Most Outstanding Player (from the champion) and the all-tournament team, from the
    Final Four and title game box scores (season.final_four_lines)."""
    champion = season.ncaa.get("champion")
    lines = season.final_four_lines
    if not champion or not lines:
        return {}
    info = {p["id"]: (p, t) for t in {x["team"] for x in lines} for p in season.rosters[t]["players"]}
    totals = {}
    for x in lines:
        t = totals.setdefault(x["player_id"], defaultdict(float))
        t["games"] += 1
        for k, v in x.items():
            if k not in ("player_id", "team"):
                t[k] += v
    rows = []
    for pid, t in totals.items():
        if pid not in info:
            continue
        p, team = info[pid]
        n = t["games"]
        rows.append({"id": pid, "name": f"{p['first_name']} {p['last_name']}", "team": team,
                     "conference": season.team_conf[team], "class": p["class"], "position": p.get("position"),
                     "PPG": round(t["PTS"] / n, 1), "RPG": round(t["REB"] / n, 1), "APG": round(t["AST"] / n, 1),
                     "SPG": round(t["STL"] / n, 1), "BPG": round(t["BLK"] / n, 1), "score": game_score(t)})
    ranked = _ranked(rows, "score")
    mop = next((r for r in ranked if r["team"] == champion), None)
    if not mop:
        return {}
    others = [r for r in ranked if r is not mop][:4]
    return {"mop": _public(mop), "all_tournament": [_public(r) for r in [mop] + others]}


def rows(awards, conference_names=None):
    """Flat [{"scope", "award", + the winner's row}], national awards first."""
    names = conference_names or {}
    out = []

    def add(scope, label, entry):
        out.append({"scope": scope, "award": label, **entry})

    national = awards.get("national", {})
    for key, label in NATIONAL:
        if key in national:
            add("national", label, national[key])
    for key, label in TEAMS:
        for e in national.get(key, []):
            add("national", f"All-America {label}", e)
    for key, label in (("freshmen", "Freshman All-America"), ("defense", "National All-Defensive Team")):
        for e in national.get(key, []):
            add("national", label, e)
    tourney = awards.get("tournament", {})
    if "mop" in tourney:
        add("tournament", "Final Four Most Outstanding Player", tourney["mop"])
    for e in tourney.get("all_tournament", []):
        add("tournament", "National All-Tournament Team", e)
    for conf, a in awards.get("conference", {}).items():
        name = names.get(conf, conf)
        for key, label in CONFERENCE:
            if key in a:
                add("conference", f"{name} {label}", a[key])
        for key, label in TEAMS:
            for e in a.get(key, []):
                add("conference", f"All-{name} {label}", e)
        for key, label in (("freshmen", "All-Freshman Team"), ("defense", "All-Defensive Team")):
            for e in a.get(key, []):
                add("conference", f"{name} {label}", e)
    return out


def award_stage(season, stage):
    """Pick one stage's awards ("conference", "national" or "tournament"), once, and add them to
    the winners' roster entries."""
    if stage in season.awards:
        return
    pick = {"conference": conference_awards, "national": national_awards, "tournament": tournament_awards}[stage]
    result = pick(season)
    if not result:
        return
    season.awards[stage] = result
    names = {c: v["short_name"] for c, v in season.conferences.items()}
    won = defaultdict(list)
    for r in rows({stage: result}, names):
        if r["id"]:
            won[r["id"]].append(r["award"])
    for roster in season.rosters.values():
        for p in roster["players"]:
            for award in won.get(p["id"], ()):
                p.setdefault("honors", []).append({"season": season.season, "award": award})
