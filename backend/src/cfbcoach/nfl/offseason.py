"""The front offices' year in a career (docs/NFL.md, N3), a step at a time, on the league's own
dates (leagues/nfl/calendar.yaml). nfl/season.py runs the steps in date order with the games:

- after the Super Bowl: ``nfl_retirements``, ``nfl_resign`` (fifth-year options and re-signings, as
  the franchise-tag window opens), ``nfl_tags`` (as it closes), ``nfl_free_agency`` (the new league
  year: contracts end, the cap turns, the draft's order is set, the first wave signs), ``nfl_wave``
  (the later waves), ``nfl_trades_spring``, and ``nfl_draft`` (three days);
- at the college rollover, on July 1 (``new_season``): the rookies join, everyone ages, the pool of
  free agents thins, camps fill, last season's stats are put away;
- in the season: ``nfl_cutdown`` (53 players, waivers, practice squads; stars' extensions just
  before), the week's moves (``weekly``) and ``nfl_deadline`` (trades).

Each step loads the office, lets the AI clubs act, writes the news and saves. The user's club
(``USER_TEAM``, none until N4) is left alone by every one of them.
"""

import json
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Connection, delete, func, insert, select, update

from cfbcoach.career.meta import CareerMeta
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.teams import load_teams_info
from cfbcoach.history import draft as college
from cfbcoach.nfl import careers, market, squads
from cfbcoach.nfl.calendar import NflCalendar, nfl_calendar
from cfbcoach.nfl.draft import DraftRoom, college_picks, rookies_report, set_order
from cfbcoach.nfl.office import FrontOffice, money, read_meta
from cfbcoach.nfl.setup import ensure_front_office
from cfbcoach.nfl.standings import NflStandings, team_results
from cfbcoach.nfl.state import NflState
from cfbcoach.nfl.stats import season_lines
from cfbcoach.nfl.tables import (
    nfl_award,
    nfl_cap,
    nfl_contract,
    nfl_dead_money,
    nfl_game,
    nfl_player_game_stat,
    nfl_player_state,
    nfl_season_stat,
    nfl_transaction,
)
from cfbcoach.nfl.teams import load_nfl_teams
from cfbcoach.nfl.trades import ai_trades
from cfbcoach.persistence.schema import STAT_GROUPS, news, player_state

USER_TEAM: int | None = None  # the club the user runs: N4's
CUTDOWN, DEADLINE = "nfl_cutdown", "nfl_deadline"
# Continue stops once each of these has happened (the user sees what they decided).
STOPS = ("nfl_tags", "nfl_free_agency", "nfl_draft_end")


# --- When -----------------------------------------------------------------------------------------


def spring(office_waves: int, calendar: NflCalendar, wave_days: tuple[int, ...],
           draft_days: int) -> list[tuple[str, date, str]]:
    """The offseason's steps in order: (its id, its date, its kind)."""
    d = calendar.dates
    opens = d["free_agency"]
    out = [("retirements", calendar.super_bowl + timedelta(days=2), "nfl_retirements"),
           ("resign", d["franchise_tag_opens"], "nfl_resign"),
           ("tags", d["franchise_tag_closes"], "nfl_tags")]
    for n in range(office_waves):
        out.append((f"wave-{n}", opens + timedelta(days=wave_days[n]),
                    "nfl_free_agency" if n == 0 else "nfl_wave"))
    out.append(("trades", opens + timedelta(days=9), "nfl_trades_spring"))
    out += [(f"draft-{n}", d["draft_opens"] + timedelta(days=n - 1),
             "nfl_draft_end" if n == draft_days else "nfl_draft")
            for n in range(1, draft_days + 1)]
    return sorted(out, key=lambda x: x[1])


def _steps(season: int) -> list[tuple[str, date, str]]:
    from cfbcoach.defs.nfl_front import load_front_office

    d = load_front_office()
    waves = d.free_agency.waves
    return spring(len(waves), nfl_calendar(season), tuple(w.day for w in waves),
                  len(d.draft.day_rounds))


