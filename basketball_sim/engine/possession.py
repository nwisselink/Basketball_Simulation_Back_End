import random
from bisect import bisect
from itertools import accumulate


class Unit:
    """Five players on the floor, with the totals and weights every possession asks for."""

    def __init__(self, players):
        self.players = list(players)
        self.others = {p: [q for q in self.players if q is not p] for p in self.players}

        def total(key):
            return sum(p.ratings[key] for p in self.players)

        self.perimeter, self.interior = total("perimeter_defense") / 5, total("interior_defense") / 5
        self.rebounding = total("rebounding")
        self.shots = [p.ratings["shooting"] + p.ratings["finishing"] for p in self.players]
        self.by_handling = list(accumulate(p.ratings["ball_handling"] for p in self.players))
        self.by_shots = list(accumulate(self.shots))
        self.by_rebounding = list(accumulate(max(1, p.ratings["rebounding"]) for p in self.players))

    def pick(self, rng, sums):
        """One of them. sums: running totals of their weights. The same as rng.choices, with the same random number."""
        return self.players[bisect(sums, rng.random() * (sums[-1] + 0.0), 0, len(sums) - 1)]


def unit(lineup, known):
    """known: {players: Unit}, the ones that were made before. Only good as long as nobody's ratings change."""
    key = tuple(getattr(lineup, "players", lineup))
    found = known.get(key)
    if found is None:
        found = known[key] = Unit(key)
    return found


