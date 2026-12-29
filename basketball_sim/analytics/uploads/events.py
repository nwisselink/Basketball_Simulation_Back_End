"""Play-by-play into possessions: who had the ball, how it ended and who was on the floor."""
import math
import re

_OFTEN = re.compile(r"\bfree throw|freethrow|^ft\b|^3$")
_THREE = re.compile(r"\b3 ?-? ?(?:pt|pointer|point|p)\b|\bthree|3pt", re.I)
_FEET = re.compile(r"(\d+(?:\.\d+)?)\s*-?\s*(?:ft|foot|feet|')", re.I)
_RIM = re.compile(r"lay ?-?up|dunk|\btip|alley|finger roll|putback|at the rim|at rim", re.I)
_SHOT = re.compile(r"shot|jumper|jump ?shot|lay ?-?up|dunk|hook|\btip|\b[23] ?-? ?(?:pt|pointer|point)|[23]pt|fade|floater|field goal|\bthree|putback", re.I)
_NAME = re.compile(r"^(.{3,40}?) (?:made|missed|makes|misses|turnover|offensive|defensive|lost|bad)\b", re.I)
_NUMBERS = {"1": "make", "2": "miss", "3": "ft", "4": "rebound", "5": "turnover"}  # stats.nba.com
YES = {"1", "1.0", "true", "t", "yes", "y", "made", "make", "x", "makes", "in", "hit", "good", "made shot"}
NO = {"0", "0.0", "false", "f", "no", "n", "missed", "miss", "misses", "out", "missed shot"}
RIM_FEET = 4.5


def made_or_not(text):
    """True, False, or None when it doesn't say."""
    v = str(text).strip().lower() if text else ""
    return True if v in YES else False if v in NO else None


def clock(text):
    """Seconds: "12:34", "PT11M34.00S", "34.2"."""
    if not text:
        return None
    text = str(text).strip()
    found = re.match(r"^PT(?:(\d+)M)?(?:([\d.]+)S)?$", text)
    try:
        if found:
            return 60 * float(found[1] or 0) + float(found[2] or 0)
        parts = [float(x) for x in text.split(":")]
    except ValueError:
        return None
    return parts[0] if len(parts) == 1 else 60 * parts[0] + parts[1]  # "11:34:00" from a spreadsheet is 11:34 too


def period(text):
    """1, 2, ...; overtimes that are only called OT come out as 11, 12, ..."""
    text = str(text or "").strip().lower()
    digits = re.search(r"\d+", text)
    if "ot" in text or "over" in text:
        return 10 + int(digits[0] if digits else 1)
    if digits:
        return int(digits[0])
    return 2 if "second" in text else 1


def zone(value, feet=None, text=""):
    if value == 3:
        return "three"
    if feet is None:
        found = _FEET.search(text)
        feet = float(found[1]) if found else None
    if feet is not None:
        return "rim" if feet <= RIM_FEET else "mid"
    return "rim" if _RIM.search(text) else "mid"


def sort_out(event, description="", made=None, value=None, feet=None):
    """What a line says: (kind, made, value, zone), or None when it doesn't matter. kind: shot, ft, rebound (made: is it offensive)
    or turnover."""
    event, description = str(event or "").strip().lower(), str(description or "").strip()
    text = f"{event} {description}".lower()
    if event in _NUMBERS:
        kind = _NUMBERS[event]
    elif event.isdigit():
        return None
    elif _OFTEN.search(event) or _OFTEN.search(text) and not re.search("rebound", event):
        kind = "ft"
    elif "turnover" in text or event in ("tov", "to") or re.search(r"\btravel", event):
        kind = "turnover"
    elif "rebound" in text or event in ("oreb", "dreb", "reb"):
        kind = "rebound"
    elif re.search(r"foul|jump ?ball|block|steal|sub|timeout|time out|period|start|end|challenge|review|violation|ejection", event) and not re.search(r"\b(?:make|made|miss)", text):
        return None
    elif _SHOT.search(text) and "shot clock" not in text or re.search(r"\b(?:make|miss)(?:es|ed)?\b|\bmade\b", event):
        kind = "shot"
    else:
        return None
    if kind == "turnover":
        return kind, None, 0, "turnover"
    if kind == "rebound":
        off = True if re.search(r"offensive|oreb|\boff\b", text) else False if re.search(r"defensive|dreb|\bdef\b", text) else None
        return kind, off, 0, None
    said = made_or_not(made)
    if re.search(r"\bmiss", text):
        in_ = False
    elif said is not None:
        in_ = said
    else:
        in_ = kind == "make" or bool(re.search(r"\b(?:make|made|makes)\b", text)) or kind == "ft" and "miss" not in text
    if kind in ("make", "miss"):
        kind, in_ = "shot", kind == "make"
    if kind == "ft":
        return kind, in_, 1, "free_throws"
    three = value == 3 or value is None and bool(_THREE.search(text)) or value not in (2, 3) and bool(_THREE.search(text))
    return kind, in_, 3 if three else 2, zone(3 if three else 2, feet, text)


