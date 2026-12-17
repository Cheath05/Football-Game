"""The roster's tools (docs/SEASON.md, "Player information"): comparing two people side by side
(career/compare.py), the depth chart's warnings for positions thin next season (career/thin.py)
and the potential tiers the roster's filter offers (roster_tools.yaml). All need a career."""

from fastapi import APIRouter
from pydantic import BaseModel

from cfbcoach.api.career import TeamBrief, _answers
from cfbcoach.api.money import _ready
from cfbcoach.api.routes import Session
from cfbcoach.career.meta import read_career
from cfbcoach.career.teams import load_teams_info
from cfbcoach.defs.roster_tools import load_roster_tools

router = APIRouter(prefix="/api")


# --- Shapes --------------------------------------------------------------------------------


class ComparePotential(BaseModel):
    """As the game shows it: the staff's estimate (``own``) or a scouted range (``value`` its
    middle); the trait for the user's own players and well-scouted recruits."""
    value: int
    low: int
    high: int
    trait: str | None
    own: bool
    tier: str  # roster_tools.yaml's potential tier


class CompareStats(BaseModel):
    season: int
    games: int
    current: bool  # the season still being played
    stats: dict[str, dict[str, float]]  # group -> field -> total, as the player page's


class CompareSide(BaseModel):
    ref: str  # p<id> or r<id>
    kind: str  # player or recruit
    id: int
    name: str
    position: str
    position_label: str
    where: str  # "Your roster", "Transfer portal · from Texas", "Recruit · class of 2027"
    team: TeamBrief | None  # his school, or the one a recruit committed to
    class_label: str  # Fr ... 5th, or HS for a recruit
    seasons_left: int | None  # a player's eligibility, counting this season
    class_year: int | None  # a recruit's class
    height_in: int
    weight_lb: int
    overall: tuple[int, int]  # a player's (the same twice), or a recruit's scouted range
    knowledge: float | None  # a recruit's scouting, 0-1
    potential: ComparePotential | None
    stars: int | None
    national_rank: int | None
    fit: int | None  # 0-100 in the user's playbooks; null: they don't lean on his position
    attributes: dict[str, int] | None  # a player's ratings; a recruit's stay hidden
    stats: CompareStats | None  # a player's latest season with a stat line


class CompareAttribute(BaseModel):
    key: str
    abbr: str
    label: str


class CompareOut(BaseModel):
    a: CompareSide
    b: CompareSide | None
    attributes: list[CompareAttribute]  # the key ratings: the first's position's, then the second's


class Candidate(BaseModel):
    ref: str
    kind: str
    name: str
    position: str
    where: str  # "Your roster", "Portal · TEX", "Recruiting board", "Your class"
    class_label: str
    overall: tuple[int, int]
    stars: int | None


class CandidatesOut(BaseModel):
    rows: list[Candidate]


class ThinPosition(BaseModel):
    position: str
    label: str
    starters: int  # the depth chart's starting slots
    backups: int  # wanted behind them
    needed: int
    returning: int  # returners counted on
    leaving: int  # returners likely to leave (out of eligibility isn't counted here)
    transfers: int  # committed to the team
    commits: int  # the class
    projected: int
    short: int
    no_starter: bool  # nobody coming is good enough to start: the portal's job


class ThinOut(BaseModel):
    season: int
    next_season: int
    portal_open: bool
    positions: list[ThinPosition]  # only the thin ones


class PotentialTier(BaseModel):
    key: str
    label: str
    min: int


class PotentialTiersOut(BaseModel):
    tiers: list[PotentialTier]  # best first


# --- Endpoints ------------------------------------------------------------------------------


@router.get("/compare")
def get_compare(session: Session, a: str, b: str | None = None) -> CompareOut:
    """Two people side by side: ``a`` and ``b`` are p<id> (a player) or r<id> (a recruit).
    404 for nobody, 422 for a bad reference."""
    from cfbcoach.career.compare import compare

    with session.read() as conn, _answers():
        meta = read_career(conn)
        return CompareOut.model_validate(
            compare(conn, meta, load_teams_info(conn, meta.season), a, b or None))


@router.get("/compare/candidates")
def get_compare_candidates(session: Session, q: str | None = None,
                           position: str | None = None, exclude: str | None = None,
                           limit: int | None = None) -> CandidatesOut:
    """Whom to compare with: the user's roster, the portal's entrants and the class's prospects
    on his board or in his class (any prospect, searching by name); ``position``'s first."""
    from cfbcoach.career.compare import candidates

    with session.read() as conn, _answers():
        meta = read_career(conn)
        return CandidatesOut(rows=[Candidate.model_validate(r) for r in candidates(
            conn, meta, load_teams_info(conn, meta.season), q=q, position=position,
            exclude=exclude, limit=limit)])


@router.get("/roster/thin")
def get_thin_positions(session: Session) -> ThinOut:
    """Positions short of their starters and backups next season (career/thin.py)."""
    from cfbcoach.career.thin import thin_view

    _ready(session)
    with session.read() as conn, _answers():
        meta = read_career(conn)
        return ThinOut.model_validate(thin_view(conn, meta, load_teams_info(conn, meta.season)))


@router.get("/potential-tiers")
def get_potential_tiers() -> PotentialTiersOut:
    """The potential tiers (roster_tools.yaml), best first."""
    return PotentialTiersOut(tiers=[PotentialTier(key=t.key, label=t.label, min=t.min)
                                    for t in load_roster_tools().potential_tiers])
