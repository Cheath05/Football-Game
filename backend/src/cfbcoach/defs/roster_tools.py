"""data/config/roster_tools.yaml: comparing two players, the potential tiers of the roster's
filter and the backups a position needs next season (the depth chart's thin-position warnings)."""

from functools import cache
from pathlib import Path
from typing import Self

from pydantic import Field, model_validator

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel, Label, Slug
from cfbcoach.defs.loader import load_yaml
from cfbcoach.domain.positions import POSITION_KEYS


class CompareDef(DefModel):
    key_attributes: int = Field(ge=1, le=40)
    candidates: int = Field(ge=1, le=200)


class TierDef(DefModel):
    key: Slug
    label: Label
    min: int = Field(ge=0, le=99)


class RosterToolsDef(DefModel):
    compare: CompareDef
    potential_tiers: tuple[TierDef, ...]
    backups: dict[str, int]

    @model_validator(mode="after")
    def _check(self) -> Self:
        if set(self.backups) != set(POSITION_KEYS):
            raise ValueError("backups needs every position")
        if any(n < 0 for n in self.backups.values()):
            raise ValueError("backups can't be negative")
        mins = [t.min for t in self.potential_tiers]
        if not mins or mins != sorted(mins, reverse=True) or len(set(mins)) != len(mins):
            raise ValueError("potential_tiers: best first, each with a lower min")
        if mins[-1] != 0:
            raise ValueError("potential_tiers: the last tier's min must be 0")
        if len({t.key for t in self.potential_tiers}) != len(self.potential_tiers):
            raise ValueError("potential_tiers: keys repeat")
        return self

    def tier(self, potential: int) -> str:
        """The key of the tier a potential (an estimate or a range's middle) falls in."""
        return next(t.key for t in self.potential_tiers if potential >= t.min)


def load_roster_tools() -> RosterToolsDef:
    return _roster_tools(config_dir())


@cache
def _roster_tools(root: Path) -> RosterToolsDef:
    return load_yaml(root / "roster_tools.yaml", RosterToolsDef)
