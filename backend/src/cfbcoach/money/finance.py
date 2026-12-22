"""A program's books (docs/SEASON.md, "M8: finances"): the athletic director's budget and
expectations, the NIL collective, the ledger, and facilities. All amounts are US cents.

- **The season's finance row** (at career start and every rollover) holds the AD's budget and
  expected wins (by prestige), the goal, and the NIL collective. The collective starts from
  prestige and stadium size, then grows or shrinks with each season's results.
- **The ledger:**
  - each home game's ticket money;
  - on the 1st of every month (July to June), the month's TV, donors and institutional support
    in, and staff salaries, revenue share, facility upkeep, recruiting travel and operations out;
  - at the season's end, the playoff and bowl payouts;
  - facility upgrades, and a new career's opening reserves.
  A program's reserves are the sum of all its entries.
- **Facilities** (5 kinds, levels 1-10): an upgrade costs money, is paid from reserves, and takes
  months. ``facility_level`` is what recruiting (M7) reads. Training and the weight room lift
  development. AI programs upgrade their weakest facility when their reserves allow.
"""

import json
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any

from sqlalchemy import Connection, func, select, update

from cfbcoach.career.meta import CareerError
from cfbcoach.core.rng import derive_random, normal
from cfbcoach.defs.money import load_money
from cfbcoach.persistence.schema import (
    champion,
    conference,
    facility,
    finance,
    game,
    game_meta,
    ledger,
    membership,
    player_pay,
    staff,
    team,
    team_season,
)

FACILITIES = ("stadium", "training", "academic", "recruiting", "weight_room")
REVENUE = ("opening", "tickets", "tv", "donors", "support", "cfp", "bowl")
COSTS = ("staff", "revenue_share", "facilities", "recruiting", "operations", "upgrade", "buyout")
KINDS = REVENUE + COSTS


# --- Facilities ---------------------------------------------------------------------------------


def facility_level(conn: Connection, team: int | str, kind: str) -> int:
    """A program's facility level (1-10) by team id or key; 5 when it has none recorded (FCS)."""
    if kind not in FACILITIES:
        raise ValueError(f"no facility kind {kind!r}")
    tid = _team_id(conn, team)
    level = conn.execute(select(facility.c.level).where(facility.c.team_id == tid,
                                                        facility.c.kind == kind)).scalar()
    return int(level) if level is not None else 5


def facility_boosts(conn: Connection) -> dict[int, float]:
    """Each program's growth multiplier from its training center and weight room."""
    per = load_money().facilities.development_per_level
    levels: dict[int, list[int]] = defaultdict(list)
    for tid, level in conn.execute(select(facility.c.team_id, facility.c.level).where(
            facility.c.kind.in_(("training", "weight_room")))):
        levels[int(tid)].append(int(level))
    return {tid: max(0.0, 1 + per * (sum(v) / len(v) - 5)) for tid, v in levels.items()}


def upgrade(conn: Connection, team_id: int, kind: str, *, season: int, today: date) -> None:
    """Start upgrading ``kind`` one level, paid now from reserves. ``CareerError`` when it is
    already being upgraded, at level 10, or the reserves can't cover it."""
    f = load_money().facilities
    if kind not in f.kinds:
        raise CareerError(f"no facility {kind!r}")
    row = conn.execute(select(facility).where(facility.c.team_id == team_id,
                                              facility.c.kind == kind)).one()
    if row.upgrading_to is not None:
        raise CareerError(f"the {f.kinds[kind].name.lower()} is already being upgraded")
    if row.level >= 10:
        raise CareerError(f"the {f.kinds[kind].name.lower()} is at the top level")
    cost = f.cost(kind, row.level + 1)
    if reserves(conn, team_id) < cost:
        raise CareerError(f"the upgrade costs ${cost / 100:,.0f}, more than the reserves")
    ready = _add_months(today, f.kinds[kind].months)
    conn.execute(update(facility).where(facility.c.team_id == team_id, facility.c.kind == kind)
                 .values(upgrading_to=row.level + 1, ready=ready.isoformat()))
    post(conn, season, team_id, today, "upgrade", -cost,
         f"{f.kinds[kind].name} to level {row.level + 1}")


