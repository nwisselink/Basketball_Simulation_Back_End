"""The floor in the advanced engine: where the five stand in every play, the ball's way from
player to player, and where everybody is at each touch.

Places are x (sideline to sideline) and y (toward half court) in feet from the rim.

While a possession is played only the ball needs a place (class Ball). In a logged game its path is
kept as a short text, and frames() works out the other nine from it: the offense from the play's
formation, the defense from its rules. The same path always gives the same picture.

A path is a header and then five characters for every touch:
    side (l or r), screener (size order, or -), a spot for each player (and for a play the
    coach drew, where those five spots are; and for a defense he drew, looks.shape) "." his defender for each "."
    kind, player, x, y, extra
kinds: s starts with it, p catches a pass, x shoots (extra: feet of space), t turns it over (extra: 1
if a pass went wrong). For a pass, extra is the player the
passer trades places with after it, or -. Players are numbered smallest to biggest.
"""
import math
import random
from collections import namedtuple
from functools import lru_cache

from basketball_sim.engine.boxscore import draw

RIM = (0.0, 0.0)
# Where the five start: the ball, then the other four from smallest to biggest. In plays with a
# ball screen the last one is the screener. Half the time everything is mirrored.
FORMATIONS = {
    "Motion": ((0, 25), (18, 17), (-18, 17), (22, 2), (-7, 7)),
    "Triangle": ((14, 22), (22, 3), (-7, 23), (-15, 10), (8, 5)),
    "High pick and roll": ((3, 27), (20, 15), (-20, 15), (-22, 1), (6, 23)),
    "Spanish pick and roll": ((0, 28), (1, 16), (22, 4), (-22, 4), (3, 24)),
    "Horns": ((0, 28), (22, 3), (-22, 3), (-8, 19), (8, 19)),
    "Isolation": ((9, 23), (-8, 24), (-21, 12), (-22, 1), (-7, 3)),
    "Post up": ((16, 19), (0, 25), (-18, 17), (-21, 3), (8, 5)),
    "Transition": ((4, 24), (19, 15), (-19, 15), (-9, 9), (4, 14)),
    "Second chance": ((4, 5), (20, 10), (0, 24), (-20, 13), (-6, 5)),
}
CUTS = {"Motion": .5, "Triangle": .4, "Horns": .2, "Post up": .2}  # how often the passer cuts and trades places
REACH = 17.0          # feet: passes get less likely beyond a normal pass
SWING = (1.35, 1.2, 1.05, .85, .75)  # who the ball swings to, smallest to biggest
BLOCK = (7.5, 3.5)
ZONE = ((-6, 17), (6, 17), (-12, 6), (12, 6), (0, 4))      # 2-3, by size: guards up top, the biggest inside
PRESS = ((0, 35), (-14, 30), (14, 30), (0, 21), (0, 7))    # 1-2-1-1 as the ball crosses half court

Frame = namedtuple("Frame", "kind player ball offense defense space thrown")


def _clip(x, y):
    return (-24.5 if x < -24.5 else 24.5 if x > 24.5 else x), (-4.0 if y < -4.0 else 40.0 if y > 40.0 else y)


@lru_cache(maxsize=1000)
def _letters(form):
    """The five spots of a play the coach drew, for the header of a path. The other way around: _placed."""
    return "".join([chr(round(v) + base) for x, y in form for v, base in ((x, 96), (y, 70))])


