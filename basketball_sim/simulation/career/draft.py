"""The Pro Basketball Draft: the projections during the season and what happened in earlier years."""
from basketball_sim.simulation.media import commentary
from basketball_sim.simulation.recruiting import draft


class DraftMixin:
    """Part of Career."""

    def draft_board(self, limit=100):
        """The best prospects right now, with their projected pick and chance to be in the draft."""
        self._require("regular_season", "postseason", "season_complete")
        rows = draft.board(self.season, self.settings)
        keep = self._leave_multipliers()
        for r in rows:
            r["you"] = r["team"] == self.team_id
            if not r["last_year"]:
                r["chance"] = min(1.0, r["chance"] * keep.get(r["id"], 1.0))
        return [{**r, "school": self.team_name(r["team"])} for i, r in enumerate(rows)
                if limit is None or i < limit or (r["you"] and r["chance"] > 0)]

    def _hold_draft(self, rows, state):
        """rows: the board from before anyone left. Adds the picks to the offseason's departures."""
        out = {p["id"]: p for p in state["graduated"] + state["declared"]}
        picks = draft.run(rows, set(out), self.settings, self.rng)
        for p in picks:
            out[p["id"]]["pick"] = p["pick"]
            out[p["id"]]["pro_team"] = p["pro_team"]
        entry = {"season": self.season.season, "year": int(self.season.season.split("-")[0]) + 1, "picks": picks}
        self.drafts = [d for d in self.drafts or [] if d["season"] != entry["season"]] + [entry]
        state["draft"] = {"schema": "cbb.draft/v1", **entry}
        commentary.write_draft(self, entry, state["declared"])

    def draft_table(self):
        """{team: picks, first-rounders and best pick} over this career's drafts, most picks first."""
        rows = {}
        for d in self.drafts or []:
            for p in d["picks"]:
                r = rows.setdefault(p["team"], {"team": self.team_name(p["team"]), "team_id": p["team"], "picks": 0,
                                                "first_round": 0, "best_pick": draft.PICKS, "you": p["team"] == self.team_id})
                r["picks"] += 1
                r["first_round"] += p["round"] == 1
                r["best_pick"] = min(r["best_pick"], p["pick"])
        return sorted(rows.values(), key=lambda r: (-r["picks"], -r["first_round"], r["best_pick"]))
