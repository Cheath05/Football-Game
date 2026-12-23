"""The NFL season in a career (docs/NFL.md, docs/SEASON.md "The NFL season"): it runs alongside
college football's every season, on one career date.

- **The schedule** is made when the season is set up (a new career, the rollover, or a save that
  met the NFL before its season): the real one when the world or data/raw has nflverse's
  schedule for the season, else the NFL's formula (nfl/schedule.py), from last season's places.
- **Events**, which the career loop runs in date order with college football's (an NFL event on
  the same day comes after the day's college games):
  - ``nfl_games``: a game day. Every game is played (the engine under the NFL's rules, a tie
    allowed in the regular season; with Quick results on and the NFL not followed, the score model
    with made-up lines), stored with its box score and lines, injuries counted, the week's
    headlines written once its last game is in, and the next playoff round made once a round
    (or the regular season) is over. The Super Bowl ends the season: the champion (a
    ``champion`` row of kind "nfl"), the Super Bowl MVP and the news.
  - ``nfl_all_pro`` (calendar.yaml's ``all_pro``) and ``nfl_honors`` (``honors``): the All-Pro
    teams and the season's awards (nfl/awards.py).
- **Nothing here touches college football's rows**, and every random stream is the NFL's own
  ("nfl-..." game keys, ``nfl-schedule``, ``nfl-quick-tie``, ``nfl-tiebreak``), so a college
  season plays exactly the same with or without it.
- **The front offices** (N3, nfl/offseason.py): the final cutdown, the week's roster moves, the
  trade deadline, and the spring's steps after the Super Bowl (retirements, re-signings, tags,
  free agency, trades, the draft) are events too, in the same order.
- **The rollover:** the NFL's season and spring are always over by then (``finish_season``);
  ``new_season`` brings the rookies in, ages the pros and sets up the next season.
"""

import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import replace
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Connection, and_, func, select, update

from cfbcoach.career import quick
from cfbcoach.career.meta import CareerMeta, read_career
from cfbcoach.career.sim import Played, Simulator, play_league
from cfbcoach.core.paths import data_dir
from cfbcoach.core.rng import chance, derive_random
from cfbcoach.defs.loader import load_world
from cfbcoach.defs.nfl_season import load_nfl_calendar, load_nfl_season
from cfbcoach.nfl import club, offseason, replays
from cfbcoach.nfl.calendar import NflCalendar, nfl_calendar
from cfbcoach.nfl.playoffs import ROUNDS, Matchup, next_round, round_name
from cfbcoach.nfl.power import power_rankings
from cfbcoach.nfl.schedule import NflScheduled, formula_schedule, import_nflverse
from cfbcoach.nfl.setup import ensure_front_office, under_way
from cfbcoach.nfl.standings import NflStandings, team_results
from cfbcoach.nfl.state import NflState, read_state, write_state
from cfbcoach.nfl.tables import (
    nfl_game,
    nfl_player_game_stat,
    nfl_player_state,
    nfl_slot,
    nfl_team_game_stat,
)
from cfbcoach.nfl.teams import NflTeams, has_nfl, load_nfl_teams
from cfbcoach.nfl.user import user_club
from cfbcoach.persistence.schema import STAT_GROUPS, champion, game_meta, news
from cfbcoach.world.leagues import NFL

NEWS_KIND = "nfl"  # Home's "NFL" news section
FOLLOW_KEY = "nfl"  # in the career's followed list (Settings): the NFL's games on the engine
STOPS = ("nfl_games", *offseason.STOPS)  # Continue stops after these in the offseason
EVENT_ORDER = 6  # after the day's college games (career/loop.py's _ORDER)


# --- Setting a season up --------------------------------------------------------------------


