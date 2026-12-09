"""The user's recruiting actions between weekly steps (docs/SEASON.md, "M7"): his board, the weekly
contact plan (calls, texts, an in-home coach visit) within his hours, offers, official and
unofficial visits, scouting, and switching the assistant on or off. Each checks the rules and
raises ``CareerError`` with the reason when it can't be done.
"""

from datetime import date, timedelta

from sqlalchemy import Connection

from cfbcoach.career.meta import CareerError, CareerMeta, read_career
from cfbcoach.recruiting import cycle
from cfbcoach.recruiting.hooks import RecruitingState, calendar_of, start, write_state
from cfbcoach.recruiting.programs import user_home_games
from cfbcoach.recruiting.tables import COMMITTED, SIGNED


def _open(conn: Connection) -> tuple[CareerMeta, RecruitingState, cycle.Board]:
    meta = read_career(conn)
    state = start(conn, meta)
    if state.signing_done:
        raise CareerError(f"the class of {state.class_year} has signed: recruiting opens again "
                          "next season")
    board = cycle.load_board(conn, seed=meta.seed, season=meta.season, user_key=meta.team,
                             auto=state.auto)
    return meta, state, board


def _prospect(board: cycle.Board, recruit_id: int) -> cycle.Prospect:
    r = board.prospects.get(recruit_id)
    if r is None:
        raise CareerError(f"no prospect {recruit_id} in the class of {board.class_year}")
    return r


def _recruitable(board: cycle.Board, r: cycle.Prospect) -> None:
    if r.status in cycle.FINAL:
        raise CareerError(f"{r.name} has signed elsewhere" if r.status == SIGNED
                          else f"{r.name} is no longer recruitable")


def planned_hours(board: cycle.Board) -> float:
    a = board.defs.rules.actions
    return sum(x.calls * a.calls.hours + x.texts * a.texts.hours
               + (a.coach_visit.hours if x.coach_visit else 0.0)
               for x in board.by_team.get(board.user_id, {}).values() if x.on_board)


def _board_size(board: cycle.Board) -> int:
    return sum(1 for x in board.by_team.get(board.user_id, {}).values()
               if x.on_board and board.prospects[x.recruit_id].status not in cycle.FINAL)


def set_board(conn: Connection, recruit_id: int, on: bool) -> None:
    """Put a prospect on the user's board, or take him off (his plan is cleared)."""
    meta, _, board = _open(conn)
    r = _prospect(board, recruit_id)
    if on:
        _recruitable(board, r)
        row = board.rows.get((r.id, board.user_id))
        if (row is None or not row.on_board) and _board_size(board) >= \
                board.defs.rules.actions.board_max:
            raise CareerError(f"your board is full ({board.defs.rules.actions.board_max})")
        board.row(r, board.user, meta.game_date)
    else:
        row = board.rows.get((r.id, board.user_id))
        if row is not None:
            row.on_board, row.calls, row.texts, row.coach_visit = False, 0, 0, False
            row.changed = True
    cycle.save_board(conn, board)


def set_plan(conn: Connection, recruit_id: int, calls: int, texts: int, coach_visit: bool) -> None:
    """This week's contact with a prospect on the board (it stands until changed; a coach visit
    is for one week)."""
    meta, _, board = _open(conn)
    a = board.defs.rules.actions
    r = _prospect(board, recruit_id)
    _recruitable(board, r)
    if not 0 <= calls <= a.calls.max or not 0 <= texts <= a.texts.max:
        raise CareerError(f"at most {a.calls.max} calls and {a.texts.max} texts a week")
    row = board.row(r, board.user, meta.game_date)
    if coach_visit and not row.coach_visit and row.coach_visits >= a.coach_visit.per_recruit:
        raise CareerError(f"you've made {a.coach_visit.per_recruit} coach visits to {r.name}")
    before = (row.calls, row.texts, row.coach_visit)
    row.calls, row.texts, row.coach_visit = calls, texts, coach_visit
    budget = cycle.user_budget(board)
    if planned_hours(board) > budget + 1e-9:
        row.calls, row.texts, row.coach_visit = before
        raise CareerError(f"that's more than your {budget:.1f} hours this week")
    row.changed = True
    cycle.save_board(conn, board)


