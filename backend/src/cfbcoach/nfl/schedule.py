"""An NFL season's schedule: the real one, imported from nflverse's games.csv when it has the
season, or one made by the NFL's formula (docs/NFL.md, "The 2026 season"):

- 6 division games (home and away against each division rival);
- 4 against a same-conference division (season.yaml's 3-year ``intra`` cycle);
- 4 against an other-conference division (the 4-year ``inter`` cycle);
- 2 against the same-place teams of the conference's other two divisions;
- a 17th against the same-place team of the other-conference division the ``inter`` cycle gives
  two seasons later, the NFC at home in even-numbered seasons.

Every team plays 8 or 9 home games. The 272 games form 17 rounds (a game for every team in each:
the division's double round robin, the two 4x4 rotations, the two same-place rounds and the 17th
game) laid on 18 weeks: the ten weeks 5-14 each take a round less the games of the teams with a
bye that week, and those games, one per team, make up the 18th week's round. Week 18 is all
division games. Then each week's games are given their days: Thursday and Monday nights,
Thanksgiving, Week 18's Saturday, the rest on Sunday. Every choice draws from the season's own
stream, so a season's schedule depends only on the seed and the standings before it.
"""

import csv
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from random import Random

from cfbcoach.core.rng import randint
from cfbcoach.defs.nfl_season import GameDaysDef, NflSeasonDef, ScheduleDef
from cfbcoach.nfl.calendar import NflCalendar

Game = tuple[str, str]  # (home, away) team keys


@dataclass(frozen=True)
class NflScheduled:
    week: int
    date: date
    home: str
    away: str
    neutral: bool = False
    site: str | None = None


class ScheduleError(Exception):
    """The formula couldn't lay out the season (it never happens with the NFL's shape)."""


def shuffle[T](rng: Random, items: Sequence[T]) -> list[T]:
    """A Fisher-Yates shuffle drawn through ``core.rng`` (one draw per item)."""
    out = list(items)
    for i in range(len(out) - 1, 0, -1):
        j = randint(rng, 0, i)
        out[i], out[j] = out[j], out[i]
    return out


# --- The real schedule -----------------------------------------------------------------------


def import_nflverse(path: Path, season: int, keys_by_abbr: Mapping[str, str],
                    aliases: Mapping[str, str]) -> list[NflScheduled] | None:
    """The season's regular-season games from nflverse's games.csv (their results ignored), or
    None when the file is missing, doesn't have the season, or names a team we don't know."""
    if not path.exists():
        return None
    out: list[NflScheduled] = []
    with path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if row.get("season") != str(season) or row.get("game_type") != "REG":
                continue
            home = keys_by_abbr.get(aliases.get(row["home_team"], row["home_team"]))
            away = keys_by_abbr.get(aliases.get(row["away_team"], row["away_team"]))
            if home is None or away is None:
                return None
            neutral = row.get("location", "Home") == "Neutral"
            out.append(NflScheduled(week=int(row["week"]), date=date.fromisoformat(row["gameday"]),
                                    home=home, away=away, neutral=neutral,
                                    site=(row.get("stadium") or None) if neutral else None))
    return out or None


# --- The formula ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Round:
    kind: str  # division, intra, inter, place, seventeenth
    games: tuple[Game, ...]


