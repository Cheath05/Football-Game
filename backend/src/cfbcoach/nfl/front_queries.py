"""The front office's pages (api/nfl.py; docs/NFL.md, N3): a club's cap and contracts, a pro's
contract, the transactions, the free agents, the draft by round, and the user's former college
players in the NFL. Read only."""

import json
from collections import Counter, defaultdict
from datetime import date
from typing import Any

from sqlalchemy import Connection, and_, func, or_, select

from cfbcoach.career.coach import read_coach
from cfbcoach.career.meta import CareerMeta, read_career
from cfbcoach.career.queries import NotFound
from cfbcoach.career.teams import load_teams_info
from cfbcoach.defs.nfl_front import load_front_office
from cfbcoach.history.stats import add_line, flat, line_text
from cfbcoach.history.tables import draft_entry, draft_pick
from cfbcoach.nfl import contracts as deals
from cfbcoach.nfl.awards import ALL_PRO, AWARDS
from cfbcoach.nfl.calendar import nfl_calendar
from cfbcoach.nfl.contracts import Contract
from cfbcoach.nfl.office import ACTIVE, FrontOffice, contract_of, money, read_meta
from cfbcoach.nfl.queries import NflView
from cfbcoach.nfl.tables import (
    nfl_award,
    nfl_contract,
    nfl_dead_money,
    nfl_game,
    nfl_pick,
    nfl_player_game_stat,
    nfl_player_state,
    nfl_season_stat,
    nfl_slot,
    nfl_transaction,
)
from cfbcoach.nfl.teams import NflTeams, load_nfl_teams
from cfbcoach.nfl.user import user_club
from cfbcoach.persistence.schema import STAT_GROUPS, champion, player
from cfbcoach.world.leagues import pro_player
from cfbcoach.world.nfl import FREE_AGENT, age_on

KINDS = {"veteran": "Veteran deal", "minimum": "Minimum deal", "rookie": "Rookie deal",
         "udfa": "Undrafted rookie deal", "tag": "Franchise tag", "option": "Fifth-year option",
         "practice": "Practice squad"}
# The Transactions page's filters.
GROUPS = {"signings": ("signed", "resigned", "undrafted", "claimed"), "trades": ("traded",),
          "cuts": ("released", "waived"), "tags": ("tagged", "option"), "retirements": ("retired",),
          "draft": ("drafted",),
          "roster": ("practice", "promoted", "reserve", "activated", "restructured")}


def _office(conn: Connection, meta: CareerMeta) -> FrontOffice:
    return FrontOffice.load(conn, seed=meta.seed, season=meta.season,
                            day=date.fromisoformat(meta.game_date),
                            teams=load_nfl_teams(conn, meta.season))


def _late(year: int, day: str) -> bool:
    return day >= f"{year}-{load_front_office().cap.june_1}"


def _deal(c: Contract, year: int, day: str) -> dict[str, Any]:
    now, after = c.dead(year, late=_late(year, day))
    return {"kind": c.kind, "label": KINDS.get(c.kind, c.kind), "start": c.start, "end": c.end,
            "years": c.years, "years_left": c.years_left(year), "average": c.average,
            "total": c.total, "guaranteed": c.guaranteed_total, "hit": c.hit(year),
            "dead": now + after, "signed": c.signed}


def roster_contracts(conn: Connection, team_id: int) -> dict[int, dict[str, Any]]:
    """For an NFL roster: each player's deal in a few numbers, where he is (the active roster, the
    practice squad or injured reserve) and his injury."""
    front = read_meta(conn)
    if not front:
        return {}
    year = int(front["league_year"])
    out: dict[int, dict[str, Any]] = {}
    for r in conn.execute(select(nfl_contract).where(nfl_contract.c.team_id == team_id,
                                                     nfl_contract.c.status == "active")):
        c = contract_of(r)
        out[c.player_id] = {"contract": {"average": c.average, "end": c.end, "hit": c.hit(year),
                                         "kind": c.kind}}
    ids = sorted(out)
    for r in conn.execute(select(nfl_slot).where(nfl_slot.c.player_id.in_(ids))):
        out[int(r.player_id)]["slot"] = r.slot
    for r in conn.execute(select(nfl_player_state).where(
            nfl_player_state.c.player_id.in_(ids), nfl_player_state.c.injury_weeks > 0)):
        out[int(r.player_id)] |= {"injury": r.injury, "injury_weeks": int(r.injury_weeks)}
    return out


