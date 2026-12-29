"""The advanced engine: the intermediate one (intermediate.py), played pass by pass.

Every pass goes from one player to another in a place on the floor (floor.py):

    passes      one at a time: keep it moving or finish, to whom and where. How long they go on
                depends on the play and the defense
    turnover    a risk on every touch and pass: longer passes, passes inside, pressure, and the
                player with the ball
    shooter     whoever ends up with it; the last pass finds him where he shoots
    assist      the man who threw that pass

Tracked games also keep the ball's path, which the Analytics Lab draws maps from.
"""
import math
from functools import lru_cache

from basketball_sim.engine.boxscore import draw
from basketball_sim.engine.floor import BLOCK, REACH, Ball
from basketball_sim.engine.looks import shape
from basketball_sim.engine.intermediate import HANDLER, RATING, IntermediateGame

SELF_MADE = ("drive", "pullup", "putback")  # everything else starts with a pass to the shooter
INSIDE = ("roll", "cut", "post")
DRAWN_RISK = 1.2  # a play the coach drew often ends before its last pass, so each one risks a bit more
START_RISK = 1.5  # bringing it up and starting the play, in passes


@lru_cache(maxsize=None)
def moving(mean):
    """Chance of one more pass after 0, 1, 2... so that they average `mean`."""
    odds = [math.exp(-mean)]
    for k in range(1, 40):
        odds.append(odds[-1] * mean / k)
    left, out = 1.0, []
    for p in odds[:9]:
        out.append(max(0.0, 1 - p / left))
        left -= p
    return (*out, 0.0)


