"""At the rollover the signed class joins its teams as freshmen, and walk-ons fill what's short.

A signee becomes a player with the ratings, potential and trait he was made with (the hidden
ones the scouts were estimating), a free jersey at his position, enrolled this season with the
5-in-5 clock starting. A team never goes past the roster maximum: should it ever be full, its
lowest-ranked signees don't arrive. Then every FBS team still below a position's floor or the
roster minimum gets walk-ons (generation.yaml's ``walk_ons``: weaker, mostly local).
"""

import json
from collections import Counter, defaultdict
from typing import Any

from sqlalchemy import Connection, bindparam, delete, select, update

from cfbcoach.core.rng import derive_random, normal, randint
from cfbcoach.defs.loader import load_world
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.persistence.schema import player, player_attr, team
from cfbcoach.recruiting.programs import ideal_roster
from cfbcoach.recruiting.prospects import maker_for
from cfbcoach.recruiting.tables import (
    ENROLLED,
    GONE,
    SIGNED,
    recruit,
    recruit_event,
    recruit_interest,
    recruit_offer,
    recruit_visit,
)
from cfbcoach.world.eligibility import SEASONS
from cfbcoach.world.generate import load_generation, potential_and_trait
from cfbcoach.world.leagues import college_player, next_college_player_id


def _rosters(conn: Connection) -> dict[int, list[Any]]:
    out: dict[int, list[Any]] = defaultdict(list)
    for r in conn.execute(select(player.c.team_id, player.c.position, player.c.first_name,
                                 player.c.last_name, player.c.jersey)
                          .where(player.c.status == "active", player.c.team_id.is_not(None),
                                 college_player())):
        out[int(r.team_id)].append(r)
    return out


def _jersey(seed: int, key: str, position: str, taken: set[int]) -> int:
    ranges = load_generation().jerseys[position]
    wanted = sorted({n for lo, hi in ranges for n in range(lo, hi + 1)})
    free = [n for n in wanted if n not in taken] or [n for n in range(100) if n not in taken] \
        or wanted
    number = free[randint(derive_random(seed, "jersey", key), 0, len(free) - 1)]
    taken.add(number)
    return number


def enroll(conn: Connection, seed: int, year: int) -> dict[int, int]:
    """The class enrolling at ``year`` joins its teams. Returns how many joined each."""
    limit = load_world().roster.max_players
    rosters = _rosters(conn)
    jerseys = {tid: {int(r.jersey) for r in rows if r.jersey is not None}
               for tid, rows in rosters.items()}
    size = {tid: len(rows) for tid, rows in rosters.items()}
    next_id = next_college_player_id(conn)
    players, attrs, links, dropped = [], [], [], []
    joined: Counter[int] = Counter()
    for r in conn.execute(select(recruit).where(recruit.c.class_year == year,
                                                recruit.c.status == SIGNED)
                          .order_by(recruit.c.national_rank)):
        tid = int(r.team_id)
        if size.get(tid, 0) >= limit:
            dropped.append(int(r.id))
            continue
        size[tid] = size.get(tid, 0) + 1
        key = f"rec-{r.key}"
        players.append({
            "id": next_id, "key": key, "team_id": tid, "first_name": r.first_name,
            "last_name": r.last_name, "position": r.position, "ea_position": None,
            "jersey": _jersey(seed, key, r.position, jerseys.setdefault(tid, set())),
            "height_in": r.height_in, "weight_lb": r.weight_lb, "home_town": r.home_town,
            "home_state": r.home_state, "enrolled_season": year,
            "last_season": year + SEASONS - 1, "redshirted": False, "overall": r.overall,
            "ea_overall": None, "potential": r.potential, "dev_trait": r.dev_trait,
            "source": "recruit", "ea_id": None, "status": "active"})
        attrs.append({"player_id": next_id,
                      **dict(zip(ATTRIBUTE_KEYS, json.loads(r.ratings), strict=True))})
        links.append({"rid": int(r.id), "pid": next_id})
        joined[tid] += 1
        next_id += 1
    if players:
        conn.execute(player.insert(), players)
        conn.execute(player_attr.insert(), attrs)
        conn.execute(update(recruit).where(recruit.c.id == bindparam("rid"))
                     .values(status=ENROLLED, player_id=bindparam("pid")), links)
    if dropped:
        conn.execute(update(recruit).where(recruit.c.id.in_(dropped)).values(status=GONE))
    # Whoever never signed is gone for good.
    conn.execute(update(recruit).where(recruit.c.class_year == year,
                                       recruit.c.status.in_(("open", "committed")))
                 .values(status=GONE))
    return dict(joined)