def picked_by(conn: Connection, ids: list[int]) -> dict[int, dict[str, Any]]:
    """The NFL club that took each drafted player (none before the leagues shared a draft)."""
    rows: list[Any] = []
    for i in range(0, len(ids), 900):
        rows += conn.execute(select(nfl_pick.c.player_id, nfl_pick.c.team_id)
                             .where(nfl_pick.c.player_id.in_(ids[i:i + 900]))).all()
    if not rows:
        return {}
    teams = load_nfl_teams(conn, read_career(conn).season)
    return {int(r.player_id): teams.by_id[int(r.team_id)].brief() for r in rows}


def _need_front(conn: Connection) -> dict[str, Any]:
    front = read_meta(conn)
    if not front:
        raise NotFound("this career's NFL has no front offices yet: they come with its next step")
    return front


def club_books(conn: Connection, team_key: str) -> dict[str, Any]:
    """An NFL club's cap, contracts, dead money and draft picks."""
    view = NflView(conn)
    t = view.team(team_key)
    _need_front(conn)
    office = _office(conn, view.meta)
    year, day = office.year, view.meta.game_date
    cap, rollover = office.caps.get((year, t.id), (office.defs.cap.cap(year), 0))
    rows: list[dict[str, Any]] = []
    for i in sorted(office.rosters[t.id]):
        p = office.pros[i]
        if p.contract is None:
            continue
        rows.append({"player": {"id": p.id, "name": p.name, "position": p.position},
                     "overall": p.overall, "age": age_on(p.born, date.fromisoformat(day)),
                     "slot": p.slot, "injury_weeks": p.injury_weeks,
                     "contract": _deal(p.contract, year, day)})
    rows.sort(key=lambda r: (-r["contract"]["hit"], -r["overall"], r["player"]["id"]))
    dead = [{"player": None if r.player_id is None else {
                "id": int(r.player_id), "name": f"{r.first_name} {r.last_name}",
                "position": r.position}, "amount": int(r.amount), "reason": r.reason}
            for r in conn.execute(select(nfl_dead_money, player.c.first_name, player.c.last_name,
                                         player.c.position)
                                  .outerjoin(player, player.c.id == nfl_dead_money.c.player_id)
                                  .where(nfl_dead_money.c.team_id == t.id,
                                         nfl_dead_money.c.season == year)
                                  .order_by(nfl_dead_money.c.amount.desc(),
                                            nfl_dead_money.c.id))]
    picks = sorted((k for k in office.picks.values() if k.team == t.id and k.player is None),
                   key=lambda k: (k.year, k.round, k.overall or 0, k.id))
    slots = Counter(p.slot for i in office.rosters[t.id] if (p := office.pros[i]) is not None)
    return {
        "team": t.brief(), "season": year, "offseason": office.offseason,
        "cap": {"cap": cap, "rollover": rollover, "limit": cap + rollover,
                "used": office.used(t.id), "room": office.room(t.id),
                "dead": office.dead[(year, t.id)], "top": office.defs.cap.top
                if office.offseason else None},
        "ahead": [{"season": y, "cap": office.defs.cap.cap(y),
                   "committed": office.committed(t.id, y)} for y in range(year + 1, year + 4)],
        "roster": {"active": slots[ACTIVE], "limit": office.roster_limit(),
                   "practice": slots["practice"], "reserve": slots["reserve"]},
        "players": rows, "dead": dead,
        "picks": [{"id": k.id, "year": k.year, "round": k.round, "overall": k.overall,
                   "from": None if k.original == t.id else office.teams.by_id[k.original].abbr,
                   "compensatory": k.compensatory} for k in picks]}


