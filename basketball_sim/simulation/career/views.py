"""Read-only tables about the season for the app."""
from basketball_sim.simulation.helpers import mean_rating
from basketball_sim.simulation.league import events, stats_export
from basketball_sim.simulation.media import awards, ratings

RATING_KEYS = ["shooting", "finishing", "ball_handling", "passing", "perimeter_defense",
               "interior_defense", "rebounding", "speed", "strength", "stamina"]

TEAM_STATS = [  # column of the team stats, label, whether more is better
    ("OFF_RTG", "Points per 100 possessions", True), ("DEF_RTG", "Points allowed per 100 possessions", False),
    ("PACE", "Possessions per game", True), ("FG_PCT", "Field goal %", True), ("3P_PCT", "Three-point %", True),
    ("THREE_RATE", "Share of shots that are threes", True), ("OREB_RATE", "Offensive rebound %", True),
    ("TOV_RATE", "Turnovers per possession", False), ("OPP_FG_PCT", "Opponent field goal %", False),
]


class ViewsMixin:
    """Part of Career."""

    # -----------------------
    # Awards
    # -----------------------
    def award_rows(self, scope=None, conference=None, mine=False):
        """This season's awards so far, one row per winner."""
        names = {c: v["short_name"] for c, v in self.season.conferences.items()}
        return [{**r, "team_id": r["team"], "team": self.team_name(r["team"]), "you": r["team"] == self.team_id}
                for r in awards.rows(self.season.awards, names)
                if (not scope or r["scope"] == scope) and (not conference or r["conference"] == conference)
                and (not mine or r["team"] == self.team_id)]

    def award_race(self, n=5):
        """{award: leading candidates} if the season ended today."""
        return {key: [{**r, "team": self.team_name(r["team"]), "you": r["team"] == self.team_id} for r in rows]
                for key, rows in awards.race(self.season, n).items()}

    def award_history(self):
        """Every award won by the user's program in this career's finished seasons."""
        return [r for r in self.stats_table("awards") if r["team"] == self.team_id]

    # -----------------------
    # Views for the app
    # -----------------------
    def roster_rows(self, team=None):
        """team: any Division I team (default: the user's)."""
        team = team or self.team_id
        totals = self.season.player_totals
        squad = self.season.teams[team]
        team_players = {p.id: p for p in squad.roster}
        starters = {p.id for p in squad.starting_five()}  # not active_lineup: after a game that is who finished it
        rows = []
        for p in self.season.rosters[team]["players"]:
            t = totals.get(p["id"], {})
            gp = int(t.get("GP", 0))
            per = (lambda k: round(t.get(k, 0) / gp, 1)) if gp else (lambda k: 0.0)
            live = team_players.get(p["id"])
            rec = p.get("recruiting") or {}
            rows.append({
                "id": p["id"], "name": f"{p['first_name']} {p['last_name']}", "jersey": p.get("jersey"),
                "position": p["position"], "class": p["class"], "ovr": round(mean_rating(p["ratings"]), 1),
                "potential": p.get("potential"), "stars": rec.get("stars"),
                "height_in": p["measurables"]["height_in"], "weight_lb": p["measurables"]["weight_lb"],
                "transfer_from": self.team_name_or_id(rec.get("transfer_from")),
                "minutes_target": live.minutes if live else 0.0,
                "starter": p["id"] in starters,
                "honors": "; ".join(f"{h['award']} ({h['season']})" for h in p.get("honors", [])[::-1]),
                **({"nil": (self.payroll or {}).get(p["id"], 0.0)} if self.nil and team == self.team_id else {}),
                "GP": gp, "MPG": per("MIN"), "PPG": per("PTS"), "RPG": per("REB"), "APG": per("AST"),
                **{k: p["ratings"][k] for k in RATING_KEYS},
            })
        return sorted(rows, key=lambda r: -r["minutes_target"])

    def team_profile(self, team):
        """What to know about any team: record, ranks, style of play, honors, recruits."""
        season = self.season
        rating = next(r for r in self.computer_rating_rows() if r["team_id"] == team)
        rec, conf = season.records[team], season.team_conf[team]
        profile = {
            "record": f"{rec.w}-{rec.l}", "conf_record": f"{rec.cw}-{rec.cl}", "conference": conf,
            "conf_place": sorted(season.membership[conf], key=season._seed_key).index(team) + 1,
            "poll_rank": self.media.rank(team), "prestige": self.prestige.get(team), "ratings": rating, "stats": [],
            "commits": sorted((r for r in self.recruits.pool if self.recruits.commits.get(r["id"]) == team),
                              key=lambda r: r["recruiting"]["rank"]) if self.recruits else [],
            "all_time": next((r for r in self.stats_table("team_all_time") if r["team"] == team), None),
        }
        if season.games:
            rows = self.live_stats("teams")
            for r in rows:
                r["THREE_RATE"] = r["3PA"] / r["FGA"] if r["FGA"] else 0.0
            mine = next(r for r in rows if r["team"] == team)
            for key, label, high_first in TEAM_STATS:
                better = sum(1 for r in rows if (r[key] > mine[key] if high_first else r[key] < mine[key]))
                profile["stats"].append({"stat": label, "value": mine[key], "rank": better + 1})
        return profile

    def projected_margin(self, team):
        """Points the user's team should beat this team by on a neutral floor."""
        power = self.season.computer_ratings()["power"]
        return power[self.team_id] - power[team]

    def schedule_rows(self, team=None):
        """A team's games (default: the user's): played results (incl. postseason) then remaining schedule."""
        team = team or self.team_id
        rows = []
        for idx, g in enumerate(self.season.games):
            if team not in (g["home"], g["away"]):
                continue
            home = g["home"] == team
            us, them = (g["home_score"], g["away_score"]) if home else (g["away_score"], g["home_score"])
            opp = g["away"] if home else g["home"]
            rows.append({
                "date": g.get("date"), "type": g["type"], "round": g.get("round") or g.get("event_round"), "event": g.get("event_name"),
                "opponent": self.team_name(opp), "opponent_id": opp,
                "site": "N" if g["neutral_site"] else ("H" if home else "A"),
                "result": ("W" if us > them else "L") + (f" ({g['overtimes']}OT)" if g["overtimes"] else ""),
                "score": f"{us}-{them}", "game_index": idx,
            })
        for g in self.season.postseason_games:
            if g["winner"] is None and team in g["teams"]:
                opp = next((t for t in g["teams"] if t != team), None)
                rows.append({"date": g["date"], "type": g["stage"], "round": g["round"], "event": None,
                             "opponent": self.team_name(opp) if opp else "TBD", "opponent_id": opp,
                             "site": "N", "result": "", "score": "", "game_index": None})
        if self.season.schedule is not None and not self.season.regular_season_done:
            remaining = set(self.season.round_ids[self.season.next_round:])
            for g in self.season.schedule:
                if g["round"] in remaining and team in (g["home"], g["away"]):
                    home = g["home"] == team
                    opp = g["away"] if home else g["home"]
                    rows.append({"date": g["date"], "type": g["type"], "round": g.get("event_round"), "event": g.get("event_name"),
                                 "opponent": self.team_name(opp), "opponent_id": opp,
                                 "site": "N" if g["neutral_site"] else ("H" if home else "A"),
                                 "result": "", "score": "", "game_index": None})
            for day, name in events.undecided(self.season.schedule, team):
                rows.append({"date": day, "type": "non_conference", "round": None, "event": name, "opponent": "TBD", "opponent_id": None,
                             "site": "N", "result": "", "score": "", "game_index": None})
            rows.sort(key=lambda r: r["date"] or "")
        return rows

    def box_score(self, game_index):
        res = self.season.box_scores.get(game_index)
        if res is None:
            return None
        return {
            "home": self.team_name(res["home"]), "away": self.team_name(res["away"]),
            "final": res["final"], "periods": res["periods"], "team_stats": res["team_stats"],
            "box_score": res["box_score"], "plays": res.get("plays"),
        }

    def standings(self, conference=None):
        if not self.season.srs:
            self.season.compute_srs()
        conf = conference or self.conference
        rows = []
        for i, t in enumerate(sorted(self.season.membership[conf], key=self.season._seed_key), start=1):
            r = self.season.records[t]
            rows.append({"place": i, "team": self.team_name(t), "team_id": t, "conf": f"{r.cw}-{r.cl}",
                         "overall": f"{r.w}-{r.l}", "srs": round(self.season.srs.get(t, 0), 1),
                         "you": t == self.team_id})
        return rows

    def top25(self):
        if not self.season.srs:
            self.season.compute_srs()
        srs = self.season.srs
        rows = []
        for i, t in enumerate(sorted(srs, key=lambda x: -srs[x])[:25], start=1):
            r = self.season.records[t]
            rows.append({"rank": i, "team": self.team_name(t), "conference": self.season.conferences[
                self.season.team_conf[t]]["short_name"], "record": f"{r.w}-{r.l}",
                "srs": round(srs[t], 1), "you": t == self.team_id})
        return rows

    def computer_rating_rows(self, conference=None):
        """Every team in the three computer ratings (ratings.py), best average rank first."""
        season, rated = self.season, self.season.computer_ratings()
        rank = {k: ratings.ranks(rated[k]) for k in ("results", "victory", "power", "sos")}
        systems = [s["id"] for s in ratings.SYSTEMS]
        average = {t: sum(rank[k][t] for k in systems) / len(systems) for t in season.teams}
        rows = []
        for i, t in enumerate(sorted(average, key=lambda t: (average[t], rank["power"][t])), start=1):
            if conference and season.team_conf[t] != conference:
                continue
            r = season.records[t]
            rows.append({"rank": i, "team": self.team_name(t), "team_id": t,
                         "conference": season.conferences[season.team_conf[t]]["short_name"],
                         "record": f"{r.w}-{r.l}", "average": round(average[t], 1),
                         **{x: y for k in systems for x, y in ((f"{k}_rank", rank[k][t]), (k, rated[k][t]))},
                         "sos_rank": rank["sos"][t] if r.games else None, "you": t == self.team_id})
        return rows

    def games_played(self):
        r = self.season.records[self.team_id]
        return r.w + r.l

    def live_stats(self, kind="players"):
        """This season's stats so far (any time, not just after the season):
        kind = players (every D1 player) or teams. Same columns as the stats CSVs, plus height and weight."""
        if kind == "teams":
            if not self.season.srs:
                self.season.compute_srs()
            return stats_export.team_season_rows(self.season, self.prestige)
        if kind == "players":
            sizes = {p["id"]: p["measurables"] for r in self.season.rosters.values() for p in r["players"]}
            return [{**r, "height_in": sizes[r["player_id"]]["height_in"], "weight_lb": sizes[r["player_id"]]["weight_lb"]}
                    for r in stats_export.player_season_rows(self.season)]
        raise ValueError(f"Unknown stats kind {kind!r}")

    def leaders(self, stat="PTS", n=15, min_gp=None):
        """Per-game leaders. min_gp defaults to 60% of the user's games so far."""
        if min_gp is None:
            min_gp = max(1, round(0.6 * self.games_played()))
        rows = self.season.leaders(stat, n=n, min_gp=min_gp)
        for r in rows:
            r["team"] = self.team_name(r["team"])
        return rows

    def stats_table(self, name):
        """A stats table of this career (player_seasons, team_seasons, games, player_careers, team_all_time).
        Teams and conferences are ids; "name" is what a team is called now."""
        rows = self.store.table(name)
        if name in ("team_seasons", "team_all_time"):
            for r in rows:
                r["name"] = self.team_name_or_id(r["team"])
        return rows

    def team_name_or_id(self, team):
        """For teams that may have left the league, or None."""
        return self.season.teams_meta.get(team, {}).get("name", team)

    def with_names(self, rows):
        """The rows of a stats CSV with names in place of team and conference ids."""
        conferences = {i: x["short_name"] for i, x in self.season.conferences.items()}
        out = []
        for r in rows:
            r = dict(r)
            for k in ("team", "home", "away", "winner", "transfer_from"):
                if r.get(k):
                    r[k] = self.team_name_or_id(r[k])
            if r.get("teams"):
                r["teams"] = ", ".join(self.team_name_or_id(t) for t in r["teams"].split("|"))
            if r.get("conference"):
                r["conference"] = conferences.get(r["conference"], r["conference"])
            out.append(r)
        return out
