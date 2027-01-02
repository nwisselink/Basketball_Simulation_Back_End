"""One game's box score and possession log, small enough to keep a whole league's.

    data, paths = pack(result)      two blobs. paths: the ball's way (advanced engine only), half of the size, or None
    result = unpack(data, paths)    the same game, without the players' names

As JSON a game is 55 to 90 KB, mostly the ids of the ten players on the floor, again for every possession. Here every kind of
value is a column of small numbers: a player is his place in the box score or in the lineup, a lineup is written down once,
and what follows from the rest (rebounds, points, usually who finished) is left out. That compresses about four times as well
as JSON. A game that doesn't fit the format exactly, such as one from an engine with something new, is kept as JSON instead,
so nothing is ever lost or rounded.

The first byte says which format it is: 1 for this one, "x" (the start of zlib data) for JSON. TEXTS belongs to format 1:
only add to its end.
"""
import json
import lzma
import zlib
from array import array

KEEP = ("box_score", "team_stats", "possession_log")
SIDES = ("home", "away")
OTHER = {"home": "away", "away": "home"}
COUNTED = ("FGM", "FGA", "3PM", "3PA", "FTM", "FTA", "OREB", "DREB", "AST", "STL", "BLK", "TOV", "FOULS", "FLAGRANT")
TOTALS = (*COUNTED, "PTS", "REB")
BOX = {"player_id", "MIN", *TOTALS}
TEAM = BOX - {"player_id"}
POSSESSION = {"offense", *SIDES, "points", "end", "player", "orebs", "period", "seconds", "shots"}
DETAIL = {"play", "defense", "coverage", "passes", "tired", "def_tired", "focus", "shots"}
# How many values each group of columns has is in the header
GROUPS = {
    "players": (*COUNTED, "MIN"),
    "teams": tuple(f"team_{k}" for k in (*TOTALS, "MIN")),
    "lineups": tuple(f"man_{i}" for i in range(5)),
    "possessions": ("offense", *SIDES, "shots", "end", "player", "points", "orebs", "period", "seconds", "detail"),
    "shots": ("zone", "value", "shooter"),
    "details": ("play", "defense", "coverage", "focus", "passes", "tired", "def_tired", "spots", "paths"),
    "spots": ("x", "y", "space", "chance", "action", "defender", "assist", "real"),
}
COLUMNS = [c for columns in GROUPS.values() for c in columns]
AT = {f"{group}.{c}": i for i, (group, c) in enumerate((g, c) for g, columns in GROUPS.items() for c in columns)}
TEXTS = (
    None, "rim", "mid", "three", "turnover", "free_throws", "spot", "drive", "pullup", "cut", "putback", "roll", "pop", "post",
    "Normal", "Drop", "Switch", "Under", "Hedge", "Blitz", "Transition", "Horns flare", "Spain slip", "Flare and slip",
    "Horns roll", "Spain roll", "Backdoor", "Clear out", "Post split", "Pin down", "Empty the wing", "Empty corner", "Horns pop",
    "Pick and kick", "Triangle split", "Give and go", "Spain leak", "Gap drive", "Triangle backdoor", "Handoff", "Two picks",
    "Pick and pop", "Triangle corner", "Spain pop", "Horns down", "Pinch post", "Read the pick", "Iso off a switch",
    "Cross screen", "Five out", "Skip it", "Horns handoff", "Horns backdoor", "Triangle post", "High post flash", "High-low",
    "Duck in", "Overload", "Horns read", "Pick and slip", "Drive and kick", "Post entry", "Man, big drops", "2-3 base",
    "Switch everything", "Man, go under", "2-3 matchup", "Pack line", "Man, hard hedge", "2-1-2", "1-3-1 trap", "Blitz the ball",
    "Diamond press", "3-2", "Box and one", "Triangle and two", "Run and jump", "Deny the wings", "2-2-1 press",
)
KNOWN = {t: i for i, t in enumerate(TEXTS)}
TYPES = (("B", 0, 255), ("b", -128, 127), ("H", 0, 65535), ("h", -32768, 32767), ("i", -2 ** 31, 2 ** 31 - 1))
FILTERS = [{"id": lzma.FILTER_LZMA2, "preset": 6, "dict_size": 1 << 16, "lc": 3, "lp": 0, "pb": 0}]


class Misfit(ValueError):
    """The game has something this format can't say."""


def pack(result):
    game = {k: result[k] for k in KEEP if k in result}
    try:
        return _pack(game)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError):
        return pack_json(game), None


def unpack(data, paths=None):
    return unpack_json(data) if data[:1] == b"x" else _unpack(data, paths)


