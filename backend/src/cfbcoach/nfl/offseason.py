"""The front offices' year in a career (docs/NFL.md, N3), a step at a time, on the league's own
dates (leagues/nfl/calendar.yaml). nfl/season.py runs the steps in date order with the games:

- after the Super Bowl: ``nfl_retirements``, ``nfl_resign`` (fifth-year options and re-signings, as
  the franchise-tag window opens), ``nfl_tags`` (as it closes), ``nfl_free_agency`` (the new league
  year: contracts end, the cap turns, the draft's order is set, the first wave signs), ``nfl_wave``
  (the later waves), ``nfl_trades_spring``, and ``nfl_draft`` (three days);
- at the college rollover, on July 1 (``new_season``): the rookies join, everyone ages, the pool of
  free agents thins, camps fill, last season's stats are put away;
- in the season: ``nfl_cutdown`` (53 players, waivers, practice squads; stars' extensions just
  before), the week's moves (``weekly``) and ``nfl_deadline`` (trades). When the user runs his own
  squad the waiver wire stays open a day for his claims: ``nfl_waivers`` then does the rest.

Each step loads the office, lets the AI clubs act, writes the news and saves. The user's club
(nfl/gm.py's ``Seat``; None while he coaches in college) is left alone in the areas he runs
himself, but for the least the rules need at each deadline.
"""

import json
from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Connection, delete, func, insert, select, update

from cfbcoach.career.meta import CareerMeta
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.teams import load_teams_info
from cfbcoach.defs.nfl_gm import Area
from cfbcoach.history import draft as college
from cfbcoach.nfl import careers, gm, market, squads
from cfbcoach.nfl.calendar import NflCalendar, nfl_calendar
from cfbcoach.nfl.draft import (
    DraftRoom,
    college_picks,
    finish_rounds,
    rookies_report,
    set_order,
)
from cfbcoach.nfl.gm import Seat
from cfbcoach.nfl.gm_trades import drop_stale, look_for_offers
from cfbcoach.nfl.office import FrontOffice, Pro, Release, money, read_meta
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

CUTDOWN, WAIVERS, DEADLINE = "nfl_cutdown", "nfl_waivers", "nfl_deadline"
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
    if front.get("wire"):
        return nfl_calendar(season).dates["final_cutdown"] + timedelta(days=1), WAIVERS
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
    seat = Seat.open(conn, meta, office)
    lines: list[str] = []
    if kind == CUTDOWN:
        _cutdown(office, seat)
    elif kind == WAIVERS:
        _waivers(office, seat)
    elif kind == DEADLINE:
        office.meta["pct"] = percentages(conn, meta, office) or office.meta.get("pct", {})
        office.week = 9
        with _watching(seat, office, "trades"):
            ai_trades(office, office.defs.trades.deadline, "deadline", _skip(seat, "trades"))
        with _watching(seat, office, "squads"):
            for t in market.clubs(office, _skip(seat, "squads")):
                squads.top_up(office, t)
        office.waivers.clear()
        office.meta["deadline"] = meta.season
    else:
        step = next(s for s, _, k in _steps(meta.season)
                    if k == kind and s not in office.meta.get("steps", []))
        lines = _SPRING[kind](conn, meta, office, step, seat)
        office.waivers.clear()
        office.meta["steps"] = [*office.meta.get("steps", []), step]
    _stories(conn, meta, office)
    _close(conn, meta, office, seat)
    office.save(conn)
    return lines


def _skip(seat: Seat | None, area: Area) -> int | None:
    """The club the AI leaves alone in an area: the user's, unless his assistant runs it."""
    return None if seat is None else seat.skip(area)


def _watching(seat: Seat | None, office: FrontOffice, area: Area) -> AbstractContextManager[None]:
    return nullcontext() if seat is None else seat.watching(office, area)


def _close(conn: Connection, meta: CareerMeta, office: FrontOffice, seat: Seat | None) -> None:
    """The user's side of a step kept, with a news item when the assistant had to act for him."""
    if seat is None:
        return
    drop_stale(office, seat.club, seat.state)
    if seat.told:
        _post(conn, meta, office, seat.club, "Your assistant GM stepped in",
              " ".join(seat.told) + " Front office has the details.")
    gm.write_gm(conn, seat.state)


def _cutdown(office: FrontOffice, seat: Seat | None) -> None:
    with _watching(seat, office, "contracts"):
        market.extend(office, _skip(seat, "contracts"))
    club = _skip(seat, "squads")
    with _watching(seat, office, "squads"):
        squads.cutdown(office, club, hold=club is not None)
    if seat is None or club is None:
        return
    # The men over 53 go and the cap is met; the waiver wire waits a day for the user's claims.
    seat.least(office, "squads", "The final cutdown came: 53 players, under the cap.",
               lambda: squads.trim(office, club))
    seat.state.wire = gm.wire_rows(office)
    office.meta["wire"] = True