def finish_upgrades(conn: Connection, today: date) -> list[tuple[int, str, int]]:
    """Upgrades done by ``today``: (team id, kind, new level)."""
    done = [(int(r.team_id), r.kind, int(r.upgrading_to)) for r in conn.execute(
        select(facility).where(facility.c.upgrading_to.is_not(None),
                               facility.c.ready <= today.isoformat())
        .order_by(facility.c.team_id, facility.c.kind))]
    for tid, kind, level in done:
        conn.execute(update(facility).where(facility.c.team_id == tid, facility.c.kind == kind)
                     .values(level=level, upgrading_to=None, ready=None))
    return done


def ai_upgrades(conn: Connection, season: int, today: date, user_id: int) -> None:
    """Each AI program upgrades its weakest facility when its reserves cover it amply."""
    f = load_money().facilities
    held = reserves_all(conn)
    rows: dict[int, list[Any]] = defaultdict(list)
    for r in conn.execute(select(facility).order_by(facility.c.team_id, facility.c.kind)):
        rows[int(r.team_id)].append(r)
    for tid, items in sorted(rows.items()):
        if tid == user_id or any(r.upgrading_to is not None for r in items):
            continue
        weakest = min(items, key=lambda r: (r.level, FACILITIES.index(r.kind)))
        if weakest.level >= 10:
            continue
        cost = f.cost(weakest.kind, weakest.level + 1)
        if held.get(tid, 0) >= cost * f.ai_upgrade_reserve:
            upgrade(conn, tid, weakest.kind, season=season, today=today)


# --- The season's finances ----------------------------------------------------------------------


def setup_money(conn: Connection, *, seed: int, season: int, today: date) -> None:
    """A new career's money: facilities, the season's finance rows, opening reserves and the
    revenue-share split for every FBS program."""
    from cfbcoach.money.pay import auto_allocate

    m = load_money()
    programs = _programs(conn)
    rows = []
    for tid, p in sorted(programs.items()):
        rng = derive_random(seed, "facilities", p["key"])
        for kind in FACILITIES:
            level = m.facilities.start.base + m.facilities.start.per_prestige * p["prestige"]
            rows.append({"team_id": tid, "kind": kind, "upgrading_to": None, "ready": None,
                         "level": max(1, min(10, round(normal(rng, level,
                                                              m.facilities.start.sd))))})
    conn.execute(facility.insert(), rows)
    for tid, p in sorted(programs.items()):
        post(conn, season, tid, today, "opening",
             m.revenue.opening_reserve_per_prestige * p["prestige"], "opening reserves")
    season_finances(conn, season, None)
    auto_allocate(conn, season)


def season_finances(conn: Connection, season: int, done: int | None) -> None:
    """Every FBS program's finance row for ``season``: the AD's budget and expectations, and the
    NIL collective (grown from season ``done``'s, or new)."""
    m = load_money()
    programs = _programs(conn)
    before = {} if done is None else {int(r.team_id): r for r in conn.execute(
        select(finance).where(finance.c.season == done))}
    results = {} if done is None else {int(r.team_id): r for r in conn.execute(
        select(team_season).where(team_season.c.season == done))}
    titles: dict[int, set[str]] = defaultdict(set)
    if done is not None:
        for tid, kind in conn.execute(select(champion.c.team_id, champion.c.kind)
                                      .where(champion.c.season == done,
                                             champion.c.kind != "nfl")):
            titles[int(tid)].add("national" if kind == "national" else "conference")
    n = m.nil
    rows = []
    for tid, p in sorted(programs.items()):
        level = n.base + n.per_prestige * p["prestige"] + n.per_seat * p["capacity"]
        old = before.get(tid)
        if old is None:
            collective = level
        else:
            s = results.get(tid)
            pct = s.wins / max(1, s.wins + s.losses) if s is not None else 0.5
            growth = (n.win_pct * (pct - 0.5)
                      + (n.conference_title if "conference" in titles[tid] else 0.0)
                      + (n.national_title if "national" in titles[tid] else 0.0)
                      + (n.playoff if s is not None and s.cfp_seed is not None else 0.0))
            grown = int(old.nil_collective) * (1 + growth)
            collective = round(grown + n.regression * (level - grown))
        b = m.budget
        rows.append({"season": season, "team_id": tid, "nil_spent": 0,
                     "budget": b.base + b.per_prestige * p["prestige"],
                     "expected_wins": round(b.expected_wins.base
                                            + b.expected_wins.per_prestige * p["prestige"], 1),
                     "goal": b.goal(p["prestige"]), "nil_collective": max(0, collective)})
    conn.execute(finance.delete().where(finance.c.season == season))
    conn.execute(finance.insert(), rows)