def offer(conn: Connection, recruit_id: int) -> None:
    """Offer a scholarship (he goes on the board)."""
    meta, _, board = _open(conn)
    r = _prospect(board, recruit_id)
    _recruitable(board, r)
    if r.status == COMMITTED and r.team_id == board.user_id:
        raise CareerError(f"{r.name} is already committed to you")
    mine = sum(1 for (_, tid), o in board.offers.items()
               if tid == board.user_id and o.status == cycle.OFFERED)
    if mine >= board.defs.rules.actions.open_offers_max:
        raise CareerError(f"you have {mine} offers out: pull one first")
    board.offer(r, board.user, meta.game_date)
    cycle.save_board(conn, board)


def pull_offer(conn: Connection, recruit_id: int) -> None:
    _, _, board = _open(conn)
    r = _prospect(board, recruit_id)
    o = board.offers.get((r.id, board.user_id))
    if o is None or o.status not in (cycle.OFFERED, cycle.ACCEPTED):
        raise CareerError(f"you have no offer out to {r.name}")
    if r.status == SIGNED:
        raise CareerError(f"{r.name} has signed with you")
    if r.status == COMMITTED and r.team_id == board.user_id:
        board.decommit(r, read_career(conn).game_date)
    o.status, o.changed = cycle.PULLED, True
    cycle.save_board(conn, board)


def schedule_visit(conn: Connection, recruit_id: int, kind: str,
                   game_id: int | None = None) -> None:
    """An official visit to one of the user's home games (before signing day), or an unofficial
    one at the next weekly step."""
    meta, _, board = _open(conn)
    v = board.defs.rules.visits
    r = _prospect(board, recruit_id)
    _recruitable(board, r)
    today = date.fromisoformat(meta.game_date)
    mine = [x for x in board.visits if x.team_id == board.user_id and x.status != cycle.CANCELLED]
    if kind == "official":
        signing = calendar_of(meta).signing_day
        games = {g: d for g, d, _ in user_home_games(conn, meta.season, board.user_id,
                                                     meta.game_date, signing.isoformat())}
        if game_id not in games:
            raise CareerError("pick one of your home games still to be played")
        if any(x.recruit_id == r.id and x.kind == "official" for x in mine):
            raise CareerError(f"{r.name} has his official visit to you already")
        taken = sum(1 for x in board.visits if x.recruit_id == r.id and x.kind == "official"
                    and x.status != cycle.CANCELLED)
        if taken >= v.official.max_per_recruit:
            raise CareerError(f"{r.name} has used his {v.official.max_per_recruit} official visits")
        if sum(1 for x in mine if x.game_id == game_id) >= v.official.per_game:
            raise CareerError(f"that game has {v.official.per_game} visitors already")
        board.visits.append(cycle.Visit(None, r.id, board.user_id, "official", game_id,
                                        games[game_id], cycle.SCHEDULED))
    elif kind == "unofficial":
        week_end = (today + timedelta(days=(6 - today.weekday()) % 7)).isoformat()
        pending = [x for x in mine if x.kind == "unofficial" and x.status == cycle.SCHEDULED]
        if any(x.recruit_id == r.id for x in pending):
            raise CareerError(f"{r.name} is visiting this week already")
        if len(pending) >= v.unofficial.per_week:
            raise CareerError(f"at most {v.unofficial.per_week} unofficial visits a week")
        board.visits.append(cycle.Visit(None, r.id, board.user_id, "unofficial", None,
                                        week_end, cycle.SCHEDULED))
    else:
        raise CareerError(f"a visit is official or unofficial, not {kind!r}")
    board.row(r, board.user, meta.game_date)
    cycle.save_board(conn, board)