def player_contract(conn: Connection, player_id: int) -> dict[str, Any] | None:
    """A pro's deal year by year, his market, and his moves (None for a college player)."""
    r = conn.execute(select(player).where(player.c.id == player_id)).first()
    if r is None:
        raise NotFound(f"no player {player_id}")
    front = read_meta(conn)
    if r.years_pro is None or not front:
        return None
    meta = read_career(conn)
    year, day = int(front["league_year"]), meta.game_date
    defs = load_front_office()
    row = conn.execute(select(nfl_contract).where(nfl_contract.c.player_id == player_id,
                                                  nfl_contract.c.status == "active")).first()
    slot = conn.execute(select(nfl_slot.c.slot).where(nfl_slot.c.player_id == player_id)).scalar()
    hurt = conn.execute(select(nfl_player_state).where(
        nfl_player_state.c.player_id == player_id)).first()
    out: dict[str, Any] = {
        "season": year, "slot": slot or ACTIVE, "status": r.status, "contract": None,
        "years": [], "market": None,
        "injury": None if hurt is None or not hurt.injury_weeks else hurt.injury,
        "injury_weeks": 0 if hurt is None else int(hurt.injury_weeks),
        "moves": _moves(conn, load_nfl_teams(conn, meta.season),
                        nfl_transaction.c.player_id == player_id, limit=40)}
    if r.status in ("active", FREE_AGENT) and r.birth_date:
        age = age_on(date.fromisoformat(r.birth_date), date(year, 7, 1))
        share = deals.market_share(r.position, r.overall, r.potential, age, defs)
        out["market"] = deals.market_value(share, int(r.years_pro), year, defs)
    if row is not None:
        c = contract_of(row)
        out["contract"] = _deal(c, year, day)
        for y in range(c.start, c.end + 1):
            now, after = c.dead(y, late=_late(year, day) if y == year else False)
            out["years"].append({"season": y, "base": c.base_in(y), "bonus": c.bonus_in(y),
                                 "guaranteed": c.guaranteed_in(y), "hit": c.hit(y),
                                 "dead": now + after, "past": y < year})
    return out


# --- Transactions ---------------------------------------------------------------------------------


def _moves(conn: Connection, teams: NflTeams, *where: Any, limit: int = 100,
           offset: int = 0) -> list[dict[str, Any]]:
    rows = conn.execute(select(nfl_transaction, player.c.first_name, player.c.last_name,
                               player.c.position, player.c.overall)
                        .outerjoin(player, player.c.id == nfl_transaction.c.player_id)
                        .where(*where).order_by(nfl_transaction.c.date.desc(),
                                                nfl_transaction.c.id.desc())
                        .limit(limit).offset(offset)).all()

    def club(tid: Any) -> dict[str, Any] | None:
        t = None if tid is None else teams.by_id.get(int(tid))
        return None if t is None else t.brief()

    out = []
    for r in rows:
        trade = json.loads(r.detail) if r.kind == "traded" and r.detail else None
        out.append({
            "id": int(r.id), "date": r.date, "kind": r.kind, "team": club(r.team_id),
            "other": club(r.other_id),
            "player": None if r.player_id is None else {
                "id": int(r.player_id), "name": f"{r.first_name} {r.last_name}",
                "position": r.position, "overall": int(r.overall)},
            "years": r.years, "amount": r.amount, "text": _words(r),
            "trade": trade})
    return out


def _words(r: Any) -> str:
    """What happened, without the names: "Signed for 3 years, $14.2M a year"."""
    span = "" if not r.years else f"{r.years} {'year' if r.years == 1 else 'years'}"
    pay = "" if not r.amount else money(r.amount)
    words: dict[str, str] = {
        "signed": f"Signed for {span}, {pay} a year", "resigned": f"Re-signed for {span}, {pay} "
                                                                  "a year",
        "tagged": f"Franchise tag, {pay}", "option": f"Fifth-year option picked up, {pay}",
        "released": "Released" + (f", {pay} in dead money" if pay else ""),
        "waived": "Waived" + (f", {pay} in dead money" if pay else ""),
        "claimed": "Claimed off waivers", "traded": "Traded",
        "drafted": r.detail or "Drafted", "undrafted": "Signed as an undrafted free agent",
        "practice": "Signed to the practice squad", "promoted": "Up from the practice squad",
        "reserve": "To injured reserve", "activated": "Back from injured reserve",
        "restructured": f"Deal restructured, {pay} of cap room this year",
        "retired": f"Retired after {span.replace('year', 'season')}"}
    return words.get(r.kind, str(r.kind))