def walk_ons(conn: Connection, seed: int, year: int) -> dict[int, int]:
    """Walk-ons for FBS teams below a position's floor or the roster minimum. Returns how many
    each team got."""
    rules = load_world().roster
    gen = load_generation()
    w = gen.walk_ons
    maker = maker_for(seed)
    ideal = ideal_roster(rules.min_players)
    rosters = _rosters(conn)
    next_id = next_college_player_id(conn)
    players, attrs = [], []
    made: dict[int, int] = {}
    for t in conn.execute(select(team.c.id, team.c.key, team.c.state)
                          .where(team.c.level == "FBS").order_by(team.c.key)):
        current = rosters.get(int(t.id), [])
        counts = Counter(r.position for r in current)
        names = {(r.first_name, r.last_name) for r in current}
        jerseys = {int(r.jersey) for r in current if r.jersey is not None}
        positions: list[str] = []
        while True:
            short = [p for p in POSITION_KEYS if counts[p] < rules.floor[p]]
            total = len(current) + len(positions)
            if not short and total >= rules.min_players:
                break
            if total >= rules.max_players:
                break
            position = short[0] if short else max(
                POSITION_KEYS, key=lambda p: (ideal[p] - counts[p], -POSITION_KEYS.index(p)))
            positions.append(position)
            counts[position] += 1
        for n, position in enumerate(positions, start=1):
            key = f"wo-{year}-{t.key}-{n:02d}"
            rng = derive_random(seed, "walk-on", key)
            overall = max(w.min_overall, round(maker.overall_point(position, w.base) - w.drop
                                               + gen.class_offset[1] + normal(rng, 0.0, w.sd)))
            body = maker.make(key, position, overall, t.state, w.home_state_share, names,
                              jerseys)
            potential, trait = potential_and_trait(seed, key, body.overall, 1, gen)
            players.append({
                "id": next_id, "key": key, "team_id": t.id, "first_name": body.first_name,
                "last_name": body.last_name, "position": position, "ea_position": None,
                "jersey": body.jersey, "height_in": body.height_in, "weight_lb": body.weight_lb,
                "home_town": body.home_town, "home_state": body.home_state,
                "enrolled_season": year, "last_season": year + SEASONS - 1,
                "redshirted": False, "overall": body.overall, "ea_overall": None,
                "potential": potential, "dev_trait": trait, "source": "generated",
                "ea_id": None, "status": "active"})
            attrs.append({"player_id": next_id, **dict(zip(ATTRIBUTE_KEYS, body.ratings,
                                                            strict=True))})
            next_id += 1
        if positions:
            made[int(t.id)] = len(positions)
    if players:
        conn.execute(player.insert(), players)
        conn.execute(player_attr.insert(), attrs)
    return made


def slim(conn: Connection, through: int) -> None:
    """Keep a long career's save small: classes that have enrolled (``class_year <= through``)
    lose the prospects who never signed, and their signees keep only what the class pages and
    history read (name, position, size, home state, stars, composite and ranks, the program and
    the player he became, his hidden overall, potential and trait for the scouted ranges). His
    ratings, hometown, what mattered to him, grade, pace and readiness go. Running it again
    changes nothing."""
    unsigned = select(recruit.c.id).where(recruit.c.class_year <= through,
                                          recruit.c.status.not_in((SIGNED, ENROLLED)))
    for table in (recruit_interest, recruit_offer, recruit_visit, recruit_event):
        conn.execute(delete(table).where(table.c.recruit_id.in_(unsigned)))
    conn.execute(delete(recruit).where(recruit.c.class_year <= through,
                                       recruit.c.status.not_in((SIGNED, ENROLLED))))
    conn.execute(update(recruit).where(recruit.c.class_year <= through, recruit.c.ratings != "")
                 .values(ratings="", matters="[]", home_town="", grade=0.0, pace=0.0,
                         readiness=0.0, committed_on=None))
