import random


class Possession:

    def __init__(self, offense_lineup, defense_lineup, seed=None, rng=None,
                 shot_clock=30, base_turnover=0.08, def_reb_weight=1.0,
                 shot_bonus=0.0, three_point_mult=1.0, two_bonus=0.0, three_bonus=0.0,
                 go_to=None, go_to_weight=1.0, go_to_bonus=0.0):
        """
        offense_lineup / defense_lineup: a Lineup or a plain list of players.
        rng: share one random.Random across possessions (much faster than seeding each).
        shot_clock: seconds on the clock (30 NCAA, 20 after an offensive rebound).
        def_reb_weight: >1 gives the defense its natural rebounding edge.
        shot_bonus: added to make probability (home court).
        three_point_mult: scales how often the offense shoots threes (coach strategy).
        two_bonus / three_bonus: added to make probability for that kind of shot (tactics).
        go_to: player id who shoots go_to_weight times as often, at go_to_bonus make probability.
        The game engine passes the tuned values from sim_settings.json.
        """
        self.offense = list(getattr(offense_lineup, "players", offense_lineup))
        self.defense = list(getattr(defense_lineup, "players", defense_lineup))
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
        self.passes = []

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
        weights = [p.ratings["ball_handling"] for p in self.offense]
        return self.rng.choices(self.offense, weights=weights)[0]

    def _simulate_passing(self, current_handler):

        num_passes = self.rng.randint(0, 3)

        for _ in range(num_passes):

            if self.shot_clock <= 5 or len(self.offense) < 2:
                break

            teammate = self.rng.choice(
                [p for p in self.offense if p != current_handler]
            )

            self.passes.append((current_handler.name, teammate.name))
            current_handler = teammate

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
                "passes": self.passes,
                "shot_clock_remaining": self.shot_clock
            }

        return None

    # =====================================================
    # SHOT SELECTION
    # =====================================================

    def _choose_shooter(self):
        weights = [
            p.ratings["shooting"] + p.ratings["finishing"]
            for p in self.offense
        ]
        if self.go_to is not None:
            weights = [w * self.go_to_weight if p.id == self.go_to else w for w, p in zip(weights, self.offense)]
        return self.rng.choices(self.offense, weights=weights)[0]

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
            defense_skill = sum(
                p.ratings["perimeter_defense"] for p in self.defense
            ) / 5
            base = 0.35
        else:
            offense_skill = shooter.ratings["finishing"]
            defense_skill = sum(
                p.ratings["interior_defense"] for p in self.defense
            ) / 5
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
                "passes": self.passes,
                "shot_clock_remaining": self.shot_clock
            }

        return {
            "type": f"{shot_type}pt_make",
            "shooter": shooter,
            "points": shot_type,
            "distance": distance,
            "passes": self.passes,
            "shot_clock_remaining": self.shot_clock
        }

    # =====================================================
    # MISSED SHOT + REBOUND
    # =====================================================

    def _missed_shot_result(self, shooter, shot_type, distance):

        offense_reb = sum(p.ratings["rebounding"] for p in self.offense)
        defense_reb = sum(p.ratings["rebounding"] for p in self.defense) * self.def_reb_weight

        rebound_prob = offense_reb / (offense_reb + defense_reb)

        if self.rng.random() < rebound_prob:
            rebound_type = "off_rebound"
            group = self.offense
        else:
            rebound_type = "def_rebound"
            group = self.defense

        rebounder = self.rng.choices(
            group, weights=[max(1, p.ratings["rebounding"]) for p in group]
        )[0]

        return {
            "type": f"{shot_type}pt_miss_{rebound_type}",
            "shooter": shooter,
            "shot_type": shot_type,
            "rebounder": rebounder,
            "distance": distance,
            "passes": self.passes,
            "shot_clock_remaining": self.shot_clock
        }