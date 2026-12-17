"""data/config/weekly.yaml: the weekly flow's numbers (Home's to-do card, the scouting report, the
post-game summary and the pre-sim backups). None of it changes how a game is played."""

from functools import cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel, Label, Unit
from cfbcoach.defs.loader import load_yaml


class TodoDef(DefModel):
    plan_days: int = Field(ge=0)
    recruiting_unused: Unit
    scouting_unused: bool
    signing_days: int = Field(ge=0)
    visit_days: int = Field(ge=0)
    max_items: int = Field(ge=1)


class ScoutRuleDef(DefModel):
    metric: str
    above: float | None = None
    below: float | None = None
    coach: Literal["OC", "DC"]
    text: Label

    @model_validator(mode="after")
    def _one_bound(self) -> Self:
        if (self.above is None) == (self.below is None):
            raise ValueError(f"{self.metric}: give one of above or below")
        return self


class ScoutingDef(DefModel):
    top_players: int = Field(ge=1)
    recent_games: int = Field(ge=0)
    formations: int = Field(ge=1)
    concepts: int = Field(ge=1)
    coverages: int = Field(ge=1)
    min_games: int = Field(ge=1)
    suggestions: int = Field(ge=1)
    per_coach: int = Field(ge=1)
    rules: tuple[ScoutRuleDef, ...]
    quiet: Label


class PostgameDef(DefModel):
    key_stats: tuple[Literal["total_yards", "pass_yds", "rush_yds", "turnovers", "third_down",
                             "possession", "first_downs", "penalties", "sacked"], ...]
    key_stats_shown: int = Field(ge=1)
    score: dict[Literal["passing", "rushing", "receiving", "defense", "kicking", "punting",
                        "returns"], dict[str, float]]
    winner_bonus: float


class UndoDef(DefModel):
    keep: int = Field(ge=1, le=5)


class WeeklyDef(DefModel):
    todo: TodoDef
    scouting: ScoutingDef
    postgame: PostgameDef
    undo: UndoDef


def load_weekly() -> WeeklyDef:
    return _weekly(config_dir())


@cache
def _weekly(root: Path) -> WeeklyDef:
    return load_yaml(root / "weekly.yaml", WeeklyDef)
