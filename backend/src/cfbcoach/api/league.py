"""The wider world's routes: the national leaders, the rivalry trophies, and the quick-results
setting. Thin: the work is in ``cfbcoach.history.leaders``, ``cfbcoach.career.trophies`` and
``cfbcoach.career.quick``. Every route needs a loaded career (409 otherwise). (The AD's goals
come with GET /api/coach.)"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection

from cfbcoach.api.career import TeamBrief, _answers
from cfbcoach.api.history_routes import PlayerRef
from cfbcoach.api.routes import Session
from cfbcoach.career.meta import read_career, write_career
from cfbcoach.career.teams import load_teams_info
from cfbcoach.career.trophies import trophies_view
from cfbcoach.history import leaders as leaders_mod
from cfbcoach.nfl.season import FOLLOW_KEY as NFL_FOLLOW
from cfbcoach.nfl.teams import has_nfl

router = APIRouter(prefix="/api")


# --- National leaders ---------------------------------------------------------------------------


class Leader(BaseModel):
    rank: int
    player: PlayerRef
    team: TeamBrief
    value: float
    shown: str  # the value as shown: "3,412", "171.4"
    line: str  # the context: "212/318 (66.7%), 27 TD, 6 INT · 10 games"


class LeaderStat(BaseModel):
    key: str
    label: str
    group: str  # Passing, Rushing, Receiving, Defense
    leaders: list[Leader]


class ConferenceRef(BaseModel):
    key: str
    short_name: str
    name: str


class LeadersOut(BaseModel):
    season: int
    seasons: list[int]  # the career's, newest first
    current: bool  # the season being played (its lines so far)
    conference: str | None  # null: the whole FBS
    conferences: list[ConferenceRef]
    min_rating_attempts: float  # passer rating: attempts per team game, at least
    categories: list[LeaderStat]


@router.get("/leaders")
def get_leaders(session: Session, season: int | None = None,
                conference: str | None = None) -> LeadersOut:
    """The FBS's leaders in each stat, this season (default) or a past one, in one conference
    or all of them."""
    with session.read() as conn, _answers():
        try:
            return LeadersOut.model_validate(leaders_mod.leaders(conn, season, conference))
        except leaders_mod.NoSeason as exc:
            raise HTTPException(404, str(exc)) from exc


# --- Rivalry trophies ---------------------------------------------------------------------------


class SeriesWins(BaseModel):
    team: str  # key
    wins: int


class TrophyMeeting(BaseModel):
    season: int
    game_id: int
    date: str
    home: str
    away: str
    home_score: int | None
    away_score: int | None
    winner: str | None


class TrophyNext(BaseModel):
    game_id: int
    date: str
    season: int


class TrophyOut(BaseModel):
    key: str
    name: str  # "Paul Bunyan Trophy"
    rivalry: str | None  # the game's own name when it differs ("Big Game")
    teams: list[TeamBrief]
    holder: TeamBrief | None  # null: not yet played in this career
    held_since: int | None  # the season the holder's streak began
    series: list[SeriesWins]  # meetings won in this career, by team
    meetings: list[TrophyMeeting]  # newest first
    next_game: TrophyNext | None


class TrophyWon(BaseModel):
    key: str
    name: str
    game_id: int
    school: str  # the school the user coached then
    opponent: TeamBrief


class TrophySeason(BaseModel):
    season: int
    trophies: list[TrophyWon]


class TrophiesOut(BaseModel):
    team: TeamBrief  # the user's
    trophies: list[TrophyOut]  # every trophy game, by name
    yours: list[str]  # the keys of those his school plays for
    holding: list[str]  # ...and of those it holds
    won: list[TrophySeason]  # his trophies won, newest season first


@router.get("/trophies")
def get_trophies(session: Session) -> TrophiesOut:
    with session.read() as conn, _answers():
        return TrophiesOut.model_validate(trophies_view(conn))


# --- Quick results (Settings) -------------------------------------------------------------------


class QuickResultsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    on: bool
    followed: list[str] = Field(default_factory=list, max_length=20)  # conference keys


class QuickResultsOut(BaseModel):
    on: bool
    own: str  # the user's conference: always followed ("" for an NFL user)
    followed: list[str]  # the others he follows
    conferences: list[ConferenceRef]  # the FBS conferences (and independents) to pick from


def _quick_out(conn: Connection) -> QuickResultsOut:
    meta = read_career(conn)
    teams = load_teams_info(conn, meta.season)
    # an NFL user's own club is always played in full (nfl/season.py): no conference is his
    own = teams.by_key[meta.team].conference if meta.league == "ncaa" else ""
    short: dict[str, str] = {}
    for t in teams.by_key.values():
        if t.level == "FBS":
            short[t.conference] = t.conference_name
    conferences = [ConferenceRef(key=k, short_name=s, name=teams.conference_names.get(k, s))
                   for k, s in sorted(short.items(), key=lambda kv: kv[1])]
    if has_nfl(conn):  # the NFL's regular season: quick unless followed (nfl/season.py)
        conferences.append(ConferenceRef(key=NFL_FOLLOW, short_name="NFL",
                                         name="The NFL's regular season"))
    return QuickResultsOut(
        on=meta.settings.quick_results, own=own,
        followed=[c for c in meta.settings.followed if c != own], conferences=conferences)


@router.get("/settings/quick-results")
def get_quick_results(session: Session) -> QuickResultsOut:
    with session.read() as conn, _answers():
        return _quick_out(conn)


@router.put("/settings/quick-results")
def put_quick_results(body: QuickResultsIn, session: Session) -> QuickResultsOut:
    """Turn quick results on or off, and pick the conferences followed besides the user's."""
    with session.write() as conn, _answers():
        meta = read_career(conn)
        teams = load_teams_info(conn, meta.season)
        fbs = {t.conference for t in teams.by_key.values() if t.level == "FBS"}
        if has_nfl(conn):
            fbs.add(NFL_FOLLOW)
        unknown = sorted(set(body.followed) - fbs)
        if unknown:
            raise HTTPException(422, f"not FBS conferences: {', '.join(unknown)}")
        settings = meta.settings.model_copy(update={
            "quick_results": body.on, "followed": sorted(set(body.followed))})
        write_career(conn, meta.model_copy(update={"settings": settings}))
        return _quick_out(conn)
