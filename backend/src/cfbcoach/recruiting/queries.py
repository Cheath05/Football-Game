"""The recruiting pages' reads (docs/SEASON.md, "M7"): the overview, the user's board, the prospect
list with filters, a prospect's page, a team's class and the national class rankings (247-style
points). The hidden ratings show only through the user's scouting (prospects.scouted)."""

import json
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import date
from typing import Any

from sqlalchemy import Connection, and_, func, or_, select

from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.career.teams import Teams, load_teams_info
from cfbcoach.defs.recruiting import FACTORS, load_recruiting
from cfbcoach.recruiting import chances, cycle
from cfbcoach.recruiting.actions import planned_hours
from cfbcoach.recruiting.assistant import suggest
from cfbcoach.recruiting.hooks import calendar_of, read_state, start, sundays
from cfbcoach.recruiting.programs import user_home_games
from cfbcoach.recruiting.prospects import scouted
from cfbcoach.recruiting.tables import (
    COMMITTED,
    ENROLLED,
    SIGNED,
    recruit,
    recruit_event,
    recruit_interest,
    recruit_offer,
    recruit_visit,
)

IN_CLASS = (COMMITTED, SIGNED, ENROLLED)


def class_points(ratings: Iterable[float | None]) -> float:
    r = load_recruiting().rules.rankings
    return cycle.class_points(ratings, r.sigma, r.base)


def rank_classes(board: cycle.Board) -> list[tuple[int, float]]:
    """Every program with a class so far: (team id, points), best first."""
    ratings: dict[int, list[float | None]] = defaultdict(list)
    for r in board.prospects.values():
        if r.status in IN_CLASS and r.team_id is not None:
            ratings[r.team_id].append(r.rating)
    ranked = [(tid, class_points(values)) for tid, values in ratings.items()]
    return sorted(ranked, key=lambda x: (-x[1], x[0]))


# --- Shapes --------------------------------------------------------------------------------------


def _brief(r: Any, teams: Teams) -> dict[str, Any]:
    """docs/SEASON.md's ProspectBrief."""
    committed = teams.by_id.get(r.team_id) if r.team_id is not None else None
    return {"id": int(r.id), "key": r.key, "name": f"{r.first_name} {r.last_name}",
            "position": r.position, "stars": int(r.stars), "rating": r.rating,
            "national_rank": int(r.national_rank), "position_rank": int(r.position_rank),
            "state_rank": int(r.state_rank), "home_town": r.home_town,
            "home_state": r.home_state, "height_in": int(r.height_in),
            "weight_lb": int(r.weight_lb), "status": r.status,
            "team": committed.brief() if committed is not None else None,
            "matters": json.loads(r.matters)}


def _context(conn: Connection) -> tuple[Any, Any, Teams]:
    meta = read_career(conn)
    state = read_state(conn)
    if state is None or state.class_year != meta.season + 1:
        raise CareerError("recruiting starts with the next advance")
    return meta, state, load_teams_info(conn, meta.season)


