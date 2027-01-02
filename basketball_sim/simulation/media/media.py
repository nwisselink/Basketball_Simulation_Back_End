"""The media: polls, picks and NCAA bracket projections from made-up experts.

Each expert rates every team by weighting the same numbers differently, so their ballots
and brackets disagree. Everything is compared across the country (z-scores):

    results  the Results computer rating: wins, losses and schedule (ratings.py)
    victory  the Strength of Victory computer rating
    power    the Projected Power computer rating
    record   winning percentage
    form     the last six games
    brand    program prestige

Ballots start from preseason expectations (roster talent, some prestige) and let go of them
slowly: they still count for most of the vote after a third of the season and are gone after
about two thirds. Until then a loss costs a team some votes directly. Voters also stay close
to last week's ballot.

Polls   preseason, weekly and final: a national Top 25 and a poll of every conference.
Picks   who wins it all. In the preseason: regular season and tournament champions of every
        conference, the Final Four and the national champion. The tournament picks are made
        again when the real brackets come out.
"""
import random
from datetime import date

from basketball_sim.simulation.league.tournament import seed_ncaa_field
from basketball_sim.simulation.media import awards, ratings
from basketball_sim.simulation.media.experts import EXPERTS

PRESEASON_FADE = 0.7     # share of the regular season after which preseason expectations are gone
PRESEASON_CURVE = 1.4    # above 1: they fade slowly at first
EARLY_LOSS = 0.12        # rating lost per loss while the preseason still counts
LAST_BALLOT = 0.35       # how much of last week's ballot a voter keeps
UPSET_NOISE = 0.35       # tournament picks: anything can happen
FORM_GAMES = 6


def _z(values):
    mean = sum(values.values()) / len(values)
    sd = (sum((v - mean) ** 2 for v in values.values()) / len(values)) ** 0.5
    return {t: (v - mean) / sd if sd else 0.0 for t, v in values.items()}


def _talent(roster):
    ovrs = sorted((sum(p["ratings"].values()) / len(p["ratings"]) for p in roster["players"]), reverse=True)[:9]
    return sum(ovrs) / len(ovrs)


def team_metrics(season, prestige):
    """{metric: {team: z-score}}, plus "preseason"."""
    computer = season.computer_ratings()
    power = computer["power"]

    def average(games, value):
        return sum(value(opp, margin) for opp, margin, _ in games) / len(games) if games else 0.0

    recs = season.records
    brand = _z({t: prestige.get(t, 50) for t in season.teams})
    extra = season.opponents.power if season.opponents else lambda t: 0.0
    talent = _z({t: _talent(season.rosters[t]) + extra(t) / ratings.POINTS_PER_OVR for t in season.teams})
    return {
        **{k: _z(computer[k]) for k in ("results", "victory", "power")},
        "record": _z({t: recs[t].win_pct if recs[t].games else 0.5 for t in power}),
        "form": _z({t: average(recs[t].games[-FORM_GAMES:], lambda o, m: power[o] + max(-20, min(20, m)))
                    for t in power}),
        "brand": brand,
        "preseason": _z({t: 0.8 * talent[t] + 0.2 * brand[t] for t in power}),
    }


def preseason_weight(season, team):
    """How much of a ballot is still preseason expectations: 1 before the first game, then to 0."""
    full = PRESEASON_FADE * season.season_cfg["schedule"]["games_per_team"]
    return max(0.0, 1 - (len(season.records[team].games) / full) ** PRESEASON_CURVE)


def expert_ratings(expert, season, metrics, seed_key, last=None):
    """{team: rating}. seed_key varies the expert's small gut-feel adjustments by week.
    last: the expert's ratings from the previous poll."""
    rng = random.Random(f"{season.season}|{season.seed}|{expert['id']}|{seed_key}")
    out = {}
    for t in sorted(season.teams):
        pre = preseason_weight(season, t)
        current = sum(w * metrics[m][t] for m, w in expert["weights"].items())
        out[t] = pre * (metrics["preseason"][t] - EARLY_LOSS * season.records[t].l) + (1 - pre) * current
        if last:
            out[t] = (1 - LAST_BALLOT) * out[t] + LAST_BALLOT * last.get(t, out[t])
        out[t] += rng.gauss(0, expert["noise"])
    return out


