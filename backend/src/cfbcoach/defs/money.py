"""data/config/money.yaml: revenue share, the NIL collective, revenue and costs, the athletic
director's budget, facilities and the transfer portal (M8). Amounts in US cents."""

from functools import cache
from pathlib import Path
from typing import Self

from pydantic import Field, model_validator

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel, Label
from cfbcoach.defs.loader import load_yaml
from cfbcoach.domain.positions import POSITION_KEYS


class SpendDef(DefModel):
    low: float = Field(ge=0, le=1)
    high: float = Field(ge=0, le=1)


class RevenueShareDef(DefModel):
    caps: dict[int, int]
    spend: SpendDef
    pivot: int
    double_every: float = Field(gt=0)
    floor_overall: int
    position_value: dict[str, int]
    stars: int = Field(ge=0)
    underpaid: float = Field(ge=0, le=1)
    morale_per_week: float = Field(ge=0)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if set(self.position_value) != set(POSITION_KEYS):
            raise ValueError("position_value needs every position")
        if not self.caps:
            raise ValueError("revenue share needs at least one cap")
        return self

    def cap(self, season: int) -> int:
        """The cap for ``season`` (held flat past the last listed, the first before it)."""
        years = sorted(self.caps)
        if season <= years[0]:
            return self.caps[years[0]]
        return self.caps[max(y for y in years if y <= season)]


class NilDef(DefModel):
    base: int
    per_prestige: int
    per_seat: int
    win_pct: float
    conference_title: float
    playoff: float
    national_title: float
    regression: float = Field(ge=0, le=1)


class TicketsDef(DefModel):
    price_base: int
    price_per_prestige: int
    fill_base: float
    fill_per_prestige: float
    fill_per_win_pct: float
    stadium_level: float


class DonorsDef(DefModel):
    base: int
    per_prestige: int
    win_pct: float


class RevenueDef(DefModel):
    tv: dict[str, int]
    tickets: TicketsDef
    donors: DonorsDef
    support: dict[str, int]
    deficit_cover: float = Field(ge=0, le=1)  # M9: a share of a negative reserve, a year
    cfp_per_round: int
    bowl: int
    opening_reserve_per_prestige: int


class RecruitingCostDef(DefModel):
    base: int
    per_prestige: int


class CostsDef(DefModel):
    facility_upkeep: int
    recruiting: RecruitingCostDef
    operations: float = Field(ge=0, le=1)


class GoalDef(DefModel):
    prestige: int
    goal: Label


class ExpectedWinsDef(DefModel):
    base: float
    per_prestige: float


class BudgetDef(DefModel):
    base: int
    per_prestige: int
    expected_wins: ExpectedWinsDef
    goals: tuple[GoalDef, ...] = Field(min_length=1)

    def goal(self, prestige: int) -> str:
        return next((g.goal for g in self.goals if prestige >= g.prestige), self.goals[-1].goal)


class FacilityKindDef(DefModel):
    name: Label
    cost: int = Field(gt=0)
    months: int = Field(ge=1)


class FacilityStartDef(DefModel):
    base: float
    per_prestige: float
    sd: float = Field(ge=0)


class FacilitiesDef(DefModel):
    kinds: dict[str, FacilityKindDef]
    start: FacilityStartDef
    development_per_level: float
    ai_upgrade_reserve: float = Field(gt=0)

    def cost(self, kind: str, level: int) -> int:
        """Upgrading ``kind`` to ``level``."""
        return self.kinds[kind].cost * level // 5


class ChooseDef(DefModel):
    money: float
    starter: float
    rotation: float
    prestige: float
    distance: float
    fit: float
    sd: float = Field(ge=0)


class PortalDef(DefModel):
    base: float
    max: float = Field(ge=0, le=1)
    morale: float
    buried: float
    buried_margin: int
    backup: float
    starter: float
    coach_left: float
    graduate: float
    underpaid: float
    retention_role: float
    retention_money: float
    at_risk: float = Field(ge=0, le=1)
    decide_days: tuple[int, int]
    round_days: int = Field(ge=1)
    rounds: int = Field(ge=1)
    depth: int = Field(ge=1)
    max_bids: int = Field(ge=1)
    bidders: int = Field(ge=1)
    offer_base: float
    offer_per_prestige: float
    offer_spread: float = Field(ge=0)
    nil_share: float = Field(ge=0, le=1)
    choose: ChooseDef
    roster_max: int


class PlanDef(DefModel):
    leaving: float = Field(ge=0, le=1)
    starter_margin: float = Field(ge=0)
    retain_min: float = Field(ge=0, le=1)
    retain_pay: float = Field(ge=0)
    retain_budget: float = Field(ge=0, le=1)
    target_margin: float = Field(ge=0)
    offers_per_place: int = Field(ge=1)
    offer_pay: float = Field(ge=0)


class MoneyDef(DefModel):
    revenue_share: RevenueShareDef
    nil: NilDef
    revenue: RevenueDef
    costs: CostsDef
    budget: BudgetDef
    facilities: FacilitiesDef
    portal: PortalDef
    plan: PlanDef


def load_money() -> MoneyDef:
    return _money(config_dir())


@cache
def _money(root: Path) -> MoneyDef:
    return load_yaml(root / "money.yaml", MoneyDef)
