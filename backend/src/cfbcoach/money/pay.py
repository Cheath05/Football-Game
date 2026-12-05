"""Players' pay (docs/SEASON.md, "M8: revenue share"): what a player is worth, the season's
revenue-share cap, and each program's split of it (``player_pay``).

- A player's **worth** comes from his position and overall. It doubles every few overall points
  (money.yaml's ``revenue_share``), so stars and quarterbacks want the most.
- The **cap** is per season. A program's total revenue share never goes over it.
- **Auto-distribution** (every AI program each season, and the user's by default): the program
  spends a share of the cap that grows with prestige. Promised pay (retention and portal
  deals) is kept, and the rest is split in proportion to worth.
- The user changes his split before the season (the preseason), within the cap.
- An underpaid star loses morale every week and is more likely to enter the portal.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import Connection, func, select

from cfbcoach.career.meta import CareerError
from cfbcoach.defs.money import RevenueShareDef, load_money
from cfbcoach.persistence.schema import player, player_pay, team

ROUND = 100_000  # allocations are rounded down to $1,000


def worth(position: str, overall: int, r: RevenueShareDef | None = None) -> int:
    """What a player of ``position`` and ``overall`` is worth a year (US cents). Pass ``r``
    (money.yaml's revenue_share) when calling it in a loop."""
    r = r or load_money().revenue_share
    if overall < r.floor_overall:
        return 0
    return round(r.position_value.get(position, 0) * 2 ** ((overall - r.pivot) / r.double_every))


def cap(season: int) -> int:
    return load_money().revenue_share.cap(season)


def spend_target(season: int, prestige: int) -> int:
    """How much of the cap a program spends when its split is automatic."""
    s = load_money().revenue_share.spend
    share = s.low + (s.high - s.low) * max(0, min(100, prestige)) / 100
    return int(cap(season) * share) // ROUND * ROUND


def pay_of(conn: Connection, season: int, team_ids: Iterable[int] | None = None
           ) -> dict[int, int]:
    """Players' revenue share for ``season`` (US cents), by player id."""
    query = select(player_pay.c.player_id, player_pay.c.revenue_share).where(
        player_pay.c.season == season)
    if team_ids is not None:
        query = query.where(player_pay.c.team_id.in_(sorted(set(team_ids))))
    return {int(pid): int(v) for pid, v in conn.execute(query)}


def committed(conn: Connection, season: int, team_id: int) -> int:
    """A program's revenue share for ``season`` so far."""
    total = conn.execute(select(func.coalesce(func.sum(player_pay.c.revenue_share), 0)).where(
        player_pay.c.season == season, player_pay.c.team_id == team_id)).scalar()
    return int(total or 0)


def auto_allocate(conn: Connection, season: int, team_ids: Iterable[int] | None = None) -> None:
    """Split ``season``'s revenue share for the FBS programs ``team_ids`` (all by default),
    keeping promised pay (``source`` retention or portal). Only active players on the team are
    paid."""
    query = select(team.c.id, team.c.prestige).where(team.c.level == "FBS")
    if team_ids is not None:
        query = query.where(team.c.id.in_(sorted(set(team_ids))))
    programs = {int(r.id): int(r.prestige) for r in conn.execute(query)}
    if not programs:
        return
    rs = load_money().revenue_share
    ids = sorted(programs)
    conn.execute(player_pay.delete().where(player_pay.c.season == season,
                                           player_pay.c.team_id.in_(ids),
                                           player_pay.c.source.in_(("auto", "user"))))
    promised: dict[int, dict[int, int]] = defaultdict(dict)
    for r in conn.execute(select(player_pay).where(player_pay.c.season == season,
                                                  player_pay.c.team_id.in_(ids))):
        promised[int(r.team_id)][int(r.player_id)] = int(r.revenue_share)
    roster: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for pid, tid, position, overall in conn.execute(
            select(player.c.id, player.c.team_id, player.c.position, player.c.overall)
            .where(player.c.team_id.in_(ids), player.c.status == "active")
            .order_by(player.c.id)):
        roster[int(tid)].append((int(pid), worth(position, int(overall), rs)))
    rows = []
    for tid in ids:
        fixed = promised.get(tid, {})
        left = max(0, min(spend_target(season, programs[tid]), cap(season)) - sum(fixed.values()))
        others = [(pid, w) for pid, w in roster.get(tid, []) if pid not in fixed and w > 0]
        total = sum(w for _, w in others)
        for pid, w in others:
            amount = (left * w // total) // ROUND * ROUND if total else 0
            if amount > 0:
                rows.append({"season": season, "player_id": pid, "team_id": tid,
                             "revenue_share": amount, "nil": 0, "role": None,
                             "source": "auto"})
    if rows:
        conn.execute(player_pay.insert(), rows)


def set_allocation(conn: Connection, season: int, team_id: int,
                   amounts: Mapping[int, int]) -> None:
    """The user's split: ``amounts`` replaces the listed players' revenue share (0 removes it).
    ``CareerError`` when a player isn't on the team, an amount is negative, or the total goes
    over the cap."""
    roster: set[int] = set(conn.execute(select(player.c.id).where(
        player.c.team_id == team_id, player.c.status == "active")).scalars())
    problems = [f"player {pid} isn't on your team" for pid in sorted(amounts)
                if pid not in roster]
    problems += [f"player {pid}: a negative amount" for pid, v in sorted(amounts.items())
                 if v < 0]
    if problems:
        raise CareerError("; ".join(problems))
    current = {int(r.player_id): r for r in conn.execute(select(player_pay).where(
        player_pay.c.season == season, player_pay.c.team_id == team_id))}
    total = sum(int(r.revenue_share) for pid, r in current.items() if pid not in amounts)
    total += sum(amounts.values())
    if total > cap(season):
        raise CareerError(f"the total (${total / 100:,.0f}) is over the cap "
                          f"(${cap(season) / 100:,.0f})")
    for pid, amount in sorted(amounts.items()):
        old = current.get(pid)
        conn.execute(player_pay.delete().where(player_pay.c.season == season,
                                               player_pay.c.player_id == pid))
        if amount > 0 or (old is not None and (old.nil or old.role)):
            conn.execute(player_pay.insert(), [{
                "season": season, "player_id": pid, "team_id": team_id, "revenue_share": amount,
                "nil": 0 if old is None else int(old.nil),
                "role": None if old is None else old.role, "source": "user"}])


def allocation_view(conn: Connection, season: int, team_id: int, *,
                    editable: bool) -> dict[str, Any]:
    """docs/SEASON.md's RevenueShareOut."""
    pays = {int(r.player_id): r for r in conn.execute(select(player_pay).where(
        player_pay.c.season == season, player_pay.c.team_id == team_id))}
    players = []
    for r in conn.execute(select(player.c.id, player.c.first_name, player.c.last_name,
                                 player.c.position, player.c.overall)
                          .where(player.c.team_id == team_id, player.c.status == "active")):
        p = pays.get(int(r.id))
        w = worth(r.position, int(r.overall))
        amount = 0 if p is None else int(p.revenue_share)
        players.append({"id": r.id, "first_name": r.first_name, "last_name": r.last_name,
                        "position": r.position, "overall": int(r.overall), "worth": w,
                        "revenue_share": amount, "nil": 0 if p is None else int(p.nil),
                        "role": None if p is None else p.role,
                        "source": None if p is None else p.source,
                        "underpaid": w >= load_money().revenue_share.stars
                        and amount < w * load_money().revenue_share.underpaid})
    players.sort(key=lambda x: (-x["revenue_share"], -x["worth"], x["id"]))
    total = sum(x["revenue_share"] for x in players)
    return {"season": season, "cap": cap(season), "total": total, "room": cap(season) - total,
            "editable": editable, "players": players}
