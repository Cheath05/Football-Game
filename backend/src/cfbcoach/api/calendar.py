"""The calendar page's route (docs/SEASON.md, "The calendar"): the season's days, the user's games
and the key dates. Simming to a day is ``POST /api/career/advance {to: "date", date}``."""

from fastapi import APIRouter
from pydantic import BaseModel

from cfbcoach.api.career import GameLine, _answers
from cfbcoach.api.routes import Session
from cfbcoach.career.calendar_view import calendar

router = APIRouter(prefix="/api")


class KeyDate(BaseModel):
    key: str
    label: str
    kind: str  # season | poll | recruiting | postseason | cfp | bowls | portal | draft
    start: str
    end: str  # the same as start for a single day


class SimTarget(BaseModel):
    key: str  # next-game | early-signing | selection | portal | signing-day | nfl-team | super-bowl
    label: str
    date: str


class CalendarOut(BaseModel):
    season: int
    today: str
    phase: str
    start: str  # the season's first day (July 1)
    end: str  # the next season's first day (the rollover)
    last_stop: str | None  # the latest day a date advance reaches (None: a past season)
    game_day: int | None  # the user's game waiting today (Continue stopped on his game day)
    games: list[GameLine]  # the user's, every kind; the opponent's rank going into the game
    dates: list[KeyDate]
    targets: list[SimTarget]  # Continue's "Sim to" days still ahead, soonest first


@router.get("/calendar")
def season_calendar(session: Session, season: int | None = None) -> CalendarOut:
    with session.read() as conn, _answers():
        return CalendarOut.model_validate(calendar(conn, season))