def transactions(conn: Connection, season: int | None = None, group: str | None = None,
                 team_key: str | None = None, everything: bool = False,
                 offset: int = 0) -> dict[str, Any]:
    """The league's moves, newest first, a page at a time: the big ones, or ``everything``."""
    view = NflView(conn)
    seasons = sorted({int(s) for (s,) in conn.execute(
        select(nfl_transaction.c.season).distinct())}, reverse=True)
    if group is not None and group not in GROUPS:
        raise NotFound(f"no kind of move {group!r}")
    where: list[Any] = []
    if season is not None:
        where.append(nfl_transaction.c.season == season)
    if group is not None:
        where.append(nfl_transaction.c.kind.in_(GROUPS[group]))
    if group == "trades":
        where.append(nfl_transaction.c.detail != "")
    elif not everything and group != "roster":
        where.append(or_(nfl_transaction.c.minor.is_(False)))
    if team_key is not None:
        t = view.team(team_key)
        where.append(or_(nfl_transaction.c.team_id == t.id, and_(
            nfl_transaction.c.other_id == t.id, nfl_transaction.c.kind == "traded")))
    total = int(conn.execute(select(func.count()).select_from(nfl_transaction)
                             .where(*where)).scalar() or 0)
    size = 60
    return {"season": season, "seasons": seasons, "group": group, "groups": list(GROUPS),
            "total": total, "offset": offset, "size": size,
            "moves": _moves(conn, view.teams, *where, limit=size, offset=offset)}


# --- Free agents ----------------------------------------------------------------------------------


def free_agents(conn: Connection, position: str | None = None) -> dict[str, Any]:
    """Pros without a club, the best first, with what each asks a year."""
    view = NflView(conn)
    front = _need_front(conn)
    office = _office(conn, view.meta)
    today = date.fromisoformat(view.meta.game_date)
    last: dict[str, int] = front.get("last_team") or {}
    people = {int(r.id): r for r in conn.execute(
        select(player.c.id, player.c.college).where(pro_player(),
                                                    player.c.status == FREE_AGENT))}
    found = sorted((p for i in office.free if (p := office.pros[i]) is not None),
                   key=lambda p: (-p.overall, p.id))
    counts = Counter(p.position for p in found)
    rows = []
    for p in found:
        if position is not None and p.position != position:
            continue
        club = view.teams.by_id.get(last.get(str(p.id), 0))
        rows.append({"player": {"id": p.id, "name": p.name, "position": p.position},
                     "overall": p.overall, "age": age_on(p.born, today), "years_pro": p.years_pro,
                     "college": people[p.id].college if p.id in people else None,
                     "last_team": None if club is None else club.brief(), "asks": office.ask(p)})
    dates = nfl_calendar(view.meta.season).dates
    return {"season": office.year, "position": position, "counts": dict(counts),
            "total": len(rows), "players": rows[:150],
            "opens": dates["free_agency"].isoformat()}


# --- The draft ------------------------------------------------------------------------------------


