"""An NFL season's calendar, worked out from data/config/leagues/nfl/calendar.yaml's rules for any
season: the weeks (Thursday to Monday around each Sunday), the playoff rounds, the Super Bowl and
the offseason's dates (the trade deadline, the franchise tag, free agency, the draft)."""

from dataclasses import dataclass
from datetime import date, timedelta

from cfbcoach.defs.nfl_season import NflCalendarDef, PlayoffRoundDef, SiteDef, load_nfl_calendar
from cfbcoach.season.calendar import resolve_all

ROMAN = ((100, "C"), (90, "XC"), (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"),
         (4, "IV"), (1, "I"))


def roman(n: int) -> str:
    out = []
    for value, letters in ROMAN:
        while n >= value:
            out.append(letters)
            n -= value
    return "".join(out)


@dataclass(frozen=True)
class PlayoffRound:
    key: str
    name: str
    week: int
    days: tuple[date, ...]  # one per game, in the order the round lists its games


@dataclass(frozen=True)
class NflCalendar:
    season: int
    kickoff: date
    sundays: tuple[date, ...]  # each regular-season week's Sunday, Week 1 first
    rounds: tuple[PlayoffRound, ...]
    all_pro: date
    honors: date
    super_bowl: date
    super_bowl_number: int
    super_bowl_site: SiteDef
    dates: dict[str, date]  # every named date

    @property
    def weeks(self) -> int:
        return len(self.sundays)

    @property
    def last_regular(self) -> date:
        """Week 18's Sunday."""
        return self.sundays[-1]

    def round(self, key: str) -> PlayoffRound:
        for r in self.rounds:
            if r.key == key:
                return r
        raise KeyError(key)

    def week_of(self, day: date) -> int:
        """The regular-season week a day belongs to (Tuesday to Monday around its Sunday)."""
        first = self.sundays[0] - timedelta(days=5)
        return max(1, min(self.weeks, (day - first).days // 7 + 1))

    @property
    def super_bowl_name(self) -> str:
        return f"Super Bowl {roman(self.super_bowl_number)}"


def _round(defs: PlayoffRoundDef, dates: dict[str, date]) -> PlayoffRound:
    start = dates[defs.date]
    return PlayoffRound(defs.key, defs.name, defs.week,
                        tuple(start + timedelta(days=d) for d in defs.days))


def nfl_calendar(season: int, defs: NflCalendarDef | None = None) -> NflCalendar:
    """The NFL calendar of ``season`` (the season that kicks off in September of that year)."""
    defs = defs or load_nfl_calendar()
    fixed = defs.overrides.get(season, {})
    anchors = resolve_all(defs.anchors, season, {}, fixed)
    dates = {**anchors, **resolve_all(defs.dates, season, anchors, fixed)}
    week1 = dates["week1"]
    if week1.weekday() != 6:
        raise ValueError(f"{season}: the NFL's week1 must be a Sunday")
    sundays = tuple(week1 + timedelta(weeks=n) for n in range(defs.weeks))
    rounds = tuple(_round(r, dates) for r in defs.playoffs.rounds)
    sb = defs.super_bowl
    return NflCalendar(
        season=season, kickoff=dates["kickoff"], sundays=sundays, rounds=rounds,
        all_pro=dates["all_pro"], honors=dates["honors"], super_bowl=rounds[-1].days[0],
        super_bowl_number=sb.number(season), super_bowl_site=sb.site(season), dates=dates)