class AdvancedGame(IntermediateGame):
    model = "advanced"
    trim = {"Motion": -.03, "Triangle": .01, "Isolation": .05, "Blitz": -.03, "drawn": -.06}  # so no choice is simply the best here either
    care = .92 / .94  # turnovers compared with the intermediate engine, for the same average
    _board = None  # the last rebound: (player, where)

    def _develop(self, t):
        rng, handler = self.rng, t.handler
        t.risk = t.chance * self.care / (START_RISK + t.usual)  # what one pass risks
        # The ball starts with the handler, or with whoever got the rebound
        start, at = handler, None
        if t.second and self._board and self._board[0] in t.off.players:
            start, at = self._board
        ball = t.ball = Ball(rng, t.off, t.name, start, t.screener, at, t.guards, t.play["form"] if t.slots else None,
                           self._shape(t) if t.look and self.track else "")
        if self.track:
            ball.record(t.dfn.players)

        # Move it, pass by pass, until somebody has something
        if self._lost(t, start, START_RISK, False):
            return self._give_away(t, start)
        if t.slots:
            t.risk *= DRAWN_RISK
            return self._run_design(t)
        fed = sum(w for a, w in zip(t.actions, t.weights) if a not in SELF_MADE) / sum(t.weights)
        go_on = moving(round(max(.1, t.usual - fed), 2))
        while rng.random() < go_on[ball.passes]:
            player = ball.receiver(t.starts)
            if player is None:
                break
            gone = self._send(t, player, swing=True)
            if gone:
                return gone

        # Who finishes, and how
        action = t.action = draw(rng, t.actions, t.weights)
        holder = ball.holder
        t.shooter = start if action == "putback" else self._finisher(t, holder)
        if action in ("drive", "pullup") and holder is not handler:  # attack from here, or give it back to the man who runs the play
            mine, his = (HANDLER[t.off.spots[t.off.players.index(p)]] * max(5.0, p.ratings["ball_handling"] - 20) ** 2
                         * (t.starts or {}).get(p.id, 1.0) for p in (holder, handler))
            if rng.random() >= .8 * mine / (.8 * mine + his):
                t.shooter = handler
        if t.shooter is holder and action in ("roll", "pop") and holder is not handler:  # he needs it back first
            return self._send(t, handler)
        return None

    def _shape(self, t):
        known = self.quick.get(("shape", t.guarded))
        if known is None:
            known = self.quick["shape", t.guarded] = shape(t.look)
        return known

    def _run_design(self, t):
        """A play the coach drew, step by step up to the shot they take from it."""
        ball, slots, flip = t.ball, t.slots, t.ball.flip
        t.flip = flip
        action = t.action = draw(self.rng, t.actions, t.weights)
        t.shooter = self._finisher(t, None)
        last = t.play["plan"][action, slots.index(t.shooter)]["step"]
        for n, step in enumerate(t.play["steps"][:last + 1]):
            if step["do"] in ("pass", "handoff"):
                to = slots[step["to"]]
                if to is ball.holder or n == last and to is t.shooter and action not in SELF_MADE:
                    continue  # that is the pass he shoots from
                gone = self._send(t, to, (ball.x + flip, ball.y) if step["do"] == "handoff" else None)
                if gone:
                    return gone
            elif "at" in step:
                ball.moved[slots[step["for"] if step["do"] == "screen" else step["by"]]] = step["at"]
        if action in SELF_MADE and t.shooter is not ball.holder:
            return self._send(t, t.shooter)
        return None

    def _lost(self, t, player, weight, passing):
        """Does this touch end in a turnover? weight: how risky it is, in ordinary passes."""
        r, stopper = player.ratings, t.guards.get(player) or t.dfn.players[0]
        care = (.45 * r["ball_handling"] + .55 * r["passing"] if passing
                else .8 * r["ball_handling"] + .2 * t.off.passing)
        pressure = .3 * (.5 * stopper.ratings["perimeter_defense"] + .5 * t.dfn.speed - RATING)
        risk = t.risk * weight * (1 - (care - pressure) / 100) * (1 + .3 * max(0.0, player.fatigue))
        if player in t.eyes:
            risk *= t.eyes[player].get("turnover", 1.0)
        return self.rng.random() < risk

    def _give_away(self, t, near, target=None):
        """The man with the ball loses it. near: whose defender gets there. target: where a pass was going."""
        t.ball.lose(target)
        t.passes = t.ball.passes
        return self._describe(t, self._turnover(t.ball.holder, t.guards.get(near) or self.rng.choice(t.dfn.players)))

    def _send(self, t, player, at=None, inside=False, swing=False):
        """Pass it to a player in a place. Returns the turnover if it doesn't get there."""
        x, y, feet = t.ball.throw(player, at)
        if self._lost(t, t.ball.holder, (.55 + .45 * feet / REACH) * (1.25 if inside else 1.0), True):
            return self._give_away(t, player, (x, y))
        t.ball.catch(player, x, y, feet, swing)
        return None

    def _feed(self, t, x, y):
        ball, action, shooter, gone = t.ball, t.action, t.shooter, None
        side = ball.x if shooter is ball.holder else ball.spot(shooter)[0]
        if not t.placed and abs(side) > 5 and self.rng.random() < (.65 if action in SELF_MADE else .85):
            x = math.copysign(x, side)  # mostly from the side he is on
        if shooter is not ball.holder:  # the pass that finds him
            if action in ("spot", "pop"):
                place = (x, y)
            elif action == "post":
                place = (math.copysign(BLOCK[0], x), BLOCK[1])
            elif action in INSIDE:
                place = (.9 * x, y + (6 if action == "roll" else 2))
            else:
                place = None
            gone = self._send(t, shooter, place, inside=action in INSIDE)
        t.passes, t.passer = ball.passes, ball.passer
        return gone, x

    def _movement(self, t):
        space = super()._movement(t)
        if t.action in ("spot", "pop"):  # a longer pass makes for a longer closeout
            space += .02 * (min(t.ball.length, 35.0) - REACH)
        return space

    def _shot(self, t, x, y, feet):
        t.ball.shoot(x, y, feet)

    def _assist(self, t, rate):
        return t.passer if t.passer and self.rng.random() < rate / .50 else None

    def _rebound(self, *args):
        result, rng = super()._rebound(*args), self.rng
        self._board = (result["rebounder"], (rng.gauss(0, 5), abs(rng.gauss(0, 5)) + 1))
        return result

    # -------------------
    # The ball's path, for the log
    # -------------------
    def _detail(self, t, shot):
        return {**super()._detail(t, shot), "path": t.ball.text()}

    def _log_play(self, result):
        path = result["detail"].pop("path")
        super()._log_play(result)
        self._current["detail"].setdefault("paths", []).append(path)
