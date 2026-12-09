"""The recruiting assistant (recruiting.yaml's ``assistant``): suggests targets for the user's
board by need and fit, and when switched on runs the board the way an AI program runs its own
(cycle.manage and its effort: targets, offers, hosting visitors at home games), spending the
week's scouting points on the least-known of its best targets.

Its week (``run_week``, before each weekly step while it's on), the way a careful coach works:

1. Lost causes off the board (and their offers pulled): those committed or signed elsewhere, and
   those on the board ``drop_weeks`` or more who have the user ``drop_standing``-th or worse and
   ``drop_gap`` interest behind the program they're keenest on.
2. The board topped up to ``board_size`` open prospects from its suggestions.
3. Offers to the best chances (where the user stands, then their interest) at the positions
   still needed, ``offers_per_need`` a place; offers at positions no longer needed pulled.
4. Official visits (at most ``official_top`` a week) for offered prospects keen enough, at the
   home games still to come against the weakest opponents (the likeliest big wins); unofficial
   visits for the next best chances.
5. The week's hours planned like "Contact top targets" (contacts.plan_contacts).

Suggestions: next season's places by position (the roster's returning players and the class so
far, against the ideal roster), then the open prospects at those positions in the window of
national ranks the program can reach, not on the board yet, best by the staff's read of them and
their appeal for the program (how likely they are to come).
"""

import math
from collections import Counter
from datetime import date
from typing import TYPE_CHECKING, Any

from sqlalchemy import Connection

from cfbcoach.career.meta import read_career
from cfbcoach.recruiting import contacts, cycle
from cfbcoach.recruiting.tables import COMMITTED, OPEN, SIGNED

if TYPE_CHECKING:
    from cfbcoach.recruiting.hooks import RecruitingState


def spend_scouting(board: cycle.Board, state: "RecruitingState") -> None:
    """The week's scouting points on the least-known of the user's best targets."""
    s = board.defs.rules.scouting
    rows = [x for x in board.by_team.get(board.user_id, {}).values()
            if x.on_board and x.knowledge < 1.0
            and board.prospects[x.recruit_id].status not in cycle.FINAL]
    rows.sort(key=lambda x: (x.knowledge, board.prospects[x.recruit_id].rank))
    for x in rows:
        if state.scouting_left < s.cost:
            break
        x.knowledge = min(1.0, x.knowledge + s.step)
        x.changed = True
        state.scouting_left -= s.cost


def suggest(board: cycle.Board, limit: int | None = None) -> list[dict[str, Any]]:
    """Targets for the user's board: [{recruit_id, position, need, appeal, fit, reasons}]."""
    me = board.user
    limit = limit or board.defs.rules.assistant.suggestions
    needs = me.needs(board.defs)
    low, high = me.window(board.defs)
    mine = board.by_team.get(me.id, {})
    picks = []
    for position, need in needs.items():
        for r in board.by_position.get(position, ()):
            if not low <= r.rank <= high or r.status != OPEN:
                continue
            row = mine.get(r.id)
            if row is not None and row.on_board:
                continue
            picks.append((board.priority(r, me) + 0.1 * need, r, need))
    picks.sort(key=lambda x: (-x[0], x[1].rank))
    out = []
    for _, r, need in picks[:limit]:
        factors = board.factors(r, me)
        reasons = [f"you need {need} at {r.position}"]
        if r.state == me.state:
            reasons.append("in-state")
        elif factors["proximity"] >= 0.6:
            reasons.append("close to home")
        fit = board.fit(r, me)
        if fit is not None and fit >= 60:
            reasons.append(f"fits your scheme ({fit})")
        if factors["playing_time"] >= 0.9:
            reasons.append("would play early")
        out.append({"recruit_id": r.id, "position": r.position, "need": need,
                    "appeal": round(board.appeal(r, me), 3), "fit": fit, "reasons": reasons})
    return out


def suggestions(conn: Connection) -> list[dict[str, Any]]:
    from cfbcoach.recruiting.hooks import start

    meta = read_career(conn)
    state = start(conn, meta)
    board = cycle.load_board(conn, seed=meta.seed, season=meta.season, user_key=meta.team,
                             auto=state.auto)
    return suggest(board)


def run_week(board: cycle.Board, day: date, home_games: list[tuple[int, str, int]]) -> None:
    """The assistant's week before the weekly step on ``day`` (see the module's notes).
    ``home_games``: the user's home games still to be played before signing day (game id, date,
    opponent id)."""
    rules = board.defs.rules.assistant
    me = board.user
    stamp = day.isoformat()
    mine = board.by_team.setdefault(me.id, {})
    _drop_lost_causes(board, day)
    open_on = sum(1 for rid, x in mine.items()
                  if x.on_board and board.prospects[rid].status == OPEN)
    for pick in suggest(board, limit=max(0, rules.board_size - open_on)):
        board.row(board.prospects[pick["recruit_id"]], me, stamp)
    _offers(board, stamp)
    _visits(board, day, home_games)
    contacts.plan_contacts(board)


