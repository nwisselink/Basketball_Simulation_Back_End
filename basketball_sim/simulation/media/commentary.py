"""The daily column: what the media says about every day of games (coach mode).

snapshot() remembers how things stood before the day, write() compares and adds a column to
media.columns:

    {"date", "title", "items": [{"kind", "headline", "text", "teams"}], "quotes": [{"expert", "text"}]}

Items are found by the _find functions, each with a score for how big the news is; the biggest
make the column and the user's team always gets a word. Two of the experts in media.py then say
something in their own voice. The wording comes from its own random numbers, so the column never
changes a result.
"""
import random
from datetime import date

from basketball_sim.simulation.media import awards, ratings
from basketball_sim.simulation.media.experts import EXPERTS
from basketball_sim.simulation.media.experts import VOICES

MAX_ITEMS = 7
SAME_KIND = {"streak": 1, "close": 1, "title": 3, "tournament": 3}  # items of one kind in a column, otherwise 2
QUOTE_MEMORY = 14  # columns before an expert repeats a line
KINDS = ("you", "upset", "ranked", "star", "streak", "close", "poll", "recruiting", "race", "title", "tournament", "bubble",
         "preview", "preseason", "conference")
ROUNDS = {"first_four": "the First Four", "r64": "the first round", "r32": "the second round", "s16": "the Sweet 16",
          "e8": "the Elite Eight", "f4": "the Final Four", "final": "the national championship game"}
NEXT_ROUND = {"first_four": "the round of 64", "r64": "the second round", "r32": "the Sweet 16", "s16": "the Elite Eight",
              "e8": "the Final Four", "f4": "the title game"}


def snapshot(career):
    """What write() needs to know about the moment before a day's games."""
    media, season = career.media, career.season
    return {
        "ranks": {r["team"]: r["rank"] for r in media.polls[-1]["rows"]} if media.polls else {},
        "polls": len(media.polls), "news": len(career.recruits.news) if career.recruits else 0,
        "unbeaten": {t for t, r in season.records.items() if r.w and not r.l},
        "seeded": bool(season.ncaa.get("seeds")),
        "projected": set().union(*(p["seeds"] for p in media.projections.values())) if media.projections else set(),
        "champions": {c for c, x in season.conf_tourney.items() if x["champion"]},
    }


def streak(record):
    """Games won (plus) or lost (minus) in a row."""
    n = 0
    for _, margin, _ in reversed(record.games):
        if n and (margin > 0) != (n > 0):
            break
        n += 1 if margin > 0 else -1
    return n


def day_title(day):
    d = date.fromisoformat(day)
    return f"{d.strftime('%A')}, {d.strftime('%B')} {d.day}"


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _list(words):
    words = list(words)
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


