"""The postseason's definition files (data/config/postseason/): the College Football Playoff's
formats and each season's bowl sites, the bowls and their conference tie-ins, the conference title
games and the FCS playoff. ``load_postseason`` reads them and checks them against each other and
against the world's conferences and teams."""

import datetime as dt
from functools import cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, ValidationError, model_validator

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel, Label, Slug
from cfbcoach.defs.loader import DefinitionError, load_world, load_yaml
from cfbcoach.defs.world import StateCode, WorldDefs

Weekday = Literal["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WEEKDAYS: tuple[Weekday, ...] = (
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
Point = tuple[float, float]
"""A place as (latitude, longitude)."""


def season_year(season: int, month: int) -> int:
    """The calendar year ``month`` falls in during ``season``: August to December are in the
    season's own year, January to July in the next."""
    return season if month >= 8 else season + 1


def shift_years(day: dt.date, years: int) -> dt.date:
    """``day`` moved on whole years, keeping its month and day (postseason dates are never
    29 February)."""
    return day.replace(year=day.year + years)


class DateRule(DefModel):
    """Dates worked out for any season, so later seasons need no list of their own: the ``nth``
    ``weekday`` of ``month``, moved by each of ``days`` in turn, one per game in bracket order
    (the list repeats when a round has more games)."""

    month: int = Field(ge=1, le=12)
    weekday: Weekday
    nth: int = Field(ge=1, le=4)  # not 5: a fifth one isn't in every month
    days: tuple[int, ...] = Field(default=(0,), min_length=1)

    def anchor(self, season: int) -> dt.date:
        """The rule's weekday itself, before ``days`` moves it."""
        first = dt.date(season_year(season, self.month), self.month, 1)
        ahead = (WEEKDAYS.index(self.weekday) - first.weekday()) % 7
        return first + dt.timedelta(days=ahead + 7 * (self.nth - 1))

    def dates(self, season: int, games: int = 1) -> tuple[dt.date, ...]:
        """One date for each of ``games`` games."""
        start = self.anchor(season)
        return tuple(start + dt.timedelta(days=self.days[i % len(self.days)])
                     for i in range(games))

    def date(self, season: int) -> dt.date:
        """The first game's date: the date, for a single day."""
        return self.dates(season)[0]


class VenueDef(DefModel):
    stadium: Label
    city: Label
    state: StateCode
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)

    @property
    def point(self) -> Point:
        return (self.latitude, self.longitude)


# --- Brackets (the CFP's and the FCS playoff's) ---

SiteRule = Literal["campus", "bowls", "final"]


class LineDef(DefModel):
    """One line of a bracket: a seed with a bye, and the first-round game whose winner it meets."""

    seed: int = Field(ge=1)
    first_round: tuple[int, int]


class RoundDef(DefModel):
    """One round. A campus round (the better seed hosts) says when it is played; a bowls round's
    sites and dates come from the season's CFP schedule, the final's from its own entry."""

    key: Slug
    name: Label
    site: SiteRule
    when: DateRule | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if (self.site == "campus") != (self.when is not None):
            raise ValueError(f"{self.key}: a campus round, and only a campus round, gives 'when'")
        return self