def player_in(description):
    found = _NAME.match(str(description or ""))
    return found[1] if found else None


class _Now:
    """The possession that is going on."""

    def __init__(self, team, start):
        self.team, self.start = team, start
        self.points, self.end, self.player, self.orebs, self.shots, self.over, self.five = 0, None, None, 0, [], False, None
        self.missed = False


def possessions(events):
    """[{team, points, end, player, orebs, period, seconds, shots, five}] of one game. events, in order:
    {kind, made, value, zone, team, player, period, clock, five, ...}. shots: [zone, points, player]."""
    out, now, left, quarter = [], None, None, None

    def close(clock_now):
        nonlocal now, left
        if now and now.end:
            start, end = now.start, clock_now
            seconds = max(0.0, start - end) if start is not None and end is not None else 0.0
            out.append({"team": now.team, "points": now.points, "end": now.end, "player": now.player, "orebs": now.orebs, "period": quarter,
                        "seconds": round(seconds, 1), "shots": now.shots, "five": now.five})
            left = clock_now
        now = None

    for i, e in enumerate(events):
        if e["period"] != quarter:
            close(now.at if now and now.over else 0.0 if left is not None else None)
            quarter = e["period"]
            left = _full(e["clock"])
        kind, team, at = e["kind"], e["team"], e["clock"]
        if kind == "rebound":
            if not now or now.over or not now.missed:  # after a free throw that wasn't the last one, or in between
                continue
            offensive = e["made"] if team is None or e["made"] is not None else team == now.team
            if offensive:
                now.orebs += 1
                now.missed = False
            else:
                close(at)
            continue
        if team is None:
            continue
        if now and now.over and not (kind == "ft" and team == now.team and _close(at, now.at)):
            close(now.at)
        if now and now.team != team:
            close(at)
        if now is None:
            now = _Now(team, left)
        now.at, now.player = at, e["player"] or now.player
        now.five = now.five or e.get("five")
        if kind == "turnover":
            now.end, now.over = "turnover", True
        elif kind == "shot":
            now.end, now.missed, now.over = e["zone"], not e["made"], e["made"]
            now.shots.append([e["zone"], e["value"] if e["made"] else 0, e["player"]])
            now.points += e["value"] if e["made"] else 0
        else:
            now.points += e["made"]
            if not (now.end and now.shots and now.shots[-1][1]):  # an and-one ended with the basket
                now.end = "free_throws"
            more = next((x for x in events[i + 1:i + 6] if x["kind"] != "rebound"), None)
            last = not (more and more["kind"] == "ft" and more["team"] == team and more["period"] == quarter and _close(more["clock"], at))
            now.over, now.missed = last and e["made"], last and not e["made"]
    close(now.at if now and now.over else 0.0 if left is not None else None)
    return out


def _close(a, b):
    return a is None or b is None or math.isclose(a, b, abs_tol=1)


def _full(clock_now):
    """The clock at the start of a period, from the first thing that happened in it."""
    if clock_now is None:
        return None
    return next((60.0 * m for m in (5, 10, 12, 20) if clock_now <= 60 * m), clock_now)
