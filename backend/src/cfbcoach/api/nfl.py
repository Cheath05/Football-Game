"""The NFL's pages (docs/NFL.md "What's built", N2b): its scoreboard, standings and power
rankings, playoff picture and bracket, a team's season, a game's box score, the awards and
All-Pro teams, the leaders and Home's "Around the NFL"; and the front office's (N3): a club's cap
and contracts, a pro's contract, transactions, free agents, the draft and the user's former
players. Shapes: frontend/src/api/nfl.ts and nflFront.ts."""

from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from cfbcoach.api.career import _answers
from cfbcoach.api.routes import Session
from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.nfl import favorite, front_queries, queries
from cfbcoach.nfl import home as pro_home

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
    """An NFL game's box score (the GameReport shape, with no plays), with ``watchable`` (it can
    be watched again) or ``watch_note`` (why it can't)."""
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


@router.get("/home")
def home(session: Session) -> dict[str, Any]:
    """An NFL user's Home: his division, the playoff picture, injuries, leaders, coordinators,
    front-office decisions and the days ahead (422 for a college coach)."""
    with session.read() as conn, _answers():
        if read_career(conn).league != "nfl":
            raise CareerError("you coach in college football")
        return pro_home.home(conn)


@router.get("/around")
def around(session: Session) -> dict[str, Any] | None:
    """Home's "Around the NFL" card (null when the world has no NFL)."""
    with session.read() as conn, _answers():
        return queries.around(conn)


class FavoriteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    team: str | None  # an NFL team's key, or null for none


@router.get("/favorite")
def get_favorite(session: Session) -> dict[str, Any]:
    """The user's favourite NFL team and the teams to pick from (Settings)."""
    with session.read() as conn, _answers():
        return queries.favorite_choice(conn)


@router.put("/favorite")
def put_favorite(body: FavoriteIn, session: Session) -> dict[str, Any]:
    """Pick the favourite team: its games are never quick results from now on, its news is
    marked, and Sim to goes to its next game."""
    with session.write() as conn, _answers():
        favorite.choose(conn, body.team)
        return queries.favorite_choice(conn)


# --- The front office (N3) ------------------------------------------------------------------------


@router.get("/teams/{team_key}/books")
def club_books(team_key: str, session: Session) -> dict[str, Any]:
    """A club's cap, every contract, its dead money and its draft picks."""
    with session.read() as conn, _answers():
        return front_queries.club_books(conn, team_key)


@router.get("/players/{player_id}/contract")
def player_contract(player_id: int, session: Session) -> dict[str, Any] | None:
    """A pro's contract by year, his market value and his moves (null for a college player)."""
    with session.read() as conn, _answers():
        return front_queries.player_contract(conn, player_id)


@router.get("/transactions")
def transactions(session: Session, season: int | None = None, group: str | None = None,
                 team: str | None = None, everything: bool = False,
                 offset: int = 0) -> dict[str, Any]:
    """The league's moves, newest first, 60 at a time (``everything``: the small ones too)."""
    with session.read() as conn, _answers():
        return front_queries.transactions(conn, season, group, team, everything, max(0, offset))


@router.get("/free-agents")
def free_agents(session: Session, position: str | None = None) -> dict[str, Any]:
    """Pros without a club, the best first, with what each asks."""
    with session.read() as conn, _answers():
        return front_queries.free_agents(conn, position)


@router.get("/draft")
def draft(session: Session, year: int | None = None) -> dict[str, Any]:
    """An NFL Draft by round (the latest by default), or its order before it is held."""
    with session.read() as conn, _answers():
        return front_queries.draft(conn, year)


@router.get("/former")
def former_players(session: Session) -> dict[str, Any]:
    """The pros from the schools the user has coached."""
    with session.read() as conn, _answers():
        return front_queries.former_players(conn)