def overview(conn: Connection) -> dict[str, Any]:
    """RecruitingOut: the cycle's dates and the user's week (hours, scouting, offers, board)."""
    meta, state, teams = _context(conn)
    board = cycle.load_board(conn, seed=meta.seed, season=meta.season, user_key=meta.team,
                             auto=state.auto)
    cal = calendar_of(meta)
    today = date.fromisoformat(meta.game_date)
    upcoming = [d for d in sundays(cal) if state.last_step is None
                or d.isoformat() > state.last_step]
    a = board.defs.rules.actions
    me = board.user
    mine = [r for r in board.prospects.values() if r.team_id == me.id and r.status in IN_CLASS]
    ranks = rank_classes(board)
    place = next((n for n, (tid, _) in enumerate(ranks, start=1) if tid == me.id), None)
    return {
        "class_year": state.class_year, "date": meta.game_date,
        "next_step": upcoming[0].isoformat() if upcoming and not state.signing_done else None,
        "early_signing": {"start": cal.early_signing.start.isoformat(),
                          "end": cal.early_signing.end.isoformat()},
        "signing_day": cal.signing_day.isoformat(),
        "period": ("closed" if state.signing_done else "early-signed" if state.early_done
                   else "early-signing" if today in cal.early_signing else "open"),
        "auto": state.auto,
        "hours": {"budget": round(cycle.user_budget(board), 1),
                  "planned": round(planned_hours(board), 1)},
        "contact": {"call_hours": a.calls.hours, "text_hours": a.texts.hours,
                    "visit_hours": a.coach_visit.hours, "max_calls": a.calls.max,
                    "max_texts": a.texts.max},
        "scouting": {"left": state.scouting_left, "cost": board.defs.rules.scouting.cost},
        "rules": _rules(board),
        "offers": {"open": sum(1 for (_, t), o in board.offers.items()
                               if t == me.id and o.status == cycle.OFFERED),
                   "max": a.open_offers_max},
        "board": {"count": sum(1 for x in board.by_team.get(me.id, {}).values()
                               if x.on_board), "max": a.board_max},
        "class": {"commits": sum(1 for r in mine if r.status == COMMITTED),
                  "signed": sum(1 for r in mine if r.status in (SIGNED, ENROLLED)),
                  "cap": me.cap(board.defs), "rank": place,
                  "points": next((pts for tid, pts in ranks if tid == me.id), 0.0)},
        "needs": me.needs(board.defs),
        "portal_needs": _portal_needs(conn, meta.season),
        "home_games": [{"game_id": g, "date": d, "opponent": teams.by_id[o].brief()}
                       for g, d, o in user_home_games(conn, meta.season, me.id, meta.game_date,
                                                      cal.signing_day.isoformat())],
    }


def _portal_needs(conn: Connection, season: int) -> dict[str, int]:
    """The starting places the roster plan fills from the portal (career/rosterplan.py)."""
    from cfbcoach.career.rosterplan import cached

    plan = cached(conn, season)
    return {} if plan is None else {k: int(v) for k, v in plan.get("from_portal", {}).items()}


def _rules(board: cycle.Board) -> dict[str, Any]:
    """The numbers the page's help quotes (recruiting.yaml)."""
    d = board.defs.rules
    a, i, v, c = d.actions, d.interest, d.visits, d.decision
    return {"hours_base": a.hours, "staff": round(board.user.staff_skill, 2),
            "call_points": a.calls.points, "text_points": a.texts.points,
            "visit_points": a.coach_visit.points, "visits_per_recruit": a.coach_visit.per_recruit,
            "decay": i.decay, "offer_boost": i.offer_boost, "offer_weekly": i.offer_weekly,
            "official_boost": v.official.boost, "official_min_interest": v.official.min_interest,
            "unofficial_boost": v.unofficial.boost,
            "unofficial_per_week": v.unofficial.per_week, "big_margin": v.results.big_margin,
            "results": {"big_win": v.results.big_win, "win": v.results.win,
                        "loss": v.results.loss, "big_loss": v.results.big_loss},
            "commit_min": c.commit_min, "margin": c.margin, "flip_margin": c.flip_margin,
            "interest_weight": c.interest_weight, "appeal_weight": c.appeal_weight,
            "scouting_contact": d.scouting.contact}


def _top_schools(board: cycle.Board, rid: int, teams: Teams, n: int = 3) -> list[dict[str, Any]]:
    rows = sorted((x for (r, _), x in board.rows.items() if r == rid),
                  key=lambda x: (-x.interest, x.team_id))[:n]
    return [{"team": teams.by_id[x.team_id].brief(), "interest": round(x.interest, 1),
             "offered": (o := board.offers.get((rid, x.team_id))) is not None
             and o.status in (cycle.OFFERED, cycle.ACCEPTED)} for x in rows]


