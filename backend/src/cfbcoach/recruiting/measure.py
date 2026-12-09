"""Measures the recruiting assistant over one recruiting cycle (no games are played: the weekly
steps, the early signing period and National Signing Day, as ``hooks.run_until`` runs them), for
the user's program at a few prestige levels, against

- the AI programs of about the same prestige in the same cycle, and
- a sensible manual strategy (the How this works routine): the board kept at ``BOARD`` open
  prospects from the assistant's suggestions (those committed elsewhere dropped), offers to the
  best chances at the positions still needed, unofficial visits for the best offered chances, and
  "Contact top targets" every week.

No games are played, so official visits never happen (for anyone): the comparison is of boards,
offers, unofficial visits and the weekly effort.

For each: the class's 247-style points and national rank, its size, stars, how many of the
cycle's starting needs by position it filled, and the share of the effort (interest points) spent
on prospects who signed elsewhere or nowhere.

    python -m cfbcoach.recruiting.measure [--world PATH] [--seeds 1 2] [--teams KEY ...]

Each run is a temporary copy of the base world; nothing else is touched.
"""

import argparse
import statistics
import tempfile
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.career.new import start_career
from cfbcoach.persistence.database import check_schema, open_database
from cfbcoach.persistence.migrations import migrate
from cfbcoach.persistence.saves import SaveManager
from cfbcoach.persistence.schema import team
from cfbcoach.recruiting import actions, contacts, cycle, hooks
from cfbcoach.recruiting.assistant import suggest
from cfbcoach.recruiting.queries import class_points
from cfbcoach.recruiting.tables import COMMITTED, OPEN, SIGNED

BOARD = 35  # the manual strategy's board
OFFERS_PER_NEED = 1.5  # ... and its open offers a place still needed
PEER_PRESTIGE = 5  # AI programs within this much prestige are the user's peers


def _manual_week(conn: Connection) -> None:
    """The manual strategy's week, through the same actions the page uses."""
    meta = read_career(conn)
    board = cycle.load_board(conn, seed=meta.seed, season=meta.season, user_key=meta.team,
                             auto=False)
    me = board.user_id
    mine = board.by_team.get(me, {})
    for rid, row in list(mine.items()):  # gone elsewhere: off the board, offer pulled
        r = board.prospects[rid]
        if row.on_board and r.team_id not in (None, me) and r.status in (COMMITTED, SIGNED):
            if (rid, me) in board.offers and board.offers[(rid, me)].status == cycle.OFFERED:
                actions.pull_offer(conn, rid)
            actions.set_board(conn, rid, False)
    open_on = sum(1 for rid, row in mine.items()
                  if row.on_board and board.prospects[rid].status == OPEN)
    for pick in suggest(board, limit=max(0, BOARD - open_on)):
        try:
            actions.set_board(conn, pick["recruit_id"], True)
        except CareerError:
            break
    # Offers: the best chances (standing, then interest) at the positions still needed.
    board = cycle.load_board(conn, seed=meta.seed, season=meta.season, user_key=meta.team,
                             auto=False)
    needs = board.user.needs(board.defs)
    offered: Counter[str] = Counter()
    for (rid, tid), o in board.offers.items():
        if tid == me and o.status == cycle.OFFERED and board.prospects[rid].status == OPEN:
            offered[board.prospects[rid].position] += 1
    rows = [x for x in board.by_team.get(me, {}).values()
            if x.on_board and board.prospects[x.recruit_id].status == OPEN
            and (x.recruit_id, me) not in board.offers]
    stand = contacts.standings(board, me, [x.recruit_id for x in rows])
    rows.sort(key=lambda x: (stand[x.recruit_id], -x.interest))
    for x in rows:
        position = board.prospects[x.recruit_id].position
        if offered[position] < round(needs.get(position, 0) * OFFERS_PER_NEED):
            try:
                actions.offer(conn, x.recruit_id)
            except CareerError:
                continue
            offered[position] += 1
    # Unofficial visits (the routine's step 5) for the best offered chances.
    board = cycle.load_board(conn, seed=meta.seed, season=meta.season, user_key=meta.team,
                             auto=False)
    pending = {v.recruit_id for v in board.visits if v.team_id == me
               and v.status == cycle.SCHEDULED}
    chances = [x for x in board.by_team.get(me, {}).values()
               if x.on_board and board.prospects[x.recruit_id].status == OPEN
               and contacts.offered(board, x.recruit_id, me) and x.recruit_id not in pending]
    stand = contacts.standings(board, me, [x.recruit_id for x in chances])
    chances.sort(key=lambda x: (stand[x.recruit_id], -x.interest))
    per_week = board.defs.rules.visits.unofficial.per_week
    for x in [x for x in chances if stand[x.recruit_id] <= 3][:per_week]:
        try:
            actions.schedule_visit(conn, x.recruit_id, "unofficial")
        except CareerError:
            break
    actions.plan_top(conn)


def _effort(conn: Connection) -> dict[tuple[int, int], float]:
    """Every program's effort points last week, by (prospect, program)."""
    from cfbcoach.recruiting.tables import recruit_interest

    out = {}
    for rid, tid, pts in conn.execute(select(recruit_interest.c.recruit_id,
                                             recruit_interest.c.team_id,
                                             recruit_interest.c.last_points)):
        if pts:
            out[(int(rid), int(tid))] = float(pts)
    return out


