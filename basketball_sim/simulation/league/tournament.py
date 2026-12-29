"""Single-elimination brackets: conference tournaments and the NCAA Tournament."""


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


def seed_ncaa_field(auto_bids, at_large, rating, regions):
    """
    auto_bids / at_large: team ids. rating: team id -> SRS.
    The 4 lowest-rated auto bids and 4 lowest-rated at-larges play in the First Four.
    Returns (regions_map, first_four):
      regions_map[region][seed] = team id or ("first_four", index)
      first_four = [{"seed": s, "region": r, "teams": [a, b]}, ...]
    """
    autos = sorted(auto_bids, key=lambda t: rating[t])
    ats = sorted(at_large, key=lambda t: rating[t])
    ff_auto = [autos[0:2], autos[2:4]]
    ff_al = [ats[0:2], ats[2:4]]
    in_ff = {t for pair in ff_auto + ff_al for t in pair}

    entries = [(rating[t], t) for t in auto_bids + at_large if t not in in_ff]
    entries += [(max(rating[t] for t in pair), ("al", i)) for i, pair in enumerate(ff_al)]
    entries.sort(key=lambda e: -e[0])
    entries += [(None, ("auto", 0)), (None, ("auto", 1))]  # play-in 16 seeds go last

    regions_map = {r: {} for r in regions}
    first_four = []
    for idx, (_, entry) in enumerate(entries):
        line, pos = divmod(idx, 4)
        seed = line + 1
        region = regions[pos] if line % 2 == 0 else regions[3 - pos]  # S-curve
        if isinstance(entry, tuple):
            kind, i = entry
            pair = ff_al[i] if kind == "al" else ff_auto[i]
            first_four.append({"seed": seed, "region": region, "teams": list(pair)})
            regions_map[region][seed] = ("first_four", len(first_four) - 1)
        else:
            regions_map[region][seed] = entry
    return regions_map, first_four
