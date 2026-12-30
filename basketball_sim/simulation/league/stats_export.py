"""Multi-season stat tracking to CSV (data/cbb/stats/).

Season files gain rows each season (a rerun season replaces its own rows):
    player_seasons.csv   one row per player per season
    team_seasons.csv     one row per team per season
    games.csv            one row per game
    awards.csv           one row per award won
Rebuilt from the season files after every season:
    player_careers.csv   one row per player (all seasons, all schools)
    team_all_time.csv    one row per program
"""
import csv
from collections import defaultdict
from pathlib import Path

from basketball_sim.simulation.helpers import mean_rating
from basketball_sim.simulation.media import awards
from basketball_sim.simulation.recruiting.offseason import ROUND_ORDER, ncaa_furthest_round

COUNTING = ["MIN", "PTS", "FGM", "FGA", "3PM", "3PA", "FTM", "FTA",
            "OREB", "DREB", "REB", "AST", "STL", "BLK", "TOV", "FOULS", "FLAGRANT"]

PLAYER_SEASON_COLS = (
    ["season", "player_id", "name", "team", "conference", "class", "position", "archetype",
     "ovr", "potential", "stars", "transfer_from", "GP"]
    + COUNTING
    + ["MPG", "PPG", "RPG", "APG", "SPG", "BPG", "TPG", "FG_PCT", "3P_PCT", "FT_PCT", "EFG_PCT", "TS_PCT"]
)

TEAM_SEASON_COLS = (
    ["season", "team", "name", "conference", "prestige", "W", "L", "WIN_PCT", "CONF_W", "CONF_L",
     "PF", "PA", "PPG", "OPP_PPG", "MARGIN", "SRS", "SRS_RANK", "RESULTS", "VICTORY", "POWER", "SOS", "PACE", "OFF_RTG", "DEF_RTG", "NET_RTG",
     "REG_SEASON_CHAMP", "CONF_TOURNEY_CHAMP", "NCAA_SEED", "NCAA_REGION", "NCAA_RESULT", "NATIONAL_CHAMP", "GP"]
    + COUNTING
    + [f"OPP_{k}" for k in COUNTING if k != "MIN"]
    + ["FG_PCT", "3P_PCT", "FT_PCT", "OPP_FG_PCT", "OPP_3P_PCT", "TOV_RATE", "OREB_RATE"]
)

GAME_COLS = ["season", "game_id", "date", "type", "conference", "round", "region", "home", "away",
             "neutral_site", "home_score", "away_score", "overtimes", "possessions", "winner"]

AWARD_COLS = ["season", "scope", "award", "player_id", "name", "team", "conference", "class", "position",
              "PPG", "RPG", "APG", "SPG", "BPG", "record"]

CAREER_COLS = (
    ["player_id", "name", "teams", "first_season", "last_season", "seasons", "last_class", "peak_ovr",
     "stars", "GP"]
    + COUNTING
    + ["MPG", "PPG", "RPG", "APG", "SPG", "BPG", "FG_PCT", "3P_PCT", "FT_PCT", "TS_PCT"]
)

TEAM_ALL_TIME_COLS = ["team", "name", "conference", "seasons", "W", "L", "WIN_PCT", "avg_SRS", "best_SRS_RANK",
                      "reg_season_titles", "conf_tourney_titles", "ncaa_appearances", "sweet_16s",
                      "final_fours", "title_games", "national_titles"]


# ---------------------------
# Small helpers
# ---------------------------

def _div(a, b, nd=3):
    return round(a / b, nd) if b else 0.0


def _shooting(t, prefix=""):
    g = lambda k: t.get(prefix + k, 0)
    return {
        "FG_PCT": _div(g("FGM"), g("FGA")),
        "3P_PCT": _div(g("3PM"), g("3PA")),
        "FT_PCT": _div(g("FTM"), g("FTA")),
    }


