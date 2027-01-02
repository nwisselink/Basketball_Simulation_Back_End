"""The recruiting classes of every program: the one that is coming together now, and the ones of earlier years."""


class ClassesMixin:
    """Part of Career."""

    def class_years(self):
        """Classes there is something to see of, newest first: [{"year", "open": still being recruited}]."""
        rows = [{"year": rec.class_year, "open": True} for rec in self.classes[::-1]]
        for season in sorted({e["season"] for e in self.history} | {self.season.season}, reverse=True):
            year = int(season.split("-")[0])
            if self.store.has(season, "recruiting") and year not in {r["year"] for r in rows}:
                rows.append({"year": year, "open": False, "season": season})
        return rows

    def _class(self, year):
        """(class rankings, every recruit, {team: transfers that came with it}) of a year, in the form of recruiting.json."""
        found = next((x for x in self.class_years() if x["year"] == year), None)
        if not found:
            raise ValueError(f"There is no class of {year} in this career.")
        if not found["open"]:
            season = found["season"]
            doc = self.store.read(season, "recruiting")
            portal = self.store.read(season, "transfer_portal") if self.store.has(season, "transfer_portal") else {}
            return doc["class_rankings"], doc["recruits"], {x["team"]: x["players"] for x in portal.get("rankings", ())}
        rec = next(x for x in self.classes if x.class_year == year)
        people = [{"id": r["id"], "name": f"{r['first_name']} {r['last_name']}", "position": r["position"], "committed_to": rec.commits.get(r["id"]),
                   **{k: r["recruiting"].get(k) for k in ("rank", "stars", "hometown")}} for r in rec.tracked]
        return rec.class_rankings(), people, {}

    def recruiting_class_table(self, year=None, top=100):
        """A year's class: what every program signed, best class first, and where the best recruits went."""
        years = self.class_years()
        if not years:
            return {"years": [], "year": None, "teams": [], "recruits": []}
        year = year or next((x["year"] for x in years[::-1] if x["open"]), years[0]["year"])
        rankings, people, _ = self._class(year)
        teams = []
        for x in rankings:
            signed = [p for p in x["commits"] if p.get("stars")]
            if signed:
                teams.append({"rank": x["rank"], "team": self.team_name_or_id(x["team"]), "team_id": x["team"], "points": x["points"], "commits": len(signed),
                              "conference": self.season.team_conf.get(x["team"]), "stars": round(sum(p["stars"] for p in signed) / len(signed), 2),
                              **{f"stars_{n}": sum(p["stars"] == n for p in signed) for n in (5, 4, 3)},
                              "best": min(p["rank"] for p in signed), "you": x["team"] == self.team_id})
        return {"years": [{k: x[k] for k in ("year", "open")} for x in years], "year": year, "teams": teams, "recruits": [
            {**{k: p.get(k) for k in ("id", "rank", "name", "stars", "position", "hometown")}, "team_id": p["committed_to"],
             "team": p["committed_to"] and self.team_name_or_id(p["committed_to"]), "you": p["committed_to"] == self.team_id}
            for p in people[:top]]}

    def recruiting_class_of(self, team, year):
        """One program's class, and what became of it."""
        found = {x["year"]: x for x in self.class_years()}
        rankings, people, transfers = self._class(year)
        mine = next((x for x in rankings if x["team"] == team), {"commits": [], "rank": None, "points": 0})
        homes, signed = {p["id"]: p.get("hometown") for p in people}, [p for p in mine["commits"] if p.get("stars")]
        rows = [{**{k: p[k] for k in ("id", "name", "stars", "rank", "position")}, "hometown": homes.get(p["id"])} for p in sorted(signed, key=lambda p: p["rank"])]
        out = {"year": year, "open": found[year]["open"], "rank": mine["rank"] if signed else None, "points": mine["points"], "of": sum(any(p.get("stars") for p in x["commits"]) for x in rankings),
               "commits": rows, "transfers": [{"id": p["id"], "name": p["name"], "from": self.team_name_or_id(p["from"])} for p in transfers.get(team, ())],
               "finalist": [], "years_out": year - self.recruits.class_year if found[year]["open"] else None}
        if out["open"]:
            rec = next(x for x in self.classes if x.class_year == year)
            for row in rows:
                row["week"] = rec.commit_week[row["id"]]
            # Only what he said in public: who is on the list he named
            out["finalist"] = [{"id": r["id"], "name": f"{r['first_name']} {r['last_name']}", "position": r["position"], "size": len(rec.lists[r["id"]]),
                                **{k: r["recruiting"][k] for k in ("stars", "rank", "hometown")}}
                               for r in rec.tracked if r["id"] not in rec.commits and rec.announced.get(r["id"]) and team in rec.lists[r["id"]]][:25]
        else:
            self._where_now(rows, team)
            self._where_now(out["transfers"], team)
        return out

    def _where_now(self, rows, team):
        """Adds to every row what the player does today."""
        here = {p["id"]: (t, p) for t, roster in self.season.rosters.items() for p in roster["players"]}
        picks = {p["id"]: (p, d["year"]) for d in self.drafts or [] for p in d["picks"]}
        for row in rows:
            now, p = here.get(row["id"], (None, None))
            if p:
                total = self.season.player_totals.get(row["id"], {})
                games = total.get("GP", 0)
                row.update(now=f"{p['class']}" if now == team else f"{p['class']} at {self.team_name(now)}", left=now != team, now_team_id=now,
                           GP=games, PPG=round(total.get("PTS", 0) / games, 1) if games else None)
            elif row["id"] in picks:
                pick, year = picks[row["id"]]
                row.update(now=f"No. {pick['pick']} pick in {year} ({pick['pro_team']})", left=True, now_team_id=None, GP=None, PPG=None)
            else:
                row.update(now="Left college basketball", left=True, now_team_id=None, GP=None, PPG=None)
