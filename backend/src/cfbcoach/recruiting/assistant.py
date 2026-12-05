"""The recruiting assistant (recruiting.yaml's ``assistant``): suggests targets for the user's
board by need and fit, and when switched on runs the board the way an AI program runs its own
(cycle.manage and its effort: targets, offers, hosting visitors at home games), spending the
week's scouting points on the least-known of its best targets.

Suggestions: next season's places by position (the roster's returning players and the class so
far, against the ideal roster), then the open prospects at those positions in the window of
national ranks the program can reach, not on the board yet, best by the staff's read of them and
their appeal for the program (how likely they are to come).
"""

from typing import Any

from sqlalchemy import Connection

from cfbcoach.career.meta import read_career
from cfbcoach.recruiting import cycle
from cfbcoach.recruiting.hooks import RecruitingState, start
from cfbcoach.recruiting.tables import OPEN


def spend_scouting(board: cycle.Board, state: RecruitingState) -> None:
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
    meta = read_career(conn)
    state = start(conn, meta)
    board = cycle.load_board(conn, seed=meta.seed, season=meta.season, user_key=meta.team,
                             auto=state.auto)
    return suggest(board)
