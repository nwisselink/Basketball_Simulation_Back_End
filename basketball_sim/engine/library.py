"""Ready-made plays and defenses, to use as they are or to start from (designs.py, looks.py).

Plays are grouped by the system they come from, so a team that runs Horns finds its Horns sets together. The assistants
pick from here too (simulation/coaching/playcalling.py).
"""
from functools import lru_cache

from basketball_sim.engine import designs, looks

# Where the five start. The first one has the ball, the others go from smallest to biggest
HORNS = [[0, 27], [22, 2], [-22, 2], [-7, 17], [7, 17]]
HIGH = [[0, 27], [21, 14], [-21, 14], [-22, 1], [6, 20]]
SPREAD = [[0, 27], [20, 16], [-20, 16], [-22, 1], [22, 1]]
SPAIN = [[0, 28], [2, 14], [22, 6], [-22, 6], [5, 23]]
TRIANGLE = [[15, 21], [22, 3], [-8, 24], [-12, 13], [10, 5]]
ISO = [[9, 24], [-6, 25], [-21, 14], [-22, 1], [-6, 6]]
POST = [[16, 19], [0, 25], [-19, 16], [-22, 1], [8, 5]]
GAPS = [[0, 26], [19, 17], [-19, 17], [-22, 1], [9, 5]]


def _pass(to): return {"do": "pass", "to": to - 1}  # noqa: E704
def _hand(to): return {"do": "handoff", "to": to - 1}  # noqa: E704
def _pick(by, then): return {"do": "pick", "by": by - 1, "then": then}  # noqa: E704
def _cut(by, *at): return {"do": "cut", "by": by - 1, "at": list(at)}  # noqa: E704
def _post(by): return {"do": "post", "by": by - 1}  # noqa: E704
def _screen(by, who, at, then="stay"): return {"do": "screen", "by": by - 1, "for": who - 1, "at": list(at), "then": then}  # noqa: E704


DRIVE = {"do": "drive"}
RIM = (1, 1.5)