class _Day:
    def __init__(self, career, day, games, before):
        self.c, self.season, self.media, self.day, self.before = career, career.season, career.media, day, before
        self.rng = random.Random(f"{career.season.season}|{career.season.seed}|column|{day}")
        self.me = career.team_id
        self.items = []
        self.said = {}  # first option -> the ones used today
        self.games = []
        for g in games:
            home = g["home_score"] > g["away_score"]
            w, l = (g["home"], g["away"]) if home else (g["away"], g["home"])
            self.games.append({**g, "w": w, "l": l, "ws": max(g["home_score"], g["away_score"]),
                               "ls": min(g["home_score"], g["away_score"]),
                               "road": not home and not g["neutral_site"]})
        self.lines = {x["team"]: x for x in season_lines(career.season)}
        power, srs = ratings.roster_power(self.season), self.season.srs or {}
        self.strength = {}
        for t, r in self.season.records.items():
            known = min(1.0, len(r.games) / 12) if srs else 0.0
            self.strength[t] = known * srs.get(t, 0.0) + (1 - known) * power[t]

    # Words
    def name(self, t, rank=True):
        n = self.before["ranks"].get(t) if rank else None
        return (f"No. {n} " if n else "") + self.season.teams_meta[t]["name"]

    def record(self, t):
        r = self.season.records[t]
        return f"{r.w}-{r.l}"

    def say(self, kind, *options):
        """One of the options, a different one every time that kind comes up in a day."""
        used = self.said.setdefault(kind, set())
        if len(used) >= len(options):
            used.clear()
        i = self.rng.choice([i for i in range(len(options)) if i not in used])
        used.add(i)
        return options[i]

    def add(self, score, kind, headline, text, *teams, **quote):
        self.items.append({"score": score, "kind": kind, "headline": headline, "text": text, "teams": list(teams), **quote})

    @staticmethod
    def score(g):
        return f"{g['ws']}-{g['ls']}" + (" in overtime" if g["overtimes"] == 1 else
                                         f" in {g['overtimes']} overtimes" if g["overtimes"] else "")

    def star_text(self, t):
        x = self.lines.get(t)
        if not x:
            return ""
        parts = [f"{x['PTS']} points"] + [f"{x[k]} {word}" for k, word, low in (
            ("REB", "rebounds", 8), ("AST", "assists", 6), ("STL", "steals", 4), ("BLK", "blocks", 4)) if x.get(k, 0) >= low]
        return f"{x['player']} led {self.name(t, False)} with {_list(parts)}."

    # Finding the news
    def upsets_and_big_games(self):
        ranks = self.before["ranks"]
        for g in self.games:
            w, l = g["w"], g["l"]
            rw, rl = ranks.get(w), ranks.get(l)
            if g["type"] == "ncaa":
                continue  # seeds tell that story
            gap = self.strength[l] - self.strength[w]
            where = "on the road" if g["road"] else "on a neutral floor" if g["neutral_site"] else "at home"
            W, L, n = self.name(w), self.name(l), self.name(w, rank=False)
            if rl and (not rw or rw > rl + 7):
                text = self.say(
                    "upset", f"{W} took down {L}, {self.score(g)}, {where}. {self.star_text(w)}",
                    f"Nobody told {n} who they were playing. {self.star_text(w)} Final: {n} {self.score(g)}.",
                    f"{L} came in as the favorite and lost, {self.score(g)}. {self.star_text(w)}")
                head = self.say("upset head", f"{W} stuns {L}", f"{L} goes down to {W}", f"{W} knocks off {L}")
                self.add(70 + 2 * (26 - rl) + max(0, gap), "upset", head, text, w, l, a=w, b=l)
            elif rw and rl:
                text = self.say(
                    "ranked", f"The game of the day went to {W}, {self.score(g)} {where}. {self.star_text(w)}",
                    f"{W} got past {L}, {self.score(g)}. {self.star_text(w)}",
                    f"Two ranked teams, one winner: {W}, {self.score(g)}. {self.star_text(w)}")
                self.add(60 + 52 - rw - rl, "ranked", f"{W} beats {L}", text, w, l, a=w, b=l)
            elif gap >= 12:
                self.add(28 + gap, "upset", self.say("surprise", f"{n} springs the surprise of the day", f"{n} shocks {L}"),
                         self.say("surprise text",
                                  f"On paper this wasn't close. {n} beat {L} anyway, {self.score(g)} {where}. {self.star_text(w)}",
                                  f"Almost nobody picked {n} over {L}. The final was {self.score(g)}. {self.star_text(w)}"),
                         w, l, a=w, b=l)
            elif g["overtimes"] >= 2 or (g["ws"] - g["ls"] == 1 and (rw or rl)):
                self.add(26 + 8 * g["overtimes"] + 10 * bool(rw or rl), "close",
                         f"{W} survives {L}",
                         self.say("close", f"It took everything, but {W} held off {L}, {self.score(g)}.",
                                  f"{W} beat {L}, {self.score(g)}, and it could have gone either way."), w, l, a=w, b=l)

    def performances(self):
        best = sorted(self.lines.values(), key=lambda x: -(x["PTS"] + x["REB"] + 1.4 * x["AST"] + 2 * x["STL"] + 1.5 * x.get("BLK", 0) - x["TOV"]))
        for x in best[:2]:
            triple = sum(x.get(k, 0) >= 10 for k in ("PTS", "REB", "AST", "STL", "BLK")) >= 3
            if x["PTS"] < 28 and not triple:
                continue
            line = _list([f"{x['PTS']} points"] + [f"{x[k]} {w}" for k, w, low in (
                ("REB", "rebounds", 5), ("AST", "assists", 5), ("STL", "steals", 3), ("BLK", "blocks", 3)) if x.get(k, 0) >= low]
                + ([f"{x['3PM']} threes"] if x["3PM"] >= 5 else []))
            team, opp = self.name(x["team"], False), self.name(x["opponent"])
            head = (f"Triple-double for {x['player']}" if triple else
                    self.say("star head", f"{x['player']} goes for {x['PTS']}", f"{x['PTS']} for {x['player']}"))
            text = (self.say("star won", f"The {team.removeprefix('The ')} star put up {line} in a win over {opp}.",
                             f"{opp} had no answer: {x['player']} finished with {line} for {team}.") if x["won"] else
                    self.say("star lost", f"{x['player']} had {line} for {team}, and it still wasn't enough against {opp}.",
                             f"{team} lost to {opp}, but don't blame {x['player']}: {line}."))
            self.add(30 + x["PTS"] + 15 * triple, "star", head, text, x["team"], p=x["player"], a=x["team"], b=x["opponent"])

    def streaks(self):
        unbeaten = {t for t, r in self.season.records.items() if r.w and not r.l}
        for g in self.games:
            w, l = g["w"], g["l"]
            if l in self.before["unbeaten"] and self.season.records[l].w >= 8:
                left = len(unbeaten)
                rest = ("Nobody in the country is perfect anymore." if not left else
                        f"Only {_list(sorted(self.name(t) for t in unbeaten))} {'is' if left == 1 else 'are'} still unbeaten."
                        if left <= 4 else f"{left} unbeaten teams remain.")
                self.add(66 if left <= 4 else 40, "streak", f"{self.name(l)} is no longer perfect",
                         f"{self.name(w)} won, {self.score(g)}, and ended the run at {self.season.records[l].w}-0. {rest}", l, w, a=w, b=l)
            n = streak(self.season.records[w])
            if n >= 8 and (n % 5 == 0 or n in (8, 12)):
                self.add(18 + 2 * n + 10 * (w in self.before["ranks"]), "streak", f"{n} straight for {self.name(w)}",
                         self.say("streak", f"{self.name(w, False)} ({self.record(w)}) made {self.name(l)} the latest victim, {self.score(g)}.",
                                  f"Another day, another win: {self.name(w, False)} beat {self.name(l)}, {self.score(g)}, and is now {self.record(w)}."),
                         w, a=w, b=l)
            lost = -streak(self.season.records[l])
            if lost == 4 and l in self.before["ranks"] or lost in (8, 12, 16):
                self.add(20 + (30 if l in self.before["ranks"] else 0), "streak", f"{ordinal(lost)} loss in a row for {self.name(l)}",
                         f"{self.name(w)} was next in line, {self.score(g)}. {self.name(l, False)} is {self.record(l)}.", l, a=w, b=l)

    def user_game(self):
        me = self.name(self.me, False)
        g = next((g for g in self.games if self.me in (g["w"], g["l"])), None)
        if not g:
            m = next((r for r in self.c.schedule_rows() if not r["result"] and r["opponent_id"]), None)
            if m and self.rng.random() < .5 and self.c.phase == "regular_season":
                opp, days = m["opponent_id"], (date.fromisoformat(m["date"]) - date.fromisoformat(self.day)).days
                when = "tomorrow" if days == 1 else f"in {days} days"
                r = self.season.records[opp]
                self.add(12, "preview", f"Next for {me}: {self.name(opp)}",
                         f"{me} ({self.record(self.me)}) had the day off and plays {self.name(opp)} {when}."
                         + (f" They come in at {r.w}-{r.l}." if r.games else ""), self.me, opp)
            return
        won, opp = g["w"] == self.me, g["l"] if g["w"] == self.me else g["w"]
        gap, n, margin = self.strength[self.me] - self.strength[opp], streak(self.season.records[self.me]), g["ws"] - g["ls"]
        O = self.name(opp)
        if won:
            mood = (self.say(1, "Few saw that coming.", "That one will get people talking.") if gap < -6 else
                    self.say(1, "It was never in doubt.", "The bench got plenty of work.") if margin >= 20 else
                    self.say(1, "It wasn't pretty, but it counts.", "They had to sweat for it.") if margin <= 4 else
                    self.say(1, "A solid day's work.", "They took care of business."))
            head = self.say("you head", f"{me} handles {O}", f"{me} gets the job done against {O}") if margin > 4 else f"{me} edges {O}"
        else:
            mood = (self.say(1, "The film session won't be fun.", "There will be questions about this one.") if gap > 6 else
                    self.say(1, "They were right there.", "One or two plays from a different story.") if margin <= 4 else
                    self.say(1, "They ran into a better team.", "There's work to do.") if gap < -6 else
                    self.say(1, "Not their day.", "Back to the practice gym."))
            head = f"{O} gets the better of {me}"
        text = f"{me} {'won' if won else 'lost'}, {self.score(g)}. {mood} {self.star_text(self.me)}"
        if abs(n) >= 3:
            text += f" That's {n} wins in a row." if n > 0 else f" That's {-n} losses in a row."
        self.add(200, "you", head, text.replace("  ", " ") + f" The record is {self.record(self.me)}.", self.me, opp, a=g["w"], b=g["l"])

    def poll(self):
        if len(self.media.polls) <= self.before["polls"] or self.season.complete:
            return
        poll, old = self.media.polls[-1], self.before["ranks"]
        rows = poll["rows"]
        top, parts = rows[0]["team"], []
        name = lambda t: self.name(t, False)  # noqa: E731
        if old and old.get(top) != 1:
            head, score = f"New No. 1: {name(top)}", 75
        else:
            head, score = f"New poll: {name(top)} stays on top", 34
        up = max((r for r in rows if r["previous"]), key=lambda r: r["previous"] - r["rank"], default=None)
        if up and up["previous"] - up["rank"] >= 4:
            parts.append(f"The biggest climb belongs to {name(up['team'])}, from {up['previous']} to {up['rank']}.")
        new = [r["team"] for r in rows if r["previous"] is None]
        gone = [t for t in old if t not in {r["team"] for r in rows}]
        if new:
            parts.append(f"In: {_list(name(t) for t in new)}.")
        if gone:
            parts.append(f"Out: {_list(name(t) for t in gone)}.")
        mine = next((r["rank"] for r in rows if r["team"] == self.me), None)
        was = old.get(self.me)
        if mine or was:
            parts.append(f"{name(self.me)} is " + (f"No. {mine}." if mine == was else f"No. {mine}, {'after No. ' + str(was) if was else 'new to the poll'}."
                                                   if mine else f"out, after No. {was}."))
        self.add(score, "poll", head, " ".join(parts) or "Not much moved this week.", top)

    def weekly(self):
        """The award race and the user's conference, on the days a new poll comes out."""
        if len(self.media.polls) <= self.before["polls"] or self.c.phase != "regular_season" or self.c.week < 5:
            return
        if self.c.week % 2:
            top = awards.race(self.season, 3)["poy"]
            if len(top) == 3:
                a, *rest = top
                chasing = _list(f"{p['name']} of {self.name(p['team'], False)}" for p in rest)
                self.add(37, "race", f"Player of the year watch: {a['name']}",
                         f"The {self.name(a['team'], False).removeprefix('The ')} star ({a['PPG']:.1f} points a game) is in front. "
                         + f"Chasing: {chasing}.", a["team"], p=a["name"], a=a["team"], b=a["team"])
        elif self.c.week >= 10:
            conf = self.c.conference
            order = sorted(self.season.membership[conf], key=self.season._seed_key)
            recs, place = self.season.records, order.index(self.me) + 1
            text = "; ".join(f"{self.name(t, False)} {recs[t].cw}-{recs[t].cl}" for t in order[:3])
            if place > 3:
                text += f". {self.name(self.me, False)} is {ordinal(place)} at {recs[self.me].cw}-{recs[self.me].cl}"
            self.add(36, "conference", f"The race in the {self.season.conferences[conf]['short_name']}", text + ".", *order[:3])

    def recruiting(self):
        if not self.c.recruits:
            return
        for x in self.c.recruits.news[self.before["news"]:]:
            if x["kind"] == "list":  # only of the best, and the ones the user is after
                if x["rank"] <= 10 or x.get("target"):
                    teams = x["teams"]
                    self.add(33 - x["rank"] if x["rank"] <= 10 else 20, "recruiting", f"{x['name']} is down to {len(teams)}",
                             f"The No. {x['rank']} recruit, a {x['stars']}-star {x['position']}, is still looking at {_list(self.name(t, False) for t in teams)}.", *teams[:3])
                continue
            team, stars = self.name(x["team"], False), x["stars"]
            who = f"{x['name']}, the No. {x['rank']} recruit in the country"
            if x["kind"] == "decommit":
                self.add(38, "recruiting", f"{x['name']} reopens recruitment", f"{who}, backed out of a commitment to {team}.", x["team"])
            elif x["rank"] <= 10 or x["team"] == self.me:
                self.add(48 - x["rank"] if x["rank"] <= 10 else 32, "recruiting", f"{x['name']} picks {team}",
                         f"The {stars}-star {x['position']} is ranked No. {x['rank']} nationally.", x["team"])

    def conference_tournaments(self):
        crowned = [(conf, x["champion"]) for conf, x in self.season.conf_tourney.items()
                   if x["champion"] and conf not in self.before["champions"]]
        if not crowned or self.season.ncaa.get("games"):
            return
        thieves = [t for _, t in crowned if self.before["projected"] and t not in self.before["projected"]]
        short = lambda conf: self.season.conferences[conf]["short_name"]  # noqa: E731
        for conf, t in crowned:
            game = next((g for g in self.games if g["w"] == t and g.get("conference") == conf), None)
            if not game:
                continue
            big = t in self.before["ranks"] or conf == self.c.conference
            self.add((55 if big else 24) + 25 * (t in thieves), "title", f"{self.name(t)} is the {self.c.tournament_name(conf)} champion",
                     f"{self.name(t, False)} beat {self.name(game['l'])}, {self.score(game)}. {self.star_text(t)}"
                     + (" No expert had them in the field, so somebody on the bubble just lost a seat." if t in thieves else ""),
                     t, game["l"], a=t, b=game["l"])
        if len(crowned) > 2:
            self.add(45, "tournament", f"{len(crowned)} more tickets punched",
                     "Automatic bids for " + _list(f"{self.name(t, False)} ({short(conf)})" for conf, t in crowned) + ".", *[t for _, t in crowned])

    def events(self):
        """Early-season tournaments and challenges that ended today."""
        for g in self.games:
            if g.get("event_round") == "Championship":
                w, l, mine = g["w"], g["l"], self.me in (g["w"], g["l"])
                self.add(75 if mine else 58, "title", f"{self.name(w)} wins the {g['event_name']}",
                         f"{self.name(w, False)} beat {self.name(l)}, {self.score(g)}, for the trophy. {self.star_text(w)}", w, l, a=w, b=l)
        for event in {g["event"]: g for g in self.games if g.get("event_kind") == "challenge"}.values():
            rows = [g for g in self.season.schedule if g.get("event") == event["event"]]
            if not all(g.get("winner") for g in rows):
                continue
            wins = {}
            for g in rows:
                for t in (g["home"], g["away"]):
                    c = self.season.team_conf[t]
                    wins[c] = wins.get(c, 0) + (t == g["winner"])
            (a, x), (b, y) = sorted(wins.items(), key=lambda i: -i[1])
            short = {c: self.season.conferences[c]["short_name"] for c in wins}
            self.add(57, "conference", f"The {event['event_name']} ends in a tie" if x == y else f"The {short[a]} wins the {event['event_name']}",
                     f"{short[a]} {x}, {short[b]} {y}.")

    def selection(self):
        seeds = self.season.ncaa.get("seeds")
        if not seeds or self.before["seeded"]:
            return
        ones = sorted((t for t, s in seeds.items() if s["seed"] == 1), key=lambda t: -self.strength[t])
        self.add(99, "tournament", "The bracket is out", f"The No. 1 seeds: {_list(self.name(t, False) for t in ones)}.", *ones)
        me, mine = self.name(self.me, False), seeds.get(self.me)
        if mine:
            self.add(98, "tournament", f"{me} is a {mine['seed']} seed", f"They're headed to the {mine['region']} region.", self.me)
        elif self.season.records[self.me].win_pct > .55:
            self.add(98, "bubble", f"{me} is left out", f"{self.record(self.me)} wasn't enough for the committee.", self.me)
        snubs = [r["team"] for r in self.media.consensus() if r["brackets"] >= 4 and r["team"] not in seeds][:3]
        if snubs:
            self.add(80, "bubble", f"Snubbed: {_list(self.name(t, False) for t in snubs)}",
                     "Most of our experts had them in. The committee didn't.", *snubs)

    def ncaa(self):
        seeds = self.season.ncaa.get("seeds") or {}
        games = [g for g in self.games if g["type"] == "ncaa"]
        for g in games:
            w, l, rnd = g["w"], g["l"], g["round"]
            if rnd == "first_four":
                continue
            a, b = seeds[w]["seed"], seeds[l]["seed"]
            W, L = f"{a}-seed {self.name(w, False)}", f"{b}-seed {self.name(l, False)}"
            if rnd == "final":
                self.add(150, "title", f"{self.name(w, False)} wins the national championship",
                         f"{W} beat {L}, {self.score(g)}, to finish {self.record(w)}. {self.star_text(w)}", w, l, a=w, b=l)
            elif a - b >= 4:
                self.add(60 + 4 * (a - b), "upset", f"{W} sends {L} home",
                         self.say("madness", f"The final was {self.score(g)}, and brackets everywhere are in pieces. {self.star_text(w)}",
                                  f"{self.score(g)}, and {self.name(w, False)} is off to {NEXT_ROUND[rnd]}. {self.star_text(w)}"), w, l, a=w, b=l)
            elif rnd in ("e8", "f4"):
                self.add(85, "tournament", f"{self.name(w, False)} is going to {NEXT_ROUND[rnd]}",
                         f"{W} beat {L}, {self.score(g)}. {self.star_text(w)}", w, l, a=w, b=l)
            elif g["ws"] - g["ls"] <= 2 or g["overtimes"]:
                self.add(50, "close", f"{W} escapes {L}", f"{self.score(g)}, with the season on the line. {self.star_text(w)}", w, l, a=w, b=l)
        rnd = games[0]["round"] if games else None
        if rnd in ("r64", "r32", "s16") and not any(i["kind"] == "upset" for i in self.items):
            self.add(40, "tournament", f"The favorites rule {ROUNDS[rnd]}", f"{len(games)} games, and no big upset among them.")

    # Putting it together
    def quotes(self, items):
        recent = {q["line"] for col in (self.media.columns or [])[-QUOTE_MEMORY:] for q in col["quotes"]}
        out, used = [], set()
        subjects = {}  # one of each kind, so the two talk about different things
        for i in items:
            if "a" in i and i["kind"] in ("upset", "ranked", "star", "streak", "title"):
                subjects.setdefault(i["kind"], i)
        for i in list(subjects.values())[:2] or [None]:
            experts = [e for e in EXPERTS if e["id"] not in used]
            kind = i["kind"] if i else "any"
            fill = {"a": self.name(i["a"], False), "b": self.name(i["b"], False), "p": i.get("p", "")} if i else {}
            options = [(e, line) for e in experts for line in VOICES[e["id"]][kind]]
            fresh = [x for x in options if x[1] not in recent]
            e, line = self.rng.choice(fresh or options)
            used.add(e["id"])
            out.append({"expert": e["id"], "text": line.format(**fill), "line": line})
        return out

    def column(self):
        self.upsets_and_big_games()
        self.performances()
        self.streaks()
        self.user_game()
        self.poll()
        self.weekly()
        self.recruiting()
        self.events()
        self.conference_tournaments()
        self.selection()
        self.ncaa()
        chosen, kinds, covered = [], {}, set()
        for i in sorted(self.items, key=lambda i: -i["score"]):
            pair = frozenset(i["teams"]) if len(i["teams"]) == 2 else None
            if len(chosen) >= MAX_ITEMS or kinds.get(i["kind"], 0) >= SAME_KIND.get(i["kind"], 2):
                continue
            if pair and pair in covered and i["kind"] != "title":
                continue  # one item per game
            covered.add(pair)
            kinds[i["kind"]] = kinds.get(i["kind"], 0) + 1
            chosen.append(i)
        if not chosen:
            chosen = [{"kind": "preview", "headline": "A quiet day", "teams": [],
                       "text": f"{len(self.games)} {'game' if len(self.games) == 1 else 'games'} around the country and nothing to stop the presses."}]
        return {"date": self.day, "title": day_title(self.day), "quotes": self.quotes(chosen),
                "items": [{k: i[k] for k in ("kind", "headline", "text", "teams")} for i in chosen]}


