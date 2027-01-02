"""Early-season events: invitational tournaments, one-night showcases and challenges between two conferences.

Three kinds (sim_settings.json -> nonconference_scheduling.events):
    bracket    eight teams from eight conferences, three games in a few days. Losers keep playing for a place.
    showcase   four teams, two games in one night. "teams": the programs that are in it every year.
    challenge  two conferences, one game for everybody.

"reach" is how far down the prestige ranking invitations go; any_power invites every power program. A program
plays in MAX_EVENTS events a season at most, challenges included, and never in two brackets.

plan() picks the fields, games() turns them into games. The later games of a bracket have no teams until the
ones before are played: "feeders" says where they come from, advance() fills them in.
Dates: "week" counts from the Monday of opening week, "days" from that week's Monday.
"""
from datetime import date, timedelta
from itertools import combinations

from basketball_sim.simulation.league.tournament import bracket_order

BRACKET, SHOWCASE, CHALLENGE = "bracket", "showcase", "challenge"
GAMES = {BRACKET: 3, SHOWCASE: 1, CHALLENGE: 1}  # for every team in it
MAX_EVENTS = 2  # for one team in a season, of all kinds together
SIZE = {BRACKET: 8, SHOWCASE: 4}
# The games of a bracket by day: (round, where the two teams come from: (game, its winner or loser))
LATER = [[("Semifinal", (0, "w"), (1, "w")), ("Semifinal", (2, "w"), (3, "w")),
          ("Consolation", (0, "l"), (1, "l")), ("Consolation", (2, "l"), (3, "l"))],
         [("Championship", (4, "w"), (5, "w")), ("Third place", (4, "l"), (5, "l")),
          ("Fifth place", (6, "w"), (7, "w")), ("Seventh place", (6, "l"), (7, "l"))]]


def first_monday(start):
    """Monday of opening week. A season that starts on a Sunday opens the week after."""
    d = date.fromisoformat(start)
    return d - timedelta(days=d.weekday()) if d.weekday() < 6 else d + timedelta(days=1)


def days(event, start):
    first = first_monday(start) + timedelta(days=7 * (event["week"] - 1))
    return [first + timedelta(days=n) for n in event["days"]]


def pair(a, b):
    return frozenset((a, b))


def ranking(strength):
    """{team: 1 for the strongest}"""
    return {t: i for i, t in enumerate(sorted(strength, key=lambda t: (-strength[t], t)), start=1)}


def always(events, team):
    """The showcase a team is in every year, or None."""
    return next((e for e in events if team in e.get("teams", ())), None)


def challenge_of(events, conference):
    return next((e for e in events if e["kind"] == CHALLENGE and conference in e["conferences"]), None)


def invitations(events, strength, tiers, team):
    """The events that want a team, the biggest names first."""
    rank = ranking(strength)[team]
    return [e for e in events if e["kind"] != CHALLENGE and "teams" not in e
            and (rank <= e["reach"] or (e.get("any_power") and tiers.get(team) == "power"))]


def plan(events, membership, strength, room, rng, taken=(), without=None):
    """{event id: [teams]} for the brackets and showcases.
    room: {team: games it can still have outside its conference}. taken: pairs that meet already.
    without: a team that decides for itself (join() puts it in). It is only in the event it is always in."""
    conf = {t: c for c, members in membership.items() for t in members}
    rank = ranking({t: strength.get(t, 0) for t in conf})
    left = {t: room[t] - bool(challenge_of(events, conf[t])) for t in conf}
    count = {t: int(bool(challenge_of(events, conf[t]))) for t in conf}
    taken, fields, busy = set(taken), {}, {BRACKET: set(), SHOWCASE: set()}

    def fill(event, field):
        kind = event["kind"]
        reach = event.get("reach", 1)
        luck = {t: rank[t] + rng.gauss(0, reach / 4) + (0 if rank[t] <= reach else 1000) for t in sorted(conf)}
        for t in sorted(luck, key=luck.get):
            if len(field) == SIZE[kind]:
                break
            if (t != without and t not in busy[kind] and count[t] < MAX_EVENTS and left[t] >= GAMES[kind] and t not in field
                    and all(conf[t] != conf[x] and pair(t, x) not in taken for x in field)):
                field.append(t)
        if len(field) < SIZE[kind]:
            return
        fields[event["id"]] = field
        taken.update(pair(a, b) for a, b in combinations(field, 2))
        busy[kind].update(field)
        for t in field:
            left[t] -= GAMES[kind]
            count[t] += 1

    for e in events:
        if "teams" in e:
            fill(e, [t for t in e["teams"] if t in conf and left[t] >= 1])
    for kind in (BRACKET, SHOWCASE):
        for e in events:
            if e["kind"] == kind and "teams" not in e:
                fill(e, [])
    return fields