def run_cycle(world: Path, team_key: str, seed: int, strategy: str) -> dict[str, Any]:
    """One cycle for ``team_key`` run by ``strategy`` ("assistant" or "manual"): the user's
    class and every program's, with the needs at the start and the effort spent."""
    with tempfile.TemporaryDirectory(prefix="cfbcoach-measure-") as tmp:
        engine = open_database(SaveManager(Path(tmp)).new_career(1, world))
        try:
            migrate(engine)
            check_schema(engine)
            with engine.connect() as conn:
                start_career(conn, mode="classic", team=team_key, coach="Measure", seed=seed)
                meta = read_career(conn)
                actions.set_auto(conn, strategy == "assistant")
                state = hooks.start(conn, meta)
                board = cycle.load_board(conn, seed=meta.seed, season=meta.season,
                                         user_key=meta.team, auto=state.auto)
                needs = {p.id: p.needs(board.defs) for p in board.programs.values()}
                prestige = {p.id: p.prestige for p in board.programs.values()}
                every = board.defs.rules.programs.every_weeks
                spent: dict[tuple[int, int], float] = defaultdict(float)
                user_id = board.user_id
                cal = hooks.calendar_of(meta)
                for day in hooks.sundays(cal):
                    if strategy == "manual":
                        _manual_week(conn)
                    hooks.run_until(conn, meta, day)
                    ai = (day.toordinal() // 7) % every == 0
                    for (rid, tid), pts in _effort(conn).items():
                        if tid == user_id or ai:
                            spent[(rid, tid)] += pts
                hooks.run_until(conn, meta, cal.signing_day)
                board = cycle.load_board(conn, seed=meta.seed, season=meta.season,
                                         user_key=meta.team, auto=False)
                conn.rollback()
        finally:
            engine.dispose()
    signed: dict[int, list[cycle.Prospect]] = defaultdict(list)
    for r in board.prospects.values():
        if r.status == SIGNED and r.team_id is not None:
            signed[r.team_id].append(r)
    points = {tid: class_points(r.rating for r in rows) for tid, rows in signed.items()}
    ranked = sorted(points, key=lambda t: -points[t])
    out = {}
    for tid in needs:
        rows = signed.get(tid, [])
        got = Counter(r.position for r in rows)
        need = needs[tid]
        total = sum(spent[k] for k in spent if k[1] == tid)
        wasted = sum(v for (rid, t), v in spent.items()
                     if t == tid and board.prospects[rid].team_id != tid)
        out[tid] = {"prestige": prestige[tid], "points": points.get(tid, 0.0),
                    "rank": ranked.index(tid) + 1 if tid in points else None,
                    "signed": len(rows),
                    "stars": sum(r.stars for r in rows) / len(rows) if rows else 0.0,
                    "four_plus": sum(1 for r in rows if r.stars >= 4),
                    "needed": sum(need.values()),
                    "filled": sum(min(got[p], n) for p, n in need.items()),
                    "wasted": wasted / total if total else 0.0}
    return {"user": user_id, "teams": out}


def _peers(result: dict[str, Any]) -> list[dict[str, Any]]:
    me = result["teams"][result["user"]]
    return [t for tid, t in result["teams"].items()
            if tid != result["user"] and abs(t["prestige"] - me["prestige"]) <= PEER_PRESTIGE
            and t["needed"] > 0]


def _line(label: str, rows: list[dict[str, Any]]) -> str:
    def avg(key: str, f: Callable[[Any], float] = float) -> float:
        values = [f(r[key]) for r in rows if r[key] is not None]
        return statistics.fmean(values) if values else 0.0

    filled = sum(r["filled"] for r in rows) / max(1, sum(r["needed"] for r in rows))
    return (f"  {label:<10} pts {avg('points'):6.1f}  rank {avg('rank'):5.1f}  "
            f"signed {avg('signed'):4.1f}  stars {avg('stars'):4.2f}  4*+ {avg('four_plus'):4.1f}"
            f"  needs {filled:5.1%}  wasted {avg('wasted'):5.1%}  (n={len(rows)})")


def main(argv: list[str] | None = None) -> int:
    from cfbcoach.api.session import default_base_world

    parser = argparse.ArgumentParser(prog="python -m cfbcoach.recruiting.measure")
    parser.add_argument("--world", help="the base world (default: the built one)")
    parser.add_argument("--seeds", type=int, nargs="+", default=[1])
    parser.add_argument("--teams", nargs="+",
                        help="the user's programs (default: four across the prestige range)")
    parser.add_argument("--strategies", nargs="+", default=["assistant", "manual"])
    args = parser.parse_args(argv)
    world = Path(args.world) if args.world else default_base_world()
    teams = args.teams or _spread(world)
    for key in teams:
        print(key)
        for strategy in args.strategies:
            results, began = [], time.perf_counter()
            for seed in args.seeds:
                results.append(run_cycle(world, key, seed, strategy))
            print(_line(strategy, [r["teams"][r["user"]] for r in results])
                  + f"  {time.perf_counter() - began:.0f}s")
        print(_line("AI peers", [p for r in results for p in _peers(r)]))
    return 0


def _spread(world: Path) -> list[str]:
    """Four FBS programs across the prestige range: the top, two in between and a low one."""
    engine = open_database(world)
    try:
        with engine.connect() as conn:
            rows = conn.execute(select(team.c.key, team.c.prestige).where(team.c.level == "FBS")
                                .order_by(team.c.prestige.desc(), team.c.key)).all()
    finally:
        engine.dispose()
    n = len(rows)
    return [rows[i].key for i in (2, n // 4, n // 2, (n * 7) // 8)]


if __name__ == "__main__":
    raise SystemExit(main())
