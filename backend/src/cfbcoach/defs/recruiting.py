"""data/config/recruiting/: high-school recruiting (M7). ``recruiting.yaml`` holds the class, the
interest model, the user's week, visits, AI programs, signing and the class rankings;
``states.yaml`` where prospects come from (weights, blue-chip tilt, centres and regions)."""

from functools import cache
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel
from cfbcoach.defs.loader import DefinitionError, load_yaml
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.importers.ea_cfb import STATE_CODES

Positive = Annotated[float, Field(gt=0.0)]
NonNegative = Annotated[float, Field(ge=0.0)]
Share = Annotated[float, Field(ge=0.0, le=1.0)]
Curve = tuple[tuple[float, float], ...]

# What a prospect weighs about a program (recruiting/interest.py), each 0-1.
FACTORS: tuple[str, ...] = ("prestige", "proximity", "pipeline", "playing_time", "coaches",
                            "winning", "conference", "facilities", "nil", "scheme_fit")
Factor = Literal["prestige", "proximity", "pipeline", "playing_time", "coaches", "winning",
                 "conference", "facilities", "nil", "scheme_fit"]
Region = Literal["southeast", "southwest", "mid-atlantic", "northeast", "midwest", "plains",
                 "mountain", "pacific"]


def _rising(curve: Curve, name: str) -> None:
    xs = [x for x, _ in curve]
    if len(curve) < 2 or xs != sorted(xs) or len(set(xs)) != len(xs):
        raise ValueError(f"{name} needs two or more points in rising order")


class Ability(DefModel):
    base: Literal["p10", "p25", "p50", "p75", "p90", "mean"]
    offset: float
    per_sd: Positive
    min_overall: int = Field(ge=1, le=99)
    max_overall: int = Field(ge=1, le=99)


class Grade(DefModel):
    potential_weight: NonNegative
    room_sd: Positive
    error_sd: NonNegative


class WhatMatters(DefModel):
    count: tuple[int, int]
    base: Positive
    boost: tuple[Positive, ...]
    picks: dict[Factor, Positive]

    @model_validator(mode="after")
    def _check(self) -> Self:
        low, high = self.count
        if not 1 <= low <= high <= len(self.boost) or high > len(FACTORS):
            raise ValueError("what_matters: count must be within 1 and the boosts listed")
        if set(self.picks) != set(FACTORS):
            raise ValueError(f"what_matters.picks must list every factor: {FACTORS}")
        return self


class ProspectsDef(DefModel):
    size: int = Field(ge=100)
    stars: dict[int, int]
    rating_curve: Curve
    positions: dict[str, NonNegative]
    ability: Ability
    grade: Grade
    pace: dict[int, Positive]
    pace_sd: NonNegative
    start_readiness: tuple[float, float]
    what_matters: WhatMatters

    @model_validator(mode="after")
    def _check(self) -> Self:
        problems = []
        if set(self.stars) != {2, 3, 4, 5} or sum(self.stars.values()) > self.size:
            problems.append("stars must count 5, 4, 3 and 2 stars, within the class size")
        if set(self.pace) != {0, 2, 3, 4, 5}:
            problems.append("pace must list stars 5, 4, 3, 2 and 0 (unrated)")
        if set(self.positions) != set(POSITION_KEYS) or sum(self.positions.values()) <= 0:
            problems.append(f"positions must list every position: {POSITION_KEYS}")
        _rising(self.rating_curve, "rating_curve")
        if problems:
            raise ValueError("; ".join(problems))
        return self


class PlayingTime(DefModel):
    projection: float
    decay: Share


class Coaches(DefModel):
    low: float
    high: float
    head_share: Share


class Winning(DefModel):
    last_season_games: Positive
    default: Share


class Scale(DefModel):
    low: float
    high: float


class Facilities(DefModel):
    capacity: tuple[int, int]
    prestige_share: Share


class InterestDef(DefModel):
    expected_prestige: Curve
    prestige_scale: Positive
    home_miles: Positive
    region_floor: Share
    pipeline_full: Positive
    playing_time: PlayingTime
    coaches: Coaches
    winning: Winning
    conference: Scale
    facilities: Facilities
    nil: dict[str, Share]
    scheme_fit_unknown: Share
    start: NonNegative
    gain: NonNegative
    saturation: Positive
    decay: NonNegative
    offer_boost: NonNegative
    offer_weekly: NonNegative

    @model_validator(mode="after")
    def _check(self) -> Self:
        _rising(self.expected_prestige, "expected_prestige")
        if not {"P4", "G6", "IND", "FCS"} <= set(self.nil):
            raise ValueError("nil must list the tiers P4, G6, IND and FCS")
        return self


class DecisionDef(DefModel):
    interest_weight: NonNegative
    appeal_weight: NonNegative
    commit_min: NonNegative
    margin: NonNegative
    force_readiness: Positive
    loyalty: NonNegative
    flip_margin: NonNegative
    flip_chance: Share
    decommit_below: NonNegative
    decommit_chance: Share


class Contact(DefModel):
    hours: Positive
    points: NonNegative
    max: int = Field(ge=0)