def _waivers(office: FrontOffice, seat: Seat | None) -> None:
    """The day after the cutdown, when the user runs his squad: the claims, the practice squads."""
    office.meta.pop("wire", None)
    if seat is None:
        squads.after_waivers(office)
        return
    gm.restore_wire(office, seat.state)
    club = _skip(seat, "squads")
    claims = [(c.player, c.drop) for c in seat.state.claims]
    with _watching(seat, office, "squads"):
        got = squads.after_waivers(office, club, claims, seat.state.squad)
    for pid, t in got.items():
        p = office.pros[pid]
        seat.note(office, "squads", f"Your waiver claim: {p.position} {p.name} is yours."
                  if t == seat.club else f"Your waiver claim: {p.position} {p.name} went to the "
                  f"{office.name(t)}." if t is not None
                  else f"Your waiver claim for {p.position} {p.name} couldn't be made.")
    if club is not None:
        seat.least(office, "squads", "The season is near and the squad was short.",
                   lambda: squads.legal(office, club, least=office.defs.roster.active - 5))
    seat.state.wire, seat.state.claims, seat.state.squad = [], [], []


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


def _retirements(conn: Connection, meta: CareerMeta, office: FrontOffice, step: str,
                 seat: Seat | None) -> list[str]:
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
        if seat is not None and team == seat.club:
            seat.note(office, "squads", f"{p.position} {p.name} ({p.overall}) retired.")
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


def _resign(conn: Connection, meta: CareerMeta, office: FrontOffice, step: str,
            seat: Seat | None) -> list[str]:
    skip = _skip(seat, "contracts")
    with _watching(seat, office, "contracts"):
        market.options(office, skip)
        market.resign(office, skip)
    return []


def _tags(conn: Connection, meta: CareerMeta, office: FrontOffice, step: str,
          seat: Seat | None) -> list[str]:
    with _watching(seat, office, "contracts"):
        market.tags(office, _skip(seat, "contracts"))
    return []


def open_year(office: FrontOffice, seat: Seat | None) -> None:
    """The league year turns; the user's club comes under the new cap whatever he left undone."""
    with _watching(seat, office, "contracts"):
        market.open_league_year(office, _skip(seat, "contracts"))
    if seat is not None:
        office.let_go.clear()
        if (club := seat.skip("contracts")) is not None:
            seat.least(office, "contracts", f"The {office.year} league year opened with the club "
                       "over the cap.", lambda: market.fit_under(office, club))


def _wave(conn: Connection, meta: CareerMeta, office: FrontOffice, step: str,
          seat: Seat | None) -> list[str]:
    number = int(step.split("-")[1])
    if number == 0:
        open_year(office, seat)
        set_order(conn, office, meta.season)
    if seat is None or seat.state.runs("free_agency"):
        with _watching(seat, office, "free_agency"):
            market.wave(office, number)
    else:
        market.wave(office, number, seat.club, seat.offers(), seat.heard(office, number))
        seat.missing_bids(office, number)
    if seat is not None:
        seat.state.bids = []
        if number == 1 and not seat.state.runs("trades"):
            _offers(conn, meta, office, seat, "spring", office.gm.offers.spring)
    return []


def _offers(conn: Connection, meta: CareerMeta, office: FrontOffice, seat: Seat, tag: str,
            count: int, until: date | None = None) -> None:
    """Other clubs' offers for the user, each with its news item."""
    for o in look_for_offers(office, seat.club, seat.state, tag, count, until):
        last = date.fromisoformat(o.expires)
        _post(conn, meta, office, seat.club, f"The {office.name(o.club)} call about a trade",
              f"{o.text} The offer stands until {last:%B} {last.day}.")


def _spring_trades(conn: Connection, meta: CareerMeta, office: FrontOffice,
                   step: str, seat: Seat | None) -> list[str]:
    with _watching(seat, office, "trades"):
        ai_trades(office, office.defs.trades.offseason, "spring", _skip(seat, "trades"))
    return []


def _draft(conn: Connection, meta: CareerMeta, office: FrontOffice, step: str,
           seat: Seat | None) -> list[str]:
    """A draft day's rounds; the college pages show the picks at once."""
    d = office.defs
    number = int(step.split("-")[1])
    year = meta.season + 1
    if office.year < year:  # a league year never opened
        open_year(office, seat)
    # (Only the first day can find it unset: later on, no pick left means the user made them all.)
    if number == 1 and not any(k.year == year and k.overall is not None
                               for k in office.picks.values()):
        set_order(conn, office, meta.season)
    user = _skip(seat, "draft")
    room = DraftRoom.load(conn, office, meta, user)
    names = {p.id: p for p in room.everyone.values()}
    if seat is not None:
        seat.names = {i: f"{p.position} {p.name}" for i, p in names.items()}
    with _watching(seat, office, "draft"):
        if user is None or seat is None:
            room.run(d.draft.day_rounds[number - 1])
        else:  # what he didn't pick himself in the draft room
            seat.least(office, "draft", "You left picks to be made.",
                       lambda: finish_rounds(room, user, d.draft.day_rounds[number - 1]))
    clubs = {k.player: k for k in room.made if k.player is not None}
    teams = load_teams_info(conn, meta.season)
    if number == 1 and room.made:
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


