"""The calendar page's season (docs/SEASON.md, "The calendar"): the user's games with each
opponent's rank going into them, the key dates of the season (from the season calendar, the
draft's day from history.yaml) and the "Sim to" targets still ahead.

A ``date`` advance (career/loop.py) reaches any day after today up to National Signing Day, or the
Super Bowl while the NFL's season is on; the draft and the rollover come with Next season.
"""

from datetime import date
from typing import Any

from sqlalchemy import Connection, or_

from cfbcoach.career.loop import last_stop
from cfbcoach.career.meta import CareerMeta, calendar_format_season, read_career
from cfbcoach.career.queries import View, game_day_game
from cfbcoach.defs.season import load_season_config
from cfbcoach.history.config import load_history
from cfbcoach.nfl import favorite
from cfbcoach.nfl.calendar import nfl_calendar
from cfbcoach.nfl.season import super_bowl_day
from cfbcoach.nfl.state import read_state
from cfbcoach.persistence.schema import game
from cfbcoach.season.calendar import SeasonCalendar, season_calendar


def key_dates(cal: SeasonCalendar) -> list[dict[str, Any]]:
    """The season's key dates, in order: ``key``, ``label``, ``kind`` (its colour on the page),
    ``start`` and ``end`` (the same day for a single date)."""
    out: list[dict[str, Any]] = []

    def add(key: str, label: str, kind: str, start: date, end: date | None = None) -> None:
        out.append({"key": key, "label": label, "kind": kind, "start": start.isoformat(),
                    "end": (end or start).isoformat()})

    add("camp", "Fall camp opens", "season", cal.camp_opens)
    add("preseason-poll", "Preseason AP poll", "poll", cal.preseason_ap_poll)
    add("kickoff", "Season kicks off", "season", cal.weeks[0].saturday)
    add("cfp-ranking", "First CFP rankings", "poll", cal.first_cfp_ranking)
    add("early-signing", "Early signing period", "recruiting", cal.early_signing.start,
        cal.early_signing.end)
    if cal.title_games is not None:
        add("title-games", "Conference championships", "postseason", cal.title_games)
    add("selection", "Selection day", "cfp", cal.selection_day)
    add("army-navy", "Army–Navy", "postseason", cal.army_navy)
    add("awards", "College football awards", "awards", cal.awards_show)
    add("heisman", "Heisman Trophy", "awards", cal.heisman)
    add("bowls", "Bowl season", "bowls", cal.bowls.start, cal.bowls.end)
    for rnd in cal.cfp_rounds:
        label = rnd.name if rnd.key == "final" else f"CFP {rnd.name.lower()}"
        for n, day in enumerate(rnd.days, start=1):
            add(f"cfp-{rnd.key}-{n}", label, "cfp", day)
    add("portal", "Transfer portal window", "portal", cal.portal.start, cal.portal.end)
    add("signing-day", "National Signing Day", "recruiting", cal.signing_day)
    add("spring", "Spring practice", "season", cal.spring_practice.start, cal.spring_practice.end)
    draft_day = date.fromisoformat(f"{cal.season + 1}-{load_history().draft.day}")
    add("draft", "NFL Draft", "draft", draft_day)
    add("rollover", "Next season starts", "season", cal.rollover)
    return sorted(out, key=lambda e: (e["start"], e["end"]))


def _with_super_bowl(conn: Connection, season: int, dates: list[dict[str, Any]]
                     ) -> list[dict[str, Any]]:
    """The key dates with the Super Bowl among them, in a season the NFL plays."""
    state = read_state(conn, season)
    if state is None or not state.scheduled:
        return dates
    nfl = nfl_calendar(season)
    day = nfl.super_bowl.isoformat()
    at = next((i for i, d in enumerate(dates) if d["start"] > day), len(dates))
    return [*dates[:at], {"key": "super-bowl", "label": nfl.super_bowl_name, "kind": "bowls",
                          "start": day, "end": day}, *dates[at:]]


def _nfl_targets(conn: Connection, meta: CareerMeta) -> list[tuple[str, str, str | None]]:
    """The NFL's "Sim to" days: the favourite team's next game and the Super Bowl. Sim to stops
    on the morning, so the day's games can be watched."""
    out: list[tuple[str, str, str | None]] = []
    fav = favorite.favorite(conn, meta)
    if fav is not None:
        out.append(("nfl-team", f"{fav.nickname}' next game",
                    favorite.next_date(conn, meta, fav.id)))
    final = super_bowl_day(conn, meta)
    if final is not None:
        out.append(("super-bowl", final[1], final[0].isoformat()))
    return out


def calendar(conn: Connection, season: int | None = None) -> dict[str, Any]:
    """docs/SEASON.md's CalendarOut."""
    if read_career(conn).league == "nfl":
        from cfbcoach.nfl.home import calendar as pro

        return pro(conn, season)
    view = View(conn, season)
    meta = view.meta
    current = view.season == meta.season
    cal = season_calendar(load_season_config().calendar, view.season,
                          format_season=calendar_format_season(meta))
    me = view.team(meta.team)
    records = view.records()
    ranks: dict[int, dict[str, int]] = {}
    lines = []
    for row in view.games(or_(game.c.home_id == me.id, game.c.away_id == me.id)):
        week = int(row.week)
        if week not in ranks:
            ranks[week] = view.ap_ranks(week)  # the poll going into the game
        lines.append(view.line(row, ranks[week], records))
    today = date.fromisoformat(meta.game_date)
    stop = last_stop(conn, meta)[0] if current else None
    targets: list[dict[str, Any]] = []
    if current and stop is not None:
        upcoming = sorted(line["date"] for line in lines
                          if line["status"] == "scheduled" and line["date"] > meta.game_date)
        wanted = [("next-game", "My next game day", upcoming[0] if upcoming else None),
                  ("early-signing", "Early signing period", cal.early_signing.start.isoformat()),
                  ("selection", "Selection day", cal.selection_day.isoformat()),
                  ("portal", "Transfer portal opens", cal.portal.start.isoformat()),
                  ("signing-day", "National Signing Day", cal.signing_day.isoformat()),
                  *_nfl_targets(conn, meta)]
        targets = sorted(({"key": k, "label": label, "date": d} for k, label, d in wanted
                          if d is not None and today.isoformat() < d <= stop.isoformat()),
                         key=lambda t: (t["date"], t["key"]))
    return {"season": view.season, "today": meta.game_date, "phase": meta.phase,
            "start": cal.season_start.isoformat(), "end": cal.rollover.isoformat(),
            "last_stop": stop.isoformat() if stop is not None else None,
            "game_day": game_day_game(conn) if current else None,
            "games": lines, "dates": _with_super_bowl(conn, view.season, key_dates(cal)),
            "targets": targets}
