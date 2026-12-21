"""data/config/coach.yaml: the user's coaching career (M9)."""

from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import Field

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel, Label
from cfbcoach.defs.loader import load_yaml


class ReputationDef(DefModel):
    coach_start: float
    classic_base: float
    classic_per_prestige: float
    per_win_over: float
    conference_title: float
    playoff: float
    playoff_win: float
    national_title: float
    bowl_win: float
    bowl: float
    recruiting_per_star: float
    development: float
    fired: float
    max_change: float = Field(gt=0)


class ContractYearsDef(DefModel):
    coach: int = Field(ge=1)
    classic: int = Field(ge=1)
    new_job: int = Field(ge=1)


class ContractDef(DefModel):
    years: ContractYearsDef
    extend_below: int
    extend_when: float
    extension: int = Field(ge=1)
    buyout_share: float = Field(ge=0, le=1)


class HeatLabelDef(DefModel):
    at: float
    label: Label


class HotSeatDef(DefModel):
    base: float
    per_win_short: float
    last_season: float
    reputation: float
    first_season: float
    labels: tuple[HeatLabelDef, ...] = Field(min_length=1)
    fire_from: float
    fire_chance_at_100: float = Field(ge=0, le=1)

    def label(self, heat: float) -> str:
        return next((h.label for h in self.labels if heat >= h.at), self.labels[-1].label)


class OffersDef(DefModel):
    max: int = Field(ge=0)
    above_reputation: float
    step_up: int
    chance: float = Field(ge=0, le=1)
    decommit_chance: float = Field(ge=0, le=1)


GoalKind = Literal["wins", "playoff", "bowl", "conference_title", "conference_top", "rival",
                   "recruiting"]


class GoalRuleDef(DefModel):
    """One of the athletic director's goals, for programs of a prestige range."""

    kind: GoalKind
    min_prestige: int = Field(default=0, ge=0, le=100)
    max_prestige: int = Field(default=100, ge=0, le=100)
    top: int | None = Field(default=None, ge=1)  # conference_top, recruiting: the place needed
    share: float | None = Field(default=None, gt=0, le=1)  # conference_top: the top share
    offset: float = 0.0  # wins: added to the AD's expected wins before rounding
    within: int = Field(default=10, ge=0)  # rival: a rival this much less prestigious or more


class GoalEffectsDef(DefModel):
    """How the goals move the hot seat and reputation (bounded either way)."""

    heat_per_missed: float = Field(ge=0)  # this season, per goal missed
    heat_per_met: float = Field(ge=0)  # cooler, per goal met
    in_play_share: float = Field(ge=0, le=1)  # a goal behind or on track counts this much
    heat_cap: float = Field(ge=0)
    last_missed: float = Field(ge=0)  # per goal missed last season (at this school)
    last_met: float = Field(ge=0)
    last_cap: float = Field(ge=0)
    reputation_per_met: float = Field(ge=0)  # at the season's end
    reputation_per_missed: float = Field(ge=0)


class GoalsDef(DefModel):
    most: int = Field(ge=1, le=6)  # goals a season
    wins_lowest: int = Field(ge=0)
    wins_highest: int = Field(ge=0)
    bowl_wins: int = Field(ge=1)  # wins that make a team bowl-eligible
    class_judged_at: int = Field(ge=1)  # commits before a class short of its mark is "behind"
    rules: tuple[GoalRuleDef, ...] = Field(min_length=1)
    effects: GoalEffectsDef


class CoachDef(DefModel):
    reputation: ReputationDef
    contract: ContractDef
    hot_seat: HotSeatDef
    offers: OffersDef
    goals: GoalsDef


def load_coach() -> CoachDef:
    return _coach(config_dir())


@cache
def _coach(root: Path) -> CoachDef:
    return load_yaml(root / "coach.yaml", CoachDef)