def cover_deficits(conn: Connection, season: int, day: date) -> None:
    """The rollover (M9): each university covers part of its program's negative reserve, as
    institutional support (money.yaml's ``deficit_cover``), so no program sinks for good."""
    share = load_money().revenue.deficit_cover
    rows = [_row(season, tid, day, "support", round(-held * share), note="deficit covered")
            for tid, held in sorted(reserves_all(conn).items()) if held < 0 and share > 0]
    if rows:
        conn.execute(ledger.insert(), rows)


def nil_available(conn: Connection, team: int | str, season: int) -> int:
    """What a program's NIL collective has left this season (US cents)."""
    tid = _team_id(conn, team)
    row = conn.execute(select(finance.c.nil_collective, finance.c.nil_spent).where(
        finance.c.season == season, finance.c.team_id == tid)).first()
    return 0 if row is None else max(0, int(row.nil_collective) - int(row.nil_spent))


def spend_nil(conn: Connection, team_id: int, season: int, amount: int) -> int:
    """Take up to ``amount`` from the collective; returns what it paid."""
    paid = min(amount, nil_available(conn, team_id, season))
    if paid > 0:
        conn.execute(update(finance).where(finance.c.season == season,
                                           finance.c.team_id == team_id)
                     .values(nil_spent=finance.c.nil_spent + paid))
    return paid


# --- The ledger ---------------------------------------------------------------------------------


def post(conn: Connection, season: int, team_id: int, day: date, kind: str, amount: int,
         note: str | None = None) -> None:
    if kind not in KINDS:
        raise ValueError(f"no ledger kind {kind!r}")
    conn.execute(ledger.insert(), [{"season": season, "team_id": team_id,
                                    "date": day.isoformat(), "kind": kind,
                                    "amount": int(amount), "note": note}])


def reserves(conn: Connection, team_id: int) -> int:
    total = conn.execute(select(func.coalesce(func.sum(ledger.c.amount), 0))
                         .where(ledger.c.team_id == team_id)).scalar()
    return int(total or 0)


def reserves_all(conn: Connection) -> dict[int, int]:
    return {int(t): int(v) for t, v in conn.execute(
        select(ledger.c.team_id, func.sum(ledger.c.amount)).group_by(ledger.c.team_id))}


def months_of(season: int) -> list[date]:
    """The 1st of each month of a season: July 1 to June 1."""
    return [date(season + (m < 7), m, 1) for m in (7, 8, 9, 10, 11, 12, 1, 2, 3, 4, 5, 6)]


def post_months(conn: Connection, season: int, today: date) -> list[date]:
    """Post every month of ``season`` up to ``today`` not posted yet, and finish the upgrades
    due. Returns the months posted."""
    key = f"money-{season}"
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == key)).scalar()
    posted: list[str] = [] if raw is None else list(json.loads(raw).get("months", []))
    due = [d for d in months_of(season) if d <= today and d.isoformat() not in posted]
    for day in due:
        finish_upgrades(conn, day)
        _month(conn, season, day)
        posted.append(day.isoformat())
    if due:
        conn.execute(game_meta.delete().where(game_meta.c.key == key))
        conn.execute(game_meta.insert(), [{"key": key,
                                           "value": json.dumps({"months": posted})}])
    finish_upgrades(conn, today)
    return due