def next_step(conn: Connection, meta: CareerMeta, state: NflState) -> tuple[date, str] | None:
    """The front offices' next step this season: (its date, its kind), or None."""
    front = read_meta(conn)
    if not front:
        return None
    season = meta.season
    if front.get("offseason") and front.get("league_year") == season:
        return nfl_calendar(season).dates["final_cutdown"], CUTDOWN
    if state.scheduled and not state.done:
        if front.get("deadline") == season:
            return None
        return nfl_calendar(season).dates["trade_deadline"], DEADLINE
    done = front.get("steps", [])
    return next(((day, kind) for step, day, kind in _steps(season) if step not in done), None)


# --- The steps ------------------------------------------------------------------------------------


def _load(conn: Connection, meta: CareerMeta, day: date) -> FrontOffice:
    return FrontOffice.load(conn, seed=meta.seed, season=meta.season, day=day,
                            teams=load_nfl_teams(conn, meta.season))


def run_step(conn: Connection, meta: CareerMeta, day: date, kind: str) -> list[str]:
    """Run the front offices' step of ``kind`` due on ``day`` (not committed). Returns the
    headlines worth showing in the advance's summary."""
    day = max(day, date.fromisoformat(meta.game_date))
    office = _load(conn, meta, day)
    if kind == CUTDOWN:
        market.extend(office, USER_TEAM)
        squads.cutdown(office, USER_TEAM)
    elif kind == DEADLINE:
        office.meta["pct"] = percentages(conn, meta, office) or office.meta.get("pct", {})
        office.week = 9
        ai_trades(office, office.defs.trades.deadline, "deadline", USER_TEAM)
        for t in market.clubs(office, USER_TEAM):
            squads.top_up(office, t)
        office.waivers.clear()
        office.meta["deadline"] = meta.season
    else:
        step = next(s for s, _, k in _steps(meta.season)
                    if k == kind and s not in office.meta.get("steps", []))
        lines = _SPRING[kind](conn, meta, office, step)
        office.waivers.clear()
        office.meta["steps"] = [*office.meta.get("steps", []), step]
        _stories(conn, meta, office)
        office.save(conn)
        return lines
    _stories(conn, meta, office)
    office.save(conn)
    return []


def percentages(conn: Connection, meta: CareerMeta, office: FrontOffice) -> dict[str, float]:
    """Each club's winning percentage this season (empty before a game)."""
    rows = conn.execute(select(nfl_game).where(
        nfl_game.c.season == meta.season, nfl_game.c.kind == "regular",
        nfl_game.c.status == "final")).all()
    if not rows:
        return {}
    key_of = {t.id: t.key for t in office.teams.by_id.values()}
    table = NflStandings(office.teams.divisions, office.teams.conferences,
                         team_results(rows, key_of), seed=meta.seed, season=meta.season)
    return {str(t): round(table.pct(k), 3) for t, k in key_of.items()}


def _retirements(conn: Connection, meta: CareerMeta, office: FrontOffice, step: str) -> list[str]:
    office.meta["pct"] = percentages(conn, meta, office) or office.meta.get("pct", {})
    r = office.defs.careers.retire
    honoured = {int(pid): int(n) for pid, n in conn.execute(
        select(nfl_award.c.player_id, func.count()).group_by(nfl_award.c.player_id))}
    leaving = [office.pros[i] for i in sorted(office.pros) if careers.retires(office,
                                                                             office.pros[i])]
    stories: list[tuple[int, int | None, str, str]] = []
    for p in leaving:
        team, years = p.team, p.years_pro + 1
        office.retire(p)
        # A peak nobody stored: a man's best is about his potential now, or his honours.
        star = p.potential >= r.star or p.overall >= r.star - 3 or honoured.get(p.id, 0) > 0
        if team is not None or star:  # an unsigned man nobody remembers just leaves
            office.log("retired", team=team, player=p.id, years=years)
        if star:
            club = office.name(team) if team is not None else ""
            last = f" He played last for the {club}." if club else ""
            won = honoured.get(p.id, 0)
            words = f" He won {won} {'honour' if won == 1 else 'honours'}." if won else ""
            stories.append((p.overall + 3 * won, team, f"{p.position} {p.name} retires",
                            f"He leaves the NFL at {office.age(p) + 1} after {years} seasons."
                            f"{last}{words}"))
    stories.sort(key=lambda s: -s[0])
    for _, team, headline, body in stories[: office.defs.news.a_step]:
        _post(conn, meta, office, team, headline, body)
    return []