def world_schedules(path_csv: Any, seasons: Sequence[int]) -> dict[str, list[list[Any]]]:
    """nflverse's schedules for ``seasons``, as the world build keeps them in its meta (so the
    phone, which has no data/raw, plays the real schedule too): season -> [week, date, home,
    away, neutral, site] rows."""
    defs = load_nfl_season()
    keys = {t.abbr: t.key for t in load_world(NFL).teams}
    out: dict[str, list[list[Any]]] = {}
    for season in seasons:
        found = import_nflverse(path_csv, season, keys, defs.nflverse.abbr)
        if found:
            out[str(season)] = [[g.week, g.date.isoformat(), g.home, g.away, g.neutral, g.site]
                                for g in found]
    return out


def _from_world(conn: Connection, season: int) -> list[NflScheduled] | None:
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == "world")).scalar()
    if raw is None:
        return None
    try:
        rows = (json.loads(raw).get("nfl") or {}).get("schedules", {}).get(str(season))
    except (ValueError, AttributeError):
        return None
    if not rows:
        return None
    return [NflScheduled(week=int(w), date=date.fromisoformat(d), home=h, away=a,
                         neutral=bool(n), site=s) for w, d, h, a, n, s in rows]


def places(conn: Connection, teams: NflTeams, season: int, seed: int) -> dict[str, list[str]]:
    """Each division's teams by their place last season (its standings when the career played
    it; before that, by roster rating)."""
    rows = conn.execute(select(nfl_game).where(
        nfl_game.c.season == season - 1, nfl_game.c.kind == "regular",
        nfl_game.c.status == "final")).all()
    key_of = {t.id: t.key for t in teams.by_id.values()}
    if rows:
        standings = NflStandings(teams.divisions, teams.conferences,
                                 team_results(rows, key_of), seed=seed, season=season - 1)
        return {d: standings.division_order(d) for d in teams.divisions}
    return {d: sorted(keys, key=lambda k: (-(teams.by_key[k].overall or 0), k))
            for d, keys in teams.divisions.items()}


def make_schedule(conn: Connection, teams: NflTeams, season: int, seed: int
                  ) -> tuple[list[NflScheduled], str]:
    """The season's games and where they came from: the world's copy of the real schedule,
    data/raw's nflverse file, or the formula."""
    defs = load_nfl_season()
    found = _from_world(conn, season)
    if found:
        return found, "world"
    keys = {t.abbr: t.key for t in load_world(NFL).teams}
    found = import_nflverse(data_dir() / "raw" / defs.nflverse.file, season, keys,
                            defs.nflverse.abbr)
    if found and {g.home for g in found} | {g.away for g in found} <= set(teams.by_key):
        return found, "nflverse"
    cal_defs = load_nfl_calendar()
    calendar = nfl_calendar(season)
    games = formula_schedule(season, places(conn, teams, season, seed),
                             {c: list(ds) for c, ds in teams.conferences.items()}, calendar, defs,
                             cal_defs.game_days, cal_defs.bye_weeks,
                             derive_random(seed, "nfl-schedule", season))
    return games, "formula"


def game_key(season: int, week: int, home: str, away: str, neutral: bool) -> str:
    return f"nfl-{season}-W{week:02d}-{away}{'vs' if neutral else '@'}{home}"


def store_schedule(conn: Connection, teams: NflTeams, season: int,
                   games: Sequence[NflScheduled]) -> None:
    rows = []
    for g in games:
        home, away = teams.by_key[g.home], teams.by_key[g.away]
        rows.append({"key": game_key(season, g.week, g.home, g.away, g.neutral),
                     "season": season, "week": g.week, "date": g.date.isoformat(),
                     "kind": "regular", "round": None, "name": None, "home_id": home.id,
                     "away_id": away.id, "neutral": g.neutral, "site": g.site,
                     "division_game": home.division == away.division,
                     "conference_game": home.conference == away.conference,
                     "status": "scheduled", "overtimes": 0})
    if rows:
        conn.execute(nfl_game.insert(), rows)