class CoachVisit(DefModel):
    hours: Positive
    points: NonNegative
    per_recruit: int = Field(ge=0)


class StaffSkill(DefModel):
    per_point: NonNegative
    rc_share: Share
    hc_share: Share
    position_per_point: NonNegative


class ActionsDef(DefModel):
    hours: Positive
    calls: Contact
    texts: Contact
    coach_visit: CoachVisit
    staff: StaffSkill
    board_max: int = Field(ge=1)
    open_offers_max: int = Field(ge=1)


class ScoutingDef(DefModel):
    points: int = Field(ge=0)
    cost: int = Field(ge=1)
    step: Share
    contact: Share
    overall_sd: NonNegative
    potential_sd: NonNegative
    width: NonNegative
    trait_at: Share


class OfficialVisits(DefModel):
    boost: NonNegative
    per_game: int = Field(ge=0)
    max_per_recruit: int = Field(ge=0)
    min_interest: NonNegative


class UnofficialVisits(DefModel):
    boost: NonNegative
    per_week: int = Field(ge=0)


class VisitResults(DefModel):
    big_win: NonNegative
    win: NonNegative
    loss: NonNegative
    big_loss: NonNegative
    big_margin: int = Field(ge=1)
    no_game: NonNegative


class VisitsDef(DefModel):
    official: OfficialVisits
    unofficial: UnofficialVisits
    results: VisitResults


class Window(DefModel):
    per_rank: Positive
    low_offset: float
    low_factor: NonNegative
    high_factor: Positive
    high_plus: NonNegative


class ProgramsDef(DefModel):
    class_cap: int = Field(ge=1)
    target_roster: int = Field(ge=1)
    class_min: int = Field(ge=0)
    board_factor: Positive
    every_weeks: int = Field(ge=1)
    offer_factor: Positive
    hours: tuple[float, float]
    points_per_hour: Positive
    top_share: Share
    elsewhere_effort: Share
    window: Window
    scouting_noise: NonNegative

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.class_min > self.class_cap:
            raise ValueError("class_min is above class_cap")
        return self


class SigningDef(DefModel):
    early_share: Share
    late_fill: bool


class AssistantDef(DefModel):
    suggestions: int = Field(ge=1)
    board_size: int = Field(ge=1)
    offers_per_need: float = Field(ge=0)
    drop_weeks: int = Field(ge=0)
    drop_standing: int = Field(ge=2)
    drop_gap: float = Field(ge=0)
    official_top: int = Field(ge=0)
    visit_interest: float = Field(ge=0, le=100)
    visits_a_week: int = Field(ge=0)


class RankingsDef(DefModel):
    sigma: Positive
    base: NonNegative


ChanceLabel = Literal["good", "reach", "long_shot"]


class ChancesDef(DefModel):
    prestige_weight: NonNegative
    proximity_weight: NonNegative
    standing: tuple[tuple[int, float], ...]
    not_recruiting: float
    committed_elsewhere: NonNegative
    labels: tuple[tuple[float, ChanceLabel], ...]

    @model_validator(mode="after")
    def _check(self) -> Self:
        cuts = [t for t, _ in self.labels]
        if not cuts or cuts != sorted(cuts, reverse=True):
            raise ValueError("chances: labels need thresholds from highest to lowest")
        tops = [n for n, _ in self.standing]
        if not tops or tops != sorted(tops):
            raise ValueError("chances: standing needs rising standings")
        return self


class RecruitingDef(DefModel):
    prospects: ProspectsDef
    interest: InterestDef
    decision: DecisionDef
    actions: ActionsDef
    scouting: ScoutingDef
    visits: VisitsDef
    programs: ProgramsDef
    signing: SigningDef
    assistant: AssistantDef
    rankings: RankingsDef
    chances: ChancesDef


class StateDef(DefModel):
    weight: NonNegative
    tilt: float
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    region: Region


class StatesDef(DefModel):
    states: dict[str, StateDef]

    @model_validator(mode="after")
    def _check(self) -> Self:
        missing = sorted(STATE_CODES - set(self.states))
        unknown = sorted(set(self.states) - STATE_CODES)
        if missing or unknown:
            raise ValueError(f"states: missing {missing}, unknown {unknown}")
        if sum(s.weight for s in self.states.values()) <= 0:
            raise ValueError("states: the weights' total must be above 0")
        return self


class RecruitingDefs(DefModel):
    rules: RecruitingDef
    states: dict[str, StateDef]


FOLDER = Path("recruiting")


def load_recruiting() -> RecruitingDefs:
    """data/config/recruiting/, read once per config folder."""
    return _recruiting(config_dir())


@cache
def _recruiting(root: Path) -> RecruitingDefs:
    folder = root / FOLDER
    rules = load_yaml(folder / "recruiting.yaml", RecruitingDef)
    states = load_yaml(folder / "states.yaml", StatesDef)
    try:
        return RecruitingDefs(rules=rules, states=states.states)
    except ValueError as exc:  # pragma: no cover: both halves are checked above
        raise DefinitionError(f"{folder}: {exc}") from exc