def _resign(conn: Connection, meta: CareerMeta, office: FrontOffice, step: str) -> list[str]:
    market.options(office, USER_TEAM)
    market.resign(office, USER_TEAM)
    return []


def _tags(conn: Connection, meta: CareerMeta, office: FrontOffice, step: str) -> list[str]:
    market.tags(office, USER_TEAM)
    return []


def _wave(conn: Connection, meta: CareerMeta, office: FrontOffice, step: str) -> list[str]:
    number = int(step.split("-")[1])
    if number == 0:
        market.open_league_year(office, USER_TEAM)
        set_order(conn, office, meta.season)
    market.wave(office, number, USER_TEAM)
    return []


def _spring_trades(conn: Connection, meta: CareerMeta, office: FrontOffice,
                   step: str) -> list[str]:
    ai_trades(office, office.defs.trades.offseason, "spring", USER_TEAM)
    return []


def _draft(conn: Connection, meta: CareerMeta, office: FrontOffice, step: str) -> list[str]:
    """A draft day's rounds; the college pages show the picks at once."""
    d = office.defs
    number = int(step.split("-")[1])
    year = meta.season + 1
    if office.year < year:  # a league year never opened
        market.open_league_year(office, USER_TEAM)
    if not any(k.year == year and k.overall is not None for k in office.picks.values()):
        set_order(conn, office, meta.season)
    room = DraftRoom.load(conn, office, meta, USER_TEAM)
    before = len(room.made)
    room.run(d.draft.day_rounds[number - 1])
    names = {p.id: p for p in room.everyone.values()}
    clubs = {k.player: k for k in room.made if k.player is not None}
    teams = load_teams_info(conn, meta.season)
    if number == 1 and len(room.made) > before:
        top = room.made[0]
        first = names[top.player or 0]
        club = office.teams.by_id[top.team]
        lines = [f"{k.overall}. {office.teams.by_id[k.team].nickname}: {names[k.player].position} "
                 f"{names[k.player].name}, {teams.by_id[names[k.player].college].school}"
                 for k in room.made[: d.news.first_round] if k.player is not None]
        _post(conn, meta, office, top.team,
              f"The {club.nickname} take {first.position} {first.name} first in the {year} draft",
              "; ".join(lines) + ".")
    office.save(conn)
    entries, _ = college.draft_board(conn, meta)
    picks = college.store_draft(conn, year, entries, college_picks(conn, year))
    if number < len(d.draft.day_rounds):
        return []
    office.meta["drafted"] = year
    desk = NewsDesk(conn, meta.season)
    college.draft_stories(desk, meta, teams, entries, picks, office.day.isoformat(), {
        pid: office.name(k.team) for pid, k in clubs.items()})
    return list(desk.headlines)


_SPRING: dict[str, Callable[[Connection, CareerMeta, FrontOffice, str], list[str]]] = {
    "nfl_retirements": _retirements, "nfl_resign": _resign, "nfl_tags": _tags,
    "nfl_free_agency": _wave, "nfl_wave": _wave, "nfl_trades_spring": _spring_trades,
    "nfl_draft": _draft, "nfl_draft_end": _draft}
KINDS = frozenset({*_SPRING, CUTDOWN, DEADLINE})


# --- The season's weeks ---------------------------------------------------------------------------