def _per_game(t, gp):
    return {
        "MPG": _div(t["MIN"], gp, 1), "PPG": _div(t["PTS"], gp, 1), "RPG": _div(t["REB"], gp, 1),
        "APG": _div(t["AST"], gp, 1), "SPG": _div(t["STL"], gp, 1), "BPG": _div(t["BLK"], gp, 1), "TPG": _div(t["TOV"], gp, 1),
    }


def _true_shooting(t):
    return _div(t["PTS"], 2 * (t["FGA"] + 0.44 * t["FTA"]))


def _num(v):
    if v in ("", None):
        return 0
    try:
        return int(v)
    except ValueError:
        try:
            return float(v)
        except ValueError:
            return v


# ---------------------------
# Rows for one season
# ---------------------------

def player_season_rows(season):
    rows = []
    for team, roster in season.rosters.items():
        if team not in season.teams:
            continue
        conf = season.team_conf[team]
        for p in roster["players"]:
            t = {k: season.player_totals.get(p["id"], {}).get(k, 0) for k in COUNTING + ["GP"]}
            gp = int(t["GP"])
            counting = {k: (round(t[k], 1) if k == "MIN" else int(t[k])) for k in COUNTING}
            rec = p.get("recruiting") or {}
            rows.append({
                "season": season.season, "player_id": p["id"],
                "name": f"{p['first_name']} {p['last_name']}", "team": team, "conference": conf,
                "class": p["class"], "position": p.get("position"), "archetype": p.get("archetype"),
                "ovr": round(mean_rating(p["ratings"]), 1), "potential": p.get("potential"),
                "stars": rec.get("stars"), "transfer_from": rec.get("transfer_from"), "GP": gp,
                **counting, **_per_game(counting, gp), **_shooting(counting),
                "EFG_PCT": _div(counting["FGM"] + 0.5 * counting["3PM"], counting["FGA"]),
                "TS_PCT": _true_shooting(counting),
            })
    return rows


def team_season_rows(season, prestige=None):
    tot = {t: defaultdict(float) for t in season.teams}
    opp = {t: defaultdict(float) for t in season.teams}
    poss = defaultdict(float)
    games = defaultdict(int)
    for g in season.games:
        for side, other in (("home", "away"), ("away", "home")):
            team = g[side]
            games[team] += 1
            poss[team] += g["possessions"]
            for k in COUNTING:
                tot[team][k] += g["team_stats"][side].get(k, 0)  # older saves have no blocks
                opp[team][k] += g["team_stats"][other].get(k, 0)

    ranked = sorted(season.teams, key=lambda t: -season.srs[t])
    computer = season.computer_ratings()
    srs_rank = {t: i + 1 for i, t in enumerate(ranked)}
    furthest = ncaa_furthest_round(season.ncaa)
    seeds = season.ncaa.get("seeds", {})
    reg_champs = {v["regular_season_champion"] for v in season.conf_tourney.values()}
    tourney_champs = {v["champion"] for v in season.conf_tourney.values()}

    rows = []
    for t in season.teams:
        r, s, o, gp = season.records[t], tot[t], opp[t], games[t]
        p = poss[t]
        seed = seeds.get(t, {})
        rows.append({
            "season": season.season, "team": t, "name": season.teams_meta[t]["name"],
            "conference": season.team_conf[t], "prestige": (prestige or {}).get(t),
            "W": r.w, "L": r.l, "WIN_PCT": _div(r.w, r.w + r.l), "CONF_W": r.cw, "CONF_L": r.cl,
            "PF": r.pf, "PA": r.pa, "PPG": _div(r.pf, gp, 1), "OPP_PPG": _div(r.pa, gp, 1),
            "MARGIN": _div(r.pf - r.pa, gp, 1), "SRS": round(season.srs[t], 2), "SRS_RANK": srs_rank[t],
            **{k.upper(): v[t] for k, v in computer.items()},
            "PACE": _div(p, gp, 1), "OFF_RTG": _div(100 * s["PTS"], p, 1), "DEF_RTG": _div(100 * o["PTS"], p, 1),
            "NET_RTG": round(_div(100 * s["PTS"], p, 1) - _div(100 * o["PTS"], p, 1), 1),
            "REG_SEASON_CHAMP": int(t in reg_champs), "CONF_TOURNEY_CHAMP": int(t in tourney_champs),
            "NCAA_SEED": seed.get("seed"), "NCAA_REGION": seed.get("region"),
            "NCAA_RESULT": furthest.get(t), "NATIONAL_CHAMP": int(season.ncaa.get("champion") == t), "GP": gp,
            **{k: (round(s[k], 1) if k == "MIN" else int(s[k])) for k in COUNTING},
            **{f"OPP_{k}": int(o[k]) for k in COUNTING if k != "MIN"},
            **_shooting(s),
            "OPP_FG_PCT": _div(o["FGM"], o["FGA"]), "OPP_3P_PCT": _div(o["3PM"], o["3PA"]),
            "TOV_RATE": _div(s["TOV"], p), "OREB_RATE": _div(s["OREB"], s["OREB"] + o["DREB"]),
        })
    return sorted(rows, key=lambda r: r["SRS_RANK"])


