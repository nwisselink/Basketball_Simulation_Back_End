"""Run several seasons in a row: season -> offseason (development, departures,
recruiting) -> next season."""
import random
from datetime import date

from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.league import cbb_rosters, stats_export
from basketball_sim.simulation.league.season import CBBSeason
from basketball_sim.simulation.league.tiers import team_tiers
from basketball_sim.simulation.recruiting import offseason


def next_season_id(season):
    start = int(season.split("-")[0]) + 1
    return f"{start}-{str(start + 1)[-2:]}"


def _shift_year(iso):
    d = date.fromisoformat(iso)
    try:
        return d.replace(year=d.year + 1).isoformat()
    except ValueError:  # Feb 29
        return d.replace(year=d.year + 1, day=28).isoformat()


def ensure_season_config(season, previous, root=None):
    """Create seasons/<season>/ from the previous one unless it already exists.
    An existing conferences.json (e.g. real realignment) is left untouched.
    root: a career folder; files missing there are taken from data/cbb first if present."""
    folder = dl.cbb_season_dir(season, root)
    if root is not None:
        base = dl.cbb_season_dir(season)
        for name in ("season.json", "conferences.json"):
            if not (folder / name).exists() and (base / name).exists():
                dl.write_json(folder / name, dl._read(base / name))
    if not (folder / "season.json").exists():
        cfg = dl.load_cbb_season(previous, root)
        cfg["season"] = season
        for k, v in list(cfg.items()):
            if isinstance(v, str) and len(v) == 10 and v[4] == "-" and v[7] == "-":
                cfg[k] = _shift_year(v)
        dl.write_json(folder / "season.json", cfg)
    if not (folder / "conferences.json").exists():
        membership = dl.load_cbb_season_conferences(previous, root)
        dl.write_json(folder / "conferences.json", {
            "schema": "cbb.season_conferences/v1",
            "season": season,
            "team_count": sum(len(m) for m in membership.values()),
            "conferences": membership,
        })


def load_or_init_prestige(season, settings, reset=False):
    """Prestige entering this season: programs.json if saved, else derived from talent."""
    path = season.season_dir / "programs.json"
    if path.exists() and not reset:
        return dl._read(path)["prestige"]
    prestige = offseason.initial_prestige(season.rosters, season.team_conf, season.conferences,
                                          settings["prestige"], team_tiers(season.membership, settings), settings)
    dl.write_json(path, {"schema": "cbb.programs/v1", "season": season.season, "prestige": prestige})
    return prestige


def history_entry(season, prestige):
    """Summary of a finished season for history.json."""
    n = season.ncaa
    final = n["games"][-1]
    top = sorted(season.teams, key=lambda t: -season.srs[t])[:5]
    return {
        "season": season.season,
        "champion": n["champion"],
        "runner_up": [t for t in final["teams"] if t != n["champion"]][0],
        "final_score": f"{max(final['score'], final['opp_score'])}-{min(final['score'], final['opp_score'])}",
        "final_four": list(n["region_champions"].values()),
        "top_5_srs": top,
        "conference_champions": {c: v["champion"] for c, v in season.conf_tourney.items()},
        "league_averages": season.league_averages(),
        "awards": {k: {x: v[x] for x in ("name", "team")} for k, v in
                   {**season.awards.get("national", {}), **season.awards.get("tournament", {})}.items()
                   if isinstance(v, dict)},
        "prestige_top_10": sorted(prestige, key=lambda t: -prestige[t])[:10],
    }


class League:
    def __init__(self, start_season="2025-26", seed=None, regenerate_rosters=False, log=print, engine=None, names=None):
        """names: from names.load(), None for the default names.
        engine: "simple", "mid_all" (intermediate) or "all" (advanced); None for the settings file."""
        self.engine = engine
        self.names = names
        self.start_season = start_season
        self.rng = random.Random(seed)
        self.seed = seed
        self.regenerate = regenerate_rosters
        self.log = log or (lambda *a, **k: None)
        self.settings = dl.load_cbb_settings()
        self.history = []

    @property
    def stats_dir(self):
        return dl.CBB_DIR / "stats"

    def run(self, n_seasons, on_season=None):
        season_id = self.start_season
        prestige = None
        # Seasons from the start on are re-simulated; drop their old stats and history.
        stats_export.drop_seasons_from(self.stats_dir, self.start_season)
        self._truncate_history(self.start_season)
        for i in range(n_seasons):
            self.log(f"\n######## {season_id} ########")
            season = CBBSeason(season_id, seed=self.rng.randrange(2**31),
                               regenerate_rosters=self.regenerate and i == 0, log=self.log, names=self.names)
            season.engine_mode = self.engine
            season.run()
            season.save()

            if prestige is None:
                prestige = self._load_or_init_prestige(season)
            stats_export.record_season(season, self.stats_dir, prestige)
            entry = self._history_entry(season, prestige)

            if i < n_seasons - 1:
                nxt = next_season_id(season_id)
                ensure_season_config(nxt, season_id)
                membership = dl.load_cbb_season_conferences(nxt)
                rosters, reports, prestige = offseason.run_offseason(
                    season, nxt, membership, prestige, self.settings, self.rng)
                report, rec_report, portal = reports["offseason"], reports["recruiting"], reports["transfer_portal"]
                folder = dl.cbb_season_dir(nxt)
                cbb_rosters.save_rosters(rosters, folder / "rosters", membership)
                dl.write_json(folder / "offseason.json", report)
                dl.write_json(folder / "recruiting.json", rec_report)
                dl.write_json(folder / "transfer_portal.json", portal)
                dl.write_json(folder / "programs.json", {"schema": "cbb.programs/v1", "season": nxt,
                                                         "prestige": prestige})
                top = rec_report["class_rankings"][:5]
                entry["next_recruiting_top5"] = [c["team"] for c in top]
                entry["early_entries"] = len(report["early_entry"])
                entry["transfer_portal"] = {"entries": portal["entries"], "signed": portal["signed"]}
                self.log(f"Offseason: {len(report['graduated'])} graduated, "
                         f"{len(report['early_entry'])} left early, {portal['entries']} entered the portal "
                         f"({portal['signed']} signed), {rec_report['pool_size']} recruits; "
                         f"top class: {season.teams_meta[top[0]['team']]['name']}")
                season_id = nxt

            self.history.append(entry)
            self._save_history()
            if on_season:
                on_season(season, entry)
        return self.history

    def _load_or_init_prestige(self, season):
        return load_or_init_prestige(season, self.settings,
                                     reset=self.regenerate and season.season == self.start_season)

    def _history_entry(self, season, prestige):
        return history_entry(season, prestige)

    def _truncate_history(self, first_season):
        path = dl.CBB_DIR / "history.json"
        if path.exists():
            kept = [e for e in dl._read(path)["seasons"] if e["season"] < first_season]
            dl.write_json(path, {"schema": "cbb.history/v1", "seasons": kept})

    def _save_history(self):
        path = dl.CBB_DIR / "history.json"
        existing = dl._read(path)["seasons"] if path.exists() else []
        by_season = {e["season"]: e for e in existing}
        for e in self.history:
            by_season[e["season"]] = e
        dl.write_json(path, {"schema": "cbb.history/v1",
                             "seasons": [by_season[k] for k in sorted(by_season)]})