def weekly(conn: Connection, meta: CareerMeta, day: date, week: int, playing: set[int]) -> None:
    """The clubs' moves before a week's games: ``playing`` are those with a game to come this week
    or later."""
    if read_meta(conn).get("offseason", True):
        return
    office = _load(conn, meta, day)
    office.week = week
    others = [t for t in office.rosters if t not in playing]
    squads.week_moves(office, USER_TEAM, resting=frozenset(others))
    _stories(conn, meta, office)
    office.save(conn)


# --- The new season -------------------------------------------------------------------------------


def new_season(conn: Connection, meta: CareerMeta) -> None:
    """After the college rollover (``meta`` is the new season's, on July 1): see the module's
    docstring."""
    year, done = meta.season, meta.season - 1
    day = date.fromisoformat(meta.game_date)
    put_away(conn, done)
    if not read_meta(conn):
        ensure_front_office(conn, seed=meta.seed, season=year, day=day)
        return
    conn.execute(delete(nfl_player_state))
    office = _load(conn, meta, day)
    while office.year < year:  # a spring that never came
        market.open_league_year(office, USER_TEAM)
    office.offseason = True
    office.ask_level = 0.5
    for p in office.pros.values():
        p.years_pro += 1
        p.injury_weeks = 0
        office.touch_pro(p)
    office.rerated()
    rookies_report(conn, office, meta, USER_TEAM)
    new = {i for i, p in office.pros.items() if p.years_pro == 0}
    careers.progress(conn, office)
    market.comply(office, USER_TEAM)
    for t in market.clubs(office, USER_TEAM):
        spare = sorted(office.active(t), key=lambda p: (squads.keep_score(office, p), p.id))
        for p in spare[: max(0, len(spare) - office.defs.roster.offseason)]:
            office.detach(p)
    squads.fill(office, office.defs.roster.camp_size, USER_TEAM)
    _thin_pool(office)  # after the camps are full: the veterans on hand get their chance
    office.meta["steps"] = []
    office.meta.pop("last_team", None)
    office.save(conn)
    for lot in _lots(sorted(new)):
        conn.execute(delete(player_state).where(player_state.c.player_id.in_(lot)))
    # The spring's NFL news is the new season's.
    opened = nfl_calendar(done).dates["franchise_tag_opens"].isoformat()
    conn.execute(update(news).where(news.c.season == done, news.c.kind == "nfl",
                                    news.c.date >= opened).values(season=year))


def _lots(ids: list[int]) -> list[list[int]]:
    return [ids[i:i + 900] for i in range(0, len(ids), 900)]


def _thin_pool(office: FrontOffice) -> None:
    """Free agents nobody has signed: all but the best leave the game, unnoticed."""
    r = office.defs.careers.retire
    ranked = sorted((office.pros[i] for i in office.free),
                    key=lambda p: (-squads.keep_score(office, p), p.id))
    kept: dict[str, int] = {}
    for n, p in enumerate(ranked):
        kept[p.position] = kept.get(p.position, 0) + 1
        if n >= r.pool and kept[p.position] > 4 or p.overall < 45:
            office.retire(p)


def put_away(conn: Connection, done: int) -> None:
    """The finished season's lines summed (``nfl_season_stat``), and the NFL's rows a long career
    doesn't need dropped: game lines from before last season, small moves, and old books."""
    conn.execute(delete(nfl_season_stat).where(nfl_season_stat.c.season == done))
    totals, games, teams = season_lines(conn, done)
    rows = [{"season": done, "player_id": pid, "team_id": teams[pid], "games": games[pid],
             **{g: json.dumps(groups[g], separators=(",", ":")) if g in groups else None
                for g in STAT_GROUPS}} for pid, groups in sorted(totals.items())]
    if rows:
        conn.execute(insert(nfl_season_stat), rows)
    old = select(nfl_game.c.id).where(nfl_game.c.season < done)
    conn.execute(delete(nfl_player_game_stat).where(nfl_player_game_stat.c.game_id.in_(old)))
    conn.execute(delete(nfl_transaction).where(nfl_transaction.c.season < done,
                                               nfl_transaction.c.minor.is_(True)))
    conn.execute(delete(nfl_contract).where(nfl_contract.c.status != "active",
                                            nfl_contract.c.start + nfl_contract.c.years < done))
    conn.execute(delete(nfl_dead_money).where(nfl_dead_money.c.season < done))
    conn.execute(delete(nfl_cap).where(nfl_cap.c.season < done))


