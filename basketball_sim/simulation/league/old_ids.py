"""Careers and name files from before teams got their made-up ids: what they say, in the new ids.

data/cbb/teams/old_ids.json has {old id: new id}. No id is in both, so converting something twice changes nothing. A career is
converted the first time it is opened (career/core.py): first what its store keeps, and the save itself last. So when something
goes wrong in the middle, the next try finishes it.
"""
import pickletools
import re
from functools import lru_cache
from io import BytesIO
from struct import pack

from basketball_sim.entities import data_loader as dl

TEXTS = {"SHORT_BINUNICODE", "BINUNICODE", "BINUNICODE8"}


@lru_cache(maxsize=1)
def _known():
    """(ids, the shapes of an id, every other name that changed, and a pattern for those)"""
    data = dl.load_old_ids()
    ids = data.get("teams", {})
    if not ids:
        return {}, None, {}, None
    any_id = "|".join(sorted(map(re.escape, ids), key=len, reverse=True))
    # duke, coach_duke, duke_2025_01 (a player), w2026_duke_1 (a walk-on) and 2025-11-03_duke_at_kansas (a game)
    shapes = re.compile(rf"(coach_|w\d{{4}}_|\d{{4}}-\d\d-\d\d_)?({any_id})(?:_at_({any_id}))?(_\d+(?:_\d+)?)?")
    base = {t["id"]: t["name"] for t in dl.load_cbb_teams()}
    new = dl.load_default_names()["teams"]
    coaches = [f"{t['name']} Head Coach" for t in new.values()]  # these stay: South Tulsa's isn't Tulsa's
    words = {**dict(zip(coaches, coaches)), "NBA Draft": "Pro Basketball Draft", **data["pro_teams"],
             **{f"{name} Head Coach": f"{new[t]['name']} Head Coach" for t, name in base.items()}}
    return ids, shapes, words, re.compile("|".join(sorted(map(re.escape, words), key=len, reverse=True)))


def is_old(team):
    return team in _known()[0]


@lru_cache(maxsize=200_000)
def rename(text):
    """A team, player, coach or game id in the new ids, or a sentence with the new names of the draft and its teams."""
    ids, shapes, words, pattern = _known()
    if not ids:
        return text
    if text == "nba_team":  # in a draft
        return "pro_team"
    if m := shapes.fullmatch(text):
        before, home, away, after = m.groups("")
        return before + ids[home] + (f"_at_{ids[away]}" if away else "") + after
    return pattern.sub(lambda m: words[m[0]], text) if " " in text else text


def convert(data):
    """The same JSON data with the new ids, keys too."""
    if isinstance(data, str):
        return rename(data)
    if isinstance(data, dict):
        return {rename(k) if isinstance(k, str) else k: convert(v) for k, v in data.items()}
    return [convert(x) for x in data] if isinstance(data, list) else data


def convert_pickle(raw):
    """The same pickle with the new ids. Its texts are replaced one by one, without running or changing anything else in it."""
    out, start = BytesIO(), 0  # start: of what still has to be copied. None: after the text that was just replaced
    for op, value, at in pickletools.genops(raw):
        if start is None:
            start = at
        if op.name == "FRAME":  # says how long the next part is, which changes. A pickle doesn't need them
            out.write(raw[start:at])
            start = at + 9
        elif op.name in TEXTS and (new := rename(value)) != value:
            out.write(raw[start:at])
            text = new.encode("utf-8", "surrogatepass")
            out.write(b"X" + pack("<I", len(text)) + text)
            start = None
    out.write(raw[start:])
    return out.getvalue()
