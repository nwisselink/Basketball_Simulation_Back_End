"""Where the year stands, in plain words: the steps of a season, and the milestone the user has just reached.

Both are worked out from the career as it is, so they also fit older saves. The app shows a milestone once, by its key.
"""
from datetime import date

from basketball_sim.simulation.league import stakes as league_stakes

ROUND_LABELS = {"first_four": "First Four", "r64": "Round of 64", "r32": "Round of 32", "s16": "Sweet 16",
                "e8": "Elite Eight", "f4": "Final Four", "final": "Championship", "champion": "National champion",
                "round_1": "First round", "round_2": "Second round", "quarterfinal": "Quarterfinal",
                "semifinal": "Semifinal"}
NCAA_ROUNDS = ["first_four", "r64", "r32", "s16", "e8", "f4", "final"]


def _day(iso):
    d = date.fromisoformat(iso)
    return f"{d.strftime('%A, %B')} {d.day}"


def _place(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _in(rnd):
    """A round in a sentence."""
    return {"final": "the final", "semifinal": "the semifinals", "quarterfinal": "the quarterfinals", "round_1": "the first round",
            "round_2": "the second round", "round_3": "the third round"}.get(rnd, f"the {ROUND_LABELS.get(rnd, rnd)}")


def _mine(c, stage):
    """(the user's postseason games played, the next one or None). stage: "conference_tournament" or "ncaa"."""
    games = [g for g in c.season.postseason_games if g["stage"] == stage and c.team_id in g["teams"]]
    return [g for g in games if g["winner"]], next((g for g in games if not g["winner"]), None)


def _score(c, game):
    """"72-65" and the opponent's name, of a postseason game that was played."""
    other = next(t for t in game["teams"] if t != c.team_id)
    for g in reversed(c.season.games):
        if g.get("date") == game["date"] and {g["home"], g["away"]} == set(game["teams"]):
            us, them = (g["home_score"], g["away_score"]) if g["home"] == c.team_id else (g["away_score"], g["home_score"])
            return f"{us}-{them}", c.team_name(other)
    return "", c.team_name(other)


def _conference_seed(c):
    tourney = c.season.conf_tourney.get(c.conference)
    return tourney["field"].index(c.team_id) + 1 if tourney and c.team_id in tourney["field"] else None


def _result(c, stage):
    """How the user's tournament went, in a few words: {"text", "kind"}. None before it is over."""
    done, coming = _mine(c, stage)
    if coming or not done:
        return None
    last = done[-1]
    if last["winner"] != c.team_id:
        return {"text": f"Lost in {_in(last['round'])}", "kind": "lost"}
    return {"text": "Champions", "kind": "won"}


def steps(c):
    """The year in order: [{"name", "state": done, now or ahead, "note", "kind": won, lost or None}]."""
    season, s = c.season, c.summary()
    selected, seed = c.field_selected, season.ncaa.get("seeds", {}).get(c.team_id)
    conf, ncaa = _result(c, "conference_tournament"), _result(c, "ncaa")
    if c.phase != "regular_season" and not conf:
        n = _conference_seed(c)
        conf = {"text": f"{n} seed" if n else "Didn't qualify", "kind": None if n else "lost"}
    at = {"regular_season": 0, "postseason": 1 if not selected else 3, "season_complete": 4, "recruiting": 5}[c.phase]
    notes = [
        ("Regular season", {"text": s["record"] if at == 0 else f"{_place(s['conf_place'])} in the conference", "kind": None}),
        (c.tournament_name(c.conference), conf if at >= 1 else None),
        ("Selection Sunday", ({"text": f"{seed['seed']} seed, {seed['region']}", "kind": "won"} if seed else {"text": "Not picked", "kind": "lost"}) if selected else None),
        (c.tournament_name(), (ncaa or {"text": "Still in", "kind": None}) if seed else None),
        ("Season over", {"text": f"Champion: {c.team_name(season.ncaa['champion'])}", "kind": None} if season.ncaa.get("champion") else None),
        ("Signing day", {"text": f"{c.open_spots} open scholarships", "kind": None} if c.phase == "recruiting" else None),
    ]
    return [{"name": name, "state": "done" if i < at else "now" if i == at else "ahead",
             **(note or {"text": None, "kind": None})} for i, (name, note) in enumerate(notes)]


def _odds(c):
    now = league_stakes.outlook(c.season, c.team_id)["now"]
    bid, seeds = now["bid"], now["seeds"]
    if bid < 0.01:
        return f"Winning it was the only realistic way into the {c.tournament_name()}, so this is very likely the end of your season."
    seed = "" if not seeds else f" around a {seeds[0]} seed" if seeds[0] == seeds[1] else f" somewhere from a {seeds[0]} to a {seeds[1]} seed"
    if bid > 0.99:
        return f"You are safely in the {c.tournament_name()} anyway,{seed}."
    return f"Your chance of a {c.tournament_name()} bid is about {max(1, min(99, round(100 * bid)))}%,{seed} if you get it."


def _make(c, key, kind, eyebrow, title, text, after, go=None, over=False):
    return {"key": f"{c.season.season}:{key}", "kind": kind, "eyebrow": eyebrow, "title": title, "text": [t for t in text if t],
            "after": after, "go": go, "over": over}


def moment(c):
    """The latest milestone: {"key", "kind": good, bad, title or plain, "eyebrow", "title", "text", "after": what happens now,
    "go": [page, label] or None, "over": the user's season is over}. None while nothing special is going on."""
    return {"regular_season": _regular, "postseason": _postseason, "season_complete": _complete, "recruiting": _offseason}[c.phase](c)


def _events(c):
    """The early-season events the team is in."""
    names = list(dict.fromkeys(r["event"] for r in c.schedule_rows() if r.get("event")))
    return f"You're in the {' and the '.join([', the '.join(names[:-1]), names[-1]] if len(names) > 1 else names)}." if names else None


def _regular(c):
    season, s = c.season, c.summary()
    if not season.next_round:
        guarantees = sum((c.guarantees or {}).values())
        return _make(c, "start", "plain", s["season"], "A new season", [
            f"{sum(r['result'] == '' for r in c.schedule_rows())} games until the {c.tournament_name(c.conference)}.",
            _events(c),
            f"The games you agreed to play at bigger programs add ${guarantees:.0f}K to your NIL budget." if guarantees and c.nil else None],
            ["First come the games outside your conference, then your conference schedule.",
             f"Win your conference tournament, or have a strong enough season, to reach the {c.tournament_name()}."], ["schedule", "See the schedule"])
    left = {g["type"] for g in season.schedule if g["round"] in set(season.round_ids[season.next_round:]) and c.team_id in (g["home"], g["away"])}
    r = season.records[c.team_id]
    if left == {"conference"} and r.games and r.games[-1][2] == "non_conference":
        return _make(c, "conference", "plain", "The games outside your conference are done", "Conference play begins", [
            f"You are {s['record']} so far.", f"Your early conference games count: you are {r.cw}-{r.cl} there." if r.cw + r.cl else None],
                     ["Every game from here counts in the standings.", f"The standings decide your seed in the {c.tournament_name(c.conference)}."],
                     ["standings", "See the standings"])
    return None


def _postseason(c):
    if c.field_selected:
        return _national(c)
    name, big = c.tournament_name(c.conference), c.tournament_name()
    sunday = _day(c.season.season_cfg["selection_sunday"])
    s, n, (done, coming) = c.summary(), _conference_seed(c), _mine(c, "conference_tournament")
    finish = f"You finished {s['record']}, {_place(s['conf_place'])} of {s['conf_size']} in the conference."
    picked = f"The {big} field is announced on {sunday}, when every conference tournament is over."
    if not n:
        return _make(c, "missed", "bad", "The regular season is over", f"You missed the {name}", [finish, _odds(c)], [picked])
    if not done:
        return _make(c, "tourney", "plain", "The regular season is over", f"You're the {n} seed in the {name}",
                     [finish, f"Your first game is in {_in(coming['round'])} on {_day(coming['date'])}."],
                     [f"Win the tournament and you are in the {big}, whatever your record.",
                      "Lose once and you are out of it. Then your whole season has to be good enough for an invitation."], ["postseason", "See the bracket"])
    last = done[-1]
    score, other = _score(c, last)
    if coming:
        return _make(c, f"tourney{len(done)}", "good", name, f"You're in {_in(coming['round'])}", [f"You beat {other} {score}."],
                     [f"You play again on {_day(coming['date'])}."], ["postseason", "See the bracket"])
    if last["winner"] == c.team_id:
        return _make(c, "tourney_won", "title", "Conference champions", f"You won the {name}!", [f"You beat {other} {score} in the final."],
                     [f"That is an automatic bid: you are in the {big}.", f"Your seed and your first opponent are announced on {sunday}."],
                     ["postseason", "See the bracket"])
    return _make(c, "tourney_lost", "bad", name, f"You're out of the {name}", [f"You lost to {other} {score} in {_in(last['round'])}.", _odds(c)],
                 [picked], ["postseason", "See the bracket"])


def _national(c):
    big, s, seed = c.tournament_name(), c.summary(), c.season.ncaa["seeds"].get(c.team_id)
    rest = ["The tournament goes on without you. Watch it day by day, or sim to the end.", "After the final the offseason starts: players leave, and you sign new ones."]
    if not seed:
        return _make(c, "left_out", "bad", "Selection Sunday", "Your season is over", [f"The committee left you out of the {big}.", f"Final record: {s['record']}."],
                     rest, ["postseason", "See the bracket"], over=True)
    done, coming = _mine(c, "ncaa")
    if not done:
        other = next((t for t in coming["teams"] if t and t != c.team_id), None)
        against = f"Your first opponent is {c.team_name(other)}, a {c.season.ncaa['seeds'][other]['seed']} seed," if other else "You play the winner of a First Four game"
        return _make(c, "selected", "good", "Selection Sunday", f"You're in! {seed['seed']} seed in the {seed['region']}", [f"{against} on {_day(coming['date'])}."],
                     ["Win or go home: one loss ends your season.", "Six wins make you national champion." if coming["round"] != "first_four"
                      else "You start in the First Four, so it takes seven wins to be national champion."], ["postseason", "See the bracket"])
    last = done[-1]
    score, other = _score(c, last)
    if coming:
        return _make(c, f"ncaa_{coming['round']}", "good", big, f"You're in {_in(coming['round'])}", [f"You beat {other} {score}."],
                     [f"You play again on {_day(coming['date'])}.", f"{len(NCAA_ROUNDS) - NCAA_ROUNDS.index(coming['round'])} more "
                      f"{'win' if coming['round'] == 'final' else 'wins'} for the national title."], ["postseason", "See the bracket"])
    return _make(c, "ncaa_lost", "bad", big, "Your season is over", [f"You lost to {other} {score} in {_in(last['round'])}.", f"Final record: {s['record']}."],
                 rest, ["postseason", "See the bracket"], over=True)


def _complete(c):
    season, s, big = c.season, c.summary(), c.tournament_name()
    champion, result = season.ncaa["champion"], _result(c, "ncaa")
    after = ["Seniors graduate, some players turn pro and others transfer. You get to replace them.",
             "Before that is your last chance to make NIL deals with the players you want to keep." if c.nil_mode == "manual" else None,
             f"You can still ask other programs for a game next season, until signing day."]
    if champion == c.team_id:
        final = _mine(c, "ncaa")[0][-1]
        score, other = _score(c, final)
        return _make(c, "champions", "title", big, "National champions!", [f"You beat {other} {score} in the final.", f"Final record: {s['record']}."],
                     [a for a in after if a], ["postseason", "See the bracket"], over=True)
    how = f"{result['text']} of the {big}." if result and result["text"].endswith(("final", "Four", "Eight", "16", "32", "64", "Championship")) else \
        f"You didn't make the {big}." if not result else f"{result['text']}."
    return _make(c, "complete", "plain", f"The {s['season']} season is over", f"{c.team_name(champion)} won the national title",
                 [f"Your season: {s['record']}. {how}"], [a for a in after if a], ["postseason", "See the bracket"], over=True)


def _offseason(c):
    gone = c.departures()
    return _make(c, "offseason", "plain", "The offseason", "Build next season's team",
                 [f"{len(gone)} player{'' if len(gone) == 1 else 's'} left your program.", f"You have {c.open_spots} open scholarship{'' if c.open_spots == 1 else 's'}."],
                 ["Your assistants have made offers. Review them on the Recruiting page." if c.auto_recruiting else "Make offers to recruits and transfers.",
                  "Finish next season's schedule.", f"Then hold signing day. That starts {c.offseason_state['next_season']}, and there is no way back."],
                 ["recruiting", "Go to Recruiting"])


def stakes(c):
    """What the user's next postseason game is about, or how the wait for the field looks. None when nothing is at stake."""
    if c.phase != "postseason":
        return None
    if c.field_selected:
        _, coming = _mine(c, "ncaa")
        if not coming:
            return None
        after = NCAA_ROUNDS.index(coming["round"]) + 1
        other = next((t for t in coming["teams"] if t and t != c.team_id), None)
        return {"kind": "ncaa", "tournament": c.tournament_name(), "round": ROUND_LABELS[coming["round"]], "date": coming["date"],
                "opponent": other and c.team_name(other), "win": ROUND_LABELS[NCAA_ROUNDS[after]] if after < len(NCAA_ROUNDS) else None}
    found = league_stakes.outlook(c.season, c.team_id)
    nxt, (done, coming) = found["next"], _mine(c, "conference_tournament")
    return {"kind": "conference", "tournament": c.tournament_name(c.conference), "goal": c.tournament_name(), "now": found["now"],
            "round": nxt and ROUND_LABELS.get(nxt["round"], nxt["round"]), "date": coming and coming["date"], "final": bool(nxt and nxt["round"] == "final"),
            "opponent": nxt and nxt["opponent"] and c.team_name(nxt["opponent"]), "win": found["win"], "lose": found["lose"],
            "champion": bool(done and not coming and done[-1]["winner"] == c.team_id),
            "finishes": [{**f, "round": ROUND_LABELS.get(f["round"], f["round"])} for f in found["finishes"]]}