def _drop_lost_causes(board: cycle.Board, day: date) -> None:
    rules = board.defs.rules.assistant
    me = board.user_id
    rows = [x for x in board.by_team.get(me, {}).values() if x.on_board]
    rids = [x.recruit_id for x in rows]
    stand, lead = contacts.standings(board, me, rids), contacts.leaders(board, me, rids)
    for x in rows:
        r = board.prospects[x.recruit_id]
        gone = r.team_id not in (None, me) and r.status in (COMMITTED, SIGNED)
        weeks = (day - date.fromisoformat(x.added_on[:10])).days // 7
        behind = (r.status == OPEN and weeks >= rules.drop_weeks
                  and stand[r.id] >= rules.drop_standing
                  and lead[r.id] - x.interest >= rules.drop_gap)
        if gone or behind:
            o = board.offers.get((r.id, me))
            if o is not None:
                board.pull(o)
            x.on_board, x.calls, x.texts, x.coach_visit, x.changed = False, 0, 0, False, True


def _offers(board: cycle.Board, stamp: str) -> None:
    rules = board.defs.rules.assistant
    me = board.user
    needs = me.needs(board.defs)
    out: Counter[str] = Counter()
    for rid, o in board.offers_by.get(me.id, {}).items():
        r = board.prospects[rid]
        if o.status != cycle.OFFERED or r.status != OPEN:
            continue
        if r.position not in needs:  # full there: off the board too
            board.pull(o)
            x = board.rows.get((rid, me.id))
            if x is not None:
                x.on_board, x.calls, x.texts, x.coach_visit, x.changed = False, 0, 0, False, True
        else:
            out[r.position] += 1
    rows = [x for x in board.by_team.get(me.id, {}).values()
            if x.on_board and board.prospects[x.recruit_id].status == OPEN
            and board.prospects[x.recruit_id].position in needs
            and not contacts.offered(board, x.recruit_id, me.id)]
    stand = contacts.standings(board, me.id, (x.recruit_id for x in rows))
    rows.sort(key=lambda x: (stand[x.recruit_id], -x.interest,
                             board.prospects[x.recruit_id].rank))
    total = sum(1 for o in board.offers_by.get(me.id, {}).values() if o.status == cycle.OFFERED)
    for x in rows:
        if total >= board.defs.rules.actions.open_offers_max:
            break
        r = board.prospects[x.recruit_id]
        if out[r.position] < math.ceil(needs[r.position] * rules.offers_per_need):
            board.offer(r, me, stamp)
            out[r.position] += 1
            total += 1


def _visits(board: cycle.Board, day: date, home_games: list[tuple[int, str, int]]) -> None:
    v = board.defs.rules.visits
    rules = board.defs.rules.assistant
    me = board.user_id
    stamp = day.isoformat()
    official: Counter[int] = Counter()  # each prospect's official visits, anywhere
    hosting: Counter[int] = Counter()  # the user's visitors a game
    seen: set[int] = set()  # prospects with a visit to the user (official) or one pending
    for vis in board.visits:
        if vis.status == cycle.CANCELLED:
            continue
        if vis.kind == "official":
            official[vis.recruit_id] += 1
            if vis.team_id == me:
                hosting[vis.game_id or -1] += 1
                seen.add(vis.recruit_id)
        elif vis.team_id == me and vis.status == cycle.SCHEDULED:
            seen.add(vis.recruit_id)
    games = sorted((g for g in home_games if g[1] >= stamp),
                   key=lambda g: (board.programs[g[2]].prestige if g[2] in board.programs
                                  else 0, g[1]))
    rows = [x for x in board.by_team.get(me, {}).values()
            if x.on_board and board.prospects[x.recruit_id].status == OPEN
            and contacts.offered(board, x.recruit_id, me) and x.recruit_id not in seen]
    stand = contacts.standings(board, me, (x.recruit_id for x in rows))
    rows.sort(key=lambda x: (stand[x.recruit_id], -x.interest))
    booked = unofficial = 0
    for x in rows:
        rid = x.recruit_id
        game = next((g for g in games if hosting[g[0]] < v.official.per_game), None)
        if (game is not None and booked < rules.official_top
                and x.interest >= v.official.min_interest
                and official[rid] < v.official.max_per_recruit):
            board.visits.append(cycle.Visit(None, rid, me, "official", game[0], game[1],
                                            cycle.SCHEDULED))
            hosting[game[0]] += 1
            official[rid] += 1
            booked += 1
        elif unofficial < v.unofficial.per_week and stand[rid] <= 3:
            board.visits.append(cycle.Visit(None, rid, me, "unofficial", None, stamp,
                                            cycle.SCHEDULED))
            unofficial += 1
