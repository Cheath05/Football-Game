"""The season's definition files: data/config/season/calendar.yaml (a season's dates, worked out
by rule), scheduling.yaml (conference game counts, protected pairs and the non-conference rules),
rankings.yaml (the power rating, the simulated polls and the committee) and
data/config/world/rivalries.yaml (the protected rivalry games).

``load_season_config`` reads them together and checks them against the world, so a rivalry
naming an unknown team or a conference asking for more games than it has opponents fails at
start-up instead of mid-season.
"""

from collections.abc import Mapping
from datetime import date
from functools import cache
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel, Label, Slug, Unit
from cfbcoach.defs.loader import DefinitionError, load_world, load_yaml
from cfbcoach.defs.world import WorldDefs

Weekday = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
WEEKDAYS: tuple[Weekday, ...] = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


class DateRule(DefModel):
    """One date of a season, worked out from the season's year so any future season works.

    The base is one of: another named date (``ref``), a fixed day (``month`` and ``day``), or the
    ``nth`` ``weekday`` of a ``month`` (``nth: -1`` is the last). ``next_year`` puts a fixed or
    nth-weekday base in the calendar year after the season's (January to July). Then ``weeks`` and
    ``days`` are added, and ``on_or_after`` moves the result forward to that weekday ("weekday"
    means the next Monday to Friday)."""

    ref: str | None = None
    month: int | None = Field(default=None, ge=1, le=12)
    day: int | None = Field(default=None, ge=1, le=31)
    weekday: Weekday | None = None
    nth: Literal[-1, 1, 2, 3, 4, 5] | None = None
    next_year: bool = False
    weeks: int = 0
    days: int = 0
    on_or_after: Weekday | Literal["weekday"] | None = None

    @model_validator(mode="after")
    def _one_base(self) -> Self:
        fixed = self.day is not None
        nth = self.weekday is not None or self.nth is not None
        if sum((self.ref is not None, fixed, nth)) != 1:
            raise ValueError("give exactly one base: ref, month and day, or month, weekday and nth")
        if self.ref is not None and (self.month is not None or self.next_year):
            raise ValueError("a ref takes only offsets (weeks, days, on_or_after)")
        if fixed or nth:
            if self.month is None:
                raise ValueError("a fixed or nth-weekday date needs a month")
            if nth and (self.weekday is None or self.nth is None):
                raise ValueError("an nth-weekday date needs both weekday and nth")
        if fixed:
            assert self.month is not None and self.day is not None
            try:
                date(2024, self.month, self.day)  # a leap year, so Feb 29 passes
            except ValueError as exc:
                raise ValueError(f"no such day: month {self.month}, day {self.day}") from exc
        return self


# ---------------------------------------------------------------------------- calendar.yaml

CfpSite = Literal["campus", "bowl"]


class CfpRoundDef(DefModel):
    key: Slug  # "first-round"
    name: Label
    games: int = Field(ge=1)
    site: CfpSite
    days: tuple[str, ...] = Field(min_length=1)  # names from the format's dates, in order


# Every format names these dates; the resolved calendar has a field for each.
REQUIRED_DATES: tuple[str, ...] = (
    "season_start", "camp_opens", "preseason_coaches_poll", "preseason_ap_poll", "first_week",
    "last_week", "fcs_last_week", "first_cfp_ranking", "selection_day", "army_navy",
    "awards_show", "heisman",
    "bowls_start", "bowls_end", "early_signing_start", "early_signing_end", "signing_day",
    "portal_opens", "portal_closes", "spring_practice_start", "spring_game", "rollover",
)
OPTIONAL_DATES: tuple[str, ...] = ("title_games",)  # absent when no conference plays one