def rename(data, change):
    """A packed game with other ids. change: {text: text}, as a function. Only the list of ids is written again."""
    if data[:1] == b"x":
        def walk(x):
            if isinstance(x, dict):
                return {change(k): walk(v) for k, v in x.items()}
            return [walk(v) for v in x] if isinstance(x, list) else change(x) if isinstance(x, str) else x
        return pack_json(walk(unpack_json(data)))
    _check(data[:1] == b"\x01", "a format from a newer version")
    raw = _expand(data[1:])
    size = 2 * (len(SIDES) + len(GROUPS) + 2)
    head = array("H", raw[:size])
    many, length, at = head[-2], head[-1], size + len(COLUMNS)
    texts = raw[at:at + length].decode("utf-8").split("\n")
    names = "\n".join([*map(change, texts[:many]), *texts[many:]]).encode("utf-8")
    head[-1] = len(names)
    return b"\x01" + _squeeze(head.tobytes() + raw[size:at] + names + raw[at + length:])


def pack_json(data):
    return zlib.compress(json.dumps(data, separators=(",", ":")).encode("utf-8"), 6)


def unpack_json(blob):
    return json.loads(zlib.decompress(blob))


def _check(ok, what):
    if not ok:
        raise Misfit(what)


def _squeeze(raw):
    return lzma.compress(raw, format=lzma.FORMAT_RAW, filters=FILTERS)


def _expand(blob):
    return lzma.decompress(blob, format=lzma.FORMAT_RAW, filters=FILTERS)


def _whole(x, times):
    """x as a whole number of tenths, hundredths..., if it is exactly one."""
    n = round(x * times)
    if n / times != x:
        raise Misfit(f"{x} has more decimals than expected")
    return n


def _pack(game):
    _check(len(game) == len(KEEP), "a part is missing")
    columns = [[] for _ in COLUMNS]
    add = {k: columns[i].append for k, i in AT.items()}
    texts, extra = dict(KNOWN), []
    ids, place = [], {}

    def text(t):
        if t not in texts:
            _check(isinstance(t, str), "not a text")
            texts[t] = len(texts)
            extra.append(t)
        return texts[t]

    def player(p):
        if p not in place:
            _check(isinstance(p, str) and "\n" not in p, "not an id")
            place[p] = len(ids)
            ids.append(p)
        return place[p]

    def man(p, five):
        """0: nobody. 1 to 5: his place in the lineup. More: somebody else."""
        return 0 if p is None else five.index(p) + 1 if p in five else player(p) + 6

    rows_of = []
    for side in SIDES:
        rows, team = game["box_score"][side], game["team_stats"][side]
        rows_of.append(len(rows))
        _check(team.keys() == TEAM, "other team stats")
        for r in rows:
            _check(r.keys() - {"name"} == BOX and r["player_id"] not in place, "other box score")
            _check(r["REB"] == r["OREB"] + r["DREB"] and r["PTS"] == 2 * r["FGM"] + r["3PM"] + r["FTM"], "stats that don't add up")
            player(r["player_id"])
            for k in COUNTED:
                add[f"players.{k}"](r[k])
            add["players.MIN"](_whole(r["MIN"], 10))
        for k in TOTALS:
            add[f"teams.team_{k}"](team[k] - sum(r[k] for r in rows))
        add["teams.team_MIN"](team["MIN"])

    lineups, ways = {}, []
    a = {k.split(".")[1]: f for k, f in add.items() if k.startswith("possessions.")}
    shot_zone, shot_value, shot_by = add["shots.zone"], add["shots.value"], add["shots.shooter"]
    b = {k.split(".")[1]: f for k, f in add.items() if k.startswith("details.")}
    s = {k.split(".")[1]: f for k, f in add.items() if k.startswith("spots.")}
    for p in game["possession_log"]:
        side, shots = p["offense"], p["shots"]
        detail = p.get("detail")
        _check(p.keys() == POSSESSION or detail and p.keys() - {"detail"} == POSSESSION, "another kind of possession")
        five, against = p[side], p[OTHER[side]]
        a["offense"](SIDES.index(side))
        for x in SIDES:
            key = tuple(p[x])
            if key not in lineups:
                _check(len(key) == 5, "not five players")
                lineups[key] = len(lineups)
                for i, one in enumerate(key):
                    add[f"lineups.man_{i}"](player(one))
            a[x](lineups[key])
        a["shots"](len(shots))
        worth = 0
        for zone, value, shooter in shots:
            shot_zone(text(zone))
            shot_value(value)
            shot_by(man(shooter, five))
            worth += value
        zone, _, shooter = shots[-1] if shots else (None, 0, None)
        a["end"](0 if p["end"] == zone else text(p["end"]) + 1)
        a["player"](0 if p["player"] == shooter else man(p["player"], five) + 1)
        a["points"](p["points"] - worth)
        a["orebs"](p["orebs"])
        a["period"](p["period"])
        a["seconds"](_whole(p["seconds"], 10))
        a["detail"](1 if detail else 0)
        if not detail:
            continue
        way = detail.get("paths")
        _check(detail.keys() - {"paths"} == DETAIL and (way is not None or "paths" not in detail), "another kind of detail")
        for k in ("play", "defense", "coverage", "focus"):
            b[k](text(detail[k]))
        b["passes"](detail["passes"])
        b["tired"](_whole(detail["tired"], 100))
        b["def_tired"](_whole(detail["def_tired"], 100))
        b["spots"](len(detail["shots"]))
        b["paths"](0 if way is None else len(way) + 1)
        ways += way or ()
        for x, y, space, chance, action, defender, assist, real in detail["shots"]:
            s["x"](_whole(x, 10))
            s["y"](_whole(y, 10))
            s["space"](_whole(space, 10))
            s["chance"](_whole(chance, 1000))
            s["action"](text(action))
            s["defender"](man(defender, against))
            s["assist"](man(assist, five))
            s["real"](_whole(real, 1000))

    _check(not any("\n" in w for w in ways), "a path of several lines")
    counts = [len(columns[AT[f"{g}.{c[0]}"]]) for g, c in GROUPS.items()]
    kinds, body = bytearray(), bytearray()
    for values in columns:
        low, high = (min(values), max(values)) if values else (0, 0)
        kind = next(i for i, (_, least, most) in enumerate(TYPES) if least <= low and high <= most)
        kinds.append(kind)
        body += array(TYPES[kind][0], values).tobytes()
    names = "\n".join([*ids, "", *extra]).encode("utf-8")
    head = array("H", [*rows_of, *counts, len(ids), len(names)]).tobytes()
    return b"\x01" + _squeeze(head + bytes(kinds) + names + bytes(body)), _squeeze("\n".join(ways).encode("utf-8")) if ways else None


