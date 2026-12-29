class Lineup:
    def __init__(self, players):
        if len(players) != 5:
            raise ValueError("A lineup must have exactly 5 players.")

        self.players = players

    # ---------------------------
    # Offensive Strength
    # ---------------------------

    def offensive_rating(self):
        return sum(
            (
                p.ratings["shooting"] * 0.3 +
                p.ratings["finishing"] * 0.2 +
                p.ratings["passing"] * 0.2 +
                p.ratings["ball_handling"] * 0.1 +
                p.ratings["stamina"] * 0.2
            )
            for p in self.players
        ) / 5

    # ---------------------------
    # Defensive Strength
    # ---------------------------

    def defensive_rating(self):
        return sum(
            (
                p.ratings["perimeter_defense"] * 0.3 +
                p.ratings["interior_defense"] * 0.3 +
                p.ratings["rebounding"] * 0.2 +
                p.ratings["strength"] * 0.1 +
                p.ratings["speed"] * 0.1
            )
            for p in self.players
        ) / 5

    # ---------------------------
    # Overall Strength
    # ---------------------------

    def overall(self):
        return (self.offensive_rating() + self.defensive_rating()) / 2