_PLAYS = {
    "Horns": [
        ("Horns roll", "Two bigs at the elbows. One screens and rolls, the other steps out.", HORNS, 1, [_pick(5, "roll"), _cut(4, -9, 24)]),
        ("Horns pop", "The same start, but the screener steps out for the three.", HORNS, 1, [_pick(4, "pop"), _cut(5, 7.5, 5)]),
        ("Horns read", "The ball handler reads the coverage: roll, pop or slip.", HORNS, None, [_pick(5, "read"), _cut(4, -9, 24)]),
        ("Horns flare", "Into the elbow, then a flare screen for the man who passed.", HORNS, 2, [_pass(4), _screen(5, 1, (18, 18), "slip"), _pass(1)]),
        ("Horns backdoor", "Into the elbow, and the corner cuts behind his man.", HORNS, 2, [_pass(5), _cut(2, 1.5, 1.5), _cut(1, 19, 16)]),
        ("Horns handoff", "Into the elbow for a handoff to the shooter out of the corner.", HORNS, 2, [_pass(4), _hand(3), _cut(1, 18, 17)]),
        ("Horns down", "A down screen brings the shooter out of the corner.", HORNS, 1, [_screen(5, 2, (18, 17), "slip"), _cut(4, -9, 24), _pass(2)]),
    ],
    "High pick and roll": [
        ("Pick and slip", "The big leaves before he sets the screen. For teams that switch or blitz.", HIGH, 1, [_pick(5, "slip"), _cut(2, 22, 2)]),
        ("Pick and pop", "The big steps out. For a big who can shoot.", HIGH, 1, [_pick(5, "pop"), _cut(2, 22, 2)]),
        ("Read the pick", "Roll, pop or slip, whatever they give you.", [[0, 27], [20, 15], [-20, 15], [-22, 1], [6, 20]], None, [_pick(5, "read"), _cut(3, -10, 24)]),
        ("Empty corner", "Nobody on the side of the screen, so nobody can help on the roll.", [[10, 25], [-4, 26], [-21, 14], [-22, 1], [15, 18]], 1,
         [_pick(5, "roll"), _cut(2, -8, 25)]),
        ("Two picks", "A second screener pops while the first one rolls.", [[0, 28], [21, 8], [-22, 2], [-8, 20], [7, 21]], None,
         [_pick(5, "roll"), _pick(4, "pop")]),
        ("Pick and kick", "Off the screen, into the lane, and out to the corner.", HIGH, None, [_pick(5, "roll"), DRIVE, _pass(4)]),
    ],
    "Spanish pick and roll": [
        ("Spain roll", "A guard screens the big's man as he rolls, then pops out.", SPAIN, 1, [_pick(5, "roll"), _screen(2, 5, (0, 2), "pop")]),
        ("Spain pop", "The guard behind the screen is the first look.", SPAIN, 2, [_pick(5, "roll"), _screen(2, 5, (0, 2), "pop"), _pass(2)]),
        ("Spain slip", "It starts like Spain, but the big is gone before the screen.", SPAIN, 1, [_pick(5, "slip"), _cut(2, -13, 22)]),
        ("Spain leak", "The back screener leaks to the corner while they sort it out.", [[0, 28], [2, 14], [20, 16], [-22, 6], [5, 23]], None,
         [_pick(5, "read"), _cut(2, 22, 1)]),
    ],
    "Motion": [
        ("Backdoor", "The wing cuts behind his man when they play the passing lane.", [[0, 27], [20, 16], [-20, 16], [-22, 1], [7, 19]], 2,
         [_pass(5), _cut(2, 1.5, 1.5), _cut(1, 18, 17)]),
        ("Pin down", "A big frees a shooter on the wing, and slips when they switch.", [[0, 27], [20, 2], [-20, 15], [-22, 1], [13, 11]], 1,
         [_screen(5, 2, (17, 18), "slip"), _pass(2)]),
        ("Handoff", "A big hands it to the wing on the move.", [[-3, 27], [20, 14], [-21, 14], [-22, 1], [9, 21]], 2, [_pass(5), _hand(2), _cut(1, -12, 23)]),
        ("Give and go", "Pass and cut to the rim. The others fill the spots.", SPREAD, None, [_pass(2), _cut(1, *RIM), _cut(3, -2, 26)]),
        ("Flare and slip", "Away from the ball: a flare for the shooter, a slip for the big.", SPREAD, None, [_pass(3), _screen(5, 1, (9, 25), "slip"), _pass(1)]),
        ("Five out", "Swing it, cut through, attack the closeout.", SPREAD, None, [_pass(2), _cut(1, -9, 25), _cut(4, *RIM), _pass(5), DRIVE]),
    ],
    "Triangle": [
        ("Triangle post", "The ball goes into the post, with the corner and the wing around it.", TRIANGLE, 2, [_pass(5), _post(5), _cut(4, -18, 14)]),
        ("Triangle split", "Two guards split around the post.", TRIANGLE, 2, [_pass(5), _screen(1, 2, (19, 15)), _pass(2)]),
        ("Pinch post", "Into the weak-side elbow for a handoff.", TRIANGLE, 2, [_pass(4), _hand(3), _cut(1, 19, 15)]),
        ("Triangle backdoor", "They crowd the pass to the wing, so he goes behind.", TRIANGLE, 2, [_pass(4), _cut(3, -1.5, 1.5), _cut(1, 2, 25)]),
        ("Triangle corner", "Down to the corner, and a feed to the post from there.", TRIANGLE, None, [_pass(2), _post(5), _cut(1, 2, 25), _cut(4, -18, 16)]),
    ],
    "Isolation": [
        ("Clear out", "Everybody leaves one side to your best scorer.", ISO, 1, [DRIVE, _cut(5, -10, 5)]),
        ("Drive and kick", "One on one, and out to a shooter when they help.", ISO, None, [DRIVE, _pass(2)]),
        ("Empty the wing", "A cutter takes his man away, then it's one on one.", [[12, 23], [21, 9], [-6, 25], [-21, 12], [-7, 4]], 2, [_cut(2, -21, 1), DRIVE]),
        ("Iso off a switch", "A screen to get the matchup you want, then attack it.", [[8, 26], [-4, 26], [-21, 14], [-22, 1], [13, 19]], 2, [_pick(5, "pop"), DRIVE]),
    ],
    "Post up": [
        ("Post entry", "Feed the big on the block and space the floor.", POST, 2, [_pass(5), _post(5), _cut(1, 21, 4)]),
        ("Cross screen", "A guard frees the big across the lane.", [[14, 22], [7, 5], [-2, 26], [-21, 14], [-8, 5]], 3, [_screen(2, 5, (7, 4), "pop"), _pass(5), _post(5)]),
        ("High-low", "From the elbow down to the block.", [[0, 27], [21, 13], [-21, 13], [-6, 17], [8, 5]], 2, [_pass(4), _post(5), _cut(2, 22, 1)]),
        ("Post split", "Two shooters split when the ball is in the post.", POST, 2, [_pass(5), _screen(1, 2, (20, 14)), _pass(2)]),
        ("Duck in", "Swing it, and the big seals his man in the lane.", [[4, 27], [20, 15], [-18, 18], [-22, 1], [6, 6]], None, [_pass(3), _post(5), _cut(1, 7, 25)]),
    ],
    "Against a zone": [
        ("High post flash", "A big flashes into the hole at the foul line, shooters wait in both corners.", GAPS, None, [_cut(4, 0, 15), _pass(4), _cut(3, -22, 1), _pass(2)]),
        ("Overload", "Four men on one side against three.", GAPS, None, [_pass(2), _cut(1, 7, 25), _cut(4, 22, 1), _pass(4)]),
        ("Skip it", "Draw the zone to one side and throw it over the top.", GAPS, 3, [_pass(2), _cut(1, -8, 25), _cut(3, -20, 13), _pass(3)]),
        ("Gap drive", "Drive between two of them and kick it out.", GAPS, None, [_cut(4, -20, 7.5), DRIVE, _pass(2)]),
    ],
}
PLAYS = [{"about": about, **designs.clean({"name": name, "spots": spots, "steps": steps, "first": None if first is None else first - 1, "set": kind})}
         for kind, plays in _PLAYS.items() for name, about, spots, first, steps in plays]

