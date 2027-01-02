"""NIL deals with recruits, transfers and the current players."""
from basketball_sim.simulation.coaching.difficulty import recruiting_points
from basketball_sim.simulation.helpers import mean_rating
from basketball_sim.simulation.recruiting import draft, transfer_portal
from basketball_sim.simulation.recruiting.nil import NilMarket, largest, money
from basketball_sim.simulation.recruiting.season_recruiting import full_name


class NilMixin:
    """Part of Career."""

    # -----------------------
    # NIL
    # -----------------------
    def _open_nil_market(self):
        """Turn NIL on: budgets, market values, and rivals who pay too."""
        self.nil = NilMarket(self.season.membership, self.prestige, self.settings, seed=self.season.seed)
        self.nil.budgets[self.team_id] += sum((self.guarantees or {}).values())
        self.retention, self.nil_offers = {}, {}
        self._interest_cache = {}
        if self.recruits:
            self.nil.add_class(self.recruits.typical_value)
            self.recruits.nil = self.nil
        self._staff_nil()

    @property
    def manual_nil_offers(self):
        """The user sets the NIL offers to recruits (the staff does when it recruits)."""
        return self.nil_mode == "manual" and not self.auto_recruiting

    @property
    def nil_budget(self):
        return self.nil.budgets[self.team_id] if self.nil else 0.0

    @property
    def _recruit_deals(self):
        return self.recruits.nil_deals if self.recruits else {}

    def _staff_nil(self):
        """Keep the staff's share of the NIL work up to date."""
        if not self.nil:
            return
        if self.nil_mode == "auto" and self.phase != "recruiting":
            self.retention = self._staff_retention()
        rec = self.recruits
        if rec:
            rec.nil_auto = not self.manual_nil_offers
            if self.nil_mode == "auto":
                rec.nil_budget = (1 - self.settings["nil"]["staff_retention_share"]) * self.nil_budget
            else:
                rec.nil_budget = self.nil_budget - sum(self.retention.values())
            rec.staff_nil()

    def _returning(self):
        return [p for p in self.season.rosters[self.team_id]["players"] if p.get("eligibility_remaining", 1) > 1]

    def _staff_retention(self):
        """Pay the best returning players what they ask, as far as the staff's share goes."""
        left = min(self.settings["nil"]["staff_retention_share"] * self.nil_budget,
                   self.nil_budget - sum(self._recruit_deals.values())
                   - sum(self.recruits.nil_fixed.values() if self.recruits else ()))
        deals = {}
        for p in sorted(self._returning(), key=lambda p: -mean_rating(p["ratings"])):
            ask = self.nil.ask(p)
            if ask <= left:
                deals[p["id"]] = ask
                left -= ask
        return deals

    def _staff_spring_nil(self):
        left = self.nil_budget - sum(self.retention.values()) - sum(self._recruit_deals.values())
        fixed = {pid: a for pid, a in (self.nil_fixed or {}).items() if pid in self.offers}
        targets = [r for r in self.offseason_state["board"] if r["id"] in self.offers and r["id"] not in fixed]
        self.nil_offers = {**self.nil.spread(targets, left - sum(fixed.values()), self.open_spots - len(fixed)), **fixed}

    def _staff_offers(self):
        """The assistants' offseason offers, with NIL if it is on."""
        self._staff_scouting()
        self.offers = self.auto_offers()
        if self.nil:
            self._staff_spring_nil()

    @staticmethod
    def _clean_amounts(amounts):
        out = {pid: float(a) for pid, a in amounts.items() if a and a == a}
        if any(a < 0 for a in out.values()):
            raise ValueError("NIL offers can't be negative.")
        return out

    def _check_nil_budget(self, retention, signed, offers, spots):
        need = sum(retention.values()) + sum(signed.values()) + largest(offers.values(), spots)
        if need > self.nil_budget + 0.5:
            raise ValueError(f"Those NIL deals could cost {money(need)}. Your budget is {money(self.nil_budget)}.")

    def set_nil_offer(self, pid, amount):
        """Change one recruit's NIL offer, whoever runs the rest. While the staff spends the money, an
        offer set here stays as it is and they work around it; 0 gives the recruit back to them."""
        if not self.nil:
            raise ValueError("NIL is off. Turn it on in Settings.")
        amount = self._clean_amounts({pid: amount}).get(pid, 0.0)
        spring, rec = self.phase == "recruiting", self.recruits
        if not spring:
            self._require_season_recruiting()
        targets, others = (self.offers, self.nil_offers) if spring else (rec.plan, rec.nil_offers)
        if pid not in targets:
            raise ValueError("Offer him a scholarship first." if spring else "Give him weekly hours first.")
        if self.manual_nil_offers:
            offers = {**others, pid: amount}
            if spring:
                self.set_offers(self.offers, offers)
            else:
                self.set_recruiting_plan(rec.plan, nil=offers)
            return
        if spring and self.nil_fixed is None:
            self.nil_fixed = {}
        fixed = self.nil_fixed if spring else rec.nil_fixed
        new = {**{k: v for k, v in fixed.items() if k in targets}, pid: amount}
        # The staff moves its own retention deals out of the way during the season
        kept = self.retention if spring or self.nil_mode == "manual" else {}
        need = sum(kept.values()) + sum(self._recruit_deals.values()) + sum(new.values())
        if need > self.nil_budget + 0.5:
            raise ValueError(f"Those NIL deals could cost {money(need)}. Your budget is {money(self.nil_budget)}.")
        fixed[pid] = amount
        if not amount:
            del fixed[pid]
        if spring:
            self._staff_spring_nil()
        else:
            self._staff_nil()
        self.save()

    def set_retention(self, deals):
        """deals: {player id: NIL amount} to keep players who could return next season."""
        self._require("regular_season", "postseason", "season_complete")
        if self.nil_mode != "manual":
            raise ValueError("Set NIL to manual to make these deals yourself.")
        deals = self._clean_amounts(deals)
        unknown = set(deals) - {p["id"] for p in self._returning()}
        if unknown:
            raise ValueError(f"Not returning players: {sorted(unknown)[:5]}")
        rec = self.recruits
        offers = rec.nil_offers if rec and self.phase != "season_complete" and self.manual_nil_offers else {}
        self._check_nil_budget(deals, self._recruit_deals, offers, rec.spots if rec else 0)
        self.retention = deals
        self._staff_nil()
        self.save()

    def _leave_multipliers(self):
        if not self.nil:
            return {}
        return {p["id"]: self.nil.leave_multiplier(self.retention.get(p["id"], 0.0), self.nil.ask(p))
                for p in self._returning()}

    def _extra_points(self, team, prospect):
        """NIL money, and how hard the difficulty settings make a program recruit."""
        return (self._nil_points(team, prospect) if self.nil else 0.0) + recruiting_points(self.opponents.recruiting(team))

    def _nil_points(self, team, prospect):
        if team == self.team_id:
            return self.nil.points(self.nil_offers.get(prospect["id"], 0.0), self.nil.market(prospect))
        return self.nil.rival_points(team, prospect)

    def nil_summary(self):
        """Where the NIL budget stands: budget, players kept, recruits signed, offers out, left."""
        in_spring = self.phase == "recruiting"
        rec = self.recruits
        offers, spots = (self.nil_offers, self.open_spots) if in_spring else \
            (rec.nil_offers, rec.spots) if rec and self.phase != "season_complete" else ({}, 0)
        out = {"budget": self.nil_budget, "retention": sum(self.retention.values()),
               "signed": sum(self._recruit_deals.values()), "offers": largest(offers.values(), spots),
               "guarantees": sum((self.guarantees or {}).values())}
        out["left"] = out["budget"] - out["retention"] - out["signed"] - out["offers"]
        return out

    def retention_rows(self):
        """Players who could be back next season: asking price, deal and chance to leave."""
        mult = self._leave_multipliers()
        pros = {r["id"]: r["chance"] for r in draft.board(self.season, self.settings) if r["team"] == self.team_id}
        portal_cfg = self.settings.get("transfer_portal", {"enabled": False})
        players = self.season.rosters[self.team_id]["players"]
        rotation = transfer_portal.rotation_average(players)
        rows = []
        for p in self._returning():
            t = self.season.player_totals.get(p["id"], {})
            mpg = t["MIN"] / t["GP"] if t.get("GP") else 0.0
            pro = min(1.0, pros[p["id"]] * mult[p["id"]])
            portal = 0.0
            if portal_cfg.get("enabled"):
                portal, _ = transfer_portal.entry_probability(p, mpg, rotation, self.prestige.get(self.team_id, 50),
                                                              portal_cfg)
                portal = min(1.0, portal * mult[p["id"]])
            rows.append({
                "id": p["id"], "name": full_name(p), "class": p["class"], "position": p["position"],
                "ovr": round(mean_rating(p["ratings"]), 1), "potential": p.get("potential"), "MPG": round(mpg, 1),
                "height_in": p["measurables"]["height_in"], "weight_lb": p["measurables"]["weight_lb"],
                "market": self.nil.market(p), "ask": self.nil.ask(p), "deal": self.retention.get(p["id"], 0.0),
                "leave_risk": round(100 * (pro + (1 - pro) * portal)),
            })
        return sorted(rows, key=lambda r: -r["MPG" if self.hide_ratings else "ovr"])