def _month(conn: Connection, season: int, day: date) -> None:
    m = load_money()
    programs = _programs(conn)
    tiers = _tiers(conn, season)
    salaries = {int(t): int(v) for t, v in conn.execute(
        select(staff.c.team_id, func.sum(staff.c.salary)).where(
            staff.c.team_id.is_not(None), staff.c.status == "active")
        .group_by(staff.c.team_id))}
    shares = {int(t): int(v) for t, v in conn.execute(
        select(player_pay.c.team_id, func.sum(player_pay.c.revenue_share)).where(
            player_pay.c.season == season).group_by(player_pay.c.team_id))}
    upkeep = {int(t): int(v) for t, v in conn.execute(
        select(facility.c.team_id, func.sum(facility.c.level)).group_by(facility.c.team_id))}
    last = {int(r.team_id): r for r in conn.execute(select(team_season).where(
        team_season.c.season == season - 1))}
    rows = []
    for tid, p in sorted(programs.items()):
        tier = tiers.get(tid, "G6")
        s = last.get(tid)
        pct = s.wins / max(1, s.wins + s.losses) if s is not None else 0.5
        donors = (m.revenue.donors.base + m.revenue.donors.per_prestige * p["prestige"]) * (
            1 + m.revenue.donors.win_pct * (pct - 0.5))
        income = {"tv": m.revenue.tv.get(tier, 0), "donors": donors,
                  "support": m.revenue.support.get(tier, 0)}
        recruiting = m.costs.recruiting.base + m.costs.recruiting.per_prestige * p["prestige"]
        out = {"staff": salaries.get(tid, 0), "revenue_share": shares.get(tid, 0),
               "facilities": m.costs.facility_upkeep * upkeep.get(tid, 0),
               "recruiting": recruiting,
               "operations": m.costs.operations * (income["tv"] + income["donors"])}
        for kind, yearly in income.items():
            if yearly:
                rows.append(_row(season, tid, day, kind, round(yearly / 12)))
        for kind, yearly in out.items():
            if yearly:
                rows.append(_row(season, tid, day, kind, -round(yearly / 12)))
    if rows:
        conn.execute(ledger.insert(), rows)


def post_tickets(conn: Connection, season: int, day: date, games: Iterable[Any],
                 records: Mapping[int, tuple[int, int]]) -> None:
    """Ticket money for the FBS home teams of ``games`` (game rows; neutral sites pay none).
    ``records``: each team's wins and losses so far."""
    t = load_money().revenue.tickets
    ops = load_money().costs.operations
    programs = _programs(conn)
    stadiums = {int(r.team_id): int(r.level) for r in conn.execute(
        select(facility.c.team_id, facility.c.level).where(facility.c.kind == "stadium"))}
    rows = []
    for g in games:
        tid = int(g.home_id)
        p = programs.get(tid)
        if g.neutral or p is None:
            continue
        wins, losses = records.get(tid, (0, 0))
        pct = wins / (wins + losses) if wins + losses else 0.5
        fill = (t.fill_base + t.fill_per_prestige * p["prestige"]
                + t.fill_per_win_pct * (pct - 0.5)
                + t.stadium_level * (stadiums.get(tid, 5) - 5))
        price = t.price_base + t.price_per_prestige * p["prestige"]
        amount = round(p["capacity"] * max(0.1, min(1.0, fill)) * price)
        rows.append(_row(season, tid, day, "tickets", amount, str(g.key)))
        rows.append(_row(season, tid, day, "operations", -round(amount * ops), str(g.key)))
    if rows:
        conn.execute(ledger.insert(), rows)


def post_payouts(conn: Connection, season: int, day: date) -> None:
    """The playoff (per game played) and bowl payouts, once the season is over."""
    r = load_money().revenue
    rows = []
    played: dict[int, int] = defaultdict(int)
    for g in conn.execute(select(game.c.home_id, game.c.away_id).where(
            game.c.season == season, game.c.kind == "cfp", game.c.status == "final")):
        played[int(g.home_id)] += 1
        played[int(g.away_id)] += 1
    programs = _programs(conn)
    for tid, n in sorted(played.items()):
        if tid in programs:
            rows.append(_row(season, tid, day, "cfp", r.cfp_per_round * n,
                             f"{n} playoff game{'s' if n != 1 else ''}"))
    for g in conn.execute(select(game.c.home_id, game.c.away_id, game.c.name).where(
            game.c.season == season, game.c.kind == "bowl", game.c.status == "final")):
        for tid in (int(g.home_id), int(g.away_id)):
            if tid in programs:
                rows.append(_row(season, tid, day, "bowl", r.bowl, g.name))
    ops = load_money().costs.operations
    rows += [_row(season, int(r["team_id"]), day, "operations", -round(int(r["amount"]) * ops),
                  r["note"]) for r in list(rows)]
    if rows:
        conn.execute(ledger.insert(), rows)


