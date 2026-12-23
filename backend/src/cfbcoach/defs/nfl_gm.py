"""The user's side of an NFL front office, data/config/leagues/nfl/gm.yaml (docs/NFL.md, N4b): his
assistant's areas, what players want from him, how the other clubs trade with him, and how much his
scouts see."""

from functools import cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel, Unit
from cfbcoach.defs.loader import NFL_FOLDER, load_yaml

NonNegative = Annotated[float, Field(ge=0.0)]
Area = Literal["contracts", "free_agency", "trades", "squads", "draft"]
AREAS: tuple[Area, ...] = ("contracts", "free_agency", "trades", "squads", "draft")


class AssistantDef(DefModel):
    areas: dict[Area, bool]
    log: Annotated[int, Field(ge=1)]


class TermsDef(DefModel):
    no_guarantee: Unit
    more_guarantee: Unit
    all_guaranteed: Unit
    one_year: Unit
    one_year_from: Unit


class FreeAgentsDef(DefModel):
    floor: Unit
    lowest: Unit
    long_deals: Unit
    waits: Unit


class GmResignDef(DefModel):
    mood: tuple[NonNegative, NonNegative]
    winning: Unit
    tests_market: Unit
    test_premium: Unit


class GmTradesDef(DefModel):
    stack: Annotated[float, Field(ge=1.0)]
    pieces: Annotated[int, Field(ge=1)]
    future: Unit
    outlook: Unit
    flip_days: Annotated[int, Field(ge=0)]
    hurt: Annotated[int, Field(ge=1)]
    finds: Annotated[int, Field(ge=1)]


class OffersDef(DefModel):
    spring: Annotated[int, Field(ge=0)]
    weeks: dict[int, int]
    chance: Unit
    days: Annotated[int, Field(ge=1)]
    max_open: Annotated[int, Field(ge=0)]
    value: tuple[NonNegative, NonNegative]
    pays: tuple[Unit, Unit]


class GmScoutingDef(DefModel):
    grade: Unit
    overall_sd: NonNegative
    half_width: Annotated[int, Field(ge=0)]
    board: Annotated[int, Field(ge=1)]
    clock_offers: Annotated[int, Field(ge=0)]


class GmDef(DefModel):
    assistant: AssistantDef
    terms: TermsDef
    sunk_most: Unit
    tag_again: Unit
    free_agents: FreeAgentsDef
    resign: GmResignDef
    trades: GmTradesDef
    offers: OffersDef
    scouting: GmScoutingDef


def load_gm() -> GmDef:
    """data/config/leagues/nfl/gm.yaml, read once per config folder."""
    return _gm(config_dir())


@cache
def _gm(root: Path) -> GmDef:
    return load_yaml(root / NFL_FOLDER / "gm.yaml", GmDef)
