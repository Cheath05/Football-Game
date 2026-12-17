"""data/config/football/quick.yaml: the player lines made up for quick results (career/quick.py)."""

from functools import cache
from pathlib import Path

from pydantic import Field

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel
from cfbcoach.defs.loader import load_yaml

Shares = dict[str, float]  # depth-chart spot ("RB2") -> its share


class ReturnersDef(DefModel):
    kick: tuple[str, ...] = Field(min_length=1)
    punt: tuple[str, ...] = Field(min_length=1)


class QuickDef(DefModel):
    yards_base: float
    yards_per_point: float
    yards_sd: float = Field(ge=0)
    pass_share: float = Field(gt=0, lt=1)
    pass_share_sd: float = Field(ge=0)
    pass_td_share: float = Field(ge=0, le=1)
    yards_per_attempt: float = Field(gt=0)
    yards_per_attempt_sd: float = Field(ge=0)
    completion: float = Field(gt=0, lt=1)
    completion_sd: float = Field(ge=0)
    int_per_attempt: float = Field(ge=0, lt=1)
    sack_per_attempt: float = Field(ge=0, lt=1)
    sack_yards: float = Field(ge=0)
    yards_per_carry: float = Field(gt=0)
    yards_per_carry_sd: float = Field(ge=0)
    fumbles_lost: float = Field(ge=0)
    fg_miss: float = Field(ge=0, lt=1)
    possessions: int = Field(ge=1)
    punt_avg: float = Field(gt=0)
    in20_share: float = Field(ge=0, le=1)
    tackles_per_play: float = Field(gt=0)
    tfl_per_game: float = Field(ge=0)
    pd_share: float = Field(ge=0, le=1)
    kick_return_share: float = Field(ge=0, le=1)
    kick_return_avg: float = Field(ge=0)
    punt_return_share: float = Field(ge=0, le=1)
    punt_return_avg: float = Field(ge=0)
    carries: Shares
    targets: Shares
    tackles: Shares
    sacks: Shares
    tfl: Shares
    interceptions: Shares
    breakups: Shares
    returners: ReturnersDef


def load_quick() -> QuickDef:
    return _quick(config_dir())


@cache
def _quick(root: Path) -> QuickDef:
    return load_yaml(root / "football" / "quick.yaml", QuickDef)