def draft(conn: Connection, year: int | None = None) -> dict[str, Any]:
    """A draft's picks by round, with each player's college and club; or its order, once set."""
    view = NflView(conn)
    _need_front(conn)
    years = sorted({int(y) for (y,) in conn.execute(select(nfl_pick.c.year).where(
        nfl_pick.c.overall.is_not(None)).distinct())}, reverse=True)
    which = year if year is not None else (years[0] if years else None)
    if which is not None and which not in years:
        raise NotFound(f"no {which} draft yet")
    rows = [] if which is None else conn.execute(
        select(nfl_pick, player.c.first_name, player.c.last_name, player.c.position,
               player.c.overall.label("rated"), player.c.years_pro, player.c.team_id.label("now"),
               player.c.status)
        .outerjoin(player, player.c.id == nfl_pick.c.player_id)
        .where(nfl_pick.c.year == which, nfl_pick.c.overall.is_not(None))
        .order_by(nfl_pick.c.overall)).all()
    ids = [int(r.player_id) for r in rows if r.player_id is not None]
    schools: dict[int, int] = {}
    for i in range(0, len(ids), 900):
        schools |= {int(p): int(t) for p, t in conn.execute(
            select(draft_entry.c.player_id, draft_entry.c.team_id).where(
                draft_entry.c.player_id.in_(ids[i:i + 900])))}
    college = load_teams_info(conn, view.meta.season)
    school_of_his = college.by_key.get(view.meta.team)
    mine = None if school_of_his is None else school_of_his.id
    club = user_club(conn, view.meta)
    rounds: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        school = college.by_id.get(schools.get(int(r.player_id), 0)) if r.player_id else None
        rounds[int(r.round)].append({
            "overall": int(r.overall), "round_pick": int(r.round_pick),
            "team": view.teams.by_id[int(r.team_id)].brief(),
            "from": None if r.original_id == r.team_id
            else view.teams.by_id[int(r.original_id)].abbr,
            "compensatory": bool(r.compensatory),
            "player": None if r.player_id is None else {
                "id": int(r.player_id), "name": f"{r.first_name} {r.last_name}",
                "position": r.position},
            "rated": int(r.rated) if r.years_pro is not None else None,
            "college": None if school is None else school.brief(),
            "mine": school is not None and school.id == mine or r.team_id == club})
    calendar = nfl_calendar(view.meta.season)
    return {"year": which, "years": years, "held": bool(ids),
            "rounds": [{"round": n, "picks": rounds[n]} for n in sorted(rounds)],
            "opens": calendar.dates["draft_opens"].isoformat(),
            "closes": calendar.dates["draft_closes"].isoformat()}


# --- A pro's seasons ------------------------------------------------------------------------------


def _groups(r: Any) -> dict[str, dict[str, float]]:
    return {g: json.loads(raw) for g in STAT_GROUPS if (raw := getattr(r, g)) is not None}


def pro_seasons(conn: Connection, ids: list[int], season: int
                ) -> dict[int, list[tuple[int, int, int, dict[str, dict[str, float]], bool]]]:
    """Pros' regular seasons, oldest first: (season, team, games, stat groups, whether it is the
    one being played)."""
    out: dict[int, list[tuple[int, int, int, dict[str, dict[str, float]], bool]]] = \
        defaultdict(list)
    for r in conn.execute(select(nfl_season_stat).where(nfl_season_stat.c.player_id.in_(ids))
                          .order_by(nfl_season_stat.c.season)):
        out[int(r.player_id)].append((int(r.season), int(r.team_id), int(r.games), _groups(r),
                                      False))
    kept = {int(s) for (s,) in conn.execute(select(nfl_season_stat.c.season).distinct())}
    played = [int(s) for (s,) in conn.execute(select(nfl_game.c.season).distinct())
              if int(s) not in kept]
    totals: dict[tuple[int, int], dict[str, dict[str, float]]] = {}
    games: Counter[tuple[int, int]] = Counter()
    club: dict[tuple[int, int], int] = {}
    for r in conn.execute(select(nfl_player_game_stat, nfl_game.c.season).join(
            nfl_game, nfl_game.c.id == nfl_player_game_stat.c.game_id).where(
            nfl_player_game_stat.c.player_id.in_(ids), nfl_game.c.kind == "regular",
            nfl_game.c.season.in_(played)).order_by(nfl_game.c.date)):
        key = (int(r.player_id), int(r.season))
        games[key] += 1
        club[key] = int(r.team_id)
        add_line(totals.setdefault(key, {}), _groups(r))
    for (pid, year), groups in sorted(totals.items()):
        out[pid].append((year, club[(pid, year)], games[(pid, year)], groups, year == season))
    for lines in out.values():
        lines.sort(key=lambda x: x[0])
    return out