def user_board(conn: Connection) -> dict[str, Any]:
    """BoardOut: the user's board, best ranked first."""
    meta, state, teams = _context(conn)
    board = cycle.load_board(conn, seed=meta.seed, season=meta.season, user_key=meta.team,
                             auto=state.auto)
    me = board.user
    rows = [x for x in board.by_team.get(me.id, {}).values() if x.on_board]
    ids = [x.recruit_id for x in rows]
    found = {int(r.id): r for r in conn.execute(select(recruit).where(recruit.c.id.in_(ids)))}
    visits = {v.recruit_id: v for v in board.visits
              if v.team_id == me.id and v.status != cycle.CANCELLED}
    per = board.defs.rules.actions.coach_visit.per_recruit
    program = chances.program(conn, me.id, board.defs)
    out = []
    for x in sorted(rows, key=lambda x: found[x.recruit_id].national_rank):
        r = found[x.recruit_id]
        p = board.prospects[x.recruit_id]
        o = board.offers.get((x.recruit_id, me.id))
        suitors = sorted(((y.interest, y.team_id) for (rid, _), y in board.rows.items()
                          if rid == x.recruit_id), reverse=True)
        standing = 1 + sum(1 for i, t in suitors if i > x.interest and t != me.id)
        out.append({
            "prospect": _brief(r, teams), "interest": round(x.interest, 1),
            "standing": standing,
            "chance": chances.chance(program, national_rank=int(r.national_rank),
                                     state=r.home_state, status=r.status, team_id=r.team_id,
                                     standing=standing, defs=board.defs),
            "offered": o is not None and o.status in (cycle.OFFERED, cycle.ACCEPTED),
            "knowledge": round(x.knowledge, 2),
            "scouted": scouted(r, x.knowledge, meta.seed, meta.team),
            "appeal": round(board.appeal(p, me), 3),
            "plan": {"calls": x.calls, "texts": x.texts, "coach_visit": x.coach_visit},
            "coach_visits_left": max(0, per - x.coach_visits),
            "last_points": round(x.last_points, 1),
            "visit": None if x.recruit_id not in visits else {
                "kind": visits[x.recruit_id].kind, "date": visits[x.recruit_id].date,
                "status": visits[x.recruit_id].status},
            "top_schools": _top_schools(board, x.recruit_id, teams)})
    return {"class_year": state.class_year, "rows": out}


def prospects(conn: Connection, *, position: str | None = None, stars: int | None = None,
              state: str | None = None, min_interest: float | None = None,
              status: str | None = None, sort: str = "rank", limit: int = 50,
              offset: int = 0, realistic: bool = False) -> dict[str, Any]:
    """ProspectsOut: the class, filtered: position, stars (0 = unrated), home state, the user's
    interest at least ``min_interest`` (0: any he's recruiting), status, and ``realistic`` (his
    chances a good fit or a reach); by national rank or the user's interest."""
    meta, rstate, teams = _context(conn)
    me = teams.by_key[meta.team].id
    mine = recruit_interest.alias("mine")
    query = (select(recruit, mine.c.interest, mine.c.on_board, mine.c.knowledge,
                    recruit_offer.c.status.label("offer"))
             .outerjoin(mine, and_(mine.c.recruit_id == recruit.c.id, mine.c.team_id == me))
             .outerjoin(recruit_offer, and_(recruit_offer.c.recruit_id == recruit.c.id,
                                            recruit_offer.c.team_id == me))
             .where(recruit.c.class_year == rstate.class_year))
    if position:
        query = query.where(recruit.c.position == position)
    if stars is not None:
        query = query.where(recruit.c.stars == stars)
    if state:
        query = query.where(recruit.c.home_state == state.upper())
    if min_interest is not None:
        query = query.where(mine.c.interest >= min_interest)
    if status:
        query = query.where(recruit.c.status == status)
    order = ([mine.c.interest.desc().nulls_last(), recruit.c.national_rank]
             if sort == "interest" else [recruit.c.national_rank])
    query = query.order_by(*order)
    program = chances.program(conn, me)
    limit, offset = max(1, min(limit, 200)), max(0, offset)

    def chance(r: Any, standing: dict[int, int]) -> dict[str, Any] | None:
        return chances.chance(program, national_rank=int(r.national_rank), state=r.home_state,
                              status=r.status, team_id=r.team_id,
                              standing=standing.get(int(r.id)))

    if realistic:  # the label decides, so every match is scored (a cheap sum per row)
        standing = chances.standings(conn, me, rstate.class_year)
        scored: list[tuple[Any, dict[str, Any] | None]] = [
            (r, c) for r in conn.execute(query)
            if (c := chance(r, standing)) is not None and c["label"] in chances.REALISTIC]
        total, page = len(scored), scored[offset:offset + limit]
    else:
        total = conn.execute(select(func.count()).select_from(query.subquery())).scalar() or 0
        rows = conn.execute(query.limit(limit).offset(offset)).all()
        standing = chances.standings(conn, me, rstate.class_year, [int(r.id) for r in rows])
        page = [(r, chance(r, standing)) for r in rows]
    return {"class_year": rstate.class_year, "total": int(total), "rows": [
        {**_brief(r, teams), "interest": None if r.interest is None else round(r.interest, 1),
         "on_board": bool(r.on_board), "offered": r.offer in ("open", "accepted"),
         "scouted": scouted(r, float(r.knowledge or 0.0), meta.seed, meta.team), "chance": c}
        for r, c in page]}


