"""data/config/history.yaml: awards, All-Americans, the draft, records and the Hall of Fame."""

from functools import cache
from pathlib import Path

from pydantic import Field

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel
from cfbcoach.defs.loader import load_yaml


class TeamTermDef(DefModel):
    win: float
    ap: float
    weight: float


class WeightDef(DefModel):
    production: float = Field(ge=0)
    rating: float = Field(ge=0)


class HeismanDef(DefModel):
    voters: int = Field(ge=1)
    voter_noise: float = Field(ge=0)
    candidates: int = Field(ge=4)
    finalists: int = Field(ge=1)
    shown: int = Field(ge=1)
    team_weight: float = Field(ge=0)
    position: dict[str, float]
    tier: dict[str, float] = {}  # by the team's conference tier
    # The Heisman watch shows once this many weeks of the season have been played.
    watch_after_weeks: int = Field(default=2, ge=0)


class CoachDef(DefModel):
    expected_ranked: tuple[float, float]
    expected_unranked: tuple[float, float]


class AwardDef(DefModel):
    key: str
    name: str
    about: str
    positions: tuple[str, ...] = ()
    score: str | None = None  # "heisman", "rating", or None: each position's own score


class AwardsDef(DefModel):
    min_games: int = Field(ge=1)
    noise: float = Field(ge=0)
    team: TeamTermDef
    weights: dict[str, WeightDef]
    production: dict[str, float]
    heisman: HeismanDef
    coach: CoachDef
    list: tuple[AwardDef, ...]
    finalists: int = Field(ge=0)


class AllTeamsDef(DefModel):
    slots: dict[str, int]
    all_america: int = Field(ge=1)
    all_conference: int = Field(ge=1)


class DeclareDef(DefModel):
    class_year: int
    best: int = Field(ge=0)
    chance: float = Field(ge=0, le=1)


class SpeedDef(DefModel):
    positions: tuple[str, ...]
    center: float
    per_point: float


class SizeDef(DefModel):
    per_inch: float
    norms: dict[str, float]


class StayDef(DefModel):
    """Asking a player who may leave early to stay (career/stay.py)."""
    base: float
    playing_time: float = Field(ge=0)
    backup_share: float = Field(ge=0, le=1)
    prestige: float = Field(ge=0)  # per 10 points over prestige_par
    prestige_par: float
    talent: float = Field(ge=0)
    least: float = Field(ge=0, le=1)
    most: float = Field(ge=0, le=1)


class DraftDef(DefModel):
    day: str  # "MM-DD"
    rounds: tuple[int, ...]
    noise: float = Field(ge=0)
    potential: float
    position: dict[str, float]
    speed: SpeedDef
    size: SizeDef
    declare: tuple[DeclareDef, ...]
    watch: float = Field(default=1.35, ge=1)  # the draft watch's reach past a year's mark
    stay: StayDef

    @property
    def picks(self) -> int:
        return sum(self.rounds)


class RecordStatDef(DefModel):
    key: str
    label: str
    group: str  # a stat group (persistence.schema.STAT_GROUPS)
    field: str


class RecordsDef(DefModel):
    keep: int = Field(ge=1)
    stats: tuple[RecordStatDef, ...]


class CoachHallDef(DefModel):
    per_win: float
    national_title: float
    conference_title: float
    playoff: float


class HallDef(DefModel):
    bar: float
    heisman: float
    heisman_finalist: float
    award: float
    all_america: tuple[float, float, float]
    conference_poy: float
    all_conference: float
    stats: dict[str, float]
    stat_points: float
    coach: CoachHallDef


class AlumniDef(DefModel):
    great_games: int = Field(ge=0)  # games for the program, at least
    great_stat_share: float = Field(gt=0)  # of the Hall of Fame's career stat bars
    great_draft_round: int = Field(ge=0)  # drafted in this round or earlier (0: never counts)


class LeaderStatDef(DefModel):
    key: str  # a flat stat (history/stats.py's FLAT), or "pass_rating"
    label: str
    group: str  # the heading it is listed under: Passing, Rushing, Receiving, Defense


class LeadersDef(DefModel):
    """The national leaders (history/leaders.py)."""

    shown: int = Field(ge=1)  # per stat
    rating_attempts: float = Field(ge=0)  # passer rating: attempts per team game, at least
    stats: tuple[LeaderStatDef, ...] = Field(min_length=1)


class HistoryDef(DefModel):
    awards: AwardsDef
    all_teams: AllTeamsDef
    draft: DraftDef
    records: RecordsDef
    hall_of_fame: HallDef
    alumni: AlumniDef
    leaders: LeadersDef


def load_history() -> HistoryDef:
    return _history(config_dir())


@cache
def _history(root: Path) -> HistoryDef:
    return load_yaml(root / "history.yaml", HistoryDef)
