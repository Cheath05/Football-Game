"""data/config/leagues/nfl/coach.yaml: the user's career in the NFL (docs/NFL.md, N4a)."""

from functools import cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.coach import ContractYearsDef, GoalEffectsDef, HotSeatDef
from cfbcoach.defs.common import DefModel
from cfbcoach.defs.loader import NFL_FOLDER, load_yaml

Chance = Annotated[float, Field(ge=0, le=1)]


class StartDef(DefModel):
    openings: int = Field(ge=1)
    pool: int = Field(ge=1, le=32)
    classic_base: float
    classic_per_rank: float
    last_season: int
    last_records: dict[str, str]


class ExpectedDef(DefModel):
    even: float
    per_point: float
    low: float
    high: float


class NflReputationDef(DefModel):
    per_win_over: float
    division_title: float
    playoffs: float
    playoff_win: float
    conference_title: float
    super_bowl: float
    fired: float
    max_change: float = Field(gt=0)


class NflContractDef(DefModel):
    years: ContractYearsDef
    extend_below: int
    extend_when: float
    extension: int = Field(ge=1)
    salary: tuple[int, int]


NflGoalKind = Literal["wins", "playoffs", "division_title", "division_top", "division_record",
                      "super_bowl", "points"]


class NflGoalRuleDef(DefModel):
    kind: NflGoalKind
    best_rank: int = Field(default=1, ge=1, le=32)
    worst_rank: int = Field(default=32, ge=1, le=32)
    top: int = Field(default=2, ge=1, le=4)  # division_top: the place needed
    target: int = Field(default=3, ge=1, le=6)  # division_record: the wins needed


class NflGoalsDef(DefModel):
    most: int = Field(ge=1, le=6)
    wins_lowest: int = Field(ge=0)
    wins_highest: int = Field(ge=0)
    rules: tuple[NflGoalRuleDef, ...] = Field(min_length=1)
    effects: GoalEffectsDef


class CollegeOffersDef(DefModel):
    max: int = Field(ge=0)
    pool: int = Field(ge=1)
    chance: Chance
    above_reputation: float
    working_prestige: int
    working_chance: Chance


class JobsDef(DefModel):
    fire_per_win_short: float = Field(ge=0)
    fire_most: Chance
    fire_below: Chance
    days: int = Field(ge=1)
    bar: tuple[float, float]
    from_college: float
    step_up: int
    max: int = Field(ge=0)
    chance: Chance
    college: CollegeOffersDef


class ClubStaffDef(DefModel):
    level: int = Field(ge=0, le=100)
    free_agents: int = Field(ge=3)
    budget: int = Field(ge=0)
    leave_chance: Chance
    leave_rating: int


class NflHomeDef(DefModel):
    recent: int = Field(ge=1)
    leaders: int = Field(ge=1)
    news: int = Field(ge=1)


class NflCoachDef(DefModel):
    start: StartDef
    expected: ExpectedDef
    reputation: NflReputationDef
    contract: NflContractDef
    hot_seat: HotSeatDef
    goals: NflGoalsDef
    jobs: JobsDef
    staff: ClubStaffDef
    practice: tuple[str, ...] = Field(min_length=1)
    home: NflHomeDef


def load_nfl_coach() -> NflCoachDef:
    return _coach(config_dir())


@cache
def _coach(root: Path) -> NflCoachDef:
    return load_yaml(root / NFL_FOLDER / "coach.yaml", NflCoachDef)
