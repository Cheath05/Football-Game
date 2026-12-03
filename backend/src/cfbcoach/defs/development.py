"""data/config/development.yaml: progression, freshman classes and prestige at the rollover."""

from functools import cache
from pathlib import Path

from pydantic import Field

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel
from cfbcoach.defs.loader import load_yaml


class ProgressionDef(DefModel):
    gain: dict[int, float]  # by the year in the program just finished
    sd: float = Field(ge=0)
    trait: dict[str, float]  # normal, impact, star, elite


class FreshmenDef(DefModel):
    class_min: int = Field(ge=0)
    class_max: int = Field(ge=1)
    base: str  # a point of the position's overalls ("p25")
    drop: float
    prestige_lift: float
    sd: float = Field(ge=0)
    min_overall: int = Field(ge=1, le=99)
    home_state_share: float = Field(ge=0, le=1)


class BalanceDef(DefModel):
    starters: bool
    max_shift: int = Field(ge=0)


class PrestigeDef(DefModel):
    win_pct: float
    conference_title: float
    playoff: float
    national_title: float
    regression: float = Field(ge=0, le=1)
    max_change: int = Field(ge=0)


class DevelopmentDef(DefModel):
    progression: ProgressionDef
    balance: BalanceDef
    freshmen: FreshmenDef
    prestige: PrestigeDef


def load_development() -> DevelopmentDef:
    return _development(config_dir())


@cache
def _development(root: Path) -> DevelopmentDef:
    return load_yaml(root / "development.yaml", DevelopmentDef)