class Ball:
    """Who has the ball, where, and how it got there. Draws from the game's random numbers."""

    def __init__(self, rng, five, play, handler, screener=None, at=None, guards=None, form=None, look=""):
        """five: the offense as an advanced.Five. at: where the ball is, if not where the play starts.
        form: the spots of a play the coach drew (designs.py), in its own order: the ball, then by size.
        look: a defense the coach drew, as looks.shape()."""
        self.form, self.drawn, self.moved = form or FORMATIONS[play], form is not None, {}
        self.rng, self.five, self.play = rng, five, play
        self.flip = 1 if rng.random() < .5 else -1
        order = [handler] + [p for p in five.players if p is not handler and (self.drawn or p is not screener)]
        if self.drawn:
            self.where = {p: i for i, p in enumerate(order)}
        elif screener:
            order = order[:4] + [screener]
            self.where = {p: i for i, p in enumerate(order[:-1])}
            self.where[screener] = 4
        else:
            self.where = {p: i for i, p in enumerate(order)}
        self.holder, self.passer, self.passes, self.length = handler, None, 0, 0.0
        self.x, self.y = _clip(*at) if at else self.spot(handler)
        self.path, self._guards, self._screener, self._look = None, guards, screener, look

    def record(self, defenders):
        """Keep the path. defenders: the defending five, smallest to biggest."""
        number = {p: i for i, p in enumerate(self.five.players)}
        theirs = {d: i for i, d in enumerate(defenders)}
        self._number = number
        self.path = ["l" if self.flip < 0 else "r", str(number[self._screener]) if self._screener else "-",
                     *(str(self.where[p]) for p in self.five.players),
                     _letters(tuple(self.form)) if self.drawn else "", self._look, ".",
                     *(str(theirs.get(self._guards.get(p), 9)) for p in self.five.players), "."]
        self._add("s", self.holder, self.x, self.y)

    def _add(self, kind, player, x, y, extra="-"):
        if self.path is not None:
            x, y = _clip(x, y)
            self.path.append(f"{kind}{self._number[player]}{chr(round(x) + 64)}{chr(round(y) + 41)}{extra}")

    def spot(self, player):
        x, y = self.moved.get(player) or self.form[self.where[player]]
        return _clip(self.flip * x + self.rng.gauss(0, 1.8), y + self.rng.gauss(0, 1.8))

    def receiver(self, usage=None):
        """Who the ball swings to next. usage: {id: multiplier} for players the defense takes away."""
        spots, players, weights = self.form, [], []
        for p, size in zip(self.five.players, self.five.spots):
            if p is self.holder:
                continue
            x, y = spots[self.where[p]]
            far = math.hypot(self.flip * x - self.x, y - self.y)
            w = SWING[size] * max(5.0, .5 * (p.ratings["passing"] + p.ratings["ball_handling"]) - 20)
            w *= math.exp(-(((far - REACH) / 13) ** 2)) + .03
            if p is self.passer:
                w *= .6
            if usage:
                w *= usage.get(p.id, 1.0)
            players.append(p)
            weights.append(w)
        return draw(self.rng, players, weights) if players else None

    def throw(self, player, at=None):
        """The pass before anyone knows whether it gets there. Returns (x, y, feet)."""
        x, y = _clip(*at) if at else self.spot(player)
        return x, y, math.hypot(x - self.x, y - self.y)

    def catch(self, player, x, y, feet, swing=False):
        extra = "-"
        if swing and self.rng.random() < CUTS.get(self.play, 0):  # give and go: the passer trades places
            others = [p for p in self.where if p is not self.holder and p is not player]
            if others:
                other = self.rng.choice(others)
                self.where[self.holder], self.where[other] = self.where[other], self.where[self.holder]
                if self.path is not None:
                    extra = str(self._number[other])
        self._add("p", player, x, y, extra)
        self.passer, self.holder, self.x, self.y, self.length = self.holder, player, x, y, feet
        self.passes += 1

    def shoot(self, x, y, space):
        self._add("x", self.holder, x, y, chr(41 + min(30, round(space))))

    def lose(self, target=None):
        """A turnover. target: where the pass was going."""
        x, y = ((self.x + target[0]) / 2, (self.y + target[1]) / 2) if target else (self.x, self.y)
        self._add("t", self.holder, x, y, "1" if target else "-")

    def text(self):
        return "".join(self.path)


# ---------------------------
# Everybody's place, from a path
# ---------------------------