def scout(conn: Connection, recruit_id: int) -> float:
    """Spend scouting points on a prospect. Returns his knowledge now (0-1)."""
    meta, state, board = _open(conn)
    s = board.defs.rules.scouting
    r = _prospect(board, recruit_id)
    if state.scouting_left < s.cost:
        raise CareerError(f"no scouting points left this week ({state.scouting_left})")
    row = board.row(r, board.user, meta.game_date)
    if row.knowledge >= 1.0:
        raise CareerError(f"{r.name} is fully scouted")
    row.knowledge = min(1.0, row.knowledge + s.step)
    row.changed = True
    state.scouting_left -= s.cost
    cycle.save_board(conn, board)
    write_state(conn, state)
    return row.knowledge


def set_auto(conn: Connection, auto: bool) -> None:
    """Switch the assistant: on, it runs the user's board each week."""
    meta = read_career(conn)
    state = start(conn, meta)
    write_state(conn, state.model_copy(update={"auto": auto}))


def _standing(board: cycle.Board, rid: int, me: int) -> int:
    """Where the user stands with a prospect: 1 when no program has more of his interest."""
    mine = board.rows.get((rid, me))
    if mine is None:
        return 99
    return 1 + sum(1 for (r, t), y in board.rows.items()
                   if r == rid and t != me and y.interest > mine.interest)


def plan_top(conn: Connection) -> int:
    """One tap: spend the week's hours on the board's best chances. Every plan is cleared, then:

    - in-home visits (while they last) to offered prospects he's keen on (interest at least
      ``assistant.visit_interest``) where the user leads or is second;
    - the most calls and texts to the rest, best chances first: offered, then the schools he's
      keenest on, then his interest in the user; until the hours run out;
    - prospects committed to the user get one text a week, which keeps their interest from fading.

    Returns how many prospects it planned for."""
    _, _, board = _open(conn)
    a = board.defs.rules.actions
    rules = board.defs.rules.assistant
    me = board.user_id
    budget = cycle.user_budget(board)
    rows = [x for x in board.by_team.get(me, {}).values()
            if x.on_board and board.prospects[x.recruit_id].status not in cycle.FINAL]
    for x in rows:
        if x.calls or x.texts or x.coach_visit:
            x.calls, x.texts, x.coach_visit, x.changed = 0, 0, False, True

    def offered(x: cycle.Row) -> bool:
        o = board.offers.get((x.recruit_id, me))
        return o is not None and o.status in (cycle.OFFERED, cycle.ACCEPTED)

    def ours(x: cycle.Row) -> bool:
        r = board.prospects[x.recruit_id]
        return r.status == COMMITTED and r.team_id == me

    stand = {x.recruit_id: _standing(board, x.recruit_id, me) for x in rows}
    left = budget
    for x in rows:  # committed to the user: one text keeps him warm
        if ours(x) and left >= a.texts.hours:
            x.texts, x.changed = 1, True
            left -= a.texts.hours
    chase = sorted((x for x in rows if not ours(x)),
                   key=lambda x: (not offered(x), stand[x.recruit_id] > 2, -x.interest,
                                  board.prospects[x.recruit_id].rank))
    visits = 0
    for x in chase:
        if (visits < rules.visits_a_week and offered(x) and stand[x.recruit_id] <= 2
                and x.interest >= rules.visit_interest
                and x.coach_visits < a.coach_visit.per_recruit
                and left >= a.coach_visit.hours):
            x.coach_visit, x.changed = True, True
            left -= a.coach_visit.hours
            visits += 1
    full = a.calls.max * a.calls.hours + a.texts.max * a.texts.hours
    for x in chase:
        if left < a.calls.hours:
            break
        if left >= full:
            x.calls, x.texts = a.calls.max, a.texts.max
        else:
            x.calls = min(a.calls.max, int((left + 1e-9) // a.calls.hours))
            x.texts = min(a.texts.max, int((left - x.calls * a.calls.hours + 1e-9)
                                           // a.texts.hours))
        left -= x.calls * a.calls.hours + x.texts * a.texts.hours
        x.changed = True
    cycle.save_board(conn, board)
    return sum(1 for x in rows if x.calls or x.texts or x.coach_visit)
