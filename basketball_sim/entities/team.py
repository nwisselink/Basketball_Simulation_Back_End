class Team:

    TOTAL_GAME_MINUTES = 200  # 40 minutes * 5 players
    FOUL_LIMIT = 5
    ROSTER_SIZE = 13
    staff_calls = None  # {play in engine/library.py: how often}: what the assistants of a computer team call
    staff_looks = None  # the same for its defenses
    center_within = None  # see __init__; here too for teams in older saves
    manual_subs = False  # live games: a coach makes the substitutions; only foul-outs are replaced

    def __init__(self, name, roster, total_minutes=None, foul_limit=None,
                 minutes_template=None, team_id=None, coach=None, roster_size=None,
                 minutes_override=None, starters=None, center_within=None):
        """
        roster: list of Player.
        minutes_template: minutes per roster slot, best player first (e.g. a 9-man
        rotation). None splits minutes by OVR share.
        minutes_override: {player id: minutes} set by a user; scaled to total_minutes.
        starters: up to 5 player ids to start games (default: the top 5 by minutes).
        center_within: without a center among the five best, the best one starts for the fifth if he is at most this
        many rating points worse. None: never. Only while minutes and starters are automatic.
        """
        self.name = name
        self.id = team_id or name
        self.roster_size = roster_size or self.ROSTER_SIZE
        self.total_minutes = total_minutes or self.TOTAL_GAME_MINUTES
        self.foul_limit = foul_limit or self.FOUL_LIMIT
        self.minutes_template = minutes_template
        self.coach = coach or {}
        self.roster = list(roster)
        self.minutes_override = dict(minutes_override or {})
        self.starters = list(starters or [])
        self.center_within = center_within

        self.allocate_minutes()

        # Runtime game tracking
        self.active_lineup = []
        self.reset_for_game()

    # ---------------------------
    # GAME STATE INIT
    # ---------------------------

    def reset_for_game(self):
        for p in self.roster:
            p.fatigue = 0
            p.fouls = 0
            p.flagrants = 0
            p.ejected = False
            p.minutes_played = 0

        self.set_initial_lineup()

    def starting_five(self):
        """Who starts a game: the chosen starters, filled up with the players who get the most minutes."""
        by_minutes = sorted(self.roster, key=lambda p: p.minutes, reverse=True)
        chosen = [p for p in self.roster if p.id in self.starters][:5]
        return chosen + [p for p in by_minutes if p not in chosen][:5 - len(chosen)]

    def set_initial_lineup(self):
        self.active_lineup = self.starting_five()

    def set_rotation(self, minutes_override=None, starters=None):
        """User control: custom minutes and/or starters. Pass None to go back to automatic."""
        self.minutes_override = dict(minutes_override or {})
        self.starters = list(starters or [])
        self.allocate_minutes()
        self.set_initial_lineup()

    # ---------------------------
    # LINEUP ACCESS
    # ---------------------------

    def is_out(self, player):
        """Fouled out or ejected."""
        return player.ejected or player.fouls >= self.foul_limit

    def get_lineup(self):
        return self.active_lineup

    # ---------------------------
    # ROTATION LOGIC
    # ---------------------------

    def substitute(self):
        """
        Sub players if:
        - Fouled out
        - Too fatigued
        - Played allocated minutes
        Only takes a player out when someone can come in, so the lineup
        stays at 5 unless fewer than 5 players are still eligible.
        """

        limit = self.foul_limit
        for player in self.active_lineup:
            if player.fouls >= limit or player.ejected or player.fatigue > 0.8 or player.minutes_played >= player.minutes:
                break
        else:  # nobody has to come out, as on most possessions
            if len(self.active_lineup) >= 5:
                return

        bench_empty = False  # once nobody can come in, nobody can for the others either
        for player in self.active_lineup[:]:
            fouled_out = self.is_out(player)
            if (
                fouled_out
                or player.fatigue > 0.8
                or player.minutes_played >= player.minutes
            ):
                replacement = None if bench_empty else self._best_available_player()
                bench_empty = replacement is None

                if replacement is None and fouled_out:
                    replacement = self._emergency_player()

                if replacement is not None or fouled_out:
                    self.active_lineup.remove(player)
                if replacement is not None:
                    self.active_lineup.append(replacement)

        # Refill if a foul-out left the lineup short
        while len(self.active_lineup) < 5:
            replacement = self._best_available_player() or self._emergency_player()
            if replacement is None:
                break
            self.active_lineup.append(replacement)

    def rotate(self, minutes_gone, close_game):
        """Substitutions for a live game: spread each player's minutes over the whole game
        instead of using them up early, and finish a close game with the best five."""
        self._replace_fouled_out()
        if self.manual_subs:
            return
        able = [p for p in self.roster if not self.is_out(p)]
        if close_game:
            closers = sorted(able, key=lambda p: (-p.minutes, -p.ovr))[:5]
            if len(closers) == 5:
                self.active_lineup = closers
            return
        share = min(1.0, minutes_gone * 5 / self.total_minutes)

        def owed(p):  # minutes behind schedule
            return p.minutes * share - p.minutes_played

        while True:
            bench = [p for p in able if p not in self.active_lineup]
            if not bench or not self.active_lineup:
                return
            out, come_in = min(self.active_lineup, key=owed), max(bench, key=owed)
            if owed(out) > -1 or owed(come_in) < 1:
                return
            self.active_lineup[self.active_lineup.index(out)] = come_in

    def _replace_fouled_out(self):
        for p in self.active_lineup[:]:
            if self.is_out(p):
                replacement = self._best_available_player() or self._emergency_player()
                self.active_lineup.remove(p)
                if replacement:
                    self.active_lineup.append(replacement)

    def set_lineup(self, player_ids):
        """Put these five on the floor (live coaching)."""
        by_id = {p.id: p for p in self.roster}
        five = [by_id[i] for i in dict.fromkeys(player_ids) if i in by_id]
        if len(five) != 5 or len(player_ids) != 5:
            raise ValueError("Pick exactly five players.")
        out = [p.name for p in five if self.is_out(p)]
        if out:
            raise ValueError(f"Out of the game: {'; '.join(out)}")
        self.active_lineup = five

    def _best_available_player(self):
        bench = [
            p for p in self.roster
            if p not in self.active_lineup
            and not self.is_out(p)
            and p.minutes_played < p.minutes
        ]

        if not bench:
            return None

        return max(bench, key=lambda p: p.ovr)

    def _emergency_player(self):
        """Anyone not fouled out, least tired first, ignoring minute targets."""
        bench = [
            p for p in self.roster
            if p not in self.active_lineup and not self.is_out(p)
        ]
        if not bench:
            return None
        return min(bench, key=lambda p: (p.fatigue, -p.ovr))

    # ---------------------------
    # UPDATE MINUTES + FATIGUE
    # ---------------------------

    def update_game_progress(self, possession_length_seconds=30,
                             fatigue_on=0.01, recovery_off=0.02):
        """
        Called each possession.
        """
        minutes_added = possession_length_seconds / 60

        lineup = self.active_lineup
        for p in lineup:
            p.minutes_played += minutes_added
            p.fatigue += fatigue_on

        # Bench recovery
        for p in self.roster:
            if p not in lineup:
                rested = p.fatigue - recovery_off
                p.fatigue = rested if rested > 0 else 0

    # ---------------------------
    # ROSTER CHANGES
    # ---------------------------

    def add_player(self, player):
        if len(self.roster) >= self.roster_size:
            print("Roster full.")
            return

        self.roster.append(player)
        self.allocate_minutes()

    def drop_player(self, player_name):
        for player in self.roster:
            if player.name == player_name:
                self.roster.remove(player)
                self.allocate_minutes()
                return

    # ---------------------------
    # MINUTES ALLOCATION
    # ---------------------------

    def allocate_minutes(self):
        if not self.roster:
            return

        ids = {p.id for p in self.roster}
        override_total = sum(v for k, v in self.minutes_override.items() if k in ids)
        if override_total > 0:
            scale = self.total_minutes / override_total
            for player in self.roster:
                player.minutes = round(self.minutes_override.get(player.id, 0) * scale, 1)
            return

        if self.minutes_template:
            ranked = self._with_center(sorted(self.roster, key=lambda p: p.ovr, reverse=True))
            template = list(self.minutes_template)
            scale = self.total_minutes / sum(template)
            for i, player in enumerate(ranked):
                player.minutes = round(template[i] * scale, 1) if i < len(template) else 0.0
            return

        total_ovr = sum(p.ovr for p in self.roster)

        for player in self.roster:
            share = player.ovr / total_ovr
            player.minutes = round(share * self.total_minutes, 1)

    def _with_center(self, ranked):
        """The players by who plays most, with the best center moved up to fifth if the rule asks for it (center_within)."""
        if self.center_within is None or self.starters or len(ranked) < 6 or any(p.position == "C" for p in ranked[:5]):
            return ranked
        center = next((p for p in ranked[5:] if p.position == "C"), None)
        if center is None or ranked[4].ovr - center.ovr > self.center_within:
            return ranked
        return ranked[:4] + [center] + [p for p in ranked[4:] if p is not center]

    # ---------------------------
    # TEAM OVR
    # ---------------------------

    def calculate_team_ovr(self):
        if not self.roster:
            return 0
        return round(sum(p.ovr for p in self.roster) / len(self.roster), 1)

    # ---------------------------
    # DISPLAY
    # ---------------------------

    def __str__(self):
        header = f"{self.name} | OVR: {self.calculate_team_ovr()} | Roster: {len(self.roster)}"

        lines = [header, "-" * len(header)]

        for p in sorted(self.roster, key=lambda x: x.minutes, reverse=True):
            lines.append(
                f"{p.name:<25} "
                f"{(p.class_year or ''):<3} "
                f"OVR {p.ovr:<5} "
                f"Min {p.minutes:<5}"
            )

        return "\n".join(lines)