class CalendarFormatDef(DefModel):
    first_season: int = Field(ge=2000)  # the format applies from this season until the next one's
    label: Label
    cfp_teams: int = Field(ge=2)
    # "exempt": only a few exempted games may use Week 0 (the 2026 rule); "open": any team may.
    week0: Literal["exempt", "open"]
    dates: dict[str, DateRule]
    cfp_rounds: tuple[CfpRoundDef, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        missing = [name for name in REQUIRED_DATES if name not in self.dates]
        if missing:
            raise ValueError(f"format {self.first_season} is missing dates: {missing}")
        keys = [r.key for r in self.cfp_rounds]
        if len(set(keys)) != len(keys):
            raise ValueError(f"format {self.first_season}: CFP round keys repeat")
        for rnd in self.cfp_rounds:
            unknown = [d for d in rnd.days if d not in self.dates]
            if unknown:
                raise ValueError(f"CFP round {rnd.key}: unknown dates {unknown}")
        return self


class CalendarDef(DefModel):
    anchors: dict[str, DateRule]  # dates every format can refer to (Labor Day, Thanksgiving...)
    formats: tuple[CalendarFormatDef, ...] = Field(min_length=1)
    # season -> date name -> the real date, replacing the rule (an announced exception). Dates
    # whose rules refer to an overridden one move with it.
    overrides: dict[int, dict[str, date]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check(self) -> Self:
        firsts = [f.first_season for f in self.formats]
        if firsts != sorted(set(firsts)):
            raise ValueError("formats must be in order of first_season, each season once")
        _check_refs("anchors", self.anchors, set())
        for fmt in self.formats:
            clash = sorted(set(fmt.dates) & set(self.anchors))
            if clash:
                raise ValueError(f"format {fmt.first_season} redefines anchors: {clash}")
            _check_refs(f"format {fmt.first_season}", fmt.dates, set(self.anchors))
        for season, names in self.overrides.items():
            fmt = self.format_for(season)
            unknown = sorted(n for n in names if n not in fmt.dates and n not in self.anchors)
            if unknown:
                raise ValueError(f"overrides for {season}: unknown dates {unknown}")
        return self

    def format_for(self, season: int) -> CalendarFormatDef:
        """The format a season uses: the last one starting at or before it."""
        chosen = [f for f in self.formats if f.first_season <= season]
        if not chosen:
            raise ValueError(f"no calendar format covers {season}")
        return chosen[-1]


def _check_refs(where: str, rules: Mapping[str, DateRule], outside: set[str]) -> None:
    """Every ref names a known date, and no date depends on itself."""
    for name, rule in rules.items():
        if rule.ref is not None and rule.ref not in rules and rule.ref not in outside:
            raise ValueError(f"{where}: {name} refers to unknown date {rule.ref!r}")
    state: dict[str, int] = {}  # 1 visiting, 2 done

    def visit(name: str, path: tuple[str, ...]) -> None:
        if state.get(name) == 2 or name not in rules:
            return
        if state.get(name) == 1:
            raise ValueError(f"{where}: dates refer to each other in a loop: {path + (name,)}")
        state[name] = 1
        ref = rules[name].ref
        if ref is not None:
            visit(ref, path + (name,))
        state[name] = 2

    for name in rules:
        visit(name, ())


# ---------------------------------------------------------------------------- rivalries.yaml

# "last": the last regular-season Saturday (rivalry week); "fcs-last": the FCS's last one;
# "army-navy": the calendar's Army-Navy date; a number: that week; a date rule: the week holding it.
SpecialWeek = Literal["last", "fcs-last", "army-navy"]
WeekNumber = Annotated[int, Field(ge=0, le=20)]
WeekRule = SpecialWeek | WeekNumber | DateRule


class RivalryDef(DefModel):
    key: Slug
    name: Label  # "The Game"
    teams: tuple[Slug, Slug]  # with alternate, the first hosts in even-numbered seasons
    alternate: bool = True  # False: the scheduler picks the host
    # False: not a conference game even between members (the American doesn't count Army-Navy).
    conference_game: bool = True
    week: WeekRule | None = None  # None: any week
    weeks: dict[int, WeekNumber] = Field(default_factory=dict)  # per-season week numbers
    site: Label | None = None  # a neutral site every season
    sites: dict[int, Label] = Field(default_factory=dict)  # per-season neutral sites
    first_season: int | None = None  # not played before this season
    skip: tuple[int, ...] = ()  # seasons it isn't played
    trophy: Label | None = None  # the trophy the winner takes home ("Paul Bunyan Trophy")

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.teams[0] == self.teams[1]:
            raise ValueError(f"{self.key}: a team can't be its own rival")
        return self

    def played_in(self, season: int) -> bool:
        if self.first_season is not None and season < self.first_season:
            return False
        return season not in self.skip

    def site_in(self, season: int) -> str | None:
        return self.sites.get(season, self.site)


class TrophyGameDef(DefModel):
    """A trophy game that isn't a protected rivalry: at stake whenever the two meet in the
    regular season (the Little Brown Jug)."""

    key: Slug
    trophy: Label
    teams: tuple[Slug, Slug]


class RivalriesDef(DefModel):
    rivalries: tuple[RivalryDef, ...]
    trophies: tuple[TrophyGameDef, ...] = ()

    @model_validator(mode="after")
    def _check(self) -> Self:
        keys = [r.key for r in self.rivalries]
        repeated = sorted({k for k in keys if keys.count(k) > 1})
        if repeated:
            raise ValueError(f"rivalry keys repeat: {repeated}")
        pairs = [frozenset(r.teams) for r in self.rivalries]
        twice = sorted("-".join(sorted(p)) for p in set(pairs) if pairs.count(p) > 1)
        if twice:
            raise ValueError(f"rivalries listed twice: {twice}")
        trophy_pairs = [frozenset(r.teams) for r in self.rivalries if r.trophy is not None]
        trophy_pairs += [frozenset(t.teams) for t in self.trophies]
        if len(set(trophy_pairs)) != len(trophy_pairs):
            raise ValueError("a pair of teams plays for two trophies")
        trophy_keys = {r.key for r in self.rivalries} & {t.key for t in self.trophies}
        if trophy_keys:
            raise ValueError(f"trophy keys repeat rivalry keys: {sorted(trophy_keys)}")
        return self


# ---------------------------------------------------------------------------- scheduling.yaml

TeamClass = Literal["power", "group", "fcs"]


class FewerGamesDef(DefModel):
    """Some members play fewer conference games: the named ones, or ``count`` drawn each season."""

    games: int = Field(ge=0)
    teams: tuple[Slug, ...] = ()
    count: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if bool(self.teams) == bool(self.count):
            raise ValueError("fewer games: name the teams or give a count, not both")
        return self


class ConferenceRulesDef(DefModel):
    games: int = Field(ge=0)  # conference games per team
    fewer: FewerGamesDef | None = None
    # Annual pairs: the first team hosts in even-numbered seasons, the second in odd ones.
    protected: tuple[tuple[Slug, Slug], ...] = ()
    # Divisions play a round robin inside and the rest of their games across.
    divisions: dict[Slug, tuple[Slug, ...]] | None = None
    title_game: bool = False
    # The last week is a rematch inside the conference that doesn't count in the standings
    # (the 2026 Pac-12's "flex week").
    flex_week: bool = False

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.fewer is not None and self.fewer.games >= self.games:
            raise ValueError("fewer games must be fewer than games")
        for a, b in self.protected:
            if a == b:
                raise ValueError(f"a protected pair needs two teams: {a}")
        pairs = [frozenset(p) for p in self.protected]
        if len(set(pairs)) != len(pairs):
            raise ValueError("protected pairs repeat")
        return self


class EraDef(DefModel):
    first_season: int = Field(ge=2000)
    # Replaces these conferences' rules from first_season on; unlisted ones keep earlier rules.
    conferences: dict[Slug, ConferenceRulesDef]


class ClassRulesDef(DefModel):
    home: tuple[int, int]  # the home games a team ends up with, both ends included
    fcs_games: dict[int, float] = Field(default_factory=lambda: {0: 1.0})  # count -> weight
    power_games_min: int = Field(default=0, ge=0)  # vs Power Four or power independents, all games

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.home[0] > self.home[1]:
            raise ValueError("home range must run low to high")
        if not self.fcs_games or any(c < 0 or w < 0 for c, w in self.fcs_games.items()):
            raise ValueError("fcs_games needs counts and weights of 0 or more")
        if sum(self.fcs_games.values()) <= 0:
            raise ValueError("fcs_games weights must add up to more than 0")
        return self


class PartnerDef(DefModel):
    conference: Slug
    games: int = Field(ge=1)


class KickoffDef(DefModel):
    games: int = Field(ge=0)  # neutral-site openers between power teams each season
    week: int = Field(ge=0)
    venues: tuple[Label, ...] = Field(min_length=1)


class PairingDef(DefModel):
    """How likely two teams are to be paired for a non-conference game (relative weights)."""

    power_power: float = Field(gt=0)
    power_group: float = Field(gt=0)
    group_group: float = Field(gt=0)
    fcs_fcs: float = Field(gt=0)
    distance_km: float = Field(gt=0)  # a pairing's weight halves about every 0.7 of this
    distance_floor: float = Field(ge=0)  # far-apart teams keep at least this share
    guarantee_home: Unit  # chance a power team hosts a Group of Six visitor


class PlacementDef(DefModel):
    """Soft preferences for which week a game goes in (lower cost wins)."""

    conference_from: int = Field(ge=0)  # conference games cost more before this week
    early_conference_cost: float = Field(ge=0)
    nonconference_week_cost: float = Field(ge=0)  # per week, so non-conference games go early
    nonconference_last_week_cost: float = Field(ge=0)  # keep rivalry week for rivals
    jitter: float = Field(ge=0)


class SchedulingDef(DefModel):
    fbs_games: int = Field(ge=1)
    fcs_games: int = Field(ge=1)
    max_byes: int = Field(ge=1)  # FBS
    week0_games: int = Field(ge=0)  # FBS games in Week 0 when the calendar's Week 0 is "exempt"
    fcs_fbs_games_max: int = Field(ge=0)  # FBS opponents an FCS team plays at most
    classes: dict[TeamClass, ClassRulesDef]
    power_independents: tuple[Slug, ...] = ()  # scheduled as power teams (the CFP counts them)
    no_fcs: tuple[Slug, ...] = ()  # never schedule an FCS opponent
    partners: dict[Slug, PartnerDef] = Field(default_factory=dict)  # an independent's deal
    kickoff: KickoffDef
    pairing: PairingDef
    placement: PlacementDef
    eras: tuple[EraDef, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if set(self.classes) != {"power", "group", "fcs"}:
            raise ValueError("classes must give rules for power, group and fcs")
        firsts = [e.first_season for e in self.eras]
        if firsts != sorted(set(firsts)):
            raise ValueError("eras must be in order of first_season, each season once")
        return self

    def conference_rules(self, season: int) -> dict[str, ConferenceRulesDef]:
        """Every conference's rules for a season: each era's entries replace earlier ones."""
        if season < self.eras[0].first_season:
            raise ValueError(f"no scheduling era covers {season}")
        rules: dict[str, ConferenceRulesDef] = {}
        for era in self.eras:
            if era.first_season <= season:
                rules.update(era.conferences)
        return rules


# ---------------------------------------------------------------------------- rankings.yaml


class PowerDef(DefModel):
    """The power rating: margins adjusted for opponents (SRS), pulled toward a prior that fades."""

    points_per_rating: float = Field(gt=0)  # FBS: a team-rating point is worth this many points
    points_per_prestige: float = Field(ge=0)  # per prestige point above 50
    fcs_offset: float  # an average FCS team against an average FBS team, in points
    fcs_points_per_rating: float = Field(gt=0)
    prior_games: float = Field(gt=0)  # the prior counts as this many games
    home_field: float = Field(ge=0)
    margin_cap: float = Field(gt=0)  # a blowout counts as this margin at most
    iterations: int = Field(ge=1)


class ResumeDef(DefModel):
    """What voters and the committee read into results, in points of standing."""

    loss_penalty: float = Field(ge=0)
    top_loss_relief: Unit  # a loss to the best team costs this share less
    close_loss_relief: Unit  # and a close one this share less
    close_margin: int = Field(ge=1)
    quality_win: float = Field(ge=0)  # beating the best team; less for lesser ones
    quality_cut: int = Field(ge=1)  # opponents ranked below this in power count for nothing
    fcs_loss_penalty: float = Field(ge=0)  # on top of loss_penalty
    conference_strength: Unit  # share of the conference's average power a team is credited
    earned_cut: int = Field(ge=1)  # a win over a team this high in power earns a move past an
    #                                ranked team that hasn't played since the last poll


class SeasonWeightDef(DefModel):
    """How voters' weights move as the season goes: by the share of a season played (the FBS's
    average games over ``games``), the brand pull fades and the record counts for more."""

    games: int = Field(ge=1)  # a full regular season
    brand_fade: Unit  # the brand pull's share gone by the season's end
    record_growth: float = Field(ge=0)  # the résumé (losses, quality wins) counts this much more
    record_points: float = Field(ge=0)  # by the end, points per game over .500 (wins - losses)
    record_from: float = Field(ge=0, lt=1)  # ...growing from 0 once this share is played
    inertia_fade: Unit  # the pull toward last week's place: the share gone by the season's end


class VoterPollDef(DefModel):
    name: Label
    voters: int = Field(ge=1)
    ballot: int = Field(ge=1)
    noise: float = Field(ge=0)  # a voter's noise on a team each week, in points
    conference_bias: float = Field(ge=0)  # a voter's lift for the conference they follow
    prestige_weight: float = Field(ge=0)  # brand pull, points per prestige point above 50
    prestige_spread: float = Field(ge=0)  # how much voters differ in that pull
    inertia: Unit  # pull toward last week's place for teams that didn't lose


class CommitteeDef(DefModel):
    name: Label
    ballot: int = Field(ge=1)
    power_weight: Unit  # the eye test against the résumé
    sos_weight: float = Field(ge=0)  # per point of average opponent power
    bad_loss_cut: int = Field(ge=1)  # losing to a team ranked below this in power is a bad loss
    bad_loss_penalty: float = Field(ge=0)
    champion_bonus: float = Field(ge=0)  # conference champions, final ranking only
    head_to_head_places: int = Field(ge=0)  # a winner moves above a loser ranked up to this close


class RankingsDef(DefModel):
    power: PowerDef
    resume: ResumeDef
    polls: dict[Slug, VoterPollDef]
    voters_season: SeasonWeightDef  # the voters' polls' weights through the season
    committee: CommitteeDef


# ---------------------------------------------------------------------------- all together


class SeasonConfig(DefModel):
    calendar: CalendarDef
    scheduling: SchedulingDef
    rankings: RankingsDef
    rivalries: tuple[RivalryDef, ...]
    trophies: tuple[TrophyGameDef, ...] = ()  # trophy games that aren't protected rivalries


def load_season_config() -> SeasonConfig:
    """data/config/season/{calendar,scheduling,rankings}.yaml and world/rivalries.yaml, each
    validated, then checked against the world (load_world). Read once per config folder."""
    return _season(config_dir())


@cache
def _season(root: Path) -> SeasonConfig:
    folder = root / "season"
    both = load_yaml(root / "world" / "rivalries.yaml", RivalriesDef)
    config = SeasonConfig(
        calendar=load_yaml(folder / "calendar.yaml", CalendarDef),
        scheduling=load_yaml(folder / "scheduling.yaml", SchedulingDef),
        rankings=load_yaml(folder / "rankings.yaml", RankingsDef),
        rivalries=both.rivalries,
        trophies=both.trophies,
    )
    problems = check_against_world(config, load_world())
    if problems:
        raise DefinitionError(f"{folder}: " + "; ".join(problems))
    return config


def check_against_world(config: SeasonConfig, world: WorldDefs) -> list[str]:
    """Problems between the season files and the world: unknown teams, rules a conference can't
    meet. The world has one alignment, so every era is checked against it."""
    problems: list[str] = []
    members: dict[str, list[str]] = {c.key: [] for c in world.conferences}
    for team in (*world.fbs, *world.fcs):
        members[team.conference].append(team.key)
    conference_of = {t.key: t.conference for t in (*world.fbs, *world.fcs)}
    sched = config.scheduling
    first = sched.eras[0]
    unlisted = sorted(set(members) - set(first.conferences))
    if unlisted:
        problems.append(f"the first era must give rules for every conference: {unlisted}")
    for era in sched.eras:
        rules = sched.conference_rules(era.first_season)
        for key, rule in era.conferences.items():
            if key not in members:
                problems.append(f"era {era.first_season}: unknown conference {key!r}")
                continue
            problems.extend(f"era {era.first_season}, {key}: {p}"
                            for p in _check_conference(rule, members[key]))
        problems.extend(_check_rivalries_fit(config.rivalries, rules, conference_of,
                                             era.first_season))
    for key in (*sched.power_independents, *sched.no_fcs, *sched.partners):
        if key not in conference_of:
            problems.append(f"scheduling names unknown team {key!r}")
    for owner, partner in sched.partners.items():
        if partner.conference not in members:
            problems.append(f"{owner}'s partner conference {partner.conference!r} is unknown")
    for trophy in config.trophies:
        unknown = [t for t in trophy.teams if t not in conference_of]
        if unknown:
            problems.append(f"trophy {trophy.key}: unknown teams {unknown}")
    for rivalry in config.rivalries:
        unknown = [t for t in rivalry.teams if t not in conference_of]
        if unknown:
            problems.append(f"rivalry {rivalry.key}: unknown teams {unknown}")
        week = rivalry.week
        if isinstance(week, DateRule) and week.ref is not None:
            for fmt in config.calendar.formats:
                if week.ref not in fmt.dates and week.ref not in config.calendar.anchors:
                    problems.append(f"rivalry {rivalry.key}: unknown calendar date {week.ref!r}")
                    break
    return problems


def _check_conference(rule: ConferenceRulesDef, teams: list[str]) -> list[str]:
    problems: list[str] = []
    named = [t for pair in rule.protected for t in pair]
    if rule.fewer is not None:
        named.extend(rule.fewer.teams)
        if rule.fewer.count > len(teams):
            problems.append("fewer.count is more than the members")
    if rule.divisions is not None:
        listed = [t for division in rule.divisions.values() for t in division]
        named.extend(listed)
        if sorted(listed) != sorted(teams):
            problems.append("divisions must list every member exactly once")
    outsiders = sorted({t for t in named if t not in teams})
    if outsiders:
        problems.append(f"not members: {outsiders}")
    if teams and rule.games > len(teams) - 1:
        problems.append(f"{rule.games} games but only {len(teams) - 1} opponents")
    degrees = {t: rule.games for t in teams}
    if rule.fewer is not None:
        for t in rule.fewer.teams:
            degrees[t] = rule.fewer.games
    total = sum(degrees.values())
    if rule.fewer is not None and rule.fewer.count:  # drawn each season: the total is the same
        total -= rule.fewer.count * (rule.games - rule.fewer.games)
    if total % 2:
        problems.append("conference games don't pair up (an odd total)")
    for a, b in rule.protected:
        for t in (a, b):
            mine = sum(1 for p in rule.protected if t in p)
            if t in degrees and mine > degrees[t]:
                problems.append(f"{t} has more protected games than conference games")
    if rule.divisions is not None:
        sizes = {len(d) for d in rule.divisions.values()}
        if len(sizes) != 1:
            problems.append("divisions must be the same size")
        elif rule.games < next(iter(sizes)) - 1:
            problems.append("too few games for a round robin inside each division")
    if rule.flex_week and len(teams) % 2:
        problems.append("a flex week needs an even number of members")
    return problems


def _check_rivalries_fit(rivalries: tuple[RivalryDef, ...],
                         rules: Mapping[str, ConferenceRulesDef],
                         conference_of: Mapping[str, str], season: int) -> list[str]:
    """A rivalry inside a conference becomes one of its conference games, so that conference
    must play some, and a protected pair listed as a rivalry must agree on who hosts."""
    problems: list[str] = []
    for rivalry in rivalries:
        a, b = rivalry.teams
        conf = conference_of.get(a)
        if conf is None or conf != conference_of.get(b) or not rivalry.conference_game:
            continue
        rule = rules.get(conf)
        if rule is None or rule.games == 0:
            continue  # independents: a non-conference game
        for pair in rule.protected:
            if set(pair) == {a, b} and rivalry.alternate and pair != rivalry.teams:
                problems.append(f"era {season}: rivalry {rivalry.key} and {conf}'s protected pair "
                                f"disagree on who hosts in even seasons")
    return problems