def round_sizes(lines: int) -> list[int]:
    """How many games each round of a bracket with ``lines`` lines has, the first round first: one
    a line in the first two rounds (the first-round games, then the byes' games), then half as many
    each round down to the final."""
    sizes = [lines, lines]
    while sizes[-1] > 1:
        sizes.append(sizes[-1] // 2)
    return sizes


def bracket_problems(teams: int, lines: tuple[LineDef, ...],
                     rounds: tuple[RoundDef, ...]) -> list[str]:
    """What is wrong with a bracket of ``teams`` drawn in ``lines`` and played in ``rounds``."""
    count = len(lines)
    if count < 1 or count & (count - 1):
        return [f"{count} lines: a bracket needs a power of two"]
    problems: list[str] = []
    held = sorted([line.seed for line in lines] + [s for line in lines for s in line.first_round])
    if held != list(range(1, teams + 1)):
        problems.append(f"the lines must hold seeds 1-{teams} once each")
    if sorted(line.seed for line in lines) != list(range(1, count + 1)):
        problems.append(f"the byes must go to seeds 1-{count}")
    sizes = round_sizes(count)
    if len(rounds) != len(sizes):
        problems.append(f"{count} lines make {len(sizes)} rounds, not {len(rounds)}")
    keys = [r.key for r in rounds]
    if len(set(keys)) != len(keys):
        problems.append(f"round keys repeat: {keys}")
    if [r.site == "final" for r in rounds] != [i == len(rounds) - 1 for i in range(len(rounds))]:
        problems.append("the last round, and only the last, is the final")
    return problems


# --- The College Football Playoff (cfp.yaml) ---

class BidRules(DefModel):
    """Who is in besides the at-large teams."""

    power_four_champions: bool  # every Power Four champion is in, wherever it ranks
    # The Group of Six's one place: its highest-ranked team, or its highest-ranked champion.
    group_of_six: Literal["highest-ranked-team", "highest-ranked-champion"]
    notre_dame_top: int = Field(ge=0)  # Notre Dame is in when ranked this high (0: no guarantee)


class CfpFormatDef(DefModel):
    key: Slug
    name: Label
    first_season: int
    teams: int = Field(ge=2)
    bids: BidRules
    selection: DateRule  # selection day
    lines: tuple[LineDef, ...]
    rounds: tuple[RoundDef, ...]

    @property
    def byes(self) -> int:
        return len(self.lines)

    @model_validator(mode="after")
    def _check(self) -> Self:
        problems = bracket_problems(self.teams, self.lines, self.rounds)
        if problems:
            raise ValueError(f"{self.key}: " + "; ".join(problems))
        return self


class BowlSiteDef(DefModel):
    bowl: Slug  # a key in bowls.yaml's cfp_bowls
    date: dt.date


class FinalDef(DefModel):
    """The national championship game: its date and venue, left out until announced."""

    date: dt.date | None = None
    stadium: Label | None = None
    city: Label | None = None
    state: StateCode | None = None
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)


class CfpScheduleDef(DefModel):
    season: int
    bowls: dict[Slug, tuple[BowlSiteDef, ...]]  # a bowls round's key -> its bowls, by date
    final: FinalDef = FinalDef()

    def moved(self, years: int) -> "CfpScheduleDef":
        """This schedule ``years`` seasons on: the same bowls on the same days of the year, and a
        final still to be announced."""
        return CfpScheduleDef(
            season=self.season + years,
            bowls={key: tuple(BowlSiteDef(bowl=s.bowl, date=shift_years(s.date, years))
                              for s in sites)
                   for key, sites in self.bowls.items()})