def season_lines(season):
    """The day's best line of every team, with a readable name."""
    out = []
    for x in season.day_lines or []:
        last, _, first = x["name"].partition(", ")
        out.append({**x, "player": f"{first} {last}".strip()})
    return out


def _publish(media, column):
    media.columns = (media.columns or []) + [column]


def write(career, day, games, before):
    """Add the column for a day that was just played."""
    if not career.season.srs:
        career.season.compute_srs()
    _publish(career.media, _Day(career, day, games, before).column())


def write_preseason(career):
    """The first column of the season: favorites, players to watch and the user's outlook."""
    media, season = career.media, career.season
    names = season.teams_meta
    rows, items = media.polls[-1]["rows"], []

    def add(kind, headline, text, *teams):
        items.append({"kind": kind, "headline": headline, "text": text, "teams": list(teams)})

    top = [names[r["team"]]["name"] for r in rows[:5]]
    add("preseason", f"{top[0]} opens at No. 1", f"Right behind: {_list(top[1:])}.", *[r["team"] for r in rows[:5]])
    poy = ((media.preseason_awards or {}).get("national") or {}).get("poy")
    if poy:
        add("race", f"The player to watch: {poy['name']}", f"The {names[poy['team']]['name'].removeprefix('The ')} star is the preseason pick for player of the year.",
            poy["team"])
    me, conf = career.team_id, career.conference
    place = next(r["rank"] for r in media.polls[-1]["conferences"][conf] if r["team"] == me)
    rank = media.rank(me)
    add("you", f"What to expect from {names[me]['name']}",
        f"Picked {ordinal(place)} in the {season.conferences[conf]['short_name']}" + (f" and No. {rank} in the country." if rank else "."), me)
    champs = {}
    for eid, p in media.picks["national"]["preseason"].items():
        champs.setdefault(p["champion"], []).append(next(e["name"] for e in EXPERTS if e["id"] == eid))
    add("title", "Who wins it all?", "; ".join(f"{names[t]['name']} ({_list(who)})" for t, who in champs.items()) + ".", *champs)
    _publish(media, {"date": season.season_cfg["start_date"], "title": "Preseason", "items": items, "quotes": []})


