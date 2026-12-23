"""The weekly flow's routes (docs/SEASON.md, "The weekly flow"): Home's to-do card, the scouting
report before a game, the summary after it, and undoing the last sim. Thin: the work is in
``career.weekly``, ``career.scout_report``, ``career.postgame`` and the session (the pre-sim
backups). Every route needs a loaded career (409 otherwise)."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from cfbcoach.api.career import GameLine, RankedTeam, TeamBrief
from cfbcoach.api.routes import OkOut, Session
from cfbcoach.career import queries
from cfbcoach.career.meta import CareerError

router = APIRouter(prefix="/api")


@contextmanager
def _answers() -> Iterator[None]:
    try:
        yield
    except queries.NotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except queries.NotPlayed as exc:
        raise HTTPException(409, str(exc)) from exc
    except CareerError as exc:
        raise HTTPException(422, str(exc)) from exc


# --- Home's to-do card ----------------------------------------------------------------------------


class TodoLink(BaseModel):
    to: str  # a page's path: "/roster"
    search: dict[str, str] | None = None  # its search: {"view": "depth"}


class TodoItem(BaseModel):
    key: str
    kind: Literal["depth", "injury", "plan", "recruiting", "deadline", "office", "staff"]
    title: str
    detail: str | None
    link: TodoLink
    action: Literal["plan_checked"] | None  # a button beside the link: "Keep my plan"


class TodoOut(BaseModel):
    items: list[TodoItem]  # most pressing first
    total: int  # before the card's limit


@router.get("/todo")
def todo(session: Session) -> TodoOut:
    from cfbcoach.career.weekly import todo as todo_items

    with session.read() as conn, _answers():
        return TodoOut.model_validate(todo_items(conn))


@router.post("/todo/plan-checked")
def plan_checked(session: Session) -> TodoOut:
    """Keep the game plan as it is for the coming game: the to-do item goes."""
    from cfbcoach.career.weekly import mark_plan_checked
    from cfbcoach.career.weekly import todo as todo_items

    with session.write() as conn, _answers():
        mark_plan_checked(conn)
        return TodoOut.model_validate(todo_items(conn))


# --- The scouting report --------------------------------------------------------------------------


class ScoutLine(BaseModel):
    key: str
    label: str
    value: str


class ScoutPlayer(BaseModel):
    id: int
    name: str
    position: str
    overall: int
    jersey: int | None
    class_label: str
    injury: str | None
    injury_weeks: int


class RecentResult(BaseModel):
    game_id: int
    result: Literal["W", "L", "T"]
    score: str  # theirs first: "31-24"
    where: Literal["vs", "at"]
    opponent: TeamBrief


class ScoutOpponent(RankedTeam):
    conference_record: str


class ScoutStats(BaseModel):
    games: int
    points_per_game: float | None
    points_allowed_per_game: float | None
    yards_per_game: float | None
    yards_allowed_per_game: float | None
    pass_share: float | None
    giveaways_per_game: float | None
    sacks_per_game: float | None
    run_ypc_allowed: float | None
    pass_ypa_allowed: float | None


class ScoutTip(BaseModel):
    coach: Literal["OC", "DC"]
    role: str  # "offensive coordinator"
    name: str | None  # his name; null with the job open
    metric: str | None
    text: str


class ScoutingOut(BaseModel):
    game: GameLine
    opponent: ScoutOpponent
    recent: list[RecentResult]  # newest first
    players: list[ScoutPlayer]  # its best, by overall
    offense: list[ScoutLine]
    defense: list[ScoutLine]
    stats: ScoutStats | None  # once it has played
    suggestions: list[ScoutTip]


@router.get("/scouting")
def scouting(session: Session, game_id: int | None = None) -> ScoutingOut:
    """The scouting report for one of the user's games (by default his next one)."""
    from cfbcoach.career.scout_report import scouting_report

    with session.read() as conn, _answers():
        return ScoutingOut.model_validate(scouting_report(conn, game_id))


# --- The summary after a game ---------------------------------------------------------------------


class SummaryPlayer(BaseModel):
    id: int
    name: str
    position: str
    team: TeamBrief | None
    line: str  # "22/31, 287 yds, 3 TD"


class KeyStat(BaseModel):
    key: str
    label: str
    ours: str
    theirs: str


class RankMove(BaseModel):
    status: Literal["pending", "unranked", "entered", "left", "up", "down", "same"]
    before: int | None
    after: int | None
    text: str


class InjuryRef(BaseModel):
    id: int
    name: str
    pos: str
    jersey: int | None = None


class GameInjury(BaseModel):
    player: InjuryRef
    kind: str
    weeks: int  # games out from the injury (0: back for the next)
    weeks_left: int  # still to miss now
    season_ending: bool
    text: str


class GameSummaryOut(BaseModel):
    game_id: int
    result: Literal["W", "L", "T"]
    score: str  # the user's first
    opponent: TeamBrief
    player_of_game: SummaryPlayer | None
    key_stats: list[KeyStat]
    ranking: RankMove
    injuries: list[GameInjury]


@router.get("/games/{game_id}/summary")
def game_summary(game_id: int, session: Session) -> GameSummaryOut:
    """The summary of one of the user's played games (422 for anyone else's)."""
    from cfbcoach.career.postgame import game_summary as summary

    with session.read() as conn, _answers():
        return GameSummaryOut.model_validate(summary(conn, game_id))


# --- Undo last sim --------------------------------------------------------------------------------


class UndoOut(BaseModel):
    available: bool
    reason: str | None  # why not, when it isn't
    season: int | None  # where it goes back to
    date: str | None
    phase: str | None
    week: int | None
    record: str | None


@router.get("/undo")
def undo_state(session: Session) -> UndoOut:
    """Whether the last sim can be undone, and to when."""
    slot = session.slot
    if slot is None:
        from cfbcoach.api.session import NoCareer

        raise NoCareer("no career loaded")
    info = session.saves.latest_presim(slot)
    career: dict[str, Any] = (info or {}).get("meta", {}).get("career") or {}
    reason = ("a game is being watched live: finish it first" if session.live is not None
              else "there's no sim to undo" if info is None else None)
    return UndoOut(available=reason is None, reason=reason, season=career.get("season"),
                   date=career.get("game_date"), phase=career.get("phase"),
                   week=career.get("week"), record=career.get("record"))


@router.post("/undo")
def undo(session: Session) -> OkOut:
    """Put the career back as it was before the last sim (409 while a game is watched live, 404
    with nothing to undo). Everything since is lost."""
    if session.busy and session.live is None:
        raise HTTPException(409, "the career is busy: try again when it's done")
    session.undo_sim()
    return OkOut()