# Where the defenders stand against five spread out, ball at the top
SHELL = [[0, 22], [12, 15], [-12, 15], [-12, 6], [5, 12]]
TOP_TWO = [[-6, 17], [6, 17], [-12, 6], [12, 6], [0, 4]]

_DEFENSES = {
    "Man to man": [
        ("Man, big drops", "Straight man. The big stays back and protects the rim.", SHELL, "man man man man man", "Normal", "Drop"),
        ("Man, hard hedge", "The big jumps out at the ball handler and gets back.", SHELL, "man man man man man", "Normal", "Hedge"),
        ("Man, go under", "Under every screen. For guards who can't shoot.", SHELL, "man man man man man", "Loose", "Under"),
        ("Switch everything", "Nobody gets open off a screen. Bring players of the same size.", SHELL, "man man man man man", "Normal", "Switch"),
        ("Pack line", "One on the ball, four in the lane. Make them shoot over you.", [[0, 21], [9, 13], [-9, 13], [-9, 6], [4, 9]], "man help help help help", "Normal", "Drop"),
        ("Deny the wings", "No easy pass anywhere. They have to beat you off the dribble.", [[0, 22], [15, 17], [-15, 17], [-13, 6], [4, 13]], "man deny deny man man", "Tight", "Hedge"),
        ("Blitz the ball", "Two on the ball at every screen.", [[0, 22], [12, 15], [-12, 15], [-11, 6], [5, 18]], "man man man man trap", "Tight", "Blitz"),
        ("Run and jump", "A second man jumps the dribble, and everyone rotates.", [[0, 22], [10, 18], [-12, 15], [-11, 6], [5, 12]], "man trap man man man", "Tight", "Switch"),
    ],
    "Zone": [
        ("2-3 base", "Two up top, three along the baseline. Hard inside, soft on the wings.", TOP_TWO, "zone zone zone zone zone", "Normal", "Drop"),
        ("2-3 matchup", "A zone that plays man on whoever comes into your area.", TOP_TWO, "zone zone zone zone zone", "Tight", "Drop"),
        ("3-2", "Three guard the arc, two the lane. For teams that live off the three.", [[0, 21], [14, 14], [-14, 14], [-8, 4], [8, 4]], "zone zone zone zone zone", "Normal", "Drop"),
        ("1-3-1 trap", "Long arms across the middle, and two on the ball. Open in the corners.", [[0, 23], [14, 13], [-14, 13], [0, 13], [0, 3]], "trap zone zone zone zone", "Normal", "Drop"),
        ("2-1-2", "A man in the middle takes away the high post.", [[-7, 19], [7, 19], [-10, 5], [0, 12], [10, 5]], "zone zone zone zone zone", "Normal", "Drop"),
    ],
    "Mixed": [
        ("Box and one", "One man chases their best scorer, four play a box.", [[0, 23], [8, 15], [-8, 15], [-8, 5], [8, 5]], "deny zone zone zone zone", "Normal", "Drop"),
        ("Triangle and two", "Two men chase their two best scorers, three guard the lane.", [[8, 21], [-8, 21], [0, 13], [-8, 5], [8, 5]], "man man zone zone zone", "Normal", "Drop"),
    ],
    "Press": [
        ("Diamond press", "Full court, with traps. Steals and fast breaks, for both teams.", [[0, 33], [14, 28], [-14, 28], [0, 19], [0, 7]], "trap trap man man man", "Tight", "Switch", True),
        ("2-2-1 press", "Slows them down on the way up, then falls back into a zone.", [[-8, 31], [8, 31], [-9, 19], [9, 19], [0, 6]], "zone zone zone zone zone", "Normal", "Drop", True),
        ("Full-court man", "Pick them up at their baseline and never let up.", [[0, 32], [14, 24], [-14, 24], [-9, 13], [2, 9]], "man man man man man", "Tight", "Switch like sizes", True),
    ],
}
DEFENSES = [{"about": about, "group": group, **looks.clean({"name": name, "spots": spots, "jobs": jobs.split(), "ball": ball, "pick": pick, "press": bool(press)})}
            for group, rows in _DEFENSES.items() for name, about, spots, jobs, ball, pick, *press in rows]


NAMES = frozenset(p["name"] for p in PLAYS)


GUARDS = frozenset(d["name"] for d in DEFENSES)


def play(name):
    return next({k: v for k, v in p.items() if k != "about"} for p in PLAYS if p["name"] == name)


@lru_cache(maxsize=None)
def built(name):
    """A play as the engines run it (designs.build). Shared by every game, so don't change it."""
    return designs.build(play(name))


@lru_cache(maxsize=None)
def report(name):
    return designs.report(play(name))


@lru_cache(maxsize=None)
def guard(name):
    """A defense as the engines run it (looks.build), shared like built()."""
    return looks.build(defense(name))


def defense(name):
    return next({k: v for k, v in d.items() if k not in ("about", "group")} for d in DEFENSES if d["name"] == name)