def schedule_season(conn: Connection, meta: CareerMeta,
                    season: int | None = None) -> NflState | None:
    """Set up ``season`` (the career's by default) once: its schedule, or, when the career's date
    is already past its first game, a note that the NFL starts with the next season. None when
    the world has no NFL."""
    year = meta.season if season is None else season
    if not has_nfl(conn):
        return None
    state = read_state(conn, year)
    if state is not None:
        return state
    teams = load_nfl_teams(conn, year)
    calendar = nfl_calendar(year)
    today = date.fromisoformat(meta.game_date)
    games, source = make_schedule(conn, teams, year, meta.seed)
    first = min((g.date for g in games), default=calendar.kickoff)
    if today >= first:
        state = NflState(season=year, skipped=True,
                         note=f"The NFL season was under way when this career met the NFL: it "
                              f"plays from the {year + 1} season.")
        write_state(conn, state)
        post(conn, meta.game_date, year, None, f"The NFL joins the career in {year + 1}",
             f"The {year} NFL season was already under way. The NFL's games, standings and "
             f"playoffs start with the {year + 1} season.")
        return state
    store_schedule(conn, teams, year, games)
    state = NflState(season=year, scheduled=True, source=source)  # type: ignore[arg-type]
    write_state(conn, state)
    return state


def ensure(conn: Connection, meta: CareerMeta) -> bool:
    """A career saved before the NFL season or its front offices existed: its season
    (``schedule_season``) and its contracts, picks and squads (nfl/setup.py) set up now. True
    when something was written."""
    if not has_nfl(conn):
        return False
    wrote = False
    if read_state(conn, meta.season) is None:
        schedule_season(conn, meta)
        wrote = True
    today = date.fromisoformat(meta.game_date)
    return ensure_front_office(conn, seed=meta.seed, season=meta.season, day=today,
                               played=under_way(meta.season, today)) or wrote


def new_season(conn: Connection, meta: CareerMeta) -> None:
    """After the rollover (the career's new season, on its first day): the front offices' new
    season (nfl/offseason.py), then the schedule."""
    if has_nfl(conn):
        offseason.new_season(conn, meta)
    replays.prune(conn, meta.season)
    schedule_season(conn, meta)


# --- The news ---------------------------------------------------------------------------------


def post(conn: Connection, day: str, season: int, team_id: int | None, headline: str,
         body: str) -> None:
    """An item in Home's NFL news section (``team_id``: the NFL team it is about)."""
    conn.execute(news.insert(), [{"date": day, "season": season, "kind": NEWS_KIND,
                                  "team_id": team_id, "headline": headline, "body": body}])


# --- Events -------------------------------------------------------------------------------------


def active_state(conn: Connection, meta: CareerMeta) -> NflState | None:
    state = read_state(conn, meta.season)
    if state is None or not state.scheduled or state.done:
        return None
    return state


def super_bowl_day(conn: Connection, meta: CareerMeta) -> tuple[date, str] | None:
    """The Super Bowl's day and name while it is still to be played this season, or None."""
    if active_state(conn, meta) is None:
        return None
    calendar = nfl_calendar(meta.season)
    return calendar.super_bowl, calendar.super_bowl_name


def _regular_left(conn: Connection, season: int) -> int:
    return int(conn.execute(select(func.count()).select_from(nfl_game).where(
        nfl_game.c.season == season, nfl_game.c.kind == "regular",
        nfl_game.c.status == "scheduled")).scalar() or 0)


def next_event(conn: Connection, meta: CareerMeta) -> tuple[date, str] | None:
    """The NFL's next event this season: (its date, its kind), or None."""
    state = read_state(conn, meta.season)
    if state is None:
        return None
    from cfbcoach.nfl import job

    step, work = offseason.next_step(conn, meta, state), job.next_step(conn, meta, state)
    if not state.scheduled or state.done:
        return min((e for e in (step, work) if e is not None), default=None)
    options: list[tuple[date, str]] = [e for e in (step, work) if e is not None]
    first = conn.execute(select(func.min(nfl_game.c.date)).where(
        nfl_game.c.season == meta.season, nfl_game.c.status == "scheduled")).scalar()
    if first is not None:
        options.append((date.fromisoformat(first), "nfl_games"))
    if _regular_left(conn, meta.season) == 0:
        calendar = nfl_calendar(meta.season)
        last = conn.execute(select(func.max(nfl_game.c.date)).where(
            nfl_game.c.season == meta.season, nfl_game.c.kind == "regular")).scalar()
        after = date.fromisoformat(last) + timedelta(days=1) if last else calendar.all_pro
        if not state.all_pro:
            options.append((max(calendar.all_pro, after), "nfl_all_pro"))
        elif not state.honors:
            options.append((max(calendar.honors, after), "nfl_honors"))
    if not options:
        return None
    return min(options)


