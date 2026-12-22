"""A career's state: the ``game_meta`` row ``career`` (docs/SEASON.md, CareerMeta). The start page
reads ``school``, ``abbr``, ``coach``, ``season``, ``record`` and ``game_date`` from it."""

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, select

from cfbcoach.persistence.schema import game_meta

CAREER_KEY = "career"
CareerMode = Literal["classic", "coach"]
League = Literal["ncaa", "nfl"]
Phase = Literal["preseason", "regular", "postseason", "offseason"]
CfpFormat = Literal["auto", "12", "24"]


class CareerError(Exception):
    """A career can't do what was asked (an unknown team, a slot without a career...)."""


class CareerSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The playoff format: by the season's own rules ("auto": 12 teams in 2026, 24 from 2027),
    # or one of them for every season.
    cfp_format: CfpFormat = "auto"
    # Classic mode: whether the athletic director can fire the user (coach mode: always).
    allow_firing: bool = False
    # Quick results (career/quick.py): games between two FBS teams from conferences the user
    # doesn't follow are played on the score model, with player lines made up from the result.
    # Followed: his own conference and those listed here.
    quick_results: bool = False
    followed: list[str] = Field(default_factory=list)  # conference keys
    # The user's favourite NFL team (its key): its games are never quick results, its news is
    # marked and Sim to goes to its next game (nfl/favorite.py). None: he hasn't picked one.
    nfl_team: str | None = None


class CareerMeta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: CareerMode
    # The league he coaches in: college football, or the NFL (``team`` is then the key of the club
    # he runs as head coach and general manager; nfl/user.py). It can change with his job.
    league: League = "ncaa"
    team: str  # the user's team key
    school: str
    abbr: str
    coach: str
    season: int
    game_date: str  # ISO date: the career's today
    phase: Phase
    week: int | None  # the next week to be played; None outside the season
    record: str  # the user's team: "7-2 (4-2)"
    # Drawn when the career starts (in the API, never in the sim); every stream derives from it.
    # Below 2**53, so it survives JavaScript.
    seed: int = Field(ge=0, lt=2**53)
    settings: CareerSettings = Field(default_factory=CareerSettings)


def read_career(conn: Connection) -> CareerMeta:
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == CAREER_KEY)).scalar()
    if raw is None:
        raise CareerError("this database has no career")
    return CareerMeta.model_validate(json.loads(raw))


def write_career(conn: Connection, meta: CareerMeta) -> None:
    conn.execute(game_meta.delete().where(game_meta.c.key == CAREER_KEY))
    conn.execute(game_meta.insert(), [{"key": CAREER_KEY, "value": meta.model_dump_json()}])


def calendar_format_season(meta: CareerMeta) -> int | None:
    """The season whose calendar format the career's playoff setting asks for (None: the
    season's own). 2026 is the last 12-team season and 2027 the first 24-team one."""
    return {"auto": None, "12": 2026, "24": 2027}[meta.settings.cfp_format]
