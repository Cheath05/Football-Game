"""A season's calendar, worked out from calendar.yaml's rules for any season: the regular-season
weeks, the title games, Army-Navy, bowls and playoff rounds, and the offseason dates (signing
periods, the transfer portal window, spring practice, the rollover)."""

import calendar as stdlib_calendar
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from types import MappingProxyType

from cfbcoach.defs.season import WEEKDAYS, CalendarDef, DateRule

WEEK = timedelta(days=7)


@dataclass(frozen=True)
class Week:
    number: int  # 0 for "Week 0"
    saturday: date


@dataclass(frozen=True)
class DateSpan:
    start: date
    end: date  # included

    def __contains__(self, day: object) -> bool:
        return isinstance(day, date) and self.start <= day <= self.end


@dataclass(frozen=True)
class CfpRound:
    key: str
    name: str
    games: int
    site: str  # "campus" or "bowl"
    days: tuple[date, ...]  # the days its games are played on, in order


@dataclass(frozen=True)
class SeasonCalendar:
    season: int
    label: str
    cfp_teams: int
    week0_open: bool  # False: only a few exempted games use Week 0
    weeks: tuple[Week, ...]  # the regular-season Saturdays, Week 0 first
    fcs_last_week: int  # the FCS regular season's last week number
    season_start: date
    camp_opens: date
    preseason_coaches_poll: date
    preseason_ap_poll: date
    first_cfp_ranking: date
    title_games: date | None  # conference championship Saturday
    selection_day: date
    army_navy: date
    awards_show: date  # the national awards, All-Americans and conference honours
    heisman: date  # the Heisman Trophy's presentation
    bowls: DateSpan
    cfp_rounds: tuple[CfpRound, ...]
    early_signing: DateSpan
    signing_day: date  # National Signing Day
    portal: DateSpan  # the January transfer window
    spring_practice: DateSpan  # to the spring game
    rollover: date  # the next season's start
    dates: Mapping[str, date]  # every named date, anchors included (read-only)

    @property
    def last_week(self) -> Week:
        return self.weeks[-1]

    def week(self, number: int) -> Week:
        first = self.weeks[0].number
        if not first <= number <= self.weeks[-1].number:
            raise ValueError(f"{self.season} has no week {number}")
        return self.weeks[number - first]

    def week_number(self, day: date) -> int:
        """The week a day falls in, counting on past the regular season (Army-Navy in 2026 is
        week 15): weeks run Sunday to Saturday, so a Thursday game belongs to that Saturday."""
        saturday = day + timedelta(days=(5 - day.weekday()) % 7)
        return self.weeks[0].number + (saturday - self.weeks[0].saturday).days // 7

    def cfp_round(self, key: str) -> CfpRound:
        for rnd in self.cfp_rounds:
            if rnd.key == key:
                return rnd
        raise KeyError(key)


def nth_weekday(year: int, month: int, weekday: int, nth: int) -> date:
    """The nth (1-5, or -1 for the last) weekday (0 = Monday) of a month."""
    if nth == -1:
        last = date(year, month, stdlib_calendar.monthrange(year, month)[1])
        return last - timedelta(days=(last.weekday() - weekday) % 7)
    first = date(year, month, 1)
    day = first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (nth - 1))
    if day.month != month:
        raise ValueError(f"{year}-{month:02d} has no weekday {weekday} number {nth}")
    return day


def resolve_date(rule: DateRule, season: int, named: Mapping[str, date]) -> date:
    """One rule for a season; ``named`` holds the dates it may refer to."""
    if rule.ref is not None:
        base = named[rule.ref]
    else:
        assert rule.month is not None
        year = season + 1 if rule.next_year else season
        if rule.day is not None:
            base = date(year, rule.month, rule.day)
        else:
            assert rule.weekday is not None and rule.nth is not None
            base = nth_weekday(year, rule.month, WEEKDAYS.index(rule.weekday), rule.nth)
    day = base + timedelta(weeks=rule.weeks, days=rule.days)
    if rule.on_or_after == "weekday":
        while day.weekday() >= 5:
            day += timedelta(days=1)
    elif rule.on_or_after is not None:
        day += timedelta(days=(WEEKDAYS.index(rule.on_or_after) - day.weekday()) % 7)
    return day


def resolve_all(rules: Mapping[str, DateRule], season: int, known: Mapping[str, date],
                fixed: Mapping[str, date]) -> dict[str, date]:
    """Every rule's date. ``known`` dates may be referred to; ``fixed`` ones replace their rules
    (and dates referring to them follow). The definitions were checked for loops."""
    out: dict[str, date] = {}

    def get(name: str) -> date:
        if name in fixed:
            return fixed[name]
        if name in out:
            return out[name]
        if name in known:
            return known[name]
        rule = rules[name]
        if rule.ref is not None:
            get(rule.ref)
        out[name] = resolve_date(rule, season, {**known, **out, **fixed})
        return out[name]

    for name in rules:
        out[name] = get(name)
    return out


def season_calendar(defs: CalendarDef, season: int, *,
                    format_season: int | None = None) -> SeasonCalendar:
    """The season's calendar: its format's rules, then the season's overrides.
    ``format_season`` applies another season's format instead (a career setting that keeps the
    12-team playoff after 2026 passes 2026); overrides the format doesn't name are skipped."""
    fmt = defs.format_for(season if format_season is None else format_season)
    fixed = {name: day for name, day in defs.overrides.get(season, {}).items()
             if name in fmt.dates or name in defs.anchors}
    anchors = resolve_all(defs.anchors, season, {}, fixed)
    dates = {**anchors, **resolve_all(fmt.dates, season, anchors, fixed)}

    first, last = dates["first_week"], dates["last_week"]
    if first.weekday() != 5 or last.weekday() != 5 or last < first:
        raise ValueError(f"{season}: first_week and last_week must be Saturdays, in order")
    weeks = tuple(Week(n, first + n * WEEK) for n in range((last - first).days // 7 + 1))
    fcs_last = dates["fcs_last_week"]
    if fcs_last.weekday() != 5 or not first <= fcs_last <= last:
        raise ValueError(f"{season}: fcs_last_week must be a regular-season Saturday")

    def span(start: str, end: str) -> DateSpan:
        if dates[end] < dates[start]:
            raise ValueError(f"{season}: {end} comes before {start}")
        return DateSpan(dates[start], dates[end])

    rounds = tuple(
        CfpRound(r.key, r.name, r.games, r.site, tuple(dates[d] for d in r.days))
        for r in fmt.cfp_rounds
    )
    return SeasonCalendar(
        season=season,
        label=fmt.label,
        cfp_teams=fmt.cfp_teams,
        week0_open=fmt.week0 == "open",
        weeks=weeks,
        fcs_last_week=(fcs_last - first).days // 7,
        season_start=dates["season_start"],
        camp_opens=dates["camp_opens"],
        preseason_coaches_poll=dates["preseason_coaches_poll"],
        preseason_ap_poll=dates["preseason_ap_poll"],
        first_cfp_ranking=dates["first_cfp_ranking"],
        title_games=dates.get("title_games"),
        selection_day=dates["selection_day"],
        army_navy=dates["army_navy"],
        awards_show=dates["awards_show"],
        heisman=dates["heisman"],
        bowls=span("bowls_start", "bowls_end"),
        cfp_rounds=rounds,
        early_signing=span("early_signing_start", "early_signing_end"),
        signing_day=dates["signing_day"],
        portal=span("portal_opens", "portal_closes"),
        spring_practice=span("spring_practice_start", "spring_game"),
        rollover=dates["rollover"],
        dates=MappingProxyType(dates),
    )
