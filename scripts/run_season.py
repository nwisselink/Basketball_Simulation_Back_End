"""Simulate one or more college basketball seasons.

    python scripts/run_season.py                       # 2025-26, reuse saved rosters if present
    python scripts/run_season.py --seed 7              # reproducible
    python scripts/run_season.py --regenerate-rosters  # new players for all teams in the first season
    python scripts/run_season.py --seasons 5           # 2025-26 through 2029-30 with recruiting in between
    python scripts/run_season.py --names my_teams      # names you uploaded: data/cbb/league_names/my_teams.json
    python scripts/run_season.py --start 2027-28 --seasons 3   # continue from a saved season

Each season writes to data/cbb/seasons/<season>/: rosters/, schedule.json, results/.
Between seasons it also writes the next season's offseason.json, recruiting.json and programs.json.
League history accumulates in data/cbb/history.json, and every player, team and game
stat across all seasons goes to CSVs in data/cbb/stats/:
    player_seasons.csv, team_seasons.csv, games.csv, player_careers.csv, team_all_time.csv
"""
import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from basketball_sim.simulation.league.league import League  # noqa: E402
from basketball_sim.simulation.league import names as league_names  # noqa: E402


def print_season(season):
    s = season.summary()
    name = {t: m["name"] for t, m in season.teams_meta.items()}
    conf_name = {c: v["short_name"] for c, v in season.conferences.items()}

    print("\n=== Top 25 (SRS) ===")
    for row in s["top_25_srs"]:
        t = row["team"]
        seed = season.ncaa["seeds"].get(t)
        tag = f"  ({seed['seed']} {seed['region']})" if seed else ""
        print(f"{row['rank']:>2}. {name[t]:<22} {row['record']:>6}  {conf_name[season.team_conf[t]]:<13} SRS {row['srs']:+6.1f}{tag}")

    print("\n=== Conference tournament champions ===")
    for conf, v in s["conference_tournaments"].items():
        print(f"  {conf_name[conf]:<13} {name[v['champion']]:<24} (reg. season: {name[v['regular_season_champion']]})")

    n = season.ncaa
    print(f"\n=== {season.league_name} Tournament ===")
    for r, t in n["region_champions"].items():
        print(f"  {r:<8} champion: ({n['seeds'][t]['seed']}) {name[t]}")
    final = n["games"][-1]
    a, b = final["teams"]
    print(f"  Final: ({n['seeds'][a]['seed']}) {name[a]} {final['score']} - "
          f"{final['opp_score']} ({n['seeds'][b]['seed']}) {name[b]}")
    print(f"  NATIONAL CHAMPION: {name[n['champion']]}")

    print("\n=== Leaders (per game) ===")
    for stat in ("PTS", "REB", "AST"):
        top = s["leaders"][stat][:3]
        print(f"  {stat}: " + "; ".join(f"{r['name']} ({name[r['team']]}) {r['per_game']}" for r in top))

    print("\n=== League averages (sim vs target) ===")
    target = s["league_averages_target"] or {}
    for k, v in s["league_averages"].items():
        print(f"  {k:<28} {v:>7}   target {target.get(k, '-')}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", "--season", dest="start", default="2025-26")
    ap.add_argument("--seasons", type=int, default=1)
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--regenerate-rosters", action="store_true")
    ap.add_argument("--engine", choices=("simple", "intermediate", "advanced"),
                    help="game engine (default: \"model\" in sim_settings.json, normally simple)")
    ap.add_argument("--names", default=league_names.DEFAULT, choices=list(league_names.packs()),
                    help="what the schools and conferences are called: a file in data/cbb/league_names")
    ap.add_argument("--quiet", action="store_true", help="less progress output")
    args = ap.parse_args()

    log = (lambda *a, **k: None) if args.quiet else print
    names = {}

    def on_season(season, entry):
        names.update({t: m["name"] for t, m in season.teams_meta.items()})
        if args.seasons == 1:
            print_season(season)
            return
        top = ", ".join(names[t] for t in entry["top_5_srs"])
        print(f"{entry['season']}: champion {names[entry['champion']]} over "
              f"{names[entry['runner_up']]} {entry['final_score']} | top 5 SRS: {top}")
        if "next_recruiting_top5" in entry:
            print("          next recruiting classes: "
                  + ", ".join(names[t] for t in entry["next_recruiting_top5"]))

    league = League(args.start, seed=args.seed, regenerate_rosters=args.regenerate_rosters, log=log,
                    engine={"intermediate": "mid_all", "advanced": "all"}.get(args.engine, args.engine),
                    names=league_names.load(args.names))
    history = league.run(args.seasons, on_season=on_season)

    if args.seasons > 1:
        print("\n=== Titles ===")
        for t, n in Counter(e["champion"] for e in history).most_common():
            print(f"  {names[t]:<24} {n}")
        print("\n=== League averages by season ===")
        keys = ["points_per_100_possessions", "turnover_rate", "free_throw_rate", "home_win_pct"]
        print("  season   " + "  ".join(f"{k[:12]:>12}" for k in keys))
        for e in history:
            print(f"  {e['season']}  " + "  ".join(f"{e['league_averages'][k]:>12}" for k in keys))
        print("\nHistory saved to data/cbb/history.json")
    print(f"Stats CSVs in {league.stats_dir}")


if __name__ == "__main__":
    main()
