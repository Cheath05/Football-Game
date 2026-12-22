"""What a game is played from: the two teams (players, playbooks, game plan, coordinators) and
the game's identity (its content key, seed, season and site). Plain frozen dataclasses, built by
``engine/load.py`` from a world or save database, or by hand in tests."""

from dataclasses import dataclass, field, fields, replace

from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.domain.positions import POSITION_KEYS

SLIDERS = ("run_pass", "tempo", "deep_shots", "blitz_rate", "shell", "man_zone", "press",
           "fourth_down", "two_point")
DEFAULT_COORDINATOR = 60  # every coordinator's rating until M6 brings staff


@dataclass(frozen=True, slots=True)
class PlayerInput:
    id: int  # the player's row id (FCS lineups use negative ids, so they never collide)
    name: str  # "Jalen Smith"
    pos: str  # one of domain.positions.POSITION_KEYS
    jersey: int | None
    ratings: tuple[int, ...]  # the 53 ratings in ATTRIBUTE_KEYS order, 0-99
    overall: int = 0

    def __post_init__(self) -> None:
        if self.pos not in POSITION_KEYS:
            raise ValueError(f"player {self.id}: unknown position {self.pos!r}")
        if len(self.ratings) != len(ATTRIBUTE_KEYS):
            raise ValueError(f"player {self.id}: {len(self.ratings)} ratings, expected "
                             f"{len(ATTRIBUTE_KEYS)}")


@dataclass(frozen=True, slots=True)
class GamePlan:
    """A team's game plan: sliders 0-100. ``None`` takes the playbook's default.

    - ``run_pass``: 0 all run, 100 all pass (tilts the playbook's own mix);
    - ``tempo``: how much of the play clock the offense uses (100 is no-huddle);
    - ``deep_shots``: how often it takes shots, and how readily the quarterback throws deep;
    - ``blitz_rate``: how often the defense sends extra rushers;
    - ``shell``: single-high (0: Cover 1 and 3) against two-high (100: Cover 2, 4 and 6);
    - ``man_zone``: 0 all zone, 100 all man;
    - ``press``: how often corners press;
    - ``fourth_down`` and ``two_point``: the coordinator's aggressiveness on those charts.
    """

    run_pass: int | None = None
    tempo: int | None = None
    deep_shots: int | None = None
    blitz_rate: int | None = None
    shell: int | None = None
    man_zone: int | None = None
    press: int | None = None
    fourth_down: int | None = None
    two_point: int | None = None

    def __post_init__(self) -> None:
        for f in fields(self):
            value = getattr(self, f.name)
            if value is not None and not (isinstance(value, int) and 0 <= value <= 100):
                raise ValueError(f"game plan {f.name}: {value!r} is not 0-100")

    def filled(self, defaults: "GamePlan") -> "GamePlan":
        """This plan with every slider left out taken from ``defaults``."""
        return replace(self, **{f.name: getattr(defaults, f.name) for f in fields(self)
                                if getattr(self, f.name) is None})

    def to_json(self) -> dict[str, int | None]:
        return {f.name: getattr(self, f.name) for f in fields(self)}


@dataclass(frozen=True, slots=True)
class TeamInput:
    key: str  # content key ("ohio-state")
    school: str
    nickname: str
    abbr: str
    color_primary: str
    color_secondary: str
    level: str  # FBS or FCS
    players: tuple[PlayerInput, ...]
    offense: str  # playbook keys (engine.playbook_catalog())
    defense: str
    plan: GamePlan = field(default_factory=GamePlan)
    oc: int = DEFAULT_COORDINATOR  # offensive, defensive and special-teams coordinators, 0-100
    dc: int = DEFAULT_COORDINATOR
    st: int = DEFAULT_COORDINATOR
    rating: int | None = None  # the team's overall rating (world/team_ratings.py), for reports
    # A stored depth chart (M6): position -> player ids, best first. Players missing from the
    # team (injured) are skipped and the next man moves up; a position left out, or short, is
    # filled the automatic way. Empty: the whole chart is automatic.
    depth: tuple[tuple[str, tuple[int, ...]], ...] = ()
    returners: tuple[int | None, int | None] = (None, None)  # kick and punt returner ids

    def __post_init__(self) -> None:
        for name in ("oc", "dc", "st"):
            value = getattr(self, name)
            if not 0 <= value <= 100:
                raise ValueError(f"{self.key}: coordinator {name} {value} is not 0-100")
        ids = [p.id for p in self.players]
        if len(set(ids)) != len(ids):
            raise ValueError(f"{self.key}: player ids repeat")


@dataclass(frozen=True, slots=True)
class GameSetup:
    """A game to play: ``GameSetup(home, away, key, seed, neutral)``. The key is the game's
    content key, which names its random streams ("2026-W05-michigan@ohio-state"); the seed is
    the career's (or an exhibition's own). ``season`` is reported with the result.

    ``league`` is the rules it is played under ("ncaa" or "nfl"; None: from the teams' levels,
    the NFL when both are NFL teams). ``playoff``: a game that must have a winner. Only the NFL's
    rules allow a tie (a regular-season overtime that ends level), and only when it isn't a
    playoff game (``allow_tie``)."""

    home: TeamInput
    away: TeamInput
    key: str
    seed: int
    neutral: bool = False
    season: int = 0
    league: str | None = None
    playoff: bool = False

    @property
    def allow_tie(self) -> bool:
        """Whether the game may end level, if its league's rules have ties."""
        return not self.playoff

    def __post_init__(self) -> None:
        if self.league not in (None, "ncaa", "nfl"):
            raise ValueError(f"{self.key}: unknown league {self.league!r}")
        if self.home.key == self.away.key:
            raise ValueError(f"{self.key}: a team can't play itself")
        ids = {p.id for p in self.home.players}
        if any(p.id in ids for p in self.away.players):
            raise ValueError(f"{self.key}: the two teams share player ids")