def finances_view(conn: Connection, season: int, team_id: int) -> dict[str, Any]:
    """docs/SEASON.md's FinancesOut."""
    f = conn.execute(select(finance).where(finance.c.season == season,
                                           finance.c.team_id == team_id)).first()
    if f is None:
        raise CareerError("no finances for this season yet")
    by_kind = {k: int(v) for k, v in conn.execute(
        select(ledger.c.kind, func.sum(ledger.c.amount)).where(
            ledger.c.season == season, ledger.c.team_id == team_id).group_by(ledger.c.kind))}
    revenue = sum(v for k, v in by_kind.items() if k in REVENUE and k != "opening")
    costs = -sum(v for k, v in by_kind.items() if k in COSTS)
    return {"season": season, "budget": int(f.budget), "expected_wins": float(f.expected_wins),
            "goal": f.goal, "nil_collective": int(f.nil_collective),
            "nil_spent": int(f.nil_spent), "revenue": revenue, "costs": costs,
            "net": revenue - costs, "budget_left": int(f.budget) - costs,
            "reserves": reserves(conn, team_id),
            "by_kind": [{"kind": k, "amount": by_kind[k]} for k in KINDS if k in by_kind],
            "facilities": facilities_view(conn, team_id), "rules": finance_rules(season)}


def facilities_view(conn: Connection, team_id: int) -> list[dict[str, Any]]:
    f = load_money().facilities
    rows = list(conn.execute(select(facility).where(facility.c.team_id == team_id)))
    levels = {r.kind: int(r.level) for r in rows}
    out = []
    for r in rows:
        nxt = None if r.level >= 10 else f.cost(r.kind, r.level + 1)
        helps, more = facility_effects(conn, team_id, r.kind, levels)
        out.append({"kind": r.kind, "name": f.kinds[r.kind].name, "level": int(r.level),
                    "upgrading_to": r.upgrading_to, "ready": r.ready, "upgrade_cost": nxt,
                    "months": f.kinds[r.kind].months,
                    "upkeep": load_money().costs.facility_upkeep * int(r.level),
                    "helps": helps, "next_level": more if r.level < 10 else []})
    return sorted(out, key=lambda x: FACILITIES.index(x["kind"]))


def _dollars(cents: float) -> str:
    d = abs(cents) / 100
    text = f"${d / 1e6:.2f}M" if d >= 1e6 else f"${round(d / 1e3)}K" if d >= 1e3 else f"${d:.0f}"
    return ("-" if cents < 0 else "") + text


def facility_effects(conn: Connection, team_id: int, kind: str,
                     levels: Mapping[str, int]) -> tuple[list[str], list[str]]:
    """What a facility does for the program at its level, and what its next level adds, in the
    game's own numbers: (helps, next level). Every facility counts toward the facilities score
    recruits weigh (the mean of the five levels); the stadium fills seats on game days; the
    training center and weight room (together) speed players' development."""
    m = load_money()
    level = levels.get(kind, 5)
    mean = sum(levels.values()) / max(1, len(levels))
    score = round(100 * (mean - 1) / 9)
    step = 100 / 9 / max(1, len(levels))
    helps: list[str] = []
    more: list[str] = []
    if kind == "stadium":
        t = m.revenue.tickets
        p = _programs(conn).get(team_id)
        if p is not None:
            price = t.price_base + t.price_per_prestige * p["prestige"]
            per_level = p["capacity"] * t.stadium_level * price
            fill = round(100 * t.stadium_level * (level - 5))
            helps.append(f"Home crowds: {fill:+d}% of seats filled against an average stadium "
                         f"({_dollars(per_level * (level - 5))} a home game)")
            more.append(f"+{round(100 * t.stadium_level)}% of seats filled, about "
                        f"{_dollars(per_level)} more a home game")
    if kind in ("training", "weight_room"):
        per = m.facilities.development_per_level
        both = [levels.get(k, 5) for k in ("training", "weight_room")]
        lift = round(100 * per * (sum(both) / 2 - 5))
        helps.append(f"Player development: {lift:+d}% growth each offseason (with the "
                     f"{'weight room' if kind == 'training' else 'training center'}, against "
                     "level 5)")
        more.append(f"+{100 * per / 2:g}% growth each offseason")
    helps.append(f"Recruiting: part of your facilities score, {score}/100 (the average of all "
                 "five facilities), one of the ten things recruits weigh")
    more.append(f"+{step:.1f} on the facilities score recruits weigh")
    if kind in ("academic", "recruiting"):
        helps.append("Nothing else yet: its value is the facilities score")
    return helps, more