class Possession:

    def __init__(self, offense_lineup, defense_lineup, seed=None, rng=None,
                 shot_clock=30, base_turnover=0.08, def_reb_weight=1.0,
                 shot_bonus=0.0, three_point_mult=1.0, two_bonus=0.0, three_bonus=0.0,
                 go_to=None, go_to_weight=1.0, go_to_bonus=0.0, units=None):
        """
        offense_lineup / defense_lineup: a Lineup or a plain list of players.
        rng: share one random.Random across possessions (much faster than seeding each).
        shot_clock: seconds on the clock (30 NCAA, 20 after an offensive rebound).
        def_reb_weight: >1 gives the defense its natural rebounding edge.
        shot_bonus: added to make probability (home court).
        three_point_mult: scales how often the offense shoots threes (coach strategy).
        two_bonus / three_bonus: added to make probability for that kind of shot (tactics).
        go_to: player id who shoots go_to_weight times as often, at go_to_bonus make probability.
        units: a dict to remember lineups in, to share across the possessions of a game (see unit).
        The game engine passes the tuned values from sim_settings.json.
        """
        units = {} if units is None else units
        self.offense, self.defense = unit(offense_lineup, units), unit(defense_lineup, units)
        self.rng = rng or random.Random(seed)

        self.shot_clock = shot_clock
        self.base_turnover = base_turnover
        self.def_reb_weight = def_reb_weight
        self.shot_bonus = shot_bonus
        self.three_point_mult = three_point_mult
        self.type_bonus = {2: two_bonus, 3: three_bonus}
        self.go_to = go_to
        self.go_to_weight = go_to_weight
        self.go_to_bonus = go_to_bonus

    # =====================================================
    # MAIN ENTRY
    # =====================================================

    def run(self):

        ball_handler = self._choose_ball_handler()

        # Simulate passing
        ball_handler = self._simulate_passing(ball_handler)

        # Turnover before shot?
        turnover = self._turnover_check(ball_handler)
        if turnover:
            return turnover

        # Shot attempt
        shooter = self._choose_shooter()
        shot_type = self._choose_shot_type(shooter)

        distance = self._generate_shot_distance(shot_type)

        made = self._shot_result(shooter, shot_type, distance)

        if made:
            return self._made_shot_result(shooter, shot_type, distance)
        else:
            return self._missed_shot_result(shooter, shot_type, distance)

    # =====================================================
    # BALL MOVEMENT
    # =====================================================

    def _choose_ball_handler(self):
        return self.offense.pick(self.rng, self.offense.by_handling)

    def _simulate_passing(self, current_handler):

        num_passes = self.rng.randint(0, 3)

        for _ in range(num_passes):

            if self.shot_clock <= 5 or len(self.offense.players) < 2:
                break

            current_handler = self.rng.choice(self.offense.others[current_handler])
            self.shot_clock -= self.rng.randint(2, 5)

        return current_handler

    # =====================================================
    # TURNOVERS
    # =====================================================

    def _turnover_check(self, ball_handler):

        base_turnover = self.base_turnover
        skill_factor = ball_handler.ratings["ball_handling"] / 100
        adjusted = base_turnover * (1 - skill_factor)

        if self.rng.random() < adjusted:

            live_ball = self.rng.random() < 0.6

            return {
                "type": "turnover_live" if live_ball else "turnover_dead",
                "player": ball_handler,
                "shot_clock_remaining": self.shot_clock
            }

        return None

    # =====================================================
    # SHOT SELECTION
    # =====================================================

    def _choose_shooter(self):
        five = self.offense
        if self.go_to is None:
            return five.pick(self.rng, five.by_shots)
        return five.pick(self.rng, list(accumulate(
            w * self.go_to_weight if p.id == self.go_to else w for w, p in zip(five.shots, five.players))))

    def _choose_shot_type(self, shooter):

        three_bias = shooter.ratings["shooting"] / 100

        if self.rng.random() < three_bias * 0.5 * self.three_point_mult:
            return 3
        return 2

    # =====================================================
    # SHOT DISTANCE
    # =====================================================

    def _generate_shot_distance(self, shot_type):

        if shot_type == 2:
            roll = self.rng.random()

            if roll < 0.4:
                return round(self.rng.uniform(0, 4), 1)
            elif roll < 0.75:
                return round(self.rng.uniform(5, 14), 1)
            else:
                return round(self.rng.uniform(15, 22), 1)

        else:
            if self.rng.random() < 0.85:
                return round(self.rng.uniform(22, 27), 1)
            else:
                return round(self.rng.uniform(27, 32), 1)

    # =====================================================
    # SHOT RESULT
    # =====================================================

    def _shot_result(self, shooter, shot_type, distance):

        if shot_type == 3:
            offense_skill = shooter.ratings["shooting"]
            defense_skill = self.defense.perimeter
            base = 0.35
        else:
            offense_skill = shooter.ratings["finishing"]
            defense_skill = self.defense.interior
            base = 0.50 if distance <= 4 else 0.42

        distance_penalty = (distance / 30) * 0.08

        advantage = (offense_skill - defense_skill) / 100
        make_prob = base + advantage - distance_penalty + self.shot_bonus + self.type_bonus[shot_type]
        if self.go_to is not None and shooter.id == self.go_to:
            make_prob += self.go_to_bonus

        make_prob = max(0.05, min(0.75, make_prob))

        return self.rng.random() < make_prob

    # =====================================================
    # MADE SHOT
    # =====================================================

    def _made_shot_result(self, shooter, shot_type, distance):

        # Possible foul?
        foul_chance = 0.08

        if self.rng.random() < foul_chance:
            ft_shots = 1  # and-one
            return {
                "type": "free_throws",
                "shooter": shooter,
                "shots": ft_shots,
                "value": shot_type,
                "distance": distance,
                "shot_clock_remaining": self.shot_clock
            }

        return {
            "type": f"{shot_type}pt_make",
            "shooter": shooter,
            "points": shot_type,
            "distance": distance,
            "shot_clock_remaining": self.shot_clock
        }

    # =====================================================
    # MISSED SHOT + REBOUND
    # =====================================================

    def _missed_shot_result(self, shooter, shot_type, distance):

        offense_reb = self.offense.rebounding
        defense_reb = self.defense.rebounding * self.def_reb_weight

        rebound_prob = offense_reb / (offense_reb + defense_reb)

        if self.rng.random() < rebound_prob:
            rebound_type = "off_rebound"
            group = self.offense
        else:
            rebound_type = "def_rebound"
            group = self.defense

        rebounder = group.pick(self.rng, group.by_rebounding)

        return {
            "type": f"{shot_type}pt_miss_{rebound_type}",
            "shooter": shooter,
            "shot_type": shot_type,
            "rebounder": rebounder,
            "distance": distance,
            "shot_clock_remaining": self.shot_clock
        }