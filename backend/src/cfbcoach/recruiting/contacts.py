"""The user's week of contacts, planned for the best chances: "Contact top targets" on the page
(actions.plan_top) and the assistant's own week (assistant.run_week) both use it.

- Where the user stands with a prospect: 1 when no other program has more of his interest.
- The plan: every plan on the board is cleared, then a text to each prospect committed to the
  user (it keeps his interest from fading); in-home visits (at most ``assistant.visits_a_week``)
  to offered prospects keen on the user (interest at least ``assistant.visit_interest``) who have
  him first or second; then the most calls and texts, best chances first (offered, standing 1 or
  2, then interest), until the week's hours run out. Prospects without an offer at positions the
  class has filled get nothing.
"""

from collections import defaultdict
from collections.abc import Iterable

from cfbcoach.recruiting import cycle
from cfbcoach.recruiting.tables import COMMITTED


def standings(board: cycle.Board, me: int, rids: Iterable[int]) -> dict[int, int]:
    """Where the user stands with each of ``rids`` (99 with no row): one pass over the rows."""
    wanted = set(rids)
    others: dict[int, list[float]] = defaultdict(list)
    for (rid, tid), row in board.rows.items():
        if rid in wanted and tid != me:
            others[rid].append(row.interest)
    out = {}
    for rid in wanted:
        mine = board.rows.get((rid, me))
        out[rid] = 99 if mine is None else 1 + sum(1 for x in others[rid] if x > mine.interest)
    return out


def leaders(board: cycle.Board, me: int, rids: Iterable[int]) -> dict[int, float]:
    """The most interest any other program has from each of ``rids``."""
    wanted = set(rids)
    best: dict[int, float] = defaultdict(float)
    for (rid, tid), row in board.rows.items():
        if rid in wanted and tid != me and row.interest > best[rid]:
            best[rid] = row.interest
    return best


def offered(board: cycle.Board, rid: int, me: int) -> bool:
    o = board.offers.get((rid, me))
    return o is not None and o.status in (cycle.OFFERED, cycle.ACCEPTED)


def plan_contacts(board: cycle.Board) -> int:
    """Plan the user's week (see the module's notes). Returns how many prospects it planned for."""
    a = board.defs.rules.actions
    rules = board.defs.rules.assistant
    me = board.user_id
    rows = [x for x in board.by_team.get(me, {}).values()
            if x.on_board and board.prospects[x.recruit_id].status not in cycle.FINAL]
    for x in rows:
        if x.calls or x.texts or x.coach_visit:
            x.calls, x.texts, x.coach_visit, x.changed = 0, 0, False, True

    def ours(x: cycle.Row) -> bool:
        r = board.prospects[x.recruit_id]
        return r.status == COMMITTED and r.team_id == me

    stand = standings(board, me, (x.recruit_id for x in rows))
    left = cycle.user_budget(board)
    for x in rows:  # committed to the user: one text keeps him warm
        if ours(x) and left >= a.texts.hours:
            x.texts, x.changed = 1, True
            left -= a.texts.hours
    needs = board.user.needs(board.defs)
    chase = sorted((x for x in rows if not ours(x)  # those offered, or where a place is open
                    and (offered(board, x.recruit_id, me)
                         or board.prospects[x.recruit_id].position in needs)),
                   key=lambda x: (not offered(board, x.recruit_id, me), stand[x.recruit_id] > 2,
                                  -x.interest, board.prospects[x.recruit_id].rank))
    visits = 0
    for x in chase:
        if (visits < rules.visits_a_week and offered(board, x.recruit_id, me)
                and stand[x.recruit_id] <= 2 and x.interest >= rules.visit_interest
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
    return sum(1 for x in rows if x.calls or x.texts or x.coach_visit)
