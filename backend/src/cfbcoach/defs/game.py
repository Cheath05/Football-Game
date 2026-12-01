"""The game itself (data/config/game.yaml): its name, when a career starts, where the ratings
come from, and the build roadmap the start page shows."""

from datetime import date
from typing import Literal, Self

from pydantic import model_validator

from cfbcoach.defs.common import DefModel, Label

MilestoneStatus = Literal["done", "current", "planned"]


class MilestoneDef(DefModel):
    id: Label  # "M0"
    title: Label
    summary: Label
    status: MilestoneStatus


class GameDef(DefModel):
    name: Label
    first_season: int  # the season a new career starts in
    career_start: date  # written in ISO 8601 ("2026-07-01")
    ratings_source: Label
    roadmap: tuple[MilestoneDef, ...]

    @model_validator(mode="after")
    def _check_roadmap(self) -> Self:
        ids = [m.id for m in self.roadmap]
        repeated = sorted({i for i in ids if ids.count(i) > 1})
        if repeated:
            raise ValueError(f"roadmap ids appear more than once: {repeated}")
        current = [m.id for m in self.roadmap if m.status == "current"]
        if len(current) > 1:
            raise ValueError(f"only one milestone can be current, not {current}")
        return self