def run_event(conn: Connection, meta: CareerMeta, sim: Simulator, day: date,
              kind: str) -> list[str]:
    """Run one NFL event (not committed). Returns the headlines worth showing in the advance's
    summary (the Super Bowl's champion)."""
    from cfbcoach.nfl import awards, job

    if kind in job.KINDS:
        return job.run_step(conn, meta, sim, day, kind)
    if kind in offseason.KINDS:
        return offseason.run_step(conn, meta, day, kind)
    state = active_state(conn, meta)
    if state is None:
        return []
    out: list[str] = []
    if kind == "nfl_games":
        out = play_day(conn, meta, sim, day, state)
    elif kind == "nfl_all_pro":
        awards.give_all_pro(conn, meta, day)
        state.all_pro = True
    elif kind == "nfl_honors":
        awards.give_honors(conn, meta, day)
        state.honors = True
    write_state(conn, state)
    return out


def finish_season(conn: Connection, meta: CareerMeta, sim: Simulator) -> list[str]:
    """Every NFL event still to come this season (before the rollover), committed one by one."""
    out: list[str] = []
    while (event := next_event(conn, meta)) is not None:
        out += run_event(conn, meta, sim, *event)
        conn.commit()
    return out


# --- A game day ---------------------------------------------------------------------------------


def injured(conn: Connection) -> frozenset[int]:
    """Who can't play: the injured, and those on a practice squad or injured reserve."""
    ids: list[int] = list(conn.execute(select(nfl_player_state.c.player_id).where(
        nfl_player_state.c.injury_weeks > 0)).scalars())
    off: list[int] = list(conn.execute(select(nfl_slot.c.player_id)).scalars())
    return frozenset(ids + off)


def _tick(conn: Connection) -> None:
    conn.execute(update(nfl_player_state).where(nfl_player_state.c.injury_weeks > 0)
                 .values(injury_weeks=nfl_player_state.c.injury_weeks - 1))
    conn.execute(update(nfl_player_state).where(nfl_player_state.c.injury_weeks <= 0)
                 .values(injury=None, injury_weeks=0))


def record_injuries(conn: Connection, injuries: Sequence[Mapping[str, Any]]) -> None:
    worst: dict[int, tuple[int, str]] = {}
    for i in injuries:
        pid, weeks = int(i["player"]["id"]), int(i["weeks"])
        if pid > 0 and weeks > 0 and weeks > worst.get(pid, (0, ""))[0]:
            worst[pid] = (weeks, str(i["kind"]))
    for pid, (weeks, kind) in sorted(worst.items()):
        conn.execute(nfl_player_state.delete().where(nfl_player_state.c.player_id == pid))
        conn.execute(nfl_player_state.insert(), [{"player_id": pid, "injury": kind,
                                                  "injury_weeks": weeks}])


