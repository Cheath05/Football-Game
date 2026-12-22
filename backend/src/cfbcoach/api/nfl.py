"""The NFL's pages (docs/NFL.md "What's built", N2b): its scoreboard, standings and power
rankings, playoff picture and bracket, a team's season, a game's box score, the awards and
All-Pro teams, the leaders and Home's "Around the NFL". Shapes: frontend/src/api/nfl.ts."""

from typing import Any

from fastapi import APIRouter

from cfbcoach.api.career import _answers
from cfbcoach.api.routes import Session
from cfbcoach.nfl import queries

router = APIRouter(prefix="/api/nfl")


@router.get("/scoreboard")
def scoreboard(session: Session, season: int | None = None,
               week: int | None = None) -> dict[str, Any]:
    """A week's NFL games (the latest with a result by default), and its teams on a bye."""
    with session.read() as conn, _answers():
        return queries.scoreboard(conn, season, week)


@router.get("/standings")
def standings(session: Session, season: int | None = None) -> dict[str, Any]:
    """The divisions in order by the NFL's tiebreakers, the seeds and the power rankings."""
    with session.read() as conn, _answers():
        return queries.standings(conn, season)


@router.get("/playoffs")
def playoffs(session: Session, season: int | None = None) -> dict[str, Any]:
    """The playoff picture, the bracket, the champion and the Super Bowl's history."""
    with session.read() as conn, _answers():
        return queries.playoffs(conn, season)


@router.get("/teams/{team_key}")
def team_season(team_key: str, session: Session, season: int | None = None) -> dict[str, Any]:
    """An NFL team's season: record, place, division, games, stats and leaders."""
    with session.read() as conn, _answers():
        return queries.team_season(conn, team_key, season)


@router.get("/games/{game_id}")
def game_report(game_id: int, session: Session) -> dict[str, Any]:
    """An NFL game's box score (the GameReport shape, with no plays)."""
    with session.read() as conn, _answers():
        return queries.game_report(conn, game_id)


@router.get("/awards")
def awards(session: Session, season: int | None = None) -> dict[str, Any]:
    """The MVP, OPOY, DPOY, OROY, DROY and Super Bowl MVP, and the All-Pro teams."""
    with session.read() as conn, _answers():
        return queries.awards(conn, season)


@router.get("/leaders")
def leaders(session: Session, season: int | None = None) -> dict[str, Any]:
    """The NFL's leaders in each stat (the Leaders page's NFL switch)."""
    with session.read() as conn, _answers():
        return queries.leaders(conn, season)


@router.get("/around")
def around(session: Session) -> dict[str, Any] | None:
    """Home's "Around the NFL" card (null when the world has no NFL)."""
    with session.read() as conn, _answers():
        return queries.around(conn)