class CfpDefs(DefModel):
    notre_dame: Slug  # the team the top-12 guarantee is for
    rotation_years: int = Field(ge=1)  # seasons past the last schedule repeat this far back
    final_days_after_semifinals: int = Field(ge=1)  # for a final with no announced date
    formats: tuple[CfpFormatDef, ...] = Field(min_length=1)
    schedules: tuple[CfpScheduleDef, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        problems: list[str] = []
        keys = [f.key for f in self.formats]
        if len(set(keys)) != len(keys):
            problems.append(f"format keys repeat: {keys}")
        firsts = [f.first_season for f in self.formats]
        if firsts != sorted(set(firsts)):
            problems.append("formats must be in order of first season, one a season")
        seasons = [s.season for s in self.schedules]
        if seasons != list(range(seasons[0], seasons[0] + len(seasons))):
            problems.append(f"schedules must be for consecutive seasons, in order: {seasons}")
        if len(seasons) < self.rotation_years:
            problems.append(f"a {self.rotation_years}-year rotation needs that many schedules")
        for schedule in self.schedules:
            hosts = [s.bowl for sites in schedule.bowls.values() for s in sites]
            if len(set(hosts)) != len(hosts):
                problems.append(f"{schedule.season}: a bowl hosts two games")
            for fmt in self.formats:
                sizes = round_sizes(len(fmt.lines))
                for round_def, size in zip(fmt.rounds, sizes, strict=False):
                    sites = schedule.bowls.get(round_def.key, ())
                    if round_def.site == "bowls" and len(sites) != size:
                        problems.append(f"{schedule.season}: {fmt.key}'s {round_def.key} needs "
                                        f"{size} bowls, not {len(sites)}")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def format_for(self, season: int, override: str | None = None) -> CfpFormatDef:
        """The format ``season`` plays: the latest to have begun by then, or the one ``override``
        names (a career setting)."""
        if override is not None:
            for fmt in self.formats:
                if fmt.key == override:
                    return fmt
            raise ValueError(f"no CFP format {override!r}: {[f.key for f in self.formats]}")
        started = [f for f in self.formats if f.first_season <= season]
        if not started:
            raise ValueError(f"no CFP format before {self.formats[0].first_season}")
        return started[-1]

    def schedule_for(self, season: int) -> CfpScheduleDef:
        """``season``'s bowl sites and dates, with the final's date always given. Past the last
        schedule listed, the bowls' rotation repeats (``rotation_years`` back)."""
        first, last = self.schedules[0].season, self.schedules[-1].season
        if season < first:
            raise ValueError(f"no CFP schedule before {first}")
        if season <= last:
            schedule = self.schedules[season - first]
        else:
            back = self.rotation_years * -(-(season - last) // self.rotation_years)
            schedule = self.schedules[season - back - first].moved(back)
        if schedule.final.date is not None:
            return schedule
        semifinals = max(s.date for sites in schedule.bowls.values() for s in sites)
        final_day = semifinals + dt.timedelta(days=self.final_days_after_semifinals)
        return schedule.model_copy(
            update={"final": schedule.final.model_copy(update={"date": final_day})})


# --- Bowls (bowls.yaml) ---

class CfpBowlDef(VenueDef):
    key: Slug
    name: Label


class TierDef(DefModel):
    tier: int = Field(ge=1)
    window: int = Field(ge=1)  # how many of a tie-in's next teams in line a bowl weighs
    near_home: bool  # among them, the nearest goes (otherwise the first in line)


class GroupDef(DefModel):
    """Who fills a tie-in: these conferences' teams in their standings order, less ``excluding``,
    with ``teams`` from elsewhere merged in by the ranking."""

    conferences: tuple[Slug, ...] = ()
    teams: tuple[Slug, ...] = ()
    excluding: tuple[Slug, ...] = ()


class BowlDef(VenueDef):
    key: Slug
    name: Label
    date: dt.date  # in the lineup's first season
    tier: int
    # Each side's tie-ins (a group or a conference), the primary first, then the secondary ones
    # it falls back on, in order.
    sides: tuple[tuple[Slug, ...], tuple[Slug, ...]]

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not all(self.sides):
            raise ValueError(f"{self.key}: each side needs a tie-in")
        return self


class SelectionRules(DefModel):
    wins: int = Field(ge=1)  # bowl-eligible at this many wins
    fallback_wins: int = Field(ge=0)  # too few eligible teams: these fill in (5-7 teams)
    independents: tuple[Slug, ...] = ()  # not conferences: two of their teams can meet
    tiers: tuple[TierDef, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.fallback_wins >= self.wins:
            raise ValueError("fallback_wins must be below wins")
        numbers = [t.tier for t in self.tiers]
        if len(set(numbers)) != len(numbers):
            raise ValueError(f"tiers repeat: {numbers}")
        return self

    def tier(self, number: int) -> TierDef:
        for tier in self.tiers:
            if tier.tier == number:
                return tier
        raise KeyError(number)


class LineupDef(DefModel):
    first_season: int
    rules: SelectionRules
    groups: dict[Slug, GroupDef]
    bowls: tuple[BowlDef, ...] = Field(min_length=1)  # in selection order

    @model_validator(mode="after")
    def _check(self) -> Self:
        keys = [b.key for b in self.bowls]
        repeated = sorted({k for k in keys if keys.count(k) > 1})
        if repeated:
            raise ValueError(f"bowl keys repeat: {repeated}")
        tiers = {t.tier for t in self.rules.tiers}
        unknown = sorted({b.key for b in self.bowls if b.tier not in tiers})
        if unknown:
            raise ValueError(f"bowls in a tier the rules don't give: {unknown}")
        return self

    def date_of(self, bowl: BowlDef, season: int) -> dt.date:
        """``bowl``'s date in ``season``: its listed date, moved on whole years."""
        return shift_years(bowl.date, season - self.first_season)


class BowlsDefs(DefModel):
    cfp_bowls: tuple[CfpBowlDef, ...]
    lineups: tuple[LineupDef, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        keys = [b.key for b in self.cfp_bowls]
        if len(set(keys)) != len(keys):
            raise ValueError(f"CFP bowl keys repeat: {keys}")
        firsts = [lineup.first_season for lineup in self.lineups]
        if firsts != sorted(set(firsts)):
            raise ValueError("lineups must be in order of first season, one a season")
        return self

    def lineup_for(self, season: int) -> LineupDef:
        """The lineup ``season`` uses: the latest to have begun by then."""
        started = [lineup for lineup in self.lineups if lineup.first_season <= season]
        if not started:
            raise ValueError(f"no bowl lineup before {self.lineups[0].first_season}")
        return started[-1]


# --- Conference title games (title_games.yaml) ---

class TitleGameDef(DefModel):
    conference: Slug
    day: Literal["friday", "saturday"]  # of the title weekend
    site: Literal["neutral", "higher-seed"]  # a set venue, or the higher seed's stadium
    matchup: Literal["top-two", "division-winners"] = "top-two"
    stadium: Label | None = None  # a neutral site's venue
    city: Label | None = None
    state: StateCode | None = None
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)

    @model_validator(mode="after")
    def _check(self) -> Self:
        venue = (self.stadium, self.city, self.state, self.latitude, self.longitude)
        if self.site == "neutral" and None in venue:
            raise ValueError(f"{self.conference}: a neutral site needs its venue")
        if self.site == "higher-seed" and any(v is not None for v in venue):
            raise ValueError(f"{self.conference}: the higher seed's stadium needs no venue")
        return self


class TitleSeasonDef(DefModel):
    first_season: int
    conferences: tuple[Slug, ...]  # those holding a title game from that season on


class TitleGamesDefs(DefModel):
    weekend: DateRule  # the title weekend's Saturday
    conferences: tuple[TitleGameDef, ...]
    seasons: tuple[TitleSeasonDef, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        keys = [g.conference for g in self.conferences]
        if len(set(keys)) != len(keys):
            raise ValueError(f"conferences repeat: {keys}")
        firsts = [s.first_season for s in self.seasons]
        if firsts != sorted(set(firsts)):
            raise ValueError("seasons must be in order of first season, one a season")
        missing = sorted({c for s in self.seasons for c in s.conferences} - set(keys))
        if missing:
            raise ValueError(f"title games without a site: {missing}")
        return self

    def held(self, season: int) -> tuple[str, ...]:
        """The conferences holding a title game in ``season``."""
        started = [s for s in self.seasons if s.first_season <= season]
        if not started:
            raise ValueError(f"no title games listed before {self.seasons[0].first_season}")
        return started[-1].conferences

    def game(self, conference: str) -> TitleGameDef:
        for game in self.conferences:
            if game.conference == conference:
                return game
        raise KeyError(conference)


# --- The FCS playoff (fcs_playoff.yaml) ---

class FcsFinalDef(VenueDef):
    name: Label
    when: DateRule


class FcsFormatDef(DefModel):
    first_season: int
    teams: int = Field(ge=2)
    seeds: int = Field(ge=1)  # the best-ranked this many are seeded; the rest fill the slots after
    automatic_bids: tuple[Slug, ...]  # conferences whose champions are in
    celebration_bowl: tuple[Slug, ...] = ()  # conferences whose champions play there instead
    selection: DateRule
    lines: tuple[LineDef, ...]
    rounds: tuple[RoundDef, ...]
    final: FcsFinalDef

    @model_validator(mode="after")
    def _check(self) -> Self:
        problems = bracket_problems(self.teams, self.lines, self.rounds)
        if any(r.site == "bowls" for r in self.rounds):
            problems.append("FCS rounds are played on campus, then the final")
        if not len(self.lines) <= self.seeds <= self.teams:
            problems.append(f"{self.seeds} seeds: at least the {len(self.lines)} byes, at most "
                            f"the {self.teams} teams")
        bids = self.automatic_bids
        if len(set(bids)) != len(bids) or len(bids) > self.teams:
            problems.append("automatic bids repeat or outnumber the places")
        if set(bids) & set(self.celebration_bowl):
            problems.append("a conference can't send its champion to both")
        if problems:
            raise ValueError("; ".join(problems))
        return self


class CelebrationBowlDef(VenueDef):
    name: Label
    conferences: tuple[Slug, Slug]  # their champions meet
    when: DateRule


class FcsDefs(DefModel):
    formats: tuple[FcsFormatDef, ...] = Field(min_length=1)
    celebration_bowl: CelebrationBowlDef

    @model_validator(mode="after")
    def _check(self) -> Self:
        firsts = [f.first_season for f in self.formats]
        if firsts != sorted(set(firsts)):
            raise ValueError("formats must be in order of first season, one a season")
        return self

    def format_for(self, season: int) -> FcsFormatDef:
        started = [f for f in self.formats if f.first_season <= season]
        if not started:
            raise ValueError(f"no FCS playoff format before {self.formats[0].first_season}")
        return started[-1]


# --- All four, checked together ---

class PostseasonDefs(DefModel):
    cfp: CfpDefs
    bowls: BowlsDefs
    title_games: TitleGamesDefs
    fcs: FcsDefs

    @model_validator(mode="after")
    def _cross_check(self) -> Self:
        known = {b.key for b in self.bowls.cfp_bowls}
        named = {s.bowl for schedule in self.cfp.schedules
                 for sites in schedule.bowls.values() for s in sites}
        if named - known:
            raise ValueError(f"cfp.yaml names bowls bowls.yaml's cfp_bowls lacks: "
                             f"{sorted(named - known)}")
        return self


def world_problems(defs: PostseasonDefs, world: WorldDefs) -> list[str]:
    """What the postseason files name that the world lacks, or has at the other level (an FCS
    conference with a bowl tie-in, say)."""
    fbs = {c.key for c in world.conferences if c.level == "FBS"}
    fcs = {c.key for c in world.conferences if c.level == "FCS"}
    teams = {t.key for t in world.fbs}
    problems: list[str] = []

    def need(names: set[str], known: set[str], what: str) -> None:
        if names - known:
            problems.append(f"unknown {what}: {sorted(names - known)}")

    for lineup in defs.bowls.lineups:
        groups = lineup.groups.values()
        need({c for g in groups for c in g.conferences} | set(lineup.rules.independents), fbs,
             f"FBS conferences in the {lineup.first_season} bowl lineup")
        need({t for g in groups for t in (*g.teams, *g.excluding)}, teams,
             f"FBS teams in the {lineup.first_season} bowl lineup")
        need({k for b in lineup.bowls for side in b.sides for k in side}, fbs | set(lineup.groups),
             f"tie-ins in the {lineup.first_season} bowl lineup")
    need({defs.cfp.notre_dame}, teams, "FBS team for cfp.yaml's notre_dame")
    title = defs.title_games
    need({g.conference for g in title.conferences} | {c for s in title.seasons
                                                       for c in s.conferences},
         fbs, "FBS conferences in title_games.yaml")
    need({c for f in defs.fcs.formats for c in (*f.automatic_bids, *f.celebration_bowl)}
         | set(defs.fcs.celebration_bowl.conferences), fcs, "FCS conferences in fcs_playoff.yaml")
    return problems


def load_postseason() -> PostseasonDefs:
    """data/config/postseason/: cfp.yaml, bowls.yaml, title_games.yaml and fcs_playoff.yaml,
    validated together and against the world (``load_world``). Read once per config folder."""
    return _postseason(config_dir())


@cache
def _postseason(root: Path) -> PostseasonDefs:
    folder = root / "postseason"
    try:
        defs = PostseasonDefs(cfp=load_yaml(folder / "cfp.yaml", CfpDefs),
                              bowls=load_yaml(folder / "bowls.yaml", BowlsDefs),
                              title_games=load_yaml(folder / "title_games.yaml", TitleGamesDefs),
                              fcs=load_yaml(folder / "fcs_playoff.yaml", FcsDefs))
    except ValidationError as exc:
        raise DefinitionError(f"{folder}: {exc}") from exc
    problems = world_problems(defs, load_world())
    if problems:
        raise DefinitionError(f"{folder}: " + "; ".join(problems))
    return defs
