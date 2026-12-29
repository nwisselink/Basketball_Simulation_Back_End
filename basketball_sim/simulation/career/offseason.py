"""The offseason: departures, the board, offers and signing day."""
import math

from basketball_sim.entities import data_loader as dl
from basketball_sim.simulation.career.views import RATING_KEYS
from basketball_sim.simulation.helpers import mean_rating
from basketball_sim.simulation.league import cbb_rosters
from basketball_sim.simulation.league.league import ensure_season_config, next_season_id
from basketball_sim.simulation.recruiting import development, draft, offseason, recruiting
from basketball_sim.simulation.recruiting.interest import cares_about
from basketball_sim.simulation.recruiting.scouts import OVR, POTENTIAL


class OffseasonMixin:
    """Part of Career."""

    # -----------------------
    # Offseason / recruiting
    # -----------------------
    def begin_offseason(self):
        self._require("season_complete")
        nxt = next_season_id(self.season.season)
        ensure_season_config(nxt, self.season.season, root=self.root)
        membership = dl.load_cbb_season_conferences(nxt, self.root)
        if self.team_id not in {t for m in membership.values() for t in m}:
            raise ValueError(f"{self.team_id} is not in {nxt}/conferences.json")
        prospects = draft.board(self.season, self.settings)
        self.offseason_state = offseason.begin_offseason(
            self.season, nxt, membership, self.prestige, self.settings, self.rng,
            pool=self.recruits.pool if self.recruits else None,
            early_commits=self.recruits.commits if self.recruits else None,
            stay=self._leave_multipliers(), leave={r["id"]: r["chance"] for r in prospects}, grow=self._summer(),
            lists=self.recruits.lists if self.recruits else None, user=self.team_id)
        self._hold_draft(prospects, self.offseason_state)
        if self.nil:  # deals only cost money if the player stayed
            here = {p["id"] for p in self.offseason_state["rosters_next"][self.team_id]["players"]}
            self.retention = {pid: a for pid, a in self.retention.items() if pid in here}
        self.nil_offers, self.nil_fixed = {}, {}
        self.scouts.add_weeks(self.scouts.cfg["offseason_weeks"])
        self.offers = set()
        self._interest_cache = {}
        self._effort = self.recruits.bonuses() if self.recruits else {}
        self.phase = "recruiting"
        if self.auto_recruiting:
            self._staff_offers()
        self.save()

    @property
    def open_spots(self):
        self._require("recruiting")
        return self.offseason_state["schools"][self.team_id]["needs"]["open"]

    @property
    def max_offers(self):
        return self.open_spots + self.settings["recruiting"].get("extra_offers", 4)

    def departures(self):
        """Players leaving the user's team this offseason."""
        self._require("recruiting")
        st = self.offseason_state
        out = [dict(p, reason=reason + (f", No. {p['pick']} pick by the {p['nba_team']}" if p.get("pick") else ""))
               for key, reason in (("graduated", "graduated"), ("declared", "left for the NBA Draft"))
               for p in st[key] if p["team"] == self.team_id]
        out += [{"id": p["id"], "name": f"{p['first_name']} {p['last_name']}", "team": self.team_id,
                 "ovr": round(mean_rating(p["ratings"]), 1), "reason": f"transfer portal ({p['portal']['reason']})"}
                for p in st["entrants"] if p["portal"]["from"] == self.team_id]
        return out

    def _interest(self, prospect):
        """(user school score without offer bonus, sorted scores of other open schools)."""
        pid = prospect["id"]
        if pid not in self._interest_cache:
            st, cfg = self.offseason_state, self.settings["recruiting"]
            mult = self.settings.get("transfer_portal", {}).get("playing_time_weight_multiplier", 1.0)
            origin = prospect["portal"]["from"] if prospect.get("portal") else None
            schools, considered = st["schools"], set(st["lists"][pid])
            effort = self._effort.get(pid, {})
            extra = lambda t: self._extra_points(t, prospect)  # noqa: E731
            mine = recruiting.school_score(prospect, schools[self.team_id], cfg, mult) + effort.get(self.team_id, 0.0)
            others = sorted((recruiting.school_score(prospect, s, cfg, mult) + effort.get(t, 0.0) + extra(t)
                             for t, s in schools.items()
                             if t not in (self.team_id, origin) and t in considered
                             and recruiting.has_room(s["needs"], prospect["position"])), reverse=True)
            self._interest_cache[pid] = (mine, others[:12])
        return self._interest_cache[pid]

    def considers_user(self, pid):
        """Is the user's program on this prospect's list (offseason)?"""
        return self.team_id in self.offseason_state["lists"].get(pid, ())

    def interest_label(self, prospect):
        """How a prospect would rate the user's school if offered: (label, rank among open schools)."""
        if prospect.get("portal") and prospect["portal"]["from"] == self.team_id:
            return "Left your program", None
        if not self.considers_user(prospect["id"]):
            return "Not interested", None
        mine, others = self._interest(prospect)
        mine += self.settings["recruiting"].get("offer_bonus", 0.0)
        if self.nil and self.nil_offers.get(prospect["id"]):
            mine += self.nil.points(self.nil_offers[prospect["id"]], self.nil.market(prospect))
        rank = 1 + sum(1 for s in others if s > mine)
        return recruiting.interest_label(rank, self.settings["recruiting"]), rank

    def scouted(self, prospect):
        """(overall, potential) as far as the user's scouts know, None for what they don't."""
        return self.scouts.report(prospect)

    def _scouted_value(self, prospect, known=True):
        """recruiting.prospect_value as the staff sees it. Unscouted recruits go by their ranking.
        known=False: as if nobody were scouted."""
        rec, pid = self.recruits, prospect["id"]
        if rec and pid in rec.by_id:
            return rec.estimated_value(pid) if known else rec.typical_value[pid]
        ovr, pot = self.scouted(prospect) if known else (None, None)
        if ovr is None:  # a transfer while ratings are hidden: guess from last season's numbers
            last = (prospect.get("stats_history") or [{}])[-1]
            ovr = 55 + 0.15 * last.get("min", 0) + 0.35 * last.get("pts", 0)
        return 0.6 * ovr + 0.4 * (ovr + (rec.typical_gap if rec else 8.0) if pot is None else pot)

    def _staff_scouting(self):
        """The assistants spend the points on the prospects they would make an offer."""
        for pid in sorted(self.auto_offers(2 * self.max_offers), key=lambda i: -self._scouted_value(self._board[i])):
            for what in (OVR, POTENTIAL):
                if not self.scouts.knows(self._board[pid], what) and self.scouts.points >= self.scouts.cost(what):
                    self.scouts.scout([(self._board[pid], what)])

    @property
    def _board(self):
        return {r["id"]: r for r in self.offseason_state["board"]}

    def auto_offers(self, limit=None):
        """The assistants' offseason offers: the best mix of talent, a real chance and need."""
        self._require("recruiting")
        cfg = self.settings["recruiting"]
        temp, bonus, walk_on = cfg["decision_randomness"], cfg.get("offer_bonus", 0.0), cfg["walk_on_talent"]
        if not self.open_spots:
            return set()
        limit = limit or self.max_offers
        fixed = {pid for pid in self.nil_fixed or {} if pid in self.offers}  # the user made these NIL offers himself
        board = [r for r in self.offseason_state["board"] if self.considers_user(r["id"]) and r["id"] not in fixed]
        needs = self.offseason_state["schools"][self.team_id]["needs"]
        scored = []
        for r in board:
            if not recruiting.has_room(needs, r["position"]):
                continue
            mine, others = self._interest(r)
            chance = 1 / (1 + sum(math.exp((s - mine - bonus) / temp) for s in others[:cfg["shortlist_size"]]))
            scored.append((chance * max(0.0, self._scouted_value(r) - walk_on), chance, r["position"], r["id"]))
        # Scholarships held for a position get their share of the offers, then the best of the rest
        missing = needs["missing"]
        limit -= len(fixed)
        held = min(limit, math.ceil(limit * sum(missing.values()) / self.open_spots))
        picks = recruiting.pick_for_need([c for c in scored if c[2] in missing], needs, held, cfg)
        taken = {c[3] for c in picks}
        picks += recruiting.pick_for_need([c for c in scored if c[3] not in taken], needs, limit - len(picks), cfg)
        return {c[3] for c in picks} | fixed

    def recruiting_board(self, limit=None, stars=None, positions=None, include_transfers=True,
                         include_high_school=True, considering_only=True):
        """Rows for the offseason board, best first as far as the staff can tell. While ratings are
        hidden the order doesn't use what was scouted, which would give the numbers away."""
        self._require("recruiting")
        rows, ratings = [], self.recruit_ratings()
        for r in sorted(self.offseason_state["board"], key=lambda r: -self._scouted_value(r, not self.hide_ratings)):
            transfer = bool(r.get("portal"))
            if (transfer and not include_transfers) or (not transfer and not include_high_school):
                continue
            if considering_only and not self.considers_user(r["id"]):
                continue
            rec = r.get("recruiting") or {}
            if stars and rec.get("stars") not in stars:
                continue
            if positions and r["position"] not in positions:
                continue
            label, rank = self.interest_label(r)
            ovr, potential = ratings(r)
            last = (r.get("stats_history") or [{}])[-1]  # transfers have played
            rows.append({
                "id": r["id"], "name": f"{r['first_name']} {r['last_name']}",
                "type": "Transfer" if transfer else "HS", "from": self.team_name_or_id(r["portal"]["from"]) if transfer else None,
                "class": r["class"], "position": r["position"], "stars": rec.get("stars"),
                "rank": rec.get("rank"), "hometown": rec.get("hometown"),
                "ovr": ovr, "potential": potential,
                "cares_about": cares_about(r, self.settings["recruiting"]), "schools": len(self.offseason_state["lists"][r["id"]]),
                "height_in": r["measurables"]["height_in"], "weight_lb": r["measurables"]["weight_lb"],
                "PPG": last.get("pts"), "RPG": last.get("reb"), "APG": last.get("ast"),
                "interest": label, "interest_rank": rank, "offered": r["id"] in self.offers,
                **({"nil_offer": self.nil_offers.get(r["id"], 0.0), "nil_market": self.nil.market(r)}
                   if self.nil else {}),
                # Individual ratings show once his overall is known
                **{k: r["ratings"][k] if ovr is not None and not self.hide_ratings else None for k in RATING_KEYS},
            })
            if limit and len(rows) >= limit:
                break
        return rows

    def set_offers(self, prospect_ids, nil=None):
        """nil: {prospect id: NIL offer} with manual NIL; None keeps the current offers."""
        self._require("recruiting")
        ids = set(prospect_ids)
        board_ids = {r["id"] for r in self.offseason_state["board"]}
        unknown = ids - board_ids
        if unknown:
            raise ValueError(f"Not on the recruiting board: {sorted(unknown)[:5]}")
        own = {p["id"] for p in self.offseason_state["entrants"] if p["portal"]["from"] == self.team_id}
        if ids & own:
            raise ValueError("Players who left your program can't be re-signed.")
        cold = [pid for pid in ids if not self.considers_user(pid)]
        if cold:
            names = [f"{r['first_name']} {r['last_name']}" for r in self.offseason_state["board"] if r["id"] in cold]
            raise ValueError(f"Not considering your program: {', '.join(names[:5])}")
        if len(ids) > self.max_offers:
            raise ValueError(f"At most {self.max_offers} offers ({self.open_spots} open scholarships).")
        if self.nil:
            amounts = self.nil_offers if nil is None or not self.manual_nil_offers else self._clean_amounts(nil)
            amounts = {pid: a for pid, a in amounts.items() if pid in ids}
            self._check_nil_budget(self.retention, self._recruit_deals, amounts, self.open_spots)
            self.nil_offers = amounts
        self.nil_fixed = {pid: a for pid, a in (self.nil_fixed or {}).items() if pid in ids}
        self.offers = ids
        if self.nil and not self.manual_nil_offers:
            self._staff_spring_nil()
        self.save()

    def finish_offseason(self):
        """Run signing day with the user's offers, save next season, and start it."""
        self._require("recruiting")
        st = self.offseason_state
        rosters, reports, prestige = offseason.finish_offseason(
            st, self.rng, offers={self.team_id: self.offers}, controlled={self.team_id},
            bonuses=self._effort, extra_points=self._extra_points,
            flexible=() if self.auto_recruiting else {self.team_id})
        nxt = st["next_season"]
        folder = dl.cbb_season_dir(nxt, self.root)
        cbb_rosters.save_rosters(rosters, folder / "rosters", dl.load_cbb_season_conferences(nxt, self.root))
        dl.write_json(folder / "offseason.json", reports["offseason"])
        dl.write_json(folder / "recruiting.json", reports["recruiting"])
        dl.write_json(folder / "transfer_portal.json", reports["transfer_portal"])
        if st.get("draft"):  # not for an offseason that began before there was one
            dl.write_json(folder / "draft.json", st["draft"])
            self._program_dev = development.drift(self.program_development, st["draft"]["picks"],
                                                  self.settings["development"], self.rng)
        dl.write_json(folder / "programs.json", {"schema": "cbb.programs/v1", "season": nxt, "prestige": prestige})

        early = {pid for pid, t in st.get("early_commits", {}).items() if t == self.team_id}
        signed = [p for p in rosters[self.team_id]["players"] if p["id"] in self.offers | early]
        self.last_reports = {
            "season": nxt,
            "signed": [{"id": p["id"], "name": f"{p['first_name']} {p['last_name']}", "position": p["position"],
                        "when": "in season" if p["id"] in early else "offseason", "class": p["class"], "ovr": round(mean_rating(p["ratings"]), 1),
                        "height_in": p["measurables"]["height_in"], "weight_lb": p["measurables"]["weight_lb"],
                        "stars": (p.get("recruiting") or {}).get("stars"),
                        "transfer_from": self.team_name_or_id((p.get("recruiting") or {}).get("transfer_from"))} for p in signed],
            "missed": sorted(self.offers - {p["id"] for p in signed}),
            "walk_ons": sum(1 for p in rosters[self.team_id]["players"] if str(p["id"]).startswith("w")),
            "class_rank": next((c["rank"] for c in reports["recruiting"]["class_rankings"]
                                if c["team"] == self.team_id), None),
        }
        deals = {**(self.retention or {}), **self._recruit_deals,
                 **{pid: a for pid, a in (self.nil_offers or {}).items() if pid in {p["id"] for p in signed}}}
        if self.nil:
            for row in self.last_reports["signed"]:
                row["nil"] = deals.get(row["id"], 0.0)
        self.payroll = deals
        self._start_season(nxt)
        return self.last_reports
