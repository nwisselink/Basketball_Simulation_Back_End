"""Running the team: rotation, strategy, playbook and gameplans."""
import copy
import random

from basketball_sim.engine import designs, library, looks
from basketball_sim.engine.advanced import AdvancedGame
from basketball_sim.engine.boxscore import display_name
from basketball_sim.engine.schemes import check_scheme, team_scheme
from basketball_sim.simulation.coaching import playcalling, scouting
from basketball_sim.simulation.league import cbb_rosters

CALLING = ("simple", "advanced")
KINDS = {"plays": ("calls", "play"), "defenses": ("looks", "defense")}   # where each is called, and what it is


class TeamMixin:
    """Part of Career."""

    # -----------------------
    # Team control
    # -----------------------
    def _save_roster(self):
        roster = self.season.rosters[self.team_id]
        cbb_rosters.save_rosters({self.team_id: roster}, self.season.season_dir / "rosters", self.season.membership)

    def set_rotation(self, minutes=None, starters=None):
        """minutes: {player id: minutes} (scaled to 200); starters: up to 5 player ids.
        None/empty resets to the automatic rotation."""
        self._no_live_game()
        ids = {p["id"] for p in self.season.rosters[self.team_id]["players"]}
        minutes = {k: float(v) for k, v in (minutes or {}).items() if v and float(v) > 0}
        unknown = (set(minutes) | set(starters or [])) - ids
        if unknown:
            raise ValueError(f"Not on the roster: {sorted(unknown)}")
        if minutes and len(minutes) < 5:
            raise ValueError("Give minutes to at least 5 players.")
        if starters and len(starters) > 5:
            raise ValueError("Pick at most 5 starters.")
        roster = self.season.rosters[self.team_id]
        if minutes or starters:
            roster["rotation"] = {"minutes": minutes, "starters": list(starters or [])}
        else:
            roster.pop("rotation", None)
        self.team.set_rotation(minutes, starters)
        self._save_roster()
        self.save()

    def set_strategy(self, pace=None, three_point_emphasis=None):
        tendencies = self.season.rosters[self.team_id].setdefault("coach", {}).setdefault("tendencies", {})
        for key, value in (("pace", pace), ("three_point_emphasis", three_point_emphasis)):
            if value is not None:
                if not 0 <= value <= 1:
                    raise ValueError(f"{key} must be between 0 and 1")
                tendencies[key] = round(float(value), 2)
        self.team.coach = tendencies
        self._save_roster()
        self.save()

    def scheme(self, team=None):
        """What a team runs under the engines with plays (engine/schemes.py)."""
        return team_scheme(self.season.teams[team or self.team_id])

    def their_plays(self, team):
        """The names of the plays a computer team runs, the most used first. Nothing for your own team."""
        return list(self.season.side(team).staff_calls or ())

    def their_defenses(self, team):
        return list(self.season.side(team).staff_looks or ())

    def set_scheme(self, **parts):
        """play, defense, switching, coverage. No arguments: back to what suits the roster."""
        self._no_live_game()
        check_scheme(parts)
        tendencies = self.season.rosters[self.team_id].setdefault("coach", {}).setdefault("tendencies", {})
        if parts:
            tendencies["scheme"] = {**(tendencies.get("scheme") or {}), **parts}
        else:
            tendencies.pop("scheme", None)
        self.team.coach = tendencies
        self._save_roster()
        self.save()

    # -----------------------
    # Plays the user drew, and how often to call what (engine/designs.py)
    # -----------------------
    def _tendencies(self):
        return self.season.rosters[self.team_id].setdefault("coach", {}).setdefault("tendencies", {})

    def _coach_changed(self, tendencies):
        self.team.coach = tendencies
        self._save_roster()
        self.save()

    def plays(self):
        return list(self._tendencies().get("plays") or [])

    def defenses(self):
        return list(self._tendencies().get("defenses") or [])

    @property
    def play_calling(self):
        """simple: a base offense and defense, and drawn plays on top if he likes. advanced: nothing but what is drawn
        in the playbook. The engines read it from the coach (intermediate.own_calls)."""
        return self._tendencies().get("calling") or "simple"

    def set_play_calling(self, mode):
        """Each way keeps its own call sheet. The first time in advanced the assistants fill it."""
        if mode not in CALLING:
            raise ValueError(f"play_calling must be one of {', '.join(CALLING)}")
        if mode == self.play_calling:
            return
        self._no_live_game()
        tendencies = self._tendencies()
        kept = {**(tendencies.get("sheets") or {}), self.play_calling: self.call_sheet()}
        tendencies.update(calling=mode, sheet=kept.pop(mode, {}), sheets=kept)
        self._keep_calling(tendencies)
        self._coach_changed(tendencies)

    def _keep_calling(self, tendencies):
        """In advanced something always has to be called: the assistants fill what is empty."""
        if self.play_calling != "advanced":
            return
        sheet = self.call_sheet()
        if not sheet["calls"] or not sheet["looks"]:
            staff = self._staff_sheet()
            tendencies["sheet"] = {k: sheet[k] or staff[k] for k in ("calls", "looks")}

    def _staff_sheet(self):
        """What the assistants would call. Adds the prefabs they want to the playbook, as long as there is room."""
        tendencies, sheet = self._tendencies(), {}
        for key, pick, most in (("plays", playcalling.pick_plays, designs.MAX_PLAYS), ("defenses", playcalling.pick_defenses, looks.MAX_DEFENSES)):
            own = list(tendencies.get(key) or [])
            wanted = pick(self.team, own)
            new = [d for d, _ in wanted if d["name"] not in {x["name"] for x in own}]
            if len(own) + len(new) > most:
                wanted, new = pick(self.team, own, only_own=True), []
            tendencies[key] = own + new
            sheet[KINDS[key][0]] = {d["name"]: w for d, w in wanted}
        return sheet

    def staff_call_sheet(self):
        """Let the assistants pick the plays and defenses. Returns the sheet."""
        self._no_live_game()
        tendencies = self._tendencies()
        tendencies["sheet"] = self._staff_sheet()
        self._coach_changed(tendencies)
        return self.call_sheet()

    def call_sheet(self):
        """{"calls", "looks", "covers"}: {name: how often}. Empty: one base offense and defense, as in scheme()."""
        sheet = self._tendencies().get("sheet") or {}
        return {k: dict(sheet.get(k) or {}) for k in ("calls", "looks", "covers")}

    def save_play(self, design, replaces=None):
        """A new play, or a new version of the one called `replaces`. Returns it as saved."""
        return self._save_design("plays", designs.clean(design), designs.MAX_PLAYS, replaces)

    def save_defense(self, design, replaces=None):
        """The same for a defense (engine/looks.py)."""
        return self._save_design("defenses", looks.clean(design), looks.MAX_DEFENSES, replaces)

    def _save_design(self, key, design, most, replaces):
        self._no_live_game()
        tendencies, what = self._tendencies(), KINDS[key][1]
        kept = list(tendencies.get(key) or [])
        at = next((i for i, p in enumerate(kept) if p["name"] == replaces), None)
        if replaces and at is None:
            raise ValueError(f"There is no {what} called {replaces}.")
        if any(p["name"].lower() == design["name"].lower() and i != at for i, p in enumerate(kept)):
            raise ValueError(f"You already have a {what} called {design['name']}.")
        if at is None:
            if len(kept) >= most:
                raise ValueError(f"The playbook holds {most} {key}. Delete one first.")
            kept.append(design)
        else:
            kept[at] = design
        tendencies[key] = kept
        if replaces and replaces != design["name"]:
            self._rename_calls(replaces, design["name"], KINDS[key][0])
        self._coach_changed(tendencies)
        return design

    def delete_play(self, name):
        self._delete_design("plays", name)

    def delete_defense(self, name):
        self._delete_design("defenses", name)

    def _delete_design(self, key, name):
        self._no_live_game()
        tendencies, what = self._tendencies(), KINDS[key][1]
        now = tendencies.get(key) or []
        kept = [p for p in now if p["name"] != name]
        if len(kept) == len(now):
            raise ValueError(f"There is no {what} called {name}.")
        tendencies[key] = kept
        self._rename_calls(name, None, KINDS[key][0])
        self._keep_calling(tendencies)
        self._coach_changed(tendencies)

    def _rename_calls(self, old, new, part="calls"):
        """On the call sheets and in every gameplan. new None: taken off."""
        plans, tendencies = (self.season.gameplans or {}).get(self.team_id, {}).values(), self._tendencies()
        for sheet in (tendencies.get("sheet") or {}, *(tendencies.get("sheets") or {}).values(), *(p.get("scheme") or {} for p in plans)):
            calls = sheet.get(part) or {}
            if old in calls:
                sheet[part] = {new if k == old else k: w for k, w in calls.items() if new or k != old}
                if not sheet[part]:  # nothing left: back to the usual
                    del sheet[part]

    def _drawn_names(self):
        return [p["name"] for p in self.plays()], [d["name"] for d in self.defenses()]

    def set_call_sheet(self, calls=None, defenses=None, covers=None):
        """{name: how often} each. defenses is the part of the sheet called "looks"."""
        self._no_live_game()
        own = self.play_calling == "advanced"
        sheet = {k: dict(v or {}) for k, v in (("calls", calls), ("looks", defenses), ("covers", covers)) if v or own and k != "covers"}
        designs.check_calls(sheet, *self._drawn_names(), own)
        tendencies = self._tendencies()
        tendencies["sheet"] = sheet
        self._coach_changed(tendencies)

    def practice_play(self, design, games=30, progress=None):
        """Run a play against a copy of your own team in every defense. [{"defense", "points", "error", "count"}]:
        points per 100 times it is run, with shots at their real chance. The first row is what your other set
        plays score, the last one what this play does when you run nothing else and they get used to it."""
        design = designs.clean(design)
        name, engine = design["name"], AdvancedGame if self.engine_mode in ("mine", "all") else self.season.game_class(self.team_id, self.team_id)
        if engine.model == "simple":
            raise ValueError("Plays need the intermediate or the advanced engine. Turn one on in Settings.")
        us, them = copy.deepcopy(self.team), copy.deepcopy(self.team)
        us.coach = {**us.coach, "plays": [design], "sheet": {}, "calling": "simple"}
        them.coach = {**them.coach, "sheet": {}, "calling": "simple"}
        man = {"defense": "Man", "switching": "Never"}
        tries = [("Your usual offense", None, {}), *((f"Man, {c.lower()} coverage", {name: 1}, {**man, "coverage": c}) for c in designs.COVERAGES),
                 ("Man, switching everything", {name: 1}, {"defense": "Man", "switching": "Everything"}),
                 *((d, {name: 1}, {"defense": d}) for d in designs.DEFENSES if d != "Man"),
                 ("Once they know it's coming", {name: 1}, {})]
        rows = self._practice(engine, us, them, [(label, {"calls": calls or {}}, rules, name if calls else None) for label, calls, rules in tries],
                              f"{design}", games, progress)
        return rows

    def practice_defense(self, design, games=30, progress=None):
        """Play a defense against a copy of your own team running the plays of every system. Rows like practice_play: points per 100
        set plays it allows. The first row is what your usual defense allows, the last one what this one does all game."""
        design = looks.clean(design)
        name, engine = design["name"], AdvancedGame if self.engine_mode in ("mine", "all") else self.season.game_class(self.team_id, self.team_id)
        if engine.model == "simple":
            raise ValueError("Defenses need the intermediate or the advanced engine. Turn one on in Settings.")
        us, them = copy.deepcopy(self.team), copy.deepcopy(self.team)
        us.coach = {**us.coach, "sheet": {}, "calling": "simple"}
        us.staff_calls = dict.fromkeys(library.NAMES, 1)  # every play is in the book, the tactics say which
        mix = {"calls": playcalling.staff_calls(us)}
        sets = {s: [p["name"] for p in library.PLAYS if p["set"] == s] for s in designs.SETS}
        usual = {k: v for k, v in self.call_sheet().items() if v}
        them.coach = {**them.coach, "defenses": [design, *(d for d in self.defenses() if d["name"] != name)], "sheet": {}, "calling": "simple"}
        look = {"looks": {name: 1}}
        tries = [("Your usual defense, against a mix", mix, {k: v for k, v in usual.items() if k != "calls"}, None),
                 *((s, {"calls": dict.fromkeys(names, 1)}, look, names) for s, names in sets.items()),
                 ("A mix", mix, look, None), ("Once they know it's coming", mix, look, None)]
        return self._practice(engine, us, them, tries, f"{design}", games, progress)

    def _practice(self, engine, us, them, tries, seed, games, progress):
        """tries: [(label, tactics of the offense, tactics of the defense, the play (or plays) that count or None for every set play)]."""
        rng, rows = random.Random(f"practice|{self.team_id}|{seed}"), []
        for n, (label, off, rules, only) in enumerate(tries):
            points = []
            for i in range(games):
                game = engine(us, them, rules=self.rules, engine=self.settings["engine"], neutral_site=True, rng=random.Random(rng.random()))
                game.track, game.learning = True, n == len(tries) - 1
                for t in game.tactics.values():
                    t.update(calls={}, looks={}, covers={})
                game.tactics["home"].update(off)
                game.tactics["away"].update(rules)
                for p in game.run()["possession_log"]:
                    d = p.get("detail") or {}
                    if p["offense"] == "home" and (d.get("play") in (only if isinstance(only, list) else [only]) if only else d.get("play") not in (None, "Transition")):
                        points.append(100 * (p["points"] + sum((3 if s[0] == "three" else 2) * x[7] - s[1] for s, x in zip(p["shots"], d["shots"]))))
                if progress:
                    progress((n + (i + 1) / games) / len(tries))
            mean = sum(points) / max(1, len(points))
            spread = (sum((p - mean) ** 2 for p in points) / max(1, len(points))) ** .5
            rows.append({"defense": label, "points": mean, "error": 2 * spread / max(1, len(points)) ** .5, "count": len(points)})
        return rows

    # -----------------------
    # Gameplans for one opponent (engines with plays), see scouting.py
    # -----------------------
    def gameplan(self, opponent):
        return self.season.gameplan(self.team_id, opponent)

    def set_gameplan(self, opponent, plan=None):
        """Used in every game against this opponent this season. None or empty: no plan."""
        self._no_live_game()
        if opponent == self.team_id or opponent not in self.season.teams:
            raise ValueError("Pick another Division I team.")
        plans = dict((self.season.gameplans or {}).get(self.team_id, {}))
        if plan and any(plan.values()):
            scouting.check_plan(plan, {p.id for p in self.season.teams[opponent].roster}, {p.id for p in self.team.roster},
                                *self._drawn_names(), self.play_calling == "advanced")
            plans[opponent] = plan
        else:
            plans.pop(opponent, None)
        self.season.gameplans = {**(self.season.gameplans or {}), self.team_id: plans}
        self.save()

    def suggest_gameplan(self, opponent):
        """(plan, reasons) from the assistants. Doesn't save it."""
        return scouting.suggest(self.team, self.season.side(opponent), "deep")

    def test_gameplans(self, opponent, plans, games=120, progress=None):
        """Play the matchup many times with each plan, without touching the season. plans: {name: plan
        or None}. The other coach prepares the way he would for the real game. See scouting.test_plans."""
        theirs = self.season.side(opponent)
        ids = {p.id for p in theirs.roster}, {p.id for p in self.team.roster}
        for plan in plans.values():
            scouting.check_plan(plan or {}, *ids, *self._drawn_names(), self.play_calling == "advanced")
        answers = {name: self.opponents.plan(theirs, self.team, plan) for name, plan in plans.items()}
        engine = self.season.game_class(self.team_id, opponent)
        kw = {"game_class": engine} if engine.model != "simple" else {}
        return scouting.test_plans(self.team, theirs, plans, answers, self.rules, self.settings["engine"], games,
                                   -self.opponents.power(opponent), progress, **kw)

    def upcoming_opponents(self):
        """[(team id, date)], next game first, one entry each."""
        out = {}
        for r in self.schedule_rows():
            if not r["result"] and r["opponent_id"]:
                out[r["opponent_id"]] = min(r["date"], out.get(r["opponent_id"], r["date"]))
        return sorted(out.items(), key=lambda x: x[1])

    def scouting_report(self, opponent):
        """Their players, most minutes first, with what they've done and a scout's words."""
        squad = self.season.teams[opponent]
        group, totals, rows = scouting.rotation(squad), self.season.player_totals, []
        for p in sorted(squad.roster, key=lambda p: (-p.minutes, -p.ovr)):
            t = totals.get(p.id, {})
            gp = t.get("GP", 0)
            rows.append({
                "id": p.id, "name": display_name(p), "position": p.position, "height": p.measurables["height"],
                "weight_lb": p.measurables["weight"],
                "minutes": p.minutes, "ovr": p.ovr, "scouting": ", ".join(scouting.tags(p, group)),
                "PPG": t.get("PTS", 0) / gp if gp else 0.0, "APG": t.get("AST", 0) / gp if gp else 0.0,
                "3PA": t.get("3PA", 0) / gp if gp else 0.0,
                "3P%": 100 * t.get("3PM", 0) / t["3PA"] if t.get("3PA") else None,
                **{k: p.ratings[k] for k in ("shooting", "finishing", "ball_handling", "perimeter_defense", "interior_defense")}})
        return rows
