"""data/config/management.yaml: staffs, the practice focus, morale and chemistry (M6)."""

from functools import cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel, Label
from cfbcoach.defs.loader import load_yaml
from cfbcoach.domain.positions import POSITION_KEYS

Skill = Literal["play_calling", "development", "recruiting", "discipline"]
ROLES = ("HC", "OC", "DC", "STC", "QB", "RB", "WR", "TE", "OL", "DL", "LB", "DB", "RC", "SC")


class RoleDef(DefModel):
    name: Label
    skill: Skill
    salary: tuple[int, int]  # cents a year: the cheapest to the dearest


class RatingsDef(DefModel):
    base: float
    per_prestige: float
    sd: float = Field(ge=0)
    skill_boost: float
    low: int = Field(ge=1, le=99)
    high: int = Field(ge=1, le=99)


class CarouselDef(DefModel):
    retire_age: int
    retire_chance: float = Field(ge=0, le=1)
    fire_win_pct: float = Field(ge=0, le=1)
    fire_chance: float = Field(ge=0, le=1)
    coordinator_leave_chance: float = Field(ge=0, le=1)
    poach_rating: int
    poach_chance: float = Field(ge=0, le=1)
    renew_chance: float = Field(ge=0, le=1)
    pool_retire_age: int


class StaffDef(DefModel):
    roles: dict[str, RoleDef]
    groups: dict[str, tuple[str, ...]]
    ratings: RatingsDef
    free_agent_prestige: int
    free_agents: int = Field(ge=0)
    age: tuple[int, int]
    contract_years: tuple[int, int]
    salary_curve: tuple[int, int]  # the role's skill rating paid its range's bottom and top
    budget_margin: float = Field(ge=0)
    development_per_point: float
    strength_per_point: float
    scheme_preference: float
    vacant_rating: int = Field(ge=0, le=100)
    user_head_coach: int = Field(ge=0, le=100)
    carousel: CarouselDef

    @model_validator(mode="after")
    def _check(self) -> Self:
        if tuple(self.roles) != ROLES:
            raise ValueError(f"staff roles must be {ROLES}, in that order")
        return self


class FocusDef(DefModel):
    name: Label
    oc: int
    dc: int
    st: int
    development: float = Field(ge=0)
    injury: float = Field(ge=0)
    recovery: float = Field(gt=0)


class PracticeDef(DefModel):
    default: str
    options: dict[str, FocusDef]
    young_years: int = Field(ge=1)
    points_per_week: float = Field(ge=0)
    points_per_overall: float = Field(gt=0)
    practice_injury_chance: float = Field(ge=0, le=1)
    practice_injury_weeks: tuple[int, int]

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.default not in self.options:
            raise ValueError(f"the default focus {self.default!r} isn't an option")
        return self


class MoraleDef(DefModel):
    start: int = Field(ge=0, le=100)
    win: float
    loss: float
    starter: float
    benched: float
    coach_per_point: float
    drift: float = Field(ge=0, le=1)
    chemistry_new: int = Field(ge=0, le=100)


class DepthDef(DefModel):
    slots: dict[str, tuple[str, ...]]  # engine position (and KR, PR) -> its starters' slots
    eligible: dict[str, tuple[str, ...]]  # positions listed without a flag (besides its own)

    @model_validator(mode="after")
    def _check(self) -> Self:
        known = (*POSITION_KEYS, "KR", "PR")
        if tuple(self.slots) != known:
            raise ValueError(f"depth slots must be {known}, in that order")
        listed = {p for v in self.eligible.values() for p in v} | set(self.eligible)
        unknown = sorted(listed - set(POSITION_KEYS))
        if unknown:
            raise ValueError(f"depth eligible: unknown positions {unknown}")
        return self


class SchemeFitDef(DefModel):
    center: float
    per_sd: float = Field(gt=0)


class SavedPlansDef(DefModel):
    max: int = Field(ge=1)  # saved game plans a career keeps
    name_length: int = Field(ge=1)


class ManagementDef(DefModel):
    staff: StaffDef
    practice: PracticeDef
    morale: MoraleDef
    depth: DepthDef
    scheme_fit: SchemeFitDef
    saved_plans: SavedPlansDef


def load_management() -> ManagementDef:
    return _management(config_dir())


@cache
def _management(root: Path) -> ManagementDef:
    return load_yaml(root / "management.yaml", ManagementDef)