def join(field, team, conf, strength):
    """The field with a team in it: it takes the place of the one from its conference, or of the weakest."""
    out = next((t for t in field if conf[t] == conf[team]), None) or min(field, key=lambda t: (strength.get(t, 0), t))
    return [team if t == out else t for t in field]


def _two_games(field, conf, turn):
    """Who plays whom in a showcase: another pairing every year."""
    a, b, c, d = field
    ways = [((a, b), (c, d)), ((a, c), (b, d)), ((a, d), (b, c))]
    ways = ways[turn % 3:] + ways[:turn % 3]
    return min(ways, key=lambda way: sum(conf[x] == conf[y] for x, y in way))


def games(events, fields, membership, strength, start, room, rng, taken=()):
    """The events' games: {"date", "home", "away", "neutral_site", "event": id, "event_name", "event_kind", "event_round",
    "key", "feeders"}. home and away are None where that is still open. room and taken: see plan()."""
    conf = {t: c for c, members in membership.items() for t in members}
    year, out = int(start[:4]), []
    taken = set(taken) | pairs(fields)

    def add(event, day, home, away, rnd=None, neutral=True, feeders=None):
        n = sum(g["event"] == event["id"] for g in out)
        out.append({"date": day.isoformat(), "home": home, "away": away, "neutral_site": neutral, "event": event["id"],
                    "event_name": event.get("name", event["id"]), "event_kind": event["kind"], "event_round": rnd,
                    "key": f"{event['id']}-{n}", "feeders": feeders})

    for e in events:
        when = days(e, start)
        if e["kind"] == CHALLENGE:
            if not all(c in membership for c in e["conferences"]):
                continue
            luck = {t: strength.get(t, 0) + rng.gauss(0, 4) for c in e["conferences"] for t in membership[c]}
            one, two = ([t for t in sorted(membership[c], key=luck.get, reverse=True) if room[t] > 0] for c in e["conferences"])
            for i, a in enumerate(one):
                b = next((t for t in two if pair(a, t) not in taken), None)
                if b is None:
                    continue
                two.remove(b)
                home, away = (a, b) if (i + year) % 2 else (b, a)
                add(e, when[i % len(when)], home, away, neutral=False)
        elif e["id"] in fields:
            field = fields[e["id"]]
            if e["kind"] == SHOWCASE:
                for a, b in _two_games(field, conf, year):
                    add(e, when[0], *sorted((a, b), key=lambda t: (-strength.get(t, 0), t)))
                continue
            seeds = sorted(field, key=lambda t: (-strength.get(t, 0), t))
            order = [seeds[n - 1] for n in bracket_order(len(seeds))]
            for a, b in zip(order[::2], order[1::2]):
                add(e, when[0], a, b, "First round")
            for day, later in zip(when[1:], LATER):
                for rnd, *feeders in later:
                    add(e, day, None, None, rnd, feeders=[[f"{e['id']}-{n}", side] for n, side in feeders])
    return out


def advance(schedule, game, winner, score):
    """An event's game was played: remember the result ([home, away]) and let its teams move on in the schedule."""
    game["winner"], game["score"] = winner, score
    loser = game["away"] if winner == game["home"] else game["home"]
    for g in schedule:
        for i, (key, side) in enumerate(g.get("feeders") or ()):
            if key == game["key"]:
                g["home" if i == 0 else "away"] = winner if side == "w" else loser
        if g.get("feeders") and g["home"] and g["away"]:
            g["game_id"] = f"{g['date']}_{g['away']}_at_{g['home']}"


def set_events(events, fields, conference, team):
    """How many events a team is in without an invitation: its conference's challenge and the one it is always in."""
    return bool(challenge_of(events, conference)) + sum(team in f for f in fields.values())


def reserved(events, fields, membership):
    """{team: games outside its conference that the events take}"""
    conf = {t: c for c, members in membership.items() for t in members}
    out = {t: int(bool(challenge_of(events, conf[t]))) for t in conf}
    for e in events:
        for t in fields.get(e["id"], ()):
            if t in out:
                out[t] += GAMES[e["kind"]]
    return out


def pairs(fields):
    return {pair(a, b) for f in fields.values() for a, b in combinations(f, 2)}


def undecided(schedule, team):
    """A bracket's games the team will play against somebody who isn't known yet: [(date, event name)]."""
    mine = {g["event"]: g["event_name"] for g in schedule if g.get("event_kind") == BRACKET and team in (g["home"], g["away"])}
    out = []
    for event, name in mine.items():
        rows = [g for g in schedule if g.get("event") == event]
        known = {g["date"] for g in rows if team in (g["home"], g["away"])}
        out += [(day, name) for day in sorted({g["date"] for g in rows} - known)]
    return out