def game_rows(season):
    rows = []
    for i, g in enumerate(season.games):
        rows.append({
            "season": season.season,
            "game_id": g.get("game_id") or f"{season.season}_{g['type']}_{i:05d}",
            "date": g.get("date"), "type": g["type"], "conference": g.get("conference"),
            "round": g.get("round"), "region": g.get("region"), "home": g["home"], "away": g["away"],
            "neutral_site": int(g["neutral_site"]), "home_score": g["home_score"], "away_score": g["away_score"],
            "overtimes": g["overtimes"], "possessions": g["possessions"],
            "winner": g["home"] if g["home_score"] > g["away_score"] else g["away"],
        })
    return rows


# ---------------------------
# CSV storage
# ---------------------------

def read_csv(path):
    path = Path(path)
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def award_rows(season):
    names = {c: v["short_name"] for c, v in season.conferences.items()}
    return [{"season": season.season, "player_id": r["id"], **r} for r in awards.rows(season.awards, names)]


def write_csv(path, rows, columns):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in columns})


def _replace_season(path, season_id, new_rows, columns, sort_key):
    kept = [r for r in read_csv(path) if r["season"] != season_id]
    write_csv(path, sorted(kept + new_rows, key=sort_key), columns)


def drop_seasons_from(folder, first_season):
    """Remove rows for first_season and later (they belong to an old timeline)."""
    folder = Path(folder)
    for name, cols in (("player_seasons.csv", PLAYER_SEASON_COLS), ("team_seasons.csv", TEAM_SEASON_COLS),
                       ("games.csv", GAME_COLS), ("awards.csv", AWARD_COLS)):
        path = folder / name
        if path.exists():
            write_csv(path, [r for r in read_csv(path) if r["season"] < first_season], cols)
    rebuild_summaries(folder)


def season_tables(season, prestige=None):
    """{table: rows} of a finished season."""
    return {"player_seasons": player_season_rows(season), "team_seasons": team_season_rows(season, prestige),
            "games": game_rows(season), "awards": award_rows(season)}


def record(folder, season_id, tables):
    folder = Path(folder)
    _replace_season(folder / "player_seasons.csv", season_id, tables["player_seasons"],
                    PLAYER_SEASON_COLS, lambda r: (r["season"], r["team"], r["player_id"]))
    _replace_season(folder / "team_seasons.csv", season_id, tables["team_seasons"],
                    TEAM_SEASON_COLS, lambda r: (r["season"], int(r["SRS_RANK"])))
    _replace_season(folder / "games.csv", season_id, tables["games"],
                    GAME_COLS, lambda r: (r["season"], r["date"] or "9999", r["game_id"]))
    _replace_season(folder / "awards.csv", season_id, tables["awards"], AWARD_COLS, lambda r: r["season"])
    rebuild_summaries(folder)