def _toward(a, b, feet):
    """The point `feet` from a on the way to b (never past it)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    far = math.hypot(dx, dy)
    t = min(1.0, feet / far) if far else 0.0
    return a[0] + dx * t, a[1] + dy * t


def _help(man, ball, sag):
    """An off-ball defender: between his man, the ball and the rim, further off the further away the ball is."""
    away = min(1.0, math.hypot(man[0] - ball[0], man[1] - ball[1]) / 40)
    to_rim, to_ball = sag * (.08 + .34 * away), .10 + .12 * away
    return (man[0] * (1 - to_rim - to_ball) + ball[0] * to_ball, man[1] * (1 - to_rim - to_ball) + ball[1] * to_ball)


def _placed(text):
    return [(ord(x) - 96, ord(y) - 70) for x, y in zip(text[::2], text[1::2])]


def _drawn_defense(look, frame, offense, ball, holder, guards, space):
    """Where a defense the coach drew stands (looks.py): zone men shift with the ball, the others go with their men."""
    n, on_ball = len(guards), guards[holder]
    places, jobs, press = _placed(look[:10])[:n], look[10:15][:n], look[15] == "f"
    guard_at = _toward(ball, RIM, space if space is not None else 3.5)
    if press and frame == 0:
        spots = [(x + .3 * ball[0], y) for x, y in places]
    else:
        spots, man = [(0.0, 6.0)] * n, {d: offense[o] for o, d in enumerate(guards) if o != holder}
        for i, job in enumerate(jobs):
            if job == "z" or job == "t" and jobs.count("z") >= 2:
                spots[i] = (places[i][0] + .35 * ball[0], places[i][1] * (.6 if press else 1) + .12 * (ball[1] - 25))
            elif i in man:
                spots[i] = ((man[i][0] * .82 + ball[0] * .18, man[i][1] * .82 + ball[1] * .18) if job == "d" else
                            _help(man[i], ball, 1.9 if job == "h" else 1.0))
        for i, job in enumerate(jobs):
            if job == "t" and i != on_ball and space is None:
                far = max(1.0, math.hypot(*ball))  # next to the man on the ball, on the side he comes from
                ux, uy = ball[0] / far, ball[1] / far
                side = 1 if (spots[i][0] - ball[0]) * -uy + (spots[i][1] - ball[1]) * ux >= 0 else -1
                spots[i] = (ball[0] - 1.5 * ux - 3 * uy * side, ball[1] - 1.5 * uy + 3 * ux * side)
    # Somebody has to be on the ball: his own man, or in a zone whoever is nearest
    near = min((i for i in range(n) if jobs[i] != "t"), key=lambda i: math.dist(spots[i], ball), default=on_ball)
    his = jobs[on_ball] != "z" and not (jobs[on_ball] == "t" and jobs.count("z") >= 2) and not (press and frame == 0)
    spots[on_ball if his or space is not None else near] = guard_at
    return spots


def _defense(rules, coverage, frame, offense, ball, holder, guards, screener, space):
    n = len(guards)
    on_ball = guards[holder] if guards[holder] < n else 0
    spots = [None] * n
    pressure = space if space is not None else 7.0 if coverage == "Under" and frame == 0 else 4.0
    guard_at = _toward(ball, RIM, pressure)
    man = {d: _help(offense[o], ball, 1.0) for o, d in enumerate(guards) if d < n and o != holder}
    if rules in ("2-3 zone", "Matchup zone"):
        mix = 1.0 if rules == "2-3 zone" else .5
        taken = min(range(n), key=lambda i: (ZONE[i][0] + .35 * ball[0] - ball[0]) ** 2 + (ZONE[i][1] - ball[1]) ** 2)
        for i in range(n):
            zx, zy = ZONE[i][0] + .35 * ball[0], ZONE[i][1] + .12 * (ball[1] - 15)
            mx, my = man.get(i, (zx, zy))
            spots[i] = (mix * zx + (1 - mix) * mx, mix * zy + (1 - mix) * my)
        nearest = on_ball if space is not None else taken  # the logged defender contests the shot
        spots[nearest] = guard_at
        return spots
    if rules == "1-2-1-1 press" and frame == 0:
        spots = [(x + .3 * ball[0], y) for x, y in PRESS[:n]]
        spots[on_ball] = guard_at
        return spots
    loose = 1.35 if rules is None else 1.0
    for i in range(n):
        spots[i] = man.get(i, (0.0, 6.0))
        if loose != 1.0 and i in man:
            spots[i] = _toward(spots[i], RIM, 3.0)
    spots[on_ball] = guard_at
    if screener is not None and screener != holder and frame <= 1 and space is None and guards[screener] < n:
        big = guards[screener]
        if coverage == "Drop":
            spots[big] = (ball[0] * .35, 8.0)
        elif coverage in ("Hedge", "Blitz"):
            side = 1 if offense[screener][0] >= ball[0] else -1
            spots[big] = (ball[0] + side * (4.0 if coverage == "Hedge" else 2.5), ball[1] + 1.0)
    return spots


def frames(path, play, rules=None, coverage=None):
    """Every touch of a logged trip: [Frame]. offense and defense: five (x, y), smallest to biggest."""
    head, guards, touches = path.split(".", 2)
    rng = random.Random(path)
    flip = -1 if head[0] == "l" else 1
    screener = None if head[1] == "-" else int(head[1])
    n, guards = len(guards), [int(c) for c in guards]
    where, drawn = [int(c) for c in head[2:2 + n]], head[2 + n:]
    look = drawn[-16:] if len(drawn) in (16, 26) else ""
    formation = _placed(drawn[:len(drawn) - len(look)]) or FORMATIONS[play]
    out = []
    shift = [(rng.gauss(0, 1.8), rng.gauss(0, 1.8)) for _ in range(n)]
    held = None
    for k in range(0, len(touches), 5):
        kind, who, x, y, extra = touches[k:k + 5]
        who, ball = int(who), (float(ord(x) - 64), float(ord(y) - 41))
        if kind == "p" and extra != "-" and held is not None:
            where[held], where[int(extra)] = where[int(extra)], where[held]
        space = float(ord(extra) - 41) if kind == "x" else None
        step = k // 5
        offense = []
        for i in range(n):
            fx, fy = formation[where[i]]
            px, py = flip * fx + shift[i][0], fy + shift[i][1]
            if i == screener and i != who and step >= 1:  # after the screen he rolls
                px, py = _toward((px, py), RIM, min(18.0, 7.0 * step))
            offense.append(_clip(px + rng.gauss(0, 1.0), py + rng.gauss(0, 1.0)))
        offense[who] = ball
        spots = (_drawn_defense(look, step, offense, ball, who, guards, space) if look and all(g < n for g in guards) else
                 _defense(rules, coverage, step, offense, ball, who, guards, screener, space))
        defense = [_clip(a + rng.gauss(0, .7), b + rng.gauss(0, .7)) for a, b in spots]
        out.append(Frame(kind, who, ball, offense, defense, space, kind == "t" and extra == "1"))
        held = who
    return out


AREAS = ("At the rim", "Paint", "Left corner", "Right corner", "Left wing", "Right wing", "Top", "Mid-range")


def area(x, y):
    """The name of a place. Left and right as the court is drawn, with the rim at the bottom."""
    far = math.hypot(x, y)
    if far <= 4.5:
        return "At the rim"
    if abs(x) <= 8 and y <= 14:
        return "Paint"
    if abs(x) >= 19 and y <= 9:
        return "Left corner" if x < 0 else "Right corner"
    if far >= 20 or y >= 22:
        return "Top" if abs(x) <= 9 else "Left wing" if x < 0 else "Right wing"
    return "Mid-range"