_SPRING: dict[str, Callable[[Connection, CareerMeta, FrontOffice, str, Seat | None],
                            list[str]]] = {
    "nfl_retirements": _retirements, "nfl_resign": _resign, "nfl_tags": _tags,
    "nfl_free_agency": _wave, "nfl_wave": _wave, "nfl_trades_spring": _spring_trades,
    "nfl_draft": _draft, "nfl_draft_end": _draft}
KINDS = frozenset({*_SPRING, CUTDOWN, WAIVERS, DEADLINE})


# --- The season's weeks ---------------------------------------------------------------------------


def weekly(conn: Connection, meta: CareerMeta, day: date, week: int, playing: set[int]) -> None:
    """The clubs' moves before a week's games: ``playing`` are those with a game to come this week
    or later."""
    if read_meta(conn).get("offseason", True):
        return
    office = _load(conn, meta, day)
    office.week = week
    seat = Seat.open(conn, meta, office)
    others = [t for t in office.rosters if t not in playing]
    club = _skip(seat, "squads")
    with _watching(seat, office, "squads"):
        squads.week_moves(office, club, resting=frozenset(others))
    if seat is not None:
        if club is not None and club in playing:
            seat.least(office, "squads", f"Week {week} came and the squad couldn't play.",
                       lambda: squads.legal(office, club, least=office.defs.roster.active - 5))
        looks = office.gm.offers.weeks.get(week, 0)
        if looks and not seat.state.runs("trades") and office.meta.get("deadline") != meta.season:
            closes = nfl_calendar(meta.season).dates["trade_deadline"] - timedelta(days=1)
            _offers(conn, meta, office, seat, f"week-{week}", looks, closes)
    _stories(conn, meta, office)
    _close(conn, meta, office, seat)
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
    seat = Seat.open(conn, meta, office)
    while office.year < year:  # a spring that never came
        open_year(office, seat)
    office.offseason = True
    office.ask_level = 0.5
    for p in office.pros.values():
        p.years_pro += 1
        p.injury_weeks = 0
        office.touch_pro(p)
    office.rerated()
    n = len(office.moves)
    rookies_report(conn, office, meta, _skip(seat, "draft"),
                   () if seat is None else seat.state.undrafted)
    if seat is not None:
        for text in gm.describe(office, office.moves[n:], seat.club):
            seat.note(office, "draft", text)
        seat.state.undrafted = []
    new = {i for i, p in office.pros.items() if p.years_pro == 0}
    careers.progress(conn, office)
    with _watching(seat, office, "contracts"):
        market.comply(office, _skip(seat, "contracts"))
    if seat is not None and (club := seat.skip("contracts")) is not None:
        seat.least(office, "contracts", "The rookies' deals put the club over the cap.",
                   lambda: market.fit_under(office, club))
    for t in market.clubs(office, _skip(seat, "squads")):
        for p in _over_90(office, t):
            office.detach(p)
    if seat is not None and (mine := seat.skip("squads")) is not None:
        seat.least(office, "squads", "Camp opened with more than 90 players.",
                   lambda: [office.try_apply(Release(mine, p.id))
                            for p in _over_90(office, mine)])
    with _watching(seat, office, "squads"):
        squads.fill(office, office.defs.roster.camp_size, _skip(seat, "squads"))
    _thin_pool(office)  # after the camps are full: the veterans on hand get their chance
    office.meta["steps"] = []
    office.meta.pop("last_team", None)
    _close(conn, meta, office, seat)
    office.save(conn)
    for lot in _lots(sorted(new)):
        conn.execute(delete(player_state).where(player_state.c.player_id.in_(lot)))
    # The spring's NFL news is the new season's.
    opened = nfl_calendar(done).dates["franchise_tag_opens"].isoformat()
    conn.execute(update(news).where(news.c.season == done, news.c.kind == "nfl",
                                    news.c.date >= opened).values(season=year))


def _over_90(office: FrontOffice, team: int) -> list[Pro]:
    """The players over the offseason's limit, the least worth keeping."""
    spare = sorted(office.active(team), key=lambda p: (squads.keep_score(office, p), p.id))
    return spare[: max(0, len(spare) - office.defs.roster.offseason)]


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