def store_result(conn: Connection, row: Any, played: Played, *, quick_result: bool = False
                 ) -> None:
    periods: dict[str, Any] = {"home": list(played.periods[0]), "away": list(played.periods[1])}
    if quick_result:
        periods["quick"] = True  # why it can't be watched again (nfl/replays.py)
    conn.execute(update(nfl_game).where(nfl_game.c.id == row.id).values(
        status="final", home_score=played.home, away_score=played.away,
        overtimes=played.overtimes, periods=json.dumps(periods)))
    sides = (row.home_id, row.away_id)
    if played.team_stats is not None:
        conn.execute(nfl_team_game_stat.insert(), [
            {"game_id": row.id, "team_id": tid, "stats": json.dumps(stats)}
            for tid, stats in zip(sides, played.team_stats, strict=True)])
    if played.players is not None:
        rows: list[dict[str, Any]] = []
        for tid, lines in zip(sides, played.players, strict=True):
            by_player: dict[int, dict[str, Any]] = {}
            for group in STAT_GROUPS:
                for line in lines.get(group, []):
                    pid = int(line["id"])
                    if pid <= 0:
                        continue
                    entry = by_player.setdefault(pid, {"game_id": row.id, "player_id": pid,
                                                       "team_id": tid,
                                                       **dict.fromkeys(STAT_GROUPS)})
                    entry[group] = json.dumps(line, separators=(",", ":"))
            rows += by_player.values()
        if rows:
            conn.execute(nfl_player_game_stat.insert(), rows)


def _tie_quick(meta: CareerMeta, key: str, played: Played, share: float) -> Played:
    """A quick regular-season game that went to overtime ends tied now and then (the score model
    always finds a winner)."""
    if not played.overtimes or not chance(derive_random(meta.seed, "nfl-quick-tie", key), share):
        return played
    home = sum(played.periods[0][:4])
    away = sum(played.periods[1][:4])
    if home != away:
        return played
    periods = (tuple(played.periods[0][:4]) + (0,), tuple(played.periods[1][:4]) + (0,))
    return replace(played, home=home, away=away, overtimes=1, periods=periods)


def quick_games(meta: CareerMeta) -> bool:
    """Whether the NFL's regular-season games get quick results: the setting is on and the user
    doesn't follow the NFL (Settings)."""
    return meta.settings.quick_results and FOLLOW_KEY not in meta.settings.followed


def start_week(conn: Connection, meta: CareerMeta, state: NflState, week: int, day: date) -> None:
    """The first game of ``week`` is next, on ``day``: the injury clocks drop and the clubs make
    their moves (nfl/offseason.py), once a week."""
    if week > state.tick_week:
        _tick(conn)
        state.tick_week = week
        to_come = conn.execute(select(nfl_game.c.home_id, nfl_game.c.away_id).where(
            nfl_game.c.season == meta.season, nfl_game.c.status == "scheduled")).all()
        offseason.weekly(conn, meta, day, week, {int(t) for r in to_come for t in r})


def load_day(conn: Connection, sim: Simulator, season: int, keys: Sequence[str],
             out: frozenset[int]) -> Mapping[str, object]:
    """The teams ``keys`` as they play that day, the injured (``out``) left out: the same for a
    game the season loop plays and one that's watched (nfl/watch.py). The club the user coaches
    plays his way (nfl/club.py)."""
    if not keys:
        return {}
    his = {"playbooks": {}, **club.tactics(conn, read_career(conn), keys)}
    return sim.load_teams(conn, sorted(keys), season=season, unavailable=out, **his)