def write_draft(career, entry, declared):
    """The morning after the Pro Basketball Draft. entry: {"year", "picks"}. declared: underclassmen who left."""
    picks, items = entry["picks"], []

    def school(t):
        return career.team_name(t).removeprefix("The ")

    def add(kind, headline, text, *teams):
        items.append({"kind": kind, "headline": headline, "text": text, "teams": list(teams)})

    if picks:
        first = picks[0]
        rest = _list([f"{p['name']} ({school(p['team'])})" for p in picks[1:5]])
        add("draft", f"{first['name']} goes No. 1", f"The {first['pro_team']} take the {school(first['team'])} {first['position']}. "
            f"Next off the board: {rest}.", *dict.fromkeys(p["team"] for p in picks[:5]))
    me = career.team_id
    mine = [p for p in picks if p["team"] == me]
    if mine:
        add("you", f"{len(mine)} drafted from {school(me)}", "; ".join(
            f"{p['name']} went {ordinal(p['pick'])} to the {p['pro_team']}" for p in mine) + ".", me)
    counts = {}
    for p in picks:
        counts[p["team"]] = counts.get(p["team"], 0) + 1
    most = max(counts, key=counts.get, default=None)
    if most and counts[most] > 1:
        add("draft", f"{school(most)} leads with {counts[most]} picks", f"Players from {len(counts)} schools heard their names.", most)
    surprise = max((p for p in picks if p["projected"] > p["pick"]), key=lambda p: p["projected"] - p["pick"], default=None)
    if surprise and surprise["projected"] - surprise["pick"] >= 6:
        add("draft", f"{surprise['name']} climbs to {ordinal(surprise['pick'])}", f"Scouts had the {school(surprise['team'])} {surprise['position']} "
            f"going around {ordinal(surprise['projected'])}.", surprise["team"])
    unlucky = [d for d in declared if not d.get("pick")]
    if unlucky:
        best = max(unlucky, key=lambda d: d["ovr"])
        add("draft", f"{len(unlucky)} who left early go undrafted" if len(unlucky) > 1 else "One who left early goes undrafted",
            f"{best['name']} of {school(best['team'])} is among those still looking for a job." if len(unlucky) > 1 else
            f"{best['name']} of {school(best['team'])} is still looking for a job.", best["team"])
    _publish(career.media, {"date": f"{entry['year']}-06-25", "title": f"{entry['year']} Pro Basketball Draft", "items": items, "quotes": []})
