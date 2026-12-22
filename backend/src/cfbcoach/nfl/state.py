"""An NFL season's progress in a career: the ``game_meta`` row ``nfl-<season>`` (JSON)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, select

from cfbcoach.persistence.schema import game_meta


class NflState(BaseModel):
    model_config = ConfigDict(extra="ignore")

    season: int
    scheduled: bool = False
    source: Literal["nflverse", "world", "formula"] | None = None
    # A career that met the NFL after its season had begun (an older save) plays it from the
    # next season: ``note`` says so on the NFL's pages.
    skipped: bool = False
    note: str | None = None
    seeds: dict[str, list[str]] = Field(default_factory=dict)  # "afc" -> seeds 1-7
    tick_week: int = 0  # the last NFL week whose injury clocks dropped
    news_week: int = 0  # the last regular-season week whose headlines were written
    clinched: dict[str, str] = Field(default_factory=dict)  # team -> "division" or "playoffs"
    all_pro: bool = False
    honors: bool = False
    done: bool = False  # the Super Bowl is played


def _key(season: int) -> str:
    return f"nfl-{season}"


def read_state(conn: Connection, season: int) -> NflState | None:
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == _key(season))).scalar()
    return None if raw is None else NflState.model_validate_json(raw)


def write_state(conn: Connection, state: NflState) -> None:
    conn.execute(game_meta.delete().where(game_meta.c.key == _key(state.season)))
    conn.execute(game_meta.insert(), [{"key": _key(state.season),
                                       "value": state.model_dump_json()}])
