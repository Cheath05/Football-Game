"""The NFL front office's definition file, data/config/leagues/nfl/front_office.yaml (docs/NFL.md,
N3): the salary cap, contracts and the market, rosters, free agency, the draft, trades and pros'
careers. Money is in whole US dollars."""

import math
from functools import cache
from pathlib import Path
from typing import Annotated, Self

from pydantic import Field, model_validator

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel, Unit
from cfbcoach.defs.loader import NFL_FOLDER, load_yaml
from cfbcoach.domain.positions import POSITION_KEYS

NonNegative = Annotated[float, Field(ge=0.0)]
Dollars = Annotated[int, Field(ge=0)]
Count = Annotated[int, Field(ge=0)]
Points = tuple[tuple[float, float], ...]


def interpolate(points: Points, x: float) -> float:
    """The straight lines through ``points`` (by x), flat past both ends."""
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def _rising(name: str, points: Points) -> None:
    xs = [x for x, _ in points]
    if not xs or xs != sorted(set(xs)):
        raise ValueError(f"{name}: the points must rise")


def _positions(name: str, values: dict[str, float] | dict[str, int], *, all_of: bool) -> None:
    unknown = set(values) - set(POSITION_KEYS)
    missing = set(POSITION_KEYS) - set(values) if all_of else set()
    if unknown or missing:
        raise ValueError(f"{name}: unknown positions {sorted(unknown)}, missing {sorted(missing)}")


class CapDef(DefModel):
    base_season: int
    base: Dollars
    growth: Unit
    top: Count  # the offseason's top-51 rule
    rollover_max: Unit
    june_1: str  # "06-01"

    def cap(self, season: int) -> int:
        """The league's cap in ``season``, to the nearest $100,000."""
        raw = self.base * (1 + self.growth) ** (season - self.base_season)
        return round(raw / 100_000) * 100_000

    def scale(self, season: int) -> float:
        return (1 + self.growth) ** (season - self.base_season)


class AgeDef(DefModel):
    start: int = Field(alias="from")
    per_year: Unit
    positions: dict[str, int]


class UpsideDef(DefModel):
    per_point: NonNegative
    until: int


class MarketDef(DefModel):
    top_share: dict[str, Unit]
    at: dict[str, float]
    curve: Points
    most: NonNegative
    upside: UpsideDef
    age: AgeDef

    @model_validator(mode="after")
    def _check(self) -> Self:
        _positions("top_share", self.top_share, all_of=True)
        _positions("at", self.at, all_of=True)
        _rising("curve", self.curve)
        return self


class YearsRow(DefModel):
    share: Unit
    weights: tuple[NonNegative, NonNegative, NonNegative, NonNegative, NonNegative]


class ContractsDef(DefModel):
    years: tuple[YearsRow, ...] = Field(min_length=1)
    max_years_by_age: dict[int, int]
    long_age_exempt: tuple[str, ...]
    bonus: Points
    guaranteed: Points
    escalator: NonNegative
    restructure: Unit


class RookiesDef(DefModel):
    years: int = Field(ge=1, le=5)
    scale: Points
    first_year_share: Unit
    guaranteed_picks: int
    udfa_years: int = Field(ge=1, le=4)
    udfa_bonus: Dollars
    option_rate: Unit

    def average(self, pick: int) -> float:
        """A drafted player's average a year in the base season, by overall pick."""
        logs = tuple((math.log(x), y) for x, y in self.scale)
        return interpolate(logs, math.log(max(1, pick)))


class ContractGenerationDef(DefModel):
    signed_ago_max: Count
    deal_noise: NonNegative
    old_deal_discount: Unit
    option_share: Unit
    room_mean: float
    room_sd: NonNegative
    room: tuple[float, float]
    stretch: NonNegative
    dead_max: Unit