# ---------------------------
# Career / all-time summaries
# ---------------------------

def rebuild_summaries(folder):
    folder = Path(folder)
    write_csv(folder / "player_careers.csv", player_careers(read_csv(folder / "player_seasons.csv")), CAREER_COLS)
    write_csv(folder / "team_all_time.csv", team_history(read_csv(folder / "team_seasons.csv")), TEAM_ALL_TIME_COLS)


def _numbers(rows, text):
    return [{k: v if k in text else _num(v) for k, v in r.items()} for r in rows]


def player_careers(rows):
    """The table player_careers from the rows of player_seasons, as they are read."""
    return as_text(careers(_numbers(rows, ("season", "player_id", "name", "team", "class", "conference", "position", "archetype",
                                           "transfer_from"))), CAREER_COLS)


def team_history(rows):
    """The table team_all_time from the rows of team_seasons, as they are read."""
    return as_text(team_all_time(_numbers(rows, ("season", "team", "name", "conference", "NCAA_REGION", "NCAA_RESULT"))), TEAM_ALL_TIME_COLS)


def as_text(rows, columns):
    """Rows the way read_csv gives them."""
    return [{k: "" if r.get(k) is None else str(r[k]) for k in columns} for r in rows]


def careers(player_rows):
    by_player = defaultdict(list)
    for r in player_rows:
        by_player[r["player_id"]].append(r)
    out = []
    for pid, rows in by_player.items():
        rows.sort(key=lambda r: r["season"])
        teams = list(dict.fromkeys(r["team"] for r in rows))
        t = {k: sum(r.get(k, 0) for r in rows) for k in COUNTING}
        t["MIN"] = round(t["MIN"], 1)
        gp = sum(r["GP"] for r in rows)
        out.append({
            "player_id": pid, "name": rows[-1]["name"], "teams": "|".join(teams),
            "first_season": rows[0]["season"], "last_season": rows[-1]["season"], "seasons": len(rows),
            "last_class": rows[-1]["class"], "peak_ovr": max(r["ovr"] for r in rows),
            "stars": rows[0]["stars"] if rows[0]["stars"] != 0 else "", "GP": gp, **t,
            **{k: v for k, v in _per_game(t, gp).items() if k != "TPG"},
            **_shooting(t), "TS_PCT": _true_shooting(t),
        })
    return sorted(out, key=lambda r: (-r["PTS"], r["player_id"]))


def team_all_time(team_rows):
    by_team = defaultdict(list)
    for r in team_rows:
        by_team[r["team"]].append(r)

    def reached(r, rnd):
        res = r["NCAA_RESULT"]
        return bool(res) and ROUND_ORDER.index(res) >= ROUND_ORDER.index(rnd)

    out = []
    for team, rows in by_team.items():
        rows.sort(key=lambda r: r["season"])
        w, l = sum(r["W"] for r in rows), sum(r["L"] for r in rows)
        out.append({
            "team": team, "name": rows[-1]["name"], "conference": rows[-1]["conference"],
            "seasons": len(rows), "W": w, "L": l, "WIN_PCT": _div(w, w + l),
            "avg_SRS": round(sum(r["SRS"] for r in rows) / len(rows), 2),
            "best_SRS_RANK": min(r["SRS_RANK"] for r in rows),
            "reg_season_titles": sum(r["REG_SEASON_CHAMP"] for r in rows),
            "conf_tourney_titles": sum(r["CONF_TOURNEY_CHAMP"] for r in rows),
            "ncaa_appearances": sum(1 for r in rows if reached(r, "first_four")),
            "sweet_16s": sum(1 for r in rows if reached(r, "s16")),
            "final_fours": sum(1 for r in rows if reached(r, "f4")),
            "title_games": sum(1 for r in rows if reached(r, "final")),
            "national_titles": sum(r["NATIONAL_CHAMP"] for r in rows),
        })
    return sorted(out, key=lambda r: (-r["national_titles"], -r["final_fours"], -r["WIN_PCT"], r["team"]))
