"""data/config/coach.yaml: the user's coaching career (M9)."""

from functools import cache
from pathlib import Path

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


class CoachDef(DefModel):
    reputation: ReputationDef
    contract: ContractDef
    hot_seat: HotSeatDef
    offers: OffersDef


def load_coach() -> CoachDef:
    return _coach(config_dir())


@cache
def _coach(root: Path) -> CoachDef:
    return load_yaml(root / "coach.yaml", CoachDef)