def prospect(conn: Connection, recruit_id: int) -> dict[str, Any]:
    """ProspectOut: one prospect as the user sees him."""
    meta, state, teams = _context(conn)
    r = conn.execute(select(recruit).where(recruit.c.id == recruit_id)).first()
    if r is None:
        from cfbcoach.career.queries import NotFound

        raise NotFound(f"no prospect {recruit_id}")
    board = cycle.load_board(conn, seed=meta.seed, season=meta.season, user_key=meta.team,
                             auto=state.auto) if r.class_year == state.class_year else None
    me = teams.by_key[meta.team].id
    row = conn.execute(select(recruit_interest).where(
        recruit_interest.c.recruit_id == recruit_id, recruit_interest.c.team_id == me)).first()
    knowledge = float(row.knowledge) if row is not None else 0.0
    out = {**_brief(r, teams), "class_year": int(r.class_year),
           "scouted": scouted(r, knowledge, meta.seed, meta.team),
           "interest": None if row is None else round(float(row.interest), 1),
           "on_board": bool(row.on_board) if row is not None else False,
           "plan": None if row is None else {"calls": row.calls, "texts": row.texts,
                                             "coach_visit": bool(row.coach_visit)},
           "appeal": None, "factors": None, "fit": None, "top_schools": [],
           "offers": [{"team": teams.by_id[o.team_id].brief(), "status": o.status,
                       "made_on": o.made_on} for o in conn.execute(
               select(recruit_offer).where(recruit_offer.c.recruit_id == recruit_id,
                                           recruit_offer.c.status.in_(("open", "accepted")))
               .order_by(recruit_offer.c.made_on, recruit_offer.c.team_id))],
           "visits": [{"team": teams.by_id[v.team_id].brief(), "kind": v.kind, "date": v.date,
                       "status": v.status} for v in conn.execute(
               select(recruit_visit).where(recruit_visit.c.recruit_id == recruit_id,
                                           or_(recruit_visit.c.team_id == me,
                                               recruit_visit.c.status == "done"))
               .order_by(recruit_visit.c.date))],
           "timeline": [{"date": e.date, "kind": e.kind,
                         "team": teams.by_id[e.team_id].brief() if e.team_id else None}
                        for e in conn.execute(select(recruit_event).where(
                            recruit_event.c.recruit_id == recruit_id)
                            .order_by(recruit_event.c.date, recruit_event.c.id))]}
    out["offered"] = any(o["team"]["key"] == meta.team and o["status"] == "open"
                         for o in out["offers"])
    out["chance"] = None
    if r.class_year == state.class_year:
        out["chance"] = chances.chance(
            chances.program(conn, me), national_rank=int(r.national_rank), state=r.home_state,
            status=r.status, team_id=r.team_id,
            standing=chances.standings(conn, me, state.class_year, [recruit_id]).get(recruit_id))
    if board is not None:
        p, mine = board.prospects[recruit_id], board.user
        factors = board.factors(p, mine)
        out.update(appeal=round(board.appeal(p, mine), 3),
                   factors={f: round(factors[f], 3) for f in FACTORS}, fit=board.fit(p, mine),
                   top_schools=_top_schools(board, recruit_id, teams, 5))
    return out