def play_day(conn: Connection, meta: CareerMeta, sim: Simulator, day: date,
             state: NflState, *, only: int | None = None) -> list[str]:
    """Play, store and report one NFL game day. With ``only`` (the user's game, Sim on his game
    day), that game alone, as a watched game is stored: the rest of the day comes with the next
    advance."""
    season = meta.season
    rows = conn.execute(select(nfl_game).where(and_(
        nfl_game.c.season == season, nfl_game.c.date == day.isoformat(),
        nfl_game.c.status == "scheduled")).order_by(nfl_game.c.key)).all()
    if only is not None:
        rows = [r for r in rows if int(r.id) == only]
    if not rows:
        return []
    teams = load_nfl_teams(conn, season)
    start_week(conn, meta, state, max(int(r.week) for r in rows), day)
    his = user_club(conn, meta)
    if any(club.side_of(r, his) for r in rows) and his is not None:
        club.before_game(conn, meta, his, day)
    out = injured(conn)
    favorite = teams.by_key.get(meta.settings.nfl_team or "")
    # Quick results never cover the user's own club or his favourite: their games can be watched
    # again.
    fast = {int(r.id) for r in rows if r.kind == "regular" and quick_games(meta)
            and club.side_of(r, his) is None
            and (favorite is None or favorite.id not in (r.home_id, r.away_id))}
    squads = quick.rosters(conn, (tid for r in rows if int(r.id) in fast
                                  for tid in (r.home_id, r.away_id)), out) if fast else {}
    loaded = load_day(conn, sim, season, sorted({
        teams.by_id[tid].key for r in rows if int(r.id) not in fast
        for tid in (r.home_id, r.away_id)}), out)
    cfg = load_nfl_season()
    injuries: list[dict[str, Any]] = []
    headlines: list[str] = []
    for r in rows:
        home, away = teams.by_id[r.home_id], teams.by_id[r.away_id]
        regular = r.kind == "regular"
        if int(r.id) in fast:
            played = sim.play_fast(home.key, away.key, home_rating=float(home.overall or 70),
                                   away_rating=float(away.overall or 70), key=r.key,
                                   seed=meta.seed, neutral=bool(r.neutral))
            played = _tie_quick(meta, r.key, played, cfg.quick.tie_share_of_overtime)
            stats, lines = quick.make_lines(meta.seed, r.key, (played.home, played.away),
                                            (squads.get(home.id, {}), squads.get(away.id, {})))
            played = replace(played, team_stats=stats, players=lines)
            store_result(conn, r, played, quick_result=True)
        else:
            side = club.side_of(r, his)
            played = play_league(sim, loaded[home.key], loaded[away.key], key=r.key,
                                 seed=meta.seed, season=season, neutral=bool(r.neutral),
                                 league=NFL, playoff=not regular, keep_report=side is not None)
            if not regular and played.home == played.away:  # a playoff game never ends tied
                played = replace(played, home=played.home + 3, overtimes=max(1, played.overtimes))
            if side is not None and his is not None:
                played = club.heal(conn, his, side, played)
            store_result(conn, r, played)
            setup = replays.setup_of(loaded[home.key], loaded[away.key], key=r.key,
                                     seed=meta.seed, season=season, neutral=bool(r.neutral),
                                     playoff=not regular)
            if setup is not None:
                replays.keep(conn, int(r.id), setup)
            if side is not None and his is not None:
                if played.report is not None:
                    replays.keep_report(conn, season, int(r.id), played.report)
                headlines.append(club.finished(conn, meta, teams, his, r, played))
        injuries += played.injuries
    record_injuries(conn, injuries)
    if _left_on(conn, season, day):
        return headlines
    return headlines + end_day(conn, meta, teams, state, day)


def _left_on(conn: Connection, season: int, day: date) -> bool:
    """Whether games are still to play on ``day``."""
    return conn.execute(select(nfl_game.c.id).where(
        nfl_game.c.season == season, nfl_game.c.date == day.isoformat(),
        nfl_game.c.status == "scheduled").limit(1)).first() is not None


def next_club_game(conn: Connection, meta: CareerMeta, team_id: int) -> Any | None:
    """The club's next game still to play this season (its ``nfl_game`` row), if any."""
    return conn.execute(select(nfl_game).where(
        nfl_game.c.season == meta.season, nfl_game.c.status == "scheduled",
        (nfl_game.c.home_id == team_id) | (nfl_game.c.away_id == team_id))
        .order_by(nfl_game.c.date, nfl_game.c.key).limit(1)).first()