def rounds(season: int, places: Mapping[str, Sequence[str]],
           conferences: Mapping[str, Sequence[str]], defs: ScheduleDef) -> list[Round]:
    """The season's 17 rounds. ``places``: each division's teams by last season's place (first
    first); ``conferences``: "afc" and "nfc", each with its divisions East, North, South, West."""
    afc, nfc = conferences["afc"], conferences["nfc"]
    out: list[Round] = []
    flip = season % 2 == 1
    # Division: a double round robin, the second half the first's return games.
    halves = (((0, 1), (2, 3)), ((0, 2), (1, 3)), ((0, 3), (1, 2)))
    for half in (False, True):
        for pairs in halves:
            games: list[Game] = []
            for division in (*afc, *nfc):
                teams = places[division]
                for a, b in pairs:
                    home_first = (a + b) % 2 == 1
                    if half != flip:
                        home_first = not home_first
                    games.append((teams[a], teams[b]) if home_first else (teams[b], teams[a]))
            out.append(Round("division", tuple(games)))

    def four_by_four(x: Sequence[str], y: Sequence[str], k: int) -> list[Game]:
        games = []
        for i in range(4):
            j = (i + k) % 4
            games.append((x[i], y[j]) if (i + j + season) % 2 == 0 else (y[j], x[i]))
        return games

    intra = defs.intra_for(season)
    inter = defs.inter_for(season)
    for k in range(4):
        games = []
        for conf in (afc, nfc):
            for a, b in intra:
                games += four_by_four(places[conf[a]], places[conf[b]], k)
        out.append(Round("intra", tuple(games)))
    for k in range(4):
        games = []
        for d, n in enumerate(inter):
            games += four_by_four(places[afc[d]], places[nfc[n]], k)
        out.append(Round("inter", tuple(games)))
    # Same place, the conference's other two divisions: the cycle d1 -> d2 -> r1 -> r2 -> d1
    # (host -> guest) over the two rotation pairs (d1, r1) and (d2, r2), one home game each.
    (d1, r1), (d2, r2) = intra
    first: list[Game] = []
    second: list[Game] = []
    for conf in (afc, nfc):
        for p in range(4):
            t = {i: places[conf[i]][p] for i in range(4)}
            one = [(t[d1], t[d2]), (t[r1], t[r2])]
            two = [(t[d2], t[r1]), (t[r2], t[d1])]
            if flip:
                one = [(b, a) for a, b in one]
                two = [(b, a) for a, b in two]
            first += one
            second += two
    out.append(Round("place", tuple(first)))
    out.append(Round("place", tuple(second)))
    later = defs.inter_for(season + 2)
    nfc_home = (season % 2 == 0) == defs.seventeenth_nfc_home_even
    last: list[Game] = []
    for d, n in enumerate(later):
        for place in range(4):
            ours, theirs = places[afc[d]][place], places[nfc[n]][place]
            last.append((theirs, ours) if nfc_home else (ours, theirs))
    out.append(Round("seventeenth", tuple(last)))
    return out


