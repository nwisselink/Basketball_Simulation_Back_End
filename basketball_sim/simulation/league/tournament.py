"""Single-elimination brackets: conference tournaments and the NCAA Tournament."""
import random
from itertools import permutations


def bracket_order(size):
    """Standard seed order, e.g. size 8 -> [1, 8, 4, 5, 2, 7, 3, 6]."""
    order = [1]
    while len(order) < size:
        n = len(order) * 2
        order = [x for s in order for x in (s, n + 1 - s)]
    return order


def build_bracket(seeded, round_names=None):
    """
    Lay out a single-elimination bracket without playing it.
    seeded: team ids, best seed first. Top seeds get byes when the field is not a power of 2.
    Returns games in round order: {"round", "round_index", "teams": [a, b], "next", "slot", "winner"}.
    A side of "teams" is None until the game feeding it is played; the winner goes to
    games[next]["teams"][slot] ("next" is None for the final). See advance().
    """
    size = 1
    while size < len(seeded):
        size *= 2
    # Each slot is a team id, None (bye) or an int: the index of the game that feeds it.
    slots = [seeded[s - 1] if s <= len(seeded) else None for s in bracket_order(size)]
    games = []
    rnd = 0
    while len(slots) > 1:
        name = round_names[rnd] if round_names and rnd < len(round_names) else f"round_{rnd + 1}"
        nxt = []
        for a, b in zip(slots[0::2], slots[1::2]):
            if a is None or b is None:
                nxt.append(b if a is None else a)
                continue
            idx = len(games)
            game = {"round": name, "round_index": rnd, "teams": [None, None], "next": None, "slot": None,
                    "winner": None}
            for side, x in enumerate((a, b)):
                if isinstance(x, int):
                    games[x]["next"], games[x]["slot"] = idx, side
                else:
                    game["teams"][side] = x
            games.append(game)
            nxt.append(idx)
        slots = nxt
        rnd += 1
    return games


def advance(games, game, winner):
    """Record a winner and move the winning team into its next game."""
    game["winner"] = winner
    if game["next"] is not None:
        games[game["next"]]["teams"][game["slot"]] = winner


def single_elimination(seeded, play, round_names=None):
    """
    Play a whole bracket at once. seeded: team ids, best seed first.
    play(higher_seed_team, lower_seed_team, round_name) -> winner id. Returns the champion.
    """
    seed_of = {t: i for i, t in enumerate(seeded)}
    games = build_bracket(seeded, round_names)
    for game in games:
        hi, lo = sorted(game["teams"], key=seed_of.get)
        advance(games, game, play(hi, lo, game["round"]))
    return games[-1]["winner"] if games else seeded[0]


def conference_round_names(field_size):
    size = 1
    while size < field_size:
        size *= 2
    names = {2: ["final"], 4: ["semifinal", "final"], 8: ["quarterfinal", "semifinal", "final"]}
    if size in names:
        return names[size]
    rounds = size.bit_length() - 1
    return [f"round_{i + 1}" for i in range(rounds - 3)] + ["quarterfinal", "semifinal", "final"]


STANDARD_MATCHUPS = [(1, 16), (8, 9), (5, 12), (4, 13), (6, 11), (3, 14), (7, 10), (2, 15)]
# What it costs when two teams of one conference can first meet in this round. A seed line of difference is
# only worth it to keep them apart for the first two rounds.
MEETING_COST = {"r64": 1e7, "r32": 1e5, "s16": 100.0, "e8": 10.0}
LINE_COST = 1000.0
OFF_CURVE_COST = 0.01  # a region other than the one the S-curve gives


def seed_entries(auto_bids, at_large, rating):
    """The 64 places of the bracket, best first, four to a seed line. A place is a team id, or ("al" or "auto", i)
    for the winner of a First Four game. Returns (places, {"al": [pair, pair], "auto": [pair, pair]})."""
    autos = sorted(auto_bids, key=lambda t: rating[t])
    ats = sorted(at_large, key=lambda t: rating[t])
    pairs = {"auto": [autos[0:2], autos[2:4]], "al": [ats[0:2], ats[2:4]]}
    playing = {t for games in pairs.values() for pair in games for t in pair}
    entries = [(rating[t], t) for t in [*auto_bids, *at_large] if t not in playing]
    entries += [(max(rating[t] for t in pair), ("al", i)) for i, pair in enumerate(pairs["al"])]
    entries.sort(key=lambda e: -e[0])
    return [e for _, e in entries] + [("auto", 0), ("auto", 1)], pairs  # play-in 16 seeds go last


def seed_lines(auto_bids, at_large, rating):
    """{team: seed} before anybody is moved to keep a conference apart."""
    places, pairs = seed_entries(auto_bids, at_large, rating)
    return {t: i // 4 + 1 for i, place in enumerate(places)
            for t in ([place] if isinstance(place, str) else pairs[place[0]][place[1]])}