def end_day(conn: Connection, meta: CareerMeta, teams: NflTeams, state: NflState,
            day: date) -> list[str]:
    """Once a game day's last game is stored (the season loop's, or the last one watched): its
    playoff results in the news, the week's headlines when the week is over, and the playoffs'
    next round. Returns the headlines worth showing."""
    from cfbcoach.nfl import news as nfl_news

    season, stamp = meta.season, day.isoformat()
    rows = conn.execute(select(nfl_game).where(
        nfl_game.c.season == season, nfl_game.c.date == stamp).order_by(nfl_game.c.key)).all()
    headlines: list[str] = []
    for r in rows:
        if r.kind == "playoff":
            headlines += nfl_news.playoff_story(conn, meta, teams, int(r.id), stamp)
    # The week's headlines once its last regular-season game is in.
    regular_weeks = sorted({int(r.week) for r in rows if r.kind == "regular"})
    for w in regular_weeks:
        left = conn.execute(select(func.count()).select_from(nfl_game).where(
            nfl_game.c.season == season, nfl_game.c.week == w,
            nfl_game.c.status == "scheduled")).scalar()
        if not left and w > state.news_week:
            nfl_news.week_stories(conn, meta, teams, state, w, stamp)
            state.news_week = w
    headlines += progress(conn, meta, teams, state, day)
    return headlines


# --- The playoffs -----------------------------------------------------------------------------


def standings(conn: Connection, meta: CareerMeta, teams: NflTeams,
              season: int | None = None) -> NflStandings:
    year = meta.season if season is None else season
    rows = conn.execute(select(nfl_game).where(
        nfl_game.c.season == year, nfl_game.c.kind == "regular",
        nfl_game.c.status == "final")).all()
    return NflStandings(teams.divisions, teams.conferences,
                        team_results(rows, {t.id: t.key for t in teams.by_id.values()}),
                        seed=meta.seed, season=year,
                        common_min=load_nfl_season().tiebreak.common_games_min)


def _winners(conn: Connection, season: int, round_key: str,
             teams: NflTeams) -> dict[str, list[str]] | None:
    """Each conference's winners of a finished round (None while it isn't over or not made)."""
    rows = conn.execute(select(nfl_game).where(nfl_game.c.season == season,
                                               nfl_game.c.round == round_key)).all()
    if not rows or any(r.status != "final" for r in rows):
        return None
    out: dict[str, list[str]] = defaultdict(list)
    for r in rows:
        winner = teams.by_id[r.home_id if r.home_score > r.away_score else r.away_id]
        out[winner.conference].append(winner.key)
    return dict(out)


def _create_round(conn: Connection, meta: CareerMeta, teams: NflTeams, calendar: NflCalendar,
                  games: Sequence[Matchup]) -> None:
    season = meta.season
    rnd = calendar.round(games[0].round)
    site = calendar.super_bowl_site
    rows = []
    for m, day in zip(games, rnd.days, strict=True):
        home, away = teams.by_key[m.home], teams.by_key[m.away]
        sb = m.round == "super-bowl"
        rows.append({"key": m.key(season), "season": season, "week": rnd.week,
                     "date": day.isoformat(), "kind": "playoff", "round": m.round,
                     "name": round_name(m.round, m.conference, calendar.super_bowl_name),
                     "home_id": home.id, "away_id": away.id, "neutral": sb,
                     "site": f"{site.stadium}, {site.city}, {site.state}" if sb else None,
                     "division_game": home.division == away.division,
                     "conference_game": home.conference == away.conference,
                     "status": "scheduled", "overtimes": 0})
    conn.execute(nfl_game.insert(), rows)