def honours(conn: Connection, ids: list[int]) -> dict[int, list[str]]:
    """Pros' NFL honours, newest first: awards won, All-Pro teams and Super Bowls won."""
    out: dict[int, list[tuple[int, int, str]]] = defaultdict(list)
    for r in conn.execute(select(nfl_award).where(nfl_award.c.player_id.in_(ids))):
        if r.award == ALL_PRO:
            word = "First" if r.rank == 1 else "Second"
            out[int(r.player_id)].append((-int(r.season), 2, f"{word}-team All-Pro {r.season}"))
        elif r.rank == 1:
            name = "Super Bowl MVP" if r.award == "sb_mvp" else AWARDS.get(r.award, r.award)
            out[int(r.player_id)].append((-int(r.season), 0, f"{name} {r.season}"))
    winners = {int(r.season): int(r.team_id) for r in conn.execute(
        select(champion).where(champion.c.kind == "nfl"))}
    for r in conn.execute(select(nfl_season_stat.c.player_id, nfl_season_stat.c.season,
                                 nfl_season_stat.c.team_id).where(
            nfl_season_stat.c.player_id.in_(ids))):
        if winners.get(int(r.season)) == int(r.team_id):
            out[int(r.player_id)].append((-int(r.season), 1,
                                          f"Won {nfl_calendar(int(r.season)).super_bowl_name}"))
    return {pid: [text for _, _, text in sorted(rows)] for pid, rows in out.items()}


# --- The user's former players --------------------------------------------------------------------


def former_players(conn: Connection) -> dict[str, Any]:
    """The pros who played for the user's schools: those drafted (or signed) after his seasons
    there, and, of each school he has coached, the pros from before him."""
    meta = read_career(conn)
    view = NflView(conn)
    coach = read_coach(conn)
    stints: dict[str, list[int]] = defaultdict(list)
    for s in (coach.history if coach is not None else []):
        stints[s.team].append(s.season)
    if coach is None or coach.status == "employed":
        stints[meta.team].append(meta.season)
    college = load_teams_info(conn, meta.season)
    left: dict[int, int] = {}  # player -> the season he left college
    for r in conn.execute(select(draft_entry.c.player_id, draft_entry.c.season,
                                 draft_entry.c.team_id)):
        t = college.by_id.get(int(r.team_id))
        if t is not None and int(r.season) in stints.get(t.key, []):
            left[int(r.player_id)] = int(r.season)
    rows = conn.execute(select(player).where(
        pro_player(), or_(player.c.college_key.in_(sorted(stints)),
                          player.c.id.in_(sorted(left)[:900])))).all()
    ids = [int(r.id) for r in rows]
    lines = pro_seasons(conn, ids, meta.season)
    won = honours(conn, ids)
    picks = {int(r.player_id): r for r in conn.execute(
        select(draft_pick).where(draft_pick.c.player_id.in_(ids[:900])))}
    today = date.fromisoformat(meta.game_date)
    out = []
    for r in rows:
        pid = int(r.id)
        yours = pid in left
        if not yours and r.status not in ("active", FREE_AGENT):
            continue
        club = view.teams.by_id.get(int(r.team_id)) if r.team_id is not None else None
        seasons = lines.get(pid, [])
        total: dict[str, dict[str, float]] = {}
        for _, _, _, groups, _ in seasons:
            add_line(total, groups)
        latest = seasons[-1] if seasons else None
        pick = picks.get(pid)
        school = college.by_key.get(r.college_key) if r.college_key else None
        out.append({
            "player": {"id": pid, "name": f"{r.first_name} {r.last_name}",
                       "position": r.position},
            "yours": yours, "school": None if school is None else school.brief(),
            "team": None if club is None else club.brief(), "status": r.status,
            "overall": int(r.overall), "years_pro": int(r.years_pro),
            "age": age_on(date.fromisoformat(r.birth_date), today) if r.birth_date else None,
            "drafted": None if pick is None else {"year": int(pick.year), "round": int(pick.round),
                                                  "overall": int(pick.overall)},
            "games": sum(s[2] for s in seasons),
            "season_line": "" if latest is None else line_text(r.position, flat(latest[3])),
            "season": None if latest is None else latest[0],
            "career_line": line_text(r.position, flat(total)) if len(seasons) > 1 else "",
            "honours": won.get(pid, [])})
    out.sort(key=lambda x: (not x["yours"], x["status"] == "retired", -x["overall"],
                            x["player"]["name"]))
    return {"season": meta.season, "schools": [college.by_key[k].brief() for k in stints
                                               if k in college.by_key],
            "players": out}