class FrontRosterDef(DefModel):
    offseason: int
    active: int
    camp_size: int
    practice: int
    practice_veterans: int
    practice_best: int
    plan: dict[str, int]
    most: dict[str, int]
    camp: dict[str, int]
    thin: dict[str, int]
    ir_weeks: int
    youth: NonNegative
    claims: Count
    help: Count

    @model_validator(mode="after")
    def _check(self) -> Self:
        for name in ("plan", "most", "camp", "thin"):
            _positions(name, getattr(self, name), all_of=True)
        if sum(self.plan.values()) > self.active:
            raise ValueError("roster.plan is more than the active roster")
        if sum(self.most.values()) < self.active:
            raise ValueError("roster.most can't fill the active roster")
        if any(self.plan[p] > self.most[p] or self.thin[p] > self.most[p] for p in self.plan):
            raise ValueError("roster.plan and thin can't be more than most")
        return self


class RetireDef(DefModel):
    base: dict[int, Unit]
    shift: dict[str, int]
    good: int
    good_cut: NonNegative
    always: int
    pool: int
    star: int


class CareersDef(DefModel):
    change: dict[int, float]
    shift: dict[str, int]
    trait: dict[str, NonNegative]
    sd: NonNegative
    club_sd: NonNegative
    club_lasts: Unit
    great: int
    great_decline: Unit
    late_bloom: Unit
    pull: tuple[float, float]
    pull_range: tuple[float, float]
    balance_max: Count
    retire: RetireDef


class RookieScaleDef(DefModel):
    points: dict[str, Points]
    sd: NonNegative
    low: int
    high: int
    carry: Unit
    physical: tuple[str, ...]
    physical_carry: Unit
    room: dict[int, float]
    room_sd: NonNegative
    college_room: Unit


class ResignDef(DefModel):
    keep: float
    need: float
    age: float
    cut_over: Unit
    cut_saves: Unit
    extend: Unit
    extend_overall: int
    tag_overall: int
    tag_value: NonNegative
    tag_chance: Unit
    tag_top: int = Field(ge=1)


class WaveDef(DefModel):
    day: Count
    share: Unit
    spend: Unit
    ask: NonNegative


class FreeAgencyDef(DefModel):
    waves: tuple[WaveDef, ...] = Field(min_length=1)
    min_gain: float
    gain: NonNegative
    bid: tuple[float, float]
    noise: NonNegative
    winning: NonNegative
    reserve: Unit
    thrift: Unit
    signings: Count
    carry: Count


class DraftDef(DefModel):
    rounds: int
    future_years: int = Field(ge=1)
    day_rounds: tuple[int, ...]
    max_compensatory: Count
    view: NonNegative
    need: NonNegative
    need_max: NonNegative
    qb_need: NonNegative
    repeat: NonNegative
    look: int = Field(ge=1)
    swaps: Count
    udfa: Count
    udfa_grade_sd: NonNegative


class TradesDef(DefModel):
    top: float
    fall: float
    future: Unit
    years: int
    cost: NonNegative
    points: float
    resign_years: NonNegative
    need: NonNegative
    margin: float
    refuse_star: int
    offseason: Count
    deadline: Count
    each: Count
    attempts: Count
    min_value: float


class FrontNewsDef(DefModel):
    signing_share: Unit
    resign_share: Unit
    trade_overall: int
    cut_overall: int
    first_round: Count
    a_step: Count


class FrontOfficeDef(DefModel):
    cap: CapDef
    minimum: dict[int, Dollars]
    practice_salary: Dollars
    market: MarketDef
    contracts: ContractsDef
    rookies: RookiesDef
    generation: ContractGenerationDef
    roster: FrontRosterDef
    starters: dict[str, int]
    careers: CareersDef
    rookie_scale: RookieScaleDef
    resign: ResignDef
    free_agency: FreeAgencyDef
    draft: DraftDef
    trades: TradesDef
    waivers_seasons: int
    news: FrontNewsDef

    @model_validator(mode="after")
    def _check(self) -> Self:
        _positions("starters", self.starters, all_of=True)
        if 0 not in self.minimum:
            raise ValueError("minimum needs a rookie's (0)")
        if "default" not in self.rookie_scale.points:
            raise ValueError("rookie_scale.points needs a default")
        return self


def load_front_office() -> FrontOfficeDef:
    """data/config/leagues/nfl/front_office.yaml, read once per config folder."""
    return _front(config_dir())


@cache
def _front(root: Path) -> FrontOfficeDef:
    return load_yaml(root / NFL_FOLDER / "front_office.yaml", FrontOfficeDef)
