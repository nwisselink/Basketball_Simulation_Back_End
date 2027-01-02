"""What the API accepts. The engine checks the calls themselves (tactics, lineups)."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Engine = Literal["simple", "intermediate", "advanced"]
MAX_SERIES = 100


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)  # a misspelled field is an error, not ignored


class Scheme(Body):
    """Calls a team keeps all game. Leave one out and the coach decides."""
    tempo: str | None = None
    shots: str | None = None
    play: str | None = None
    defense: str | None = None
    switching: str | None = None
    coverage: str | None = None


class Matchup(Body):
    home: str
    away: str
    neutral: bool = False
    engine: Engine = "advanced"
    seed: int | None = Field(None, ge=0, lt=2**31, description="The same seed and calls play the same game again.")

    @model_validator(mode="after")
    def two_teams(self):
        if self.home == self.away:
            raise ValueError("A team can't play itself.")
        return self


class SimGame(Matchup):
    home_scheme: Scheme = Scheme()
    away_scheme: Scheme = Scheme()

    @model_validator(mode="after")
    def engine_has_schemes(self):
        if self.engine == "simple" and any(s.model_dump(exclude_none=True) for s in (self.home_scheme, self.away_scheme)):
            raise ValueError("The simple engine only takes calls in live games.")
        return self


class SimSeries(SimGame):
    games: int = Field(50, ge=2, le=MAX_SERIES)


class NewLiveGame(Matchup):
    coach: Literal["home", "away"] = "home"


class Advance(Body):
    until: Literal["possession", "minute", "stoppage", "period", "end"] = "possession"


class PlayerPlan(Body):
    """How to guard one opponent."""
    attention: str = "Normal"
    coverage: str = "Team rule"
    defender: str | None = None


Often = dict[str, Annotated[float, Field(gt=0, le=10, allow_inf_nan=False)]]  # {name: how often}


class Tactics(Body):
    """Only the calls that are sent change. go_to and attack can be null: nobody."""
    tempo: str = ""
    shots: str = ""
    play: str = ""
    defense: str = ""
    switching: str = ""
    coverage: str = ""
    foul: bool = False
    go_to: str | None = None
    attack: str | None = None
    players: dict[str, PlayerPlan] = {}
    calls: Often = {}
    looks: Often = {}
    covers: Often = {}


class Lineup(Body):
    players: list[str] = Field(min_length=5, max_length=5)


class Substitutions(Body):
    automatic: bool


# ---------------------------
# Careers
# ---------------------------

class Options(Body):
    """How much of the job the user does, see simulation/career/options.py."""
    auto_recruiting: bool = False
    nil: Literal["off", "auto", "manual"] = "auto"
    future_classes: int = Field(0, ge=0, le=2)
    engine: Literal["simple", "mid_mine", "mid_all", "mine", "all"] = "simple"
    development: Literal["simple", "auto", "manual"] = "auto"
    play_calling: Literal["simple", "advanced"] = "simple"


Level = Literal["Easy", "Medium", "Hard", "Extremely hard"]


class NewCareer(Body):
    name: str = Field(min_length=1, max_length=80)
    team: str
    season: str = "2025-26"
    names: str = "default"
    seed: int = Field(0, ge=0, lt=2**31, description="0: random")
    new_rosters: bool = False
    success: float | None = Field(None, ge=0, le=1)
    options: Options = Options()
    hide_ratings: bool = False
    level: Level = "Medium"
    power: float = 0.0
    planning: int | None = Field(None, description="How much they prepare for you, a step of difficulty.PLANNING. None: the level's")
    cpu_recruiting: int | None = None
    volatility: int = Field(0, ge=0, le=100)
    overwrite: bool = False


class Play(Body):
    what: Literal["next_game", "next_date", "regular_season", "postseason_day", "postseason_game", "selection_sunday", "postseason"]


class Rotation(Body):
    """Leave both out for the automatic rotation."""
    minutes: dict[str, float] = {}
    starters: list[str] = []


class Strategy(Body):
    pace: float = Field(ge=0, le=1)
    threes: float = Field(ge=0, le=1)


class Playbook(Body):
    """Empty: what suits the roster."""
    play: str | None = None
    defense: str | None = None
    switching: str | None = None
    coverage: str | None = None


class CallSheet(Body):
    """How often each play, defense and way of guarding the pick is called. Empty: only the base ones."""
    calls: Often = {}
    looks: Often = {}
    covers: Often = {}


class Design(Body):
    """A play the coach drew, see engine/designs.py."""
    design: dict
    replaces: str | None = None


class Training(Body):
    """Empty: the staff's plan."""
    programs: dict[str, str] | None = None
    priority: list[str] | None = None
    intensity: str | None = None


class PlanScheme(Scheme):
    go_to: str | None = None
    calls: Often | None = None
    looks: Often | None = None
    covers: Often | None = None


class Gameplan(Body):
    scheme: PlanScheme = PlanScheme()
    players: dict[str, PlayerPlan] = {}
    attack: str | None = None

    def plan(self):
        """As the engine wants it: without anything that is just the usual."""
        usual = PlayerPlan().model_dump()
        players = {pid: {k: v for k, v in p.model_dump().items() if v != usual[k]} for pid, p in self.players.items()}
        return {"scheme": self.scheme.model_dump(exclude_none=True), "players": {pid: p for pid, p in players.items() if p},
                "attack": self.attack}


Amount = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class RecruitingPlan(Body):
    """Only what changes. hours 0 drops a target."""
    years_out: int = Field(0, ge=0, le=2)
    hours: dict[str, Amount] = {}
    nil: dict[str, Amount] = {}


class Offers(Body):
    """Only what changes."""
    offers: dict[str, bool] = {}
    nil: dict[str, Amount] = {}


class Invitation(Body):
    yes: bool


class GameRequest(Body):
    """H: at home, A: on their floor, N: on a neutral floor."""
    site: Literal["H", "A", "N"]


class Scout(Body):
    years_out: int = Field(0, ge=0, le=2)
    ovr: list[str] = []
    potential: list[str] = []


class YearsOut(Body):
    years_out: int = Field(0, ge=0, le=2)


class NilOffer(Body):
    amount: Amount


class Deals(Body):
    deals: dict[str, Amount] = {}


class OnOff(Body):
    on: bool


class Names(Body):
    names: str


class Volatility(Body):
    volatility: int = Field(ge=0, le=100)


class Opponents(Body):
    level: Level
    power: float = 0.0
    planning: int
    recruiting: int


class OpponentExtra(Body):
    """All 0: no extra."""
    power: float = 0.0
    planning: int = 0
    recruiting: int = 0


class DatasetName(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class DatasetFile(BaseModel):
    """What a file in a dataset is. columns: {what the lab calls it: the heading in the file}."""
    kind: str | None = None
    columns: dict[str, str | None] | None = None
    options: dict[str, str | None] | None = None


class LabQuery(BaseModel):
    team: str = ""
    seasons: list[str] = []
    ours: bool = True
    lineup: str = ""
    play: str = ""
    defense: str = ""
    layer: str = "ball"
    player: str = ""
    size: Literal[1, 2, 3, 5] = 5
    minimum: int = Field(100, ge=0)
    group: Literal["conference", "top", "played", "everyone"] = "conference"
    opponent: str = ""
    scheme: dict | None = None