# --- The news -------------------------------------------------------------------------------------


def _post(conn: Connection, meta: CareerMeta, office: FrontOffice, team: int | None,
          headline: str, body: str) -> None:
    conn.execute(news.insert(), [{"date": office.day.isoformat(), "season": meta.season,
                                  "kind": "nfl", "team_id": team, "headline": headline,
                                  "body": body}])


def _stories(conn: Connection, meta: CareerMeta, office: FrontOffice) -> None:
    """The step's biggest moves as news."""
    n = office.defs.news
    cap = office.defs.cap.cap(office.year)
    found: list[tuple[float, int | None, str, str]] = []
    for m in office.moves:
        p = office.pros.get(m["player_id"] or 0)
        if p is None or m["team_id"] is None or m["minor"]:
            continue
        club = office.teams.by_id[m["team_id"]]
        who, amount = f"{p.position} {p.name}", int(m["amount"] or 0)
        span = f"{m['years']} {'year' if m['years'] == 1 else 'years'}"
        if m["kind"] == "signed" and amount >= n.signing_share * cap:
            left = office.name(m["other_id"]) if m["other_id"] is not None else ""
            stays = m["other_id"] == m["team_id"]
            found.append((amount, club.id, f"The {club.nickname} "
                          f"{'bring back' if stays else 'sign'} {who}",
                          f"The deal is for {span} at {money(amount)} a year."
                          + (f" He leaves the {left}." if left and not stays else "")))
        elif m["kind"] == "resigned" and amount >= n.resign_share * cap:
            found.append((amount, club.id, f"{who} stays with the {club.nickname}",
                          f"His new deal is for {span} at {money(amount)} a year."))
        elif m["kind"] == "tagged":
            found.append((amount * 0.8, club.id, f"The {club.nickname} put the franchise tag on "
                                                 f"{who}",
                          f"He plays next season for {money(amount)}, all of it guaranteed."))
        elif m["kind"] in ("released", "waived") and p.overall >= n.cut_overall:
            found.append((cap * 0.05, club.id, f"The {club.nickname} release {who}",
                          "He is free to sign anywhere."))
        elif m["kind"] == "traded" and p.overall >= n.trade_overall and m["detail"]:
            found.append((cap * (0.06 + 0.01 * (p.overall - n.trade_overall)), club.id,
                          *_trade_story(office, m, who)))
        elif m["kind"] == "reserve" and p.overall >= 85:
            found.append((cap * 0.05, club.id, f"The {club.nickname} lose {who} to injury",
                          f"He goes on injured reserve, out for about {p.injury_weeks} weeks."))
    found.sort(key=lambda s: (-s[0], s[2]))
    for _, team, headline, body in found[: n.a_step]:
        _post(conn, meta, office, team, headline, body)


def _trade_story(office: FrontOffice, m: dict[str, Any], who: str) -> tuple[str, str]:
    detail = json.loads(m["detail"])
    p = office.pros[m["player_id"]]
    # The club he is with now is the one that got him.
    buyer = office.teams.by_id[p.team if p.team is not None else m["team_id"]]
    seller = office.teams.by_id[m["other_id"] if buyer.id == m["team_id"] else m["team_id"]]
    paid = detail["sent"] if buyer.id == m["team_id"] else detail["received"]
    also = [a["text"] for a in (detail["received"] if buyer.id == m["team_id"]
                                else detail["sent"]) if a["player_id"] != p.id]
    price = " and ".join(a["text"] for a in paid)
    extra = f" (with {' and '.join(also)})" if also else ""
    return (f"The {buyer.nickname} trade for {who}",
            f"The {seller.name} send him{extra} to {buyer.school} for {price}.")