def team_class(conn: Connection, team_key: str | None = None,
               class_year: int | None = None) -> dict[str, Any]:
    """ClassOut: a team's class (commits and signees), its points and national rank."""
    meta = read_career(conn)
    teams = load_teams_info(conn, meta.season)
    key = team_key or meta.team
    if key not in teams.by_key:
        from cfbcoach.career.queries import NotFound

        raise NotFound(f"no team {key!r}")
    year = class_year or meta.season + 1
    rows = conn.execute(select(recruit).where(
        recruit.c.class_year == year, recruit.c.team_id == teams.by_key[key].id,
        recruit.c.status.in_(IN_CLASS)).order_by(recruit.c.national_rank)).all()
    table = rankings(conn, year)["rows"]
    place = next((x for x in table if x["team"]["key"] == key), None)
    return {"class_year": year, "team": teams.by_key[key].brief(),
            "rank": place["rank"] if place else None,
            "points": place["points"] if place else 0.0,
            "stars": {str(s): sum(1 for r in rows if r.stars == s) for s in (5, 4, 3, 2, 0)},
            "positions": dict(Counter(r.position for r in rows)),
            "recruits": [_brief(r, teams) for r in rows]}


def rankings(conn: Connection, class_year: int | None = None) -> dict[str, Any]:
    """ClassRankingsOut: every FBS program's class by 247-style points."""
    meta = read_career(conn)
    teams = load_teams_info(conn, meta.season)
    year = class_year or meta.season + 1
    by_team: dict[int, list[Any]] = defaultdict(list)
    for r in conn.execute(select(recruit.c.team_id, recruit.c.stars, recruit.c.rating,
                                 recruit.c.status)
                          .where(recruit.c.class_year == year, recruit.c.status.in_(IN_CLASS))):
        by_team[int(r.team_id)].append(r)
    table: list[dict[str, Any]] = []
    for tid, rows in by_team.items():
        rated = [float(r.rating) for r in rows if r.rating is not None]
        table.append({"team": teams.by_id[tid].brief(), "commits": len(rows),
                      "signed": sum(1 for r in rows if r.status in (SIGNED, ENROLLED)),
                      "five": sum(1 for r in rows if r.stars == 5),
                      "four": sum(1 for r in rows if r.stars == 4),
                      "three": sum(1 for r in rows if r.stars == 3),
                      "average": round(sum(rated) / len(rated), 4) if rated else None,
                      "points": class_points(r.rating for r in rows)})
    table.sort(key=lambda x: (-x["points"], x["team"]["key"]))
    return {"class_year": year, "rows": [{"rank": n, **x} for n, x in enumerate(table, start=1)]}


def assistant(conn: Connection) -> dict[str, Any]:
    """AssistantOut: whether it runs the board, and its suggestions."""
    meta, state, teams = _context(conn)
    board = cycle.load_board(conn, seed=meta.seed, season=meta.season, user_key=meta.team,
                             auto=state.auto)
    picks = suggest(board)
    found = {int(r.id): r for r in conn.execute(select(recruit).where(
        recruit.c.id.in_([x["recruit_id"] for x in picks])))}
    return {"auto": state.auto, "suggestions": [
        {"prospect": _brief(found[x["recruit_id"]], teams), "need": x["need"],
         "appeal": x["appeal"], "fit": x["fit"], "reasons": x["reasons"]} for x in picks]}


def ensure(conn: Connection) -> None:
    """Start the season's recruiting if it hasn't (a write)."""
    start(conn, read_career(conn))
