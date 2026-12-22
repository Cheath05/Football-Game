"""The NFL season's definition files (docs/NFL.md, "The NFL season"): the calendar
(data/config/leagues/nfl/calendar.yaml) and the season's rules (season.yaml: the schedule formula,
the real schedule's import, quick results, standings, power rankings, awards and the news)."""

from datetime import date
from functools import cache
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel, Label, Slug
from cfbcoach.defs.loader import NFL_FOLDER, load_yaml
from cfbcoach.defs.season import DateRule, _check_refs

Weight = Annotated[float, Field(ge=0.0)]
Day = Literal["thu", "fri", "sat", "mon"]


class GameDaysDef(DefModel):
    """A generated week's games by day; the rest are played on Sunday."""

    default: dict[Day, Annotated[int, Field(ge=0, le=4)]]
    weeks: dict[int, dict[Day, Annotated[int, Field(ge=0, le=4)]]] = Field(default_factory=dict)
    thanksgiving: int = Field(ge=0, le=4)

    def counts(self, week: int) -> dict[Day, int]:
        return dict(self.weeks.get(week, self.default))


class PlayoffRoundDef(DefModel):
    key: Slug  # "wild-card"
    name: Label  # "Wild Card"
    week: int = Field(ge=19, le=25)  # the week stored on its games (as nflverse numbers them)
    date: str  # the calendar date it starts on
    days: tuple[Annotated[int, Field(ge=0, le=3)], ...] = Field(min_length=1)  # a day per game


class PlayoffsDef(DefModel):
    seeds: Literal[7] = 7
    rounds: tuple[PlayoffRoundDef, ...]

    @model_validator(mode="after")
    def _shape(self) -> Self:
        games = [len(r.days) for r in self.rounds]
        if games != [6, 4, 2, 1]:
            raise ValueError("the rounds must hold 6, 4, 2 and 1 games (seven seeds a conference)")
        return self


class SiteDef(DefModel):
    stadium: Label
    city: Label
    state: Label


class SuperBowlDef(DefModel):
    numbering_offset: int
    sites: dict[int, SiteDef]
    rotation: tuple[SiteDef, ...] = Field(min_length=1)
    nfc_home_when_odd: bool

    def number(self, season: int) -> int:
        return season - self.numbering_offset

    def site(self, season: int) -> SiteDef:
        if season in self.sites:
            return self.sites[season]
        last = max(self.sites) if self.sites else season - 1
        return self.rotation[(season - last - 1) % len(self.rotation)]


class NflCalendarDef(DefModel):
    anchors: dict[str, DateRule]
    dates: dict[str, DateRule]
    overrides: dict[int, dict[str, date]] = Field(default_factory=dict)
    weeks: int = Field(ge=17, le=20)
    bye_weeks: tuple[int, int]
    game_days: GameDaysDef
    playoffs: PlayoffsDef
    super_bowl: SuperBowlDef

    @model_validator(mode="after")
    def _check(self) -> Self:
        _check_refs("anchors", self.anchors, set())
        _check_refs("dates", self.dates, set(self.anchors))
        needed = {"week1", "kickoff", "week18", "all_pro", "honors", "trade_deadline",
                  "franchise_tag_opens", "franchise_tag_closes", "free_agency", "draft_opens",
                  "draft_closes"} | {r.date for r in self.playoffs.rounds}
        missing = sorted(needed - set(self.dates))
        if missing:
            raise ValueError(f"calendar dates missing: {missing}")
        for season, names in self.overrides.items():
            unknown = sorted(set(names) - set(self.dates) - set(self.anchors))
            if unknown:
                raise ValueError(f"overrides for {season}: unknown dates {unknown}")
        first, last = self.bye_weeks
        if not 1 < first <= last < self.weeks:
            raise ValueError("bye_weeks must fall inside the regular season")
        return self


# --- season.yaml --------------------------------------------------------------------------------

Pairing = tuple[tuple[int, int], tuple[int, int]]


class ScheduleDef(DefModel):
    base_season: int
    intra: tuple[Pairing, ...] = Field(min_length=1)
    inter: tuple[tuple[int, int, int, int], ...] = Field(min_length=1)
    seventeenth_nfc_home_even: bool
    week18_division: bool
    attempts: int = Field(ge=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        for pairing in self.intra:
            if sorted(i for pair in pairing for i in pair) != [0, 1, 2, 3]:
                raise ValueError(f"intra pairing {pairing} must pair the four divisions")
        for cycle in self.inter:
            if sorted(cycle) != [0, 1, 2, 3]:
                raise ValueError(f"inter cycle {cycle} must use each division once")
        return self

    def intra_for(self, season: int) -> Pairing:
        return self.intra[(season - self.base_season) % len(self.intra)]

    def inter_for(self, season: int) -> tuple[int, int, int, int]:
        return self.inter[(season - self.base_season) % len(self.inter)]


class NflverseDef(DefModel):
    file: str
    abbr: dict[str, str] = Field(default_factory=dict)


class QuickDef(DefModel):
    tie_share_of_overtime: float = Field(ge=0, le=1)


class TiebreakDef(DefModel):
    common_games_min: int = Field(ge=0)


class PowerDef(DefModel):
    margin_cap: int = Field(ge=1)
    points_per_overall: Weight
    prior_games: Weight
    win_bonus: Weight
    iterations: int = Field(ge=1, le=100)


class NflAwardsDef(DefModel):
    min_games: int = Field(ge=1)
    team_win: Weight
    noise: Weight
    mvp: dict[str, Weight]
    mvp_team: Weight
    opoy: dict[str, Weight]
    dpoy: dict[str, Weight]
    finalists: int = Field(ge=1)
    all_pro: dict[str, int]
    all_pro_teams: int = Field(ge=1, le=3)
    super_bowl_mvp_qb: Weight


class NewsDef(DefModel):
    per_week: int = Field(ge=0)
    blowout: int = Field(ge=1)
    upset_power: int = Field(ge=1)
    shootout: int = Field(ge=1)
    big_games: dict[str, float]


class GameOfWeekDef(DefModel):
    gap: Weight  # points off per point between the two teams' ratings
    division: Weight  # points added for a division game


class NflLeadersDef(DefModel):
    rating_attempts: float = Field(gt=0)  # passer rating: attempts per team game, at least
    shown: int = Field(ge=1)


class NflSeasonDef(DefModel):
    leaders: NflLeadersDef
    schedule: ScheduleDef
    nflverse: NflverseDef
    quick: QuickDef
    tiebreak: TiebreakDef
    power: PowerDef
    awards: NflAwardsDef
    news: NewsDef
    game_of_week: GameOfWeekDef


def load_nfl_calendar() -> NflCalendarDef:
    """data/config/leagues/nfl/calendar.yaml, read once per config folder."""
    return _calendar(config_dir())


def load_nfl_season() -> NflSeasonDef:
    """data/config/leagues/nfl/season.yaml, read once per config folder."""
    return _season(config_dir())


@cache
def _calendar(root: Path) -> NflCalendarDef:
    return load_yaml(root / NFL_FOLDER / "calendar.yaml", NflCalendarDef)


@cache
def _season(root: Path) -> NflSeasonDef:
    return load_yaml(root / NFL_FOLDER / "season.yaml", NflSeasonDef)