def finance_rules(season: int) -> dict[str, Any]:
    """The numbers the Finances page's explanations quote (money.yaml)."""
    from cfbcoach.defs.recruiting import load_recruiting

    m = load_money()
    rs = m.revenue_share
    wm = load_recruiting().rules.prospects.what_matters
    k = max(wm.count)  # what matters to him: the most factors he can name
    total = wm.base * (10 - k) + sum(wm.boost[:k])
    return {"cap": rs.cap(season),
            "facilities_weight_top": wm.boost[0] / total, "facilities_weight": wm.base / total,
            "underpaid": rs.underpaid,
            "morale_per_week": rs.morale_per_week, "stars": rs.stars,
            "portal_underpaid": m.portal.underpaid, "retention_money": m.portal.retention_money,
            "retention_role": m.portal.retention_role,
            "operations": m.costs.operations, "upkeep_per_level": m.costs.facility_upkeep,
            "deficit_cover": m.revenue.deficit_cover, "cfp_per_round": m.revenue.cfp_per_round,
            "bowl": m.revenue.bowl, "ai_upgrade_reserve": m.facilities.ai_upgrade_reserve,
            "nil_regression": m.nil.regression}


def ledger_view(conn: Connection, season: int, team_id: int) -> list[dict[str, Any]]:
    return [{"date": r.date, "kind": r.kind, "amount": int(r.amount), "note": r.note}
            for r in conn.execute(select(ledger).where(
                ledger.c.season == season, ledger.c.team_id == team_id)
                .order_by(ledger.c.date, ledger.c.id))]


# --- Helpers ------------------------------------------------------------------------------------


def _row(season: int, tid: int, day: date, kind: str, amount: int,
         note: str | None = None) -> dict[str, Any]:
    return {"season": season, "team_id": tid, "date": day.isoformat(), "kind": kind,
            "amount": int(amount), "note": note}


def _programs(conn: Connection) -> dict[int, dict[str, Any]]:
    """Every FBS program: key, prestige and stadium size."""
    return {int(r.id): {"key": r.key, "prestige": int(r.prestige),
                        "capacity": int(r.capacity or 30000)}
            for r in conn.execute(select(team.c.id, team.c.key, team.c.prestige,
                                         team.c.capacity).where(team.c.level == "FBS"))}


def _tiers(conn: Connection, season: int) -> dict[int, str]:
    year = conn.execute(select(func.max(membership.c.season)).where(
        membership.c.season <= season)).scalar()
    return {int(t): tier for t, tier in conn.execute(
        select(membership.c.team_id, conference.c.tier)
        .join(conference, conference.c.id == membership.c.conference_id)
        .where(membership.c.season == year))}


def _team_id(conn: Connection, team_ref: int | str) -> int:
    if isinstance(team_ref, int):
        return team_ref
    tid = conn.execute(select(team.c.id).where(team.c.key == team_ref)).scalar()
    if tid is None:
        raise ValueError(f"no team {team_ref!r}")
    return int(tid)


def _add_months(day: date, months: int) -> date:
    month = day.month - 1 + months
    return date(day.year + month // 12, month % 12 + 1, min(day.day, 28))