def progress(conn: Connection, meta: CareerMeta, teams: NflTeams, state: NflState,
             day: date) -> list[str]:
    """After a game day: the Wild Card round once the regular season is over (the seeds), each
    next round once the one before is over, and the season's end after the Super Bowl."""
    from cfbcoach.nfl import awards
    from cfbcoach.nfl import news as nfl_news

    season = meta.season
    if _regular_left(conn, season):
        return []
    calendar = nfl_calendar(season)
    found: list[str] = list(conn.execute(select(nfl_game.c.round).distinct().where(
        nfl_game.c.season == season, nfl_game.c.round.is_not(None))).scalars())
    made = set(found)
    if not state.seeds:
        table = standings(conn, meta, teams)
        state.seeds = {c: table.seeds(c) for c in ("afc", "nfc")}
        nfl_news.field_story(conn, meta, teams, state, day.isoformat())
    if "wild-card" not in made:
        _create_round(conn, meta, teams, calendar,
                      next_round("wild-card", state.seeds, {}))
        return []
    for before, after in zip(ROUNDS, ROUNDS[1:], strict=False):
        if after in made:
            continue
        winners = _winners(conn, season, before, teams)
        if winners is None:
            return []
        if before == "wild-card":
            for conf in ("afc", "nfc"):
                winners[conf] = [state.seeds[conf][0], *winners.get(conf, [])]
        number = load_nfl_calendar().super_bowl.number(season)
        nfc_home = (number % 2 == 1) == load_nfl_calendar().super_bowl.nfc_home_when_odd
        _create_round(conn, meta, teams, calendar,
                      next_round(after, state.seeds, winners, nfc_home=nfc_home))
        return []
    final = conn.execute(select(nfl_game).where(nfl_game.c.season == season,
                                                nfl_game.c.round == "super-bowl")).first()
    if final is None or final.status != "final" or state.done:
        return []
    champ = teams.by_id[final.home_id if final.home_score > final.away_score else final.away_id]
    conn.execute(champion.delete().where(champion.c.season == season,
                                         champion.c.kind == NEWS_KIND))
    conn.execute(champion.insert(), [{"season": season, "kind": NEWS_KIND, "team_id": champ.id}])
    if not state.all_pro:
        awards.give_all_pro(conn, meta, day)
        state.all_pro = True
    if not state.honors:
        awards.give_honors(conn, meta, day)
        state.honors = True
    awards.give_super_bowl_mvp(conn, meta, int(final.id), champ.id, day)
    state.done = True
    return [nfl_news.champion_story(conn, meta, teams, final, calendar, day.isoformat())]


# --- Reading results back --------------------------------------------------------------------


def records(conn: Connection, season: int, teams: NflTeams) -> dict[str, str]:
    """Each team's regular-season record so far: "11-5-1"."""
    tally: dict[str, list[int]] = {k: [0, 0, 0] for k in teams.by_key}
    for r in conn.execute(select(nfl_game.c.home_id, nfl_game.c.away_id, nfl_game.c.home_score,
                                 nfl_game.c.away_score).where(
            nfl_game.c.season == season, nfl_game.c.kind == "regular",
            nfl_game.c.status == "final")):
        h, a = teams.by_id[r.home_id].key, teams.by_id[r.away_id].key
        for t, pts, opp in ((h, r.home_score, r.away_score), (a, r.away_score, r.home_score)):
            tally[t][0 if pts > opp else 1 if pts < opp else 2] += 1
    return {k: f"{w}-{l_}" + (f"-{t}" if t else "") for k, (w, l_, t) in tally.items()}


def power(conn: Connection, meta: CareerMeta, teams: NflTeams, through_week: int | None = None,
          season: int | None = None) -> list[Any]:
    """The power rankings after ``through_week`` (default: every result so far)."""
    year = meta.season if season is None else season
    rows = conn.execute(select(nfl_game).where(
        nfl_game.c.season == year, nfl_game.c.kind == "regular",
        nfl_game.c.status == "final")).all()
    results = team_results(rows, {t.id: t.key for t in teams.by_id.values()})
    if through_week is not None:
        results = [r for r in results if r.week <= through_week]
    return power_rankings({k: t.overall for k, t in teams.by_key.items()}, results,
                          load_nfl_season().power)


def weeks_played(conn: Connection, season: int) -> list[int]:
    found: list[int] = list(conn.execute(select(nfl_game.c.week).distinct().where(
        nfl_game.c.season == season, nfl_game.c.kind == "regular",
        nfl_game.c.status == "final")).scalars())
    return sorted(int(w) for w in found)


def games_by_team(conn: Connection, season: int) -> Counter[int]:
    out: Counter[int] = Counter()
    for h, a in conn.execute(select(nfl_game.c.home_id, nfl_game.c.away_id).where(
            nfl_game.c.season == season, nfl_game.c.status == "final",
            nfl_game.c.kind == "regular")):
        out[int(h)] += 1
        out[int(a)] += 1
    return out