def _projected_champions(season, rating):
    """One automatic bid per conference: the champion, or the expert's favorite still alive."""
    losers = {t for g in season.postseason_games if g["winner"] and g["stage"] == "conference_tournament"
              for t in g["teams"] if t != g["winner"]}
    out = []
    for conf, members in season.membership.items():
        tourney = season.conf_tourney.get(conf)
        if tourney and tourney["champion"]:
            out.append(tourney["champion"])
        else:
            alive = [t for t in (tourney["field"] if tourney else members) if t not in losers]
            out.append(max(alive, key=rating.get))
    return out


def project_bracket(season, rating):
    """A full projected field from one expert's ratings."""
    autos = _projected_champions(season, rating)
    others = sorted((t for t in season.teams if t not in autos), key=lambda t: -rating[t])
    n = season.ncaa_cfg["field_size"] - len(autos)
    at_large, out = others[:n], others[n:]
    regions, first_four = seed_ncaa_field(autos, at_large, rating, season.ncaa_cfg["regions"],
                                          season.team_conf, season.ncaa_cfg["first_round_matchups"])
    bracket = {r: {s: ([t] if isinstance(t, str) else list(first_four[t[1]]["teams"])) for s, t in by_seed.items()}
               for r, by_seed in regions.items()}
    return {
        "bracket": bracket,
        "seeds": {t: s for by_seed in bracket.values() for s, teams in by_seed.items() for t in teams},
        "auto_bids": autos, "last_four_in": at_large[-4:],
        "first_four_out": out[:4], "next_four_out": out[4:8],
        "ratings": {t: rating[t] for t in autos + at_large},  # who the expert would pick in every game
    }