def _unpack(blob, paths):
    _check(blob[:1] == b"\x01", "a format from a newer version")
    raw = _expand(blob[1:])
    size = 2 * (len(SIDES) + len(GROUPS) + 2)
    head = array("H", raw[:size])
    rows_of, counts, (many, length) = head[:2], head[2:2 + len(GROUPS)], head[-2:]
    kinds, at = raw[size:size + len(COLUMNS)], size + len(COLUMNS)
    names = raw[at:at + length].decode("utf-8").split("\n")
    ids, texts = names[:many], (*TEXTS, *names[many + 1:])
    at += length
    groups, i = {}, 0
    for (group, columns), n in zip(GROUPS.items(), counts):
        groups[group] = []
        for _ in columns:
            values = array(TYPES[kinds[i]][0])
            values.frombytes(raw[at:at + n * values.itemsize])
            at += n * values.itemsize
            i += 1
            groups[group].append(values)

    boxes, players = [], iter(zip(ids, *groups["players"]))
    for n in rows_of:
        rows = []
        for _ in range(n):
            pid, *stats, minutes = next(players)
            r = {"player_id": pid, **dict(zip(COUNTED, stats)), "MIN": minutes / 10}
            r["REB"], r["PTS"] = r["OREB"] + r["DREB"], 2 * r["FGM"] + r["3PM"] + r["FTM"]
            rows.append(r)
        boxes.append(rows)
    teams = []
    for rows, (*more, minutes) in zip(boxes, zip(*groups["teams"])):
        teams.append({**{k: sum(r[k] for r in rows) + x for k, x in zip(TOTALS, more)}, "MIN": minutes})

    lineups = [[ids[x] for x in five] for five in zip(*groups["lineups"])]
    shots, details, spots = (iter(zip(*groups[g])) for g in ("shots", "details", "spots"))
    ways = iter(_expand(paths).decode("utf-8").split("\n")) if paths else None

    def man(n, five):
        return None if n == 0 else five[n - 1] if n < 6 else ids[n - 6]

    log = []
    for offense, home, away, n, end, player, points, orebs, period, seconds, detail in zip(*groups["possessions"]):
        home, away = lineups[home], lineups[away]
        five, against = (away, home) if offense else (home, away)
        taken, worth = [], 0
        for zone, value, shooter in (next(shots) for _ in range(n)):
            taken.append([texts[zone], value, man(shooter, five)])
            worth += value
        zone, _, shooter = taken[-1] if taken else (None, 0, None)
        p = {"offense": SIDES[offense], "home": list(home), "away": list(away), "points": points + worth,
             "end": texts[end - 1] if end else zone, "player": man(player - 1, five) if player else shooter,
             "orebs": orebs, "period": period, "seconds": seconds / 10, "shots": taken}
        if detail:
            play, defense, coverage, focus, passes, tired, def_tired, n, way = next(details)
            p["detail"] = {
                "play": texts[play], "defense": texts[defense], "coverage": texts[coverage], "passes": passes,
                "tired": tired / 100, "def_tired": def_tired / 100, "focus": texts[focus],
                "shots": [[x / 10, y / 10, space / 10, chance / 1000, texts[action], man(defender, against), man(assist, five), real / 1000]
                          for x, y, space, chance, action, defender, assist, real in (next(spots) for _ in range(n))]}
            if way:  # None: there were paths, but they weren't kept
                p["detail"]["paths"] = [next(ways) for _ in range(way - 1)] if ways or way == 1 else None
        log.append(p)
    return {"box_score": dict(zip(SIDES, boxes)), "team_stats": dict(zip(SIDES, teams)), "possession_log": log}
