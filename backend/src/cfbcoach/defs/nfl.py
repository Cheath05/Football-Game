"""The NFL's definition files (data/config/leagues/nfl/, docs/NFL.md): its conferences, divisions
and 32 teams (teams.yaml), the roster rules (roster.yaml) and how pros are generated
(generation.yaml). Loaded by ``defs.loader.load_world("nfl")`` and ``load_nfl_generation``.
"""

from typing import Annotated, Self

from pydantic import Field, RootModel, model_validator

from cfbcoach.defs.common import DefModel, Label, Slug
from cfbcoach.defs.world import Abbr, HexColor, RosterRules, StateCode
from cfbcoach.domain.positions import POSITION_KEYS

Weight = Annotated[float, Field(ge=0.0)]
Age = Annotated[int, Field(ge=18, le=45)]


class NflConferenceDef(DefModel):
    key: Slug  # "afc"
    name: Label  # "American Football Conference"
    short_name: Label  # "AFC"


class DivisionDef(DefModel):
    key: Slug  # "afc-east"
    name: Label  # "AFC East"
    conference: Slug
    ea_group: str | None = None  # EA's id for it in the ratings site's filters ("3")


class NflTeamDef(DefModel):
    key: Slug  # "kansas-city-chiefs"
    school: Label  # the place the club is named for ("Kansas City"): ``team.school``
    short_name: Label  # "Kansas City" (narrow tables)
    nickname: Label  # "Chiefs"
    abbr: Abbr  # "KC"
    division: Slug
    state: StateCode
    city: Label  # where it plays
    latitude: float = Field(ge=17.0, le=72.0)
    longitude: float = Field(ge=-170.0, le=-60.0)
    colors: tuple[HexColor, HexColor]
    stadium: Label
    capacity: int = Field(ge=1000, le=120000)
    ea_id: int  # EA's team id (Madden's ratings site)
    ea_label: Label  # EA's name for it ("NY Jets")


class NflRosterRules(RosterRules):
    """The college RosterRules (min, max, floors, the rating lineup) plus the NFL's two lists."""

    active: int = Field(ge=1)  # the 53-man roster
    practice_squad: int = Field(ge=0)  # signed to the practice squad

    @model_validator(mode="after")
    def _fits(self) -> Self:
        if self.active + self.practice_squad > self.max_players:
            raise ValueError("active plus practice squad must fit in max_players")
        return self


class NflWorldDefs(DefModel):
    season: int
    conferences: tuple[NflConferenceDef, ...]
    divisions: tuple[DivisionDef, ...]
    teams: tuple[NflTeamDef, ...]
    roster: NflRosterRules

    @model_validator(mode="after")
    def _cross_check(self) -> Self:
        problems: list[str] = []
        confs = {c.key for c in self.conferences}
        divisions = {d.key: d for d in self.divisions}
        for d in self.divisions:
            if d.conference not in confs:
                problems.append(f"{d.key}: unknown conference {d.conference!r}")
        for name, values in (("team keys", [t.key for t in self.teams]),
                             ("abbreviations", [t.abbr for t in self.teams]),
                             ("EA ids", [str(t.ea_id) for t in self.teams]),
                             ("divisions", [d.key for d in self.divisions])):
            twice = sorted({v for v in values if values.count(v) > 1})
            if twice:
                problems.append(f"{name} repeat: {twice}")
        for t in self.teams:
            if t.division not in divisions:
                problems.append(f"{t.key}: unknown division {t.division!r}")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def conference_of(self, team: NflTeamDef) -> str:
        return {d.key: d.conference for d in self.divisions}[team.division]

    def division(self, key: str) -> DivisionDef:
        return {d.key: d for d in self.divisions}[key]


class NflColleges(RootModel[dict[Slug, tuple[Label, ...]]]):
    """leagues/nfl/colleges.yaml: world team key -> Madden's spellings of it."""


# --- generation.yaml ---------------------------------------------------------------------------


class ProPotential(DefModel):
    room_by_age: dict[Age, float]  # mean room to grow (overall points) at each age; older: 0
    room_sd: Weight


class ProTraits(DefModel):
    shares: dict[str, Weight]  # every development trait's share of pros
    tilt: dict[str, float]  # how a player's standing tilts towards a trait (see world/nfl.py)
    overall_weight: float = Field(ge=0.0, le=1.0)  # his overall's part in that standing (vs room)


class GeneratedLeague(DefModel):
    """A ``--generated`` NFL (and the fallback with no Madden data)."""

    roster_shape: dict[str, int]  # each team's players by position before the depth fill
    team_sd: Weight  # how far a team's level strays from the league's
    player_sd: Weight  # a player's from his team's at his position
    age_offset: dict[Age, float]  # overall points by age (young players are rawer)
    min_overall: int = Field(ge=0, le=99)
    free_agents: int = Field(ge=0)  # the free-agent pool's size
    free_agent_drop: float  # free agents sit this far below a position's middle


class DepthFill(DefModel):
    """Generated players that fill a roster to its floors and minimum (the practice squad)."""

    base: str  # the point of a position's overalls they start from: p10, p25, p50, mean...
    drop: float
    team_factor: float  # a stronger roster's depth players are a little better
    sd: Weight
    min_overall: int = Field(ge=0, le=99)
    ages: dict[Age, Weight]  # young: undrafted and practice-squad players


class NflGenerationDef(DefModel):
    ages: dict[Age, Weight]  # a generated pro's age
    rookie_age: Age  # years pro is about age minus this
    years_pro_sd: Weight
    colleges: int = Field(ge=1)  # a generated pro played at one of the strongest this many FBS
    potential: ProPotential
    dev_traits: ProTraits
    generated: GeneratedLeague
    depth: DepthFill

    @model_validator(mode="after")
    def _check(self) -> Self:
        problems = []
        shape = self.generated.roster_shape
        if set(shape) - set(POSITION_KEYS):
            unknown = sorted(set(shape) - set(POSITION_KEYS))
            problems.append(f"roster_shape: unknown positions {unknown}")
        if not self.ages or not self.depth.ages:
            problems.append("ages can't be empty")
        if self.depth.base not in ("p10", "p25", "p50", "p75", "p90", "mean"):
            problems.append(f"depth.base {self.depth.base!r} isn't a point of the overalls")
        if set(self.dev_traits.shares) != set(self.dev_traits.tilt):
            problems.append("dev_traits: shares and tilt must list the same traits")
        if problems:
            raise ValueError("; ".join(problems))
        return self