class Media:
    # Defaults for saves from before these existed
    last_ratings = None        # expert id -> ratings behind the latest poll
    picks = None               # see _pick_conferences and _pick_national
    preseason_awards = None    # awards.preseason_awards()
    columns = None             # what the media wrote after every day, oldest first (commentary.py)

    def __init__(self):
        self.polls = []            # {"date", "label", "rows", "others"}, oldest first
        self.projections = {}      # expert id -> project_bracket()
        self.projections_date = None

    def update(self, season, prestige, day, label=None):
        """New projections (until the real field is out and one last time right after), and
        a new poll if label is given."""
        # Projections made on Selection Sunday stay as they were, to compare with the real bracket.
        project = not any(g["type"] == "ncaa" for g in season.games)
        if not (label or project):
            return
        metrics = team_metrics(season, prestige)
        ratings = {e["id"]: expert_ratings(e, season, metrics, day, (self.last_ratings or {}).get(e["id"]))
                   for e in EXPERTS}
        champion = season.ncaa.get("champion")
        if champion:  # everyone votes the champion first in the final poll
            for r in ratings.values():
                r[champion] = max(r.values()) + 1
        if label:
            self._add_poll(season, ratings, day, label)
            self.last_ratings = ratings
        if not season.games:
            self.preseason_awards = awards.preseason_awards(season)
            self._pick_conferences(season, ratings, "preseason")
        if project:
            self.projections = {eid: project_bracket(season, r) for eid, r in ratings.items()}
            self.projections_date = day
            if not season.games:
                self._pick_national(season, ratings, "preseason")
            elif season.ncaa.get("seeds") and self.picks and "bracket" not in self.picks["national"]:
                self._pick_national(season, ratings, "bracket")

    # -----------------------
    # Picks
    # -----------------------
    def pick_conference_tournaments(self, season):
        """New picks once the conference tournament brackets are set, before they start."""
        if self.picks and self.last_ratings:
            self._pick_conferences(season, self.last_ratings, "bracket")

    def _hunches(self, season, ratings, what):
        """Each expert's ratings with a tournament's worth of surprises mixed in."""
        out = {}
        for eid, rating in ratings.items():
            rng = random.Random(f"{season.season}|{season.seed}|{eid}|{what}")
            out[eid] = {t: rating[t] + rng.gauss(0, UPSET_NOISE) for t in sorted(rating)}
        return out

    def _pick_conferences(self, season, ratings, when):
        """picks["conference"][conf][when] = {"regular" (preseason only), "tournament"}: {expert id: team}"""
        if self.picks is None:
            self.picks = {"conference": {}, "national": {}}
        hunches = self._hunches(season, ratings, f"conference {when}")
        for conf, members in season.membership.items():
            field = season.conf_tourney[conf]["field"] if when == "bracket" else members
            picks = {"tournament": {eid: max(field, key=r.get) for eid, r in hunches.items()}}
            if when == "preseason":
                picks["regular"] = {eid: max(members, key=r.get) for eid, r in ratings.items()}
            self.picks["conference"].setdefault(conf, {})[when] = picks

    def _pick_national(self, season, ratings, when):
        """picks["national"][when][expert id] = {"final_four": [teams], "champion": team}. In the
        preseason each expert plays out their own projected bracket, later the real one."""
        out = {}
        for eid, r in self._hunches(season, ratings, f"national {when}").items():
            regions = {}
            if when == "bracket":
                for t, s in season.ncaa["seeds"].items():
                    regions.setdefault(s["region"], []).append(t)
            else:
                for region, seeds in self.projections[eid]["bracket"].items():
                    regions[region] = [t for teams in seeds.values() for t in teams]
            four = [max(teams, key=r.get) for teams in regions.values()]
            out[eid] = {"final_four": four, "champion": max(four, key=r.get)}
        self.picks["national"][when] = out

    # -----------------------
    # Polls
    # -----------------------
    def _add_poll(self, season, ratings, day, label):
        points, firsts, ballots = {}, {}, {}
        for eid, rating in ratings.items():
            ballot = sorted(rating, key=lambda t: -rating[t])[:25]
            firsts[ballot[0]] = firsts.get(ballot[0], 0) + 1
            for i, t in enumerate(ballot):
                points[t] = points.get(t, 0) + 25 - i
                ballots.setdefault(t, {})[eid] = i + 1
        order = sorted(points, key=lambda t: (-points[t], -sum(r[t] for r in ratings.values())))
        before = {r["team"]: r["rank"] for r in self.polls[-1]["rows"]} if self.polls else {}
        self.polls.append({
            "date": day, "label": label,
            "rows": [{"rank": i, "team": t, "points": points[t], "first_place": firsts.get(t, 0),
                      "previous": before.get(t), "ballots": ballots[t],
                      "record": f"{season.records[t].w}-{season.records[t].l}"}
                     for i, t in enumerate(order[:25], start=1)],
            "others": [{"team": t, "points": points[t]} for t in order[25:]],
            "conferences": {conf: self._conference_poll(members, ratings)
                            for conf, members in season.membership.items()},
        })

    @staticmethod
    def _conference_poll(members, ratings):
        """Every team in a conference. A vote for 1st is worth one point per member."""
        points, firsts = dict.fromkeys(members, 0), dict.fromkeys(members, 0)
        for r in ratings.values():
            ballot = sorted(members, key=lambda t: -r[t])
            firsts[ballot[0]] += 1
            for i, t in enumerate(ballot):
                points[t] += len(members) - i
        order = sorted(members, key=lambda t: (-points[t], -sum(r[t] for r in ratings.values())))
        return [{"rank": i, "team": t, "points": points[t], "first_place": firsts[t]}
                for i, t in enumerate(order, start=1)]

    def rank(self, team):
        """Current poll rank, or None."""
        return next((r["rank"] for r in self.polls[-1]["rows"] if r["team"] == team), None) if self.polls else None

    def consensus(self):
        """Every team in at least one projected field, best average seed first."""
        seeds = {}
        for eid, p in self.projections.items():
            for t, s in p["seeds"].items():
                seeds.setdefault(t, {})[eid] = s
        rows = [{"team": t, "brackets": len(s), "average_seed": round(sum(s.values()) / len(s), 1), "seeds": s}
                for t, s in seeds.items()]
        return sorted(rows, key=lambda r: (-r["brackets"], r["average_seed"]))

    def scorecard(self, season):
        """How each expert did against the real field, once it is out."""
        actual = season.ncaa.get("seeds")
        if not actual or not self.projections:
            return []
        rows = []
        for e in EXPERTS:
            mine = self.projections[e["id"]]["seeds"]
            hits = [t for t in mine if t in actual]
            off = [abs(mine[t] - actual[t]["seed"]) for t in hits]
            rows.append({"expert": e["name"], "teams_right": len(hits), "exact_seed": off.count(0),
                         "within_one": sum(1 for d in off if d <= 1)})
        return sorted(rows, key=lambda r: (-r["teams_right"], -r["exact_seed"]))


def week_label(day, week):
    d = date.fromisoformat(day)
    return f"Week {week} ({d.strftime('%b')} {d.day})"