def _meetings(matchups):
    """[seed - 1][other seed - 1]: what it costs if they are of the same conference and in the same region."""
    at = {s: i for i, pair in enumerate(matchups) for s in pair}
    cost = lambda a, b: (MEETING_COST["r64"] if at[a] == at[b] else MEETING_COST["r32"] if at[a] // 2 == at[b] // 2  # noqa: E731
                         else MEETING_COST["s16"] if at[a] // 4 == at[b] // 4 else MEETING_COST["e8"])
    return [[cost(a, b) if a != b else 0.0 for b in range(1, 17)] for a in range(1, 17)]


ORDERS = list(permutations(range(4)))


def _place(lines, confs, meet, curve):
    """Move the teams of every line between the regions until no line can do better.
    lines: [line][region] -> place, changed here. Returns what the bracket costs."""
    def prices(line):
        """What each team of the line costs in each region: [place][region]."""
        near, out = meet[line], [[0.0] * 4 for _ in range(4)]
        for r in range(4):
            there = {}
            for other, row in enumerate(lines):
                if other != line:
                    for conf in confs[row[r]]:
                        there[conf] = there.get(conf, 0.0) + near[other]
            for i, place in enumerate(lines[line]):
                out[i][r] = sum(there.get(conf, 0.0) for conf in confs[place]) + OFF_CURVE_COST * (curve[place] != r)
        return out

    waiting, costs = list(range(16)), [0.0] * 16
    while waiting:
        line = waiting.pop(0)
        p = prices(line)
        totals = [p[a][0] + p[b][1] + p[c][2] + p[d][3] for a, b, c, d in ORDERS]  # the first one: as they are
        best = min(totals)
        if best < totals[0] - 1e-9:
            lines[line] = [lines[line][i] for i in ORDERS[totals.index(best)]]
            waiting += [x for x in range(16) if x != line and x not in waiting]
    for line in range(16):
        p = prices(line)
        costs[line] = sum(p[i][i] for i in range(4))
    return sum(costs) / 2  # every meeting was counted from both sides


def _early(lines, confs, meet):
    """The places (line, region) with somebody of their own conference to meet in the first two rounds."""
    return [(line, r) for line in range(16) for r in range(4) if any(
        other != line and meet[line][other] >= MEETING_COST["r32"] and confs[lines[line][r]] & confs[lines[other][r]]
        for other in range(16))]


def _spread_conferences(lines, confs, meet):
    """Keep the teams of a conference apart for as long as possible. A team only changes its seed line if they would
    otherwise meet in the first two rounds, by one line, or by more if nothing else helps."""
    curve = {place: r for row in lines for r, place in enumerate(row)}
    home = {place: i for i, row in enumerate(lines) for place in row}
    rng = random.Random(0)  # the same field always gives the same bracket
    early = MEETING_COST["r32"]

    def settle(rows, tries):
        """The best of a few starting points, because one alone can get stuck."""
        found = None
        for n in range(tries):
            start = [list(row) if n == 0 else rng.sample(row, 4) for row in rows]
            cost = _place(start, confs, meet, curve)
            if found is None or cost < found[0]:
                found = cost, start
        return found

    cost, lines = settle(lines, 3)
    if cost >= early:
        cost, lines = min((cost, lines), settle(lines, 8), key=lambda x: x[0])
    reach = 1
    while cost >= early and reach <= 3:  # teams that trade seed lines
        options = []
        for line, r in _early(lines, confs, meet):
            for to in range(line - reach, line + reach + 1):
                if line == 0 or to == line or not 1 <= to <= 15:  # the best four stay the best four
                    continue
                x = lines[line][r]
                for b, y in enumerate(lines[to]):
                    if confs[x] == confs[y] or abs(home[x] - to) > reach or abs(home[y] - line) > reach:
                        continue
                    rows = [list(row) for row in lines]
                    rows[line][r], rows[to][b] = y, x
                    moved = sum(home[p] != i for i, row in enumerate(rows) for p in row)
                    options.append((_place(rows, confs, meet, curve) + LINE_COST * moved, rows))
        best = min(options, key=lambda o: o[0], default=(cost, lines))
        if best[0] >= cost:
            reach += 1
        else:
            cost, lines = best
    return lines


def seed_ncaa_field(auto_bids, at_large, rating, regions, conference=None, matchups=None):
    """
    auto_bids / at_large: team ids. rating: team id -> SRS.
    The 4 lowest-rated auto bids and 4 lowest-rated at-larges play in the First Four.
    conference: {team: conference}, to keep its teams from meeting for as long as possible. Without it only the
    S-curve decides. matchups: the first round, as in ncaa_tournament.json.
    Returns (regions_map, first_four):
      regions_map[region][seed] = team id or ("first_four", index)
      first_four = [{"seed": s, "region": r, "teams": [a, b]}, ...]
    """
    places, pairs = seed_entries(auto_bids, at_large, rating)
    if conference:
        for games in pairs.values():  # who meets whom in the First Four
            (a, b), (c, d) = games
            clash = lambda g: sum(conference[x] == conference[y] for x, y in g)  # noqa: E731
            games[:] = [list(p) for p in min([((a, b), (c, d)), ((a, c), (b, d)), ((a, d), (b, c))], key=clash)]
    # S-curve: the lines fill the regions back and forth
    lines = [places[i:i + 4] if i % 8 == 0 else places[i:i + 4][::-1] for i in range(0, 64, 4)]
    if conference:
        confs = {p: frozenset(conference[t] for t in ([p] if isinstance(p, str) else pairs[p[0]][p[1]])) for p in places}
        lines = _spread_conferences(lines, confs, _meetings(matchups or STANDARD_MATCHUPS))

    regions_map = {r: {} for r in regions}
    first_four = []
    at = {place: (line + 1, regions[r]) for line, row in enumerate(lines) for r, place in enumerate(row)}
    for place in places:
        seed, region = at[place]
        if isinstance(place, str):
            regions_map[region][seed] = place
        else:
            first_four.append({"seed": seed, "region": region, "teams": list(pairs[place[0]][place[1]])})
            regions_map[region][seed] = ("first_four", len(first_four) - 1)
    return {r: dict(sorted(by_seed.items())) for r, by_seed in regions_map.items()}, first_four