def _byes(rng: Random, bye_rounds: Sequence[Round], teams: Sequence[str]
          ) -> list[list[Game]] | None:
    """One game per team taken out of the bye weeks' rounds (1-3 a week, so 2-6 teams have a bye
    in each), or None if this draw's quotas can't be met."""
    weeks = len(bye_rounds)
    quotas = [1] * weeks
    for i in shuffle(rng, range(weeks))[:len(teams) // 2 - weeks]:
        quotas[i] += 1
    options: dict[str, list[tuple[int, Game]]] = {t: [] for t in teams}
    for w, rnd in enumerate(bye_rounds):
        for g in rnd.games:
            options[g[0]].append((w, g))
            options[g[1]].append((w, g))
    for t in teams:
        options[t] = shuffle(rng, options[t])
    taken: list[list[Game]] = [[] for _ in range(weeks)]
    done: set[str] = set()
    budget = [20000]

    def solve() -> bool:
        budget[0] -= 1
        if budget[0] < 0:
            return False
        left = [t for t in teams if t not in done]
        if not left:
            return all(len(taken[w]) == quotas[w] for w in range(weeks))
        t = min(left, key=lambda x: sum(1 for w, g in options[x]
                                        if len(taken[w]) < quotas[w]
                                        and g[0] not in done and g[1] not in done))
        for w, g in options[t]:
            if len(taken[w]) >= quotas[w] or g[0] in done or g[1] in done:
                continue
            taken[w].append(g)
            done.update(g)
            if solve():
                return True
            taken[w].pop()
            done.difference_update(g)
        return False

    return taken if solve() else None


def _no_close_rematch(order: Sequence[Round]) -> bool:
    """No two division rounds with the same pairings in consecutive weeks."""
    for a, b in zip(order, order[1:], strict=False):
        if a.kind == b.kind == "division" and {frozenset(g) for g in a.games} == {
                frozenset(g) for g in b.games}:
            return False
    return True


def weekly(season: int, all_rounds: Sequence[Round], weeks: int, bye_weeks: tuple[int, int],
           defs: ScheduleDef, rng: Random) -> dict[int, list[Game]]:
    """The rounds laid on the season's weeks: each week's games."""
    teams = sorted({t for g in all_rounds[0].games for t in g})
    first, last = bye_weeks
    byes = list(range(first, last + 1))
    for _ in range(defs.attempts):
        order = shuffle(rng, all_rounds)
        if defs.week18_division:
            pick = next(i for i in range(len(order) - 1, -1, -1) if order[i].kind == "division")
            order.append(order.pop(pick))
        if not _no_close_rematch(order):
            continue
        open_weeks = [w for w in range(1, weeks + 1) if w not in byes and w != weeks]
        makeup = open_weeks[randint(rng, 0, len(open_weeks) - 1)]
        slots = [w for w in range(1, weeks + 1) if w != makeup]
        assigned = dict(zip(slots, order, strict=True))
        taken = _byes(rng, [assigned[w] for w in byes], teams)
        if taken is None:
            continue
        out: dict[int, list[Game]] = {}
        for w, rnd in assigned.items():
            out[w] = list(rnd.games)
        for i, w in enumerate(byes):
            gone = set(taken[i])
            out[w] = [g for g in out[w] if g not in gone]
        out[makeup] = [g for week in taken for g in week]
        return out
    raise ScheduleError(f"no NFL schedule for {season} after {defs.attempts} tries")


def game_days(season: int, by_week: Mapping[int, Sequence[Game]], calendar: NflCalendar,
              days: GameDaysDef, rng: Random) -> list[NflScheduled]:
    """Each week's games on their days. A team that played on Monday doesn't play the Thursday
    after."""
    thanksgiving = calendar.dates.get("thanksgiving")
    out: list[NflScheduled] = []
    monday: set[str] = set()
    for week in sorted(by_week):
        sunday = calendar.sundays[week - 1]
        counts = days.counts(week)
        if thanksgiving is not None and sunday - timedelta(days=3) == thanksgiving:
            counts["thu"] = days.thanksgiving
        games = shuffle(rng, sorted(by_week[week]))
        offsets = {"thu": -3, "fri": -2, "sat": -1, "mon": 1}
        when: dict[Game, date] = {}
        for day, offset in offsets.items():
            n = counts.get(day, 0)  # type: ignore[call-overload]
            for g in [g for g in games if g not in when]:
                if n <= 0:
                    break
                if day in ("thu", "fri") and (g[0] in monday or g[1] in monday):
                    continue
                at = sunday + timedelta(days=offset)
                if week == 1 and day == "thu" and calendar.kickoff not in when.values():
                    at = calendar.kickoff  # the opener (a Wednesday in 2026)
                when[g] = at
                n -= 1
        monday = {t for g, d in when.items() if d.weekday() == 0 for t in g}
        for g in games:
            out.append(NflScheduled(week=week, date=when.get(g, sunday), home=g[0], away=g[1]))
    out.sort(key=lambda s: (s.week, s.date, s.home))
    return out


def formula_schedule(season: int, places: Mapping[str, Sequence[str]],
                     conferences: Mapping[str, Sequence[str]], calendar: NflCalendar,
                     defs: NflSeasonDef, days: GameDaysDef, bye_weeks: tuple[int, int],
                     rng: Random) -> list[NflScheduled]:
    """The season by the NFL's formula: 17 games a team, an 18-week season, byes in weeks 5-14."""
    all_rounds = rounds(season, places, conferences, defs.schedule)
    by_week = weekly(season, all_rounds, calendar.weeks, bye_weeks, defs.schedule, rng)
    return game_days(season, by_week, calendar, days, rng)
