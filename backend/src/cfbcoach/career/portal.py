"""The transfer portal (docs/SEASON.md, "M8: the portal"): one January window after each season
(the calendar's ``portal``), and money.yaml's ``portal``.

- **Before the window:** the user sees his players at risk of leaving and can make retention
  offers. An offer is next season's revenue share and NIL, and maybe a promised starting role;
  it lowers the player's chance of entering.
- **The window opens:** every FBS player with eligibility left may enter. His chance comes from
  his morale, playing time against his rating, whether his head coach left, being in his fourth
  year or later, and being underpaid. Each entrant has a date when he chooses.
- **Rounds** (every ``round_days`` from the opening, ``rounds`` of them): AI programs bid on
  entrants who'd be in their top ``depth`` at the position next season, best programs first,
  with money from their revenue-share room and collective. Players whose day has come choose
  the best offer by money, role, prestige, distance from home and scheme fit; the rest wait. At
  the last round everyone left chooses, and a player with no offer goes unsigned.
- **The user** makes offers to entrants while they're undecided, within next season's cap, his
  collective and the 105-man roster.
- **At the rollover:** transfers join their new teams (5-in-5 eligibility carries over: no
  sitting out). Unsigned players leave college football. A transfer's revenue share and role
  are his new team's for next season, and the NIL comes from its collective when he commits.

Every draw comes from a stream keyed by the player's (and the program's) key and the season.
"""

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Connection, func, select, update

from cfbcoach.career.depth import read_depth
from cfbcoach.career.fit import player_fit
from cfbcoach.career.meta import CareerError, CareerMeta
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.teams import Teams
from cfbcoach.core.rng import chance, derive_random, normal, randint, uniform
from cfbcoach.defs.loader import load_world
from cfbcoach.defs.money import load_money
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.money.finance import nil_available, spend_nil
from cfbcoach.money.pay import cap, pay_of, spend_target, worth
from cfbcoach.persistence.schema import (
    player,
    player_attr,
    player_pay,
    player_state,
    portal_entry,
    portal_offer,
    staff_history,
    team_scheme,
)
from cfbcoach.postseason.geo import miles
from cfbcoach.world.leagues import college_player

OPEN, COMMITTED, SIGNED, UNSIGNED = "open", "committed", "signed", "unsigned"
ROLES = ("starter", "rotation")
LEFT_EVENTS = ("fired", "retired", "poached", "left", "replaced")


# --- Who enters ---------------------------------------------------------------------------------


def _counts() -> dict[str, int]:
    return {p: n for unit in load_world().roster.lineup.values() for p, n in unit.items()}


def _league_levels(conn: Connection) -> dict[str, float]:
    from cfbcoach.career.rollover import starter_levels

    return starter_levels(conn)


def _starters(conn: Connection, user_id: int) -> set[int]:
    """Every FBS team's starters: the user's from his depth chart, the AI's by overall."""
    from cfbcoach.career.practice import starters

    out: set[int] = set()
    for tid, chosen in starters(conn).items():
        if tid != user_id:
            out |= chosen
    counts = _counts()
    for position, listed in read_depth(conn, user_id).items():
        out.update(listed[:counts.get(position, 0)])
    return out


def entry_chances(conn: Connection, meta: CareerMeta, teams: Teams,
                  team_ids: Sequence[int] | None = None) -> dict[int, tuple[float, str]]:
    """Each eligible player's chance of entering the portal and the main reason, for the FBS
    teams ``team_ids`` (all by default)."""
    p = load_money().portal
    rs = load_money().revenue_share
    user_id = teams.by_key[meta.team].id
    fbs = [t.id for t in teams.by_key.values() if t.level == "FBS"]
    ids = sorted(set(team_ids if team_ids is not None else fbs))
    rows = conn.execute(
        select(player.c.id, player.c.team_id, player.c.position, player.c.overall,
               player.c.enrolled_season, player.c.last_season, player_state.c.morale)
        .outerjoin(player_state, player_state.c.player_id == player.c.id)
        .where(player.c.team_id.in_(ids), player.c.status == "active",
               player.c.last_season > meta.season)
        .order_by(player.c.id)).all()
    starting = _starters(conn, user_id)
    levels = _league_levels(conn)
    pay = pay_of(conn, meta.season, ids)
    coach_left: set[int] = set(conn.execute(select(staff_history.c.team_id).where(
        staff_history.c.season == meta.season, staff_history.c.role == "HC",
        staff_history.c.event.in_(LEFT_EVENTS))).scalars())
    retention = {int(r.player_id): r for r in conn.execute(select(portal_offer).where(
        portal_offer.c.season == meta.season, portal_offer.c.kind == "retention"))}
    out: dict[int, tuple[float, str]] = {}
    for r in rows:
        parts: dict[str, float] = {}
        morale = 70 if r.morale is None else int(r.morale)
        parts["morale"] = p.morale * max(0, 60 - morale)
        if r.id in starting:
            parts["starter"] = p.starter
        elif int(r.overall) >= levels.get(r.position, 99) + p.buried_margin:
            parts["playing time"] = p.buried
        else:
            parts["playing time"] = p.backup
        if int(r.team_id) in coach_left:
            parts["coaching change"] = p.coach_left
        if meta.season - int(r.enrolled_season) + 1 >= 4:
            parts["graduate"] = p.graduate
        w = worth(r.position, int(r.overall), rs)
        paid = pay.get(int(r.id), 0)
        if w >= rs.stars:
            parts["pay"] = p.underpaid * max(0.0, 1 - paid / w)
        kept = retention.get(int(r.id))
        if kept is not None:
            if kept.role == "starter":
                parts["retention"] = p.retention_role
            if w > 0:
                lift = max(0.0, min(1.0, (int(kept.revenue_share) + int(kept.nil) - paid) / w))
                parts["retention"] = parts.get("retention", 0.0) - p.retention_money * lift
        total = max(0.0, min(p.max, p.base + sum(parts.values())))
        reason = max(sorted(parts), key=lambda k: parts[k]) if parts else "fresh start"
        out[int(r.id)] = (total, reason if parts.get(reason, 0) > 0 else "fresh start")
    return out


def at_risk(conn: Connection, meta: CareerMeta, teams: Teams) -> list[dict[str, Any]]:
    """docs/SEASON.md's AtRiskPlayer list: the user's players at or above ``at_risk``."""
    p = load_money().portal
    user_id = teams.by_key[meta.team].id
    chances = entry_chances(conn, meta, teams, [user_id])
    risky = {pid: c for pid, c in chances.items() if c[0] >= p.at_risk}
    offers = {int(r.player_id): r for r in conn.execute(select(portal_offer).where(
        portal_offer.c.season == meta.season, portal_offer.c.kind == "retention",
        portal_offer.c.team_id == user_id))}
    pay = pay_of(conn, meta.season, [user_id])
    out = []
    for r in conn.execute(select(player.c.id, player.c.first_name, player.c.last_name,
                                 player.c.position, player.c.overall)
                          .where(player.c.id.in_(sorted(risky)))):
        o = offers.get(int(r.id))
        out.append({"id": r.id, "first_name": r.first_name, "last_name": r.last_name,
                    "position": r.position, "overall": int(r.overall),
                    "chance": round(risky[int(r.id)][0], 3), "reason": risky[int(r.id)][1],
                    "worth": worth(r.position, int(r.overall)),
                    "revenue_share": pay.get(int(r.id), 0),
                    "retention": None if o is None else {
                        "revenue_share": int(o.revenue_share), "nil": int(o.nil),
                        "role": o.role}})
    return sorted(out, key=lambda x: (-x["chance"], -x["overall"], x["id"]))


# --- Offers -------------------------------------------------------------------------------------


def _next_commitments(conn: Connection, season: int, team_id: int, *,
                      open_offers: bool) -> tuple[int, int, int]:
    """A program's next-season promises: (revenue share, NIL, players), from accepted offers
    (retention and transfers), and its own open transfer offers when ``open_offers``."""
    statuses = ("accepted", "open") if open_offers else ("accepted",)
    rows = conn.execute(select(portal_offer).where(
        portal_offer.c.season == season, portal_offer.c.team_id == team_id,
        portal_offer.c.status.in_(statuses))).all()
    transfers = sum(1 for r in rows if r.kind == "transfer")
    return (sum(int(r.revenue_share) for r in rows), sum(int(r.nil) for r in rows
                                                       if r.status == "open"), transfers)


def _roster_next(conn: Connection, season: int, team_id: int) -> int:
    """Players on the team next season so far: those with eligibility left who aren't in the
    portal, and committed transfers."""
    leaving = select(portal_entry.c.player_id).where(portal_entry.c.season == season)
    staying = conn.execute(select(func.count()).select_from(player).where(
        player.c.team_id == team_id, player.c.status == "active",
        player.c.last_season > season, player.c.id.not_in(leaving))).scalar() or 0
    coming = conn.execute(select(func.count()).select_from(portal_entry).where(
        portal_entry.c.season == season, portal_entry.c.to_team_id == team_id)).scalar() or 0
    return int(staying) + int(coming)


def _check_money(conn: Connection, meta: CareerMeta, team_id: int, revenue_share: int, nil: int,
                 role: str | None, *, replacing: Any = None) -> None:
    problems = []
    if revenue_share < 0 or nil < 0:
        problems.append("amounts can't be negative")
    if role is not None and role not in ROLES:
        problems.append(f"no role {role!r}: starter, rotation or none")
    share, nil_out, _ = _next_commitments(conn, meta.season, team_id, open_offers=True)
    if replacing is not None:
        share -= int(replacing.revenue_share)
        nil_out -= int(replacing.nil) if replacing.status == "open" else 0
    if share + revenue_share > cap(meta.season + 1):
        problems.append(f"next season's revenue share would be over the cap "
                        f"(${cap(meta.season + 1) / 100:,.0f})")
    if nil_out + nil > nil_available(conn, team_id, meta.season):
        problems.append("the collective can't cover that NIL")
    if problems:
        raise CareerError("; ".join(problems))


def retain(conn: Connection, meta: CareerMeta, teams: Teams, player_id: int, *,
           revenue_share: int, nil: int, role: str | None, today: date) -> None:
    """A retention offer to one of the user's players, before the window opens."""
    user_id = teams.by_key[meta.team].id
    if window_state(conn, meta, today)["state"] != "before":
        raise CareerError("retention offers are made before the portal opens")
    row = conn.execute(select(player).where(player.c.id == player_id)).first()
    if row is None or row.team_id != user_id or row.status != "active":
        raise CareerError(f"player {player_id} isn't on your team")
    if row.last_season <= meta.season:
        raise CareerError(f"{row.first_name} {row.last_name} has no eligibility left")
    old = conn.execute(select(portal_offer).where(
        portal_offer.c.season == meta.season, portal_offer.c.player_id == player_id,
        portal_offer.c.team_id == user_id)).first()
    _check_money(conn, meta, user_id, revenue_share, nil, role, replacing=old)
    conn.execute(portal_offer.delete().where(portal_offer.c.season == meta.season,
                                             portal_offer.c.player_id == player_id,
                                             portal_offer.c.team_id == user_id))
    conn.execute(portal_offer.insert(), [{
        "season": meta.season, "player_id": player_id, "team_id": user_id, "kind": "retention",
        "revenue_share": revenue_share, "nil": nil, "role": role, "date": today.isoformat(),
        "status": "accepted"}])


def offer(conn: Connection, meta: CareerMeta, teams: Teams, player_id: int, *,
          revenue_share: int, nil: int, role: str | None, today: date) -> None:
    """The user's offer to an undecided portal entrant (replacing his earlier one)."""
    user_id = teams.by_key[meta.team].id
    if window_state(conn, meta, today)["state"] == "before":
        raise CareerError("the portal isn't open yet")
    entry = conn.execute(select(portal_entry).where(
        portal_entry.c.season == meta.season, portal_entry.c.player_id == player_id)).first()
    if entry is None:
        raise CareerError(f"player {player_id} isn't in the portal")
    if entry.status != OPEN:
        raise CareerError("he has already decided")
    if entry.from_team_id == user_id:
        raise CareerError("he's leaving your team: retention offers come before the window")
    old = conn.execute(select(portal_offer).where(
        portal_offer.c.season == meta.season, portal_offer.c.player_id == player_id,
        portal_offer.c.team_id == user_id)).first()
    _check_money(conn, meta, user_id, revenue_share, nil, role, replacing=old)
    _, _, pending = _next_commitments(conn, meta.season, user_id, open_offers=True)
    if old is None and _roster_next(conn, meta.season, user_id) + pending \
            >= load_money().portal.roster_max:
        raise CareerError(f"your roster would go over {load_money().portal.roster_max}")
    conn.execute(portal_offer.delete().where(portal_offer.c.season == meta.season,
                                             portal_offer.c.player_id == player_id,
                                             portal_offer.c.team_id == user_id))
    conn.execute(portal_offer.insert(), [{
        "season": meta.season, "player_id": player_id, "team_id": user_id, "kind": "transfer",
        "revenue_share": revenue_share, "nil": nil, "role": role, "date": today.isoformat(),
        "status": "open"}])


def withdraw(conn: Connection, meta: CareerMeta, teams: Teams, player_id: int) -> None:
    user_id = teams.by_key[meta.team].id
    gone = conn.execute(portal_offer.delete().where(
        portal_offer.c.season == meta.season, portal_offer.c.player_id == player_id,
        portal_offer.c.team_id == user_id, portal_offer.c.status == "open"))
    if not gone.rowcount:
        raise CareerError(f"no open offer to player {player_id}")


# --- The window ---------------------------------------------------------------------------------


def round_dates(opens: date) -> list[date]:
    p = load_money().portal
    return [opens + timedelta(days=p.round_days * k) for k in range(1, p.rounds + 1)]


def window_state(conn: Connection, meta: CareerMeta, today: date) -> dict[str, Any]:
    """docs/SEASON.md's PortalWindow."""
    from cfbcoach.career.loop import career_calendar

    span = career_calendar(meta).portal
    entered = conn.execute(select(func.count()).select_from(portal_entry).where(
        portal_entry.c.season == meta.season)).scalar() or 0
    undecided = conn.execute(select(func.count()).select_from(portal_entry).where(
        portal_entry.c.season == meta.season, portal_entry.c.status == OPEN)).scalar() or 0
    if not entered and today < span.start:
        state = "before"
    elif today <= span.end:
        state = "open"
    elif undecided:
        state = "deciding"
    else:
        state = "closed"
    return {"season": meta.season, "opens": span.start.isoformat(),
            "closes": span.end.isoformat(), "state": state, "entrants": int(entered),
            "undecided": int(undecided),
            "rounds": [d.isoformat() for d in round_dates(span.start)]}


def open_window(conn: Connection, meta: CareerMeta, teams: Teams, day: date,
                desk: NewsDesk) -> int:
    """The window opens: who enters (after the portal assistant's retention offers, when it's
    on). Returns how many did."""
    from cfbcoach.career.portal_assistant import before_window

    before_window(conn, meta, teams, day)
    p = load_money().portal
    user = teams.by_key[meta.team]
    chances = entry_chances(conn, meta, teams)
    keys = {int(r.id): r for r in conn.execute(
        select(player.c.id, player.c.key, player.c.team_id, player.c.first_name,
               player.c.last_name, player.c.position, player.c.overall)
        .where(player.c.id.in_(sorted(chances))))}
    rows = []
    mine = []
    for pid in sorted(chances):
        r = keys[pid]
        rng = derive_random(meta.seed, "portal-enter", r.key, meta.season)
        if not chance(rng, chances[pid][0]):
            continue
        decides = day + timedelta(days=randint(rng, *p.decide_days))
        rows.append({"season": meta.season, "player_id": pid, "from_team_id": r.team_id,
                     "reason": chances[pid][1], "entered": day.isoformat(),
                     "decides": decides.isoformat(), "status": OPEN, "to_team_id": None,
                     "committed": None})
        if r.team_id == user.id:
            mine.append(r)
    if rows:
        conn.execute(portal_entry.insert(), rows)
    desk.post(day.isoformat(), "portal", None, f"The transfer portal opens: {len(rows)} enter",
              f"{len(rows)} FBS players entered the portal on its first day. The window closes "
              "in ten days; players commit over the following weeks.")
    if mine:
        best = sorted(mine, key=lambda r: (-int(r.overall), r.id))[:3]
        names = ", ".join(f"{r.position} {r.first_name} {r.last_name}" for r in best)
        desk.post(day.isoformat(), "portal", user,
                  f"{len(mine)} {user.school} player{'s' if len(mine) != 1 else ''} "
                  "enter the portal", f"Among them: {names}.")
    bid_round(conn, meta, teams, day)
    return len(rows)


def bid_round(conn: Connection, meta: CareerMeta, teams: Teams, day: date) -> None:
    """AI programs bid on the undecided entrants (and the user's portal assistant, when it's
    on)."""
    from cfbcoach.career.portal_assistant import each_round

    each_round(conn, meta, teams, day)
    p = load_money().portal
    user_id = teams.by_key[meta.team].id
    entrants = conn.execute(
        select(portal_entry.c.player_id, portal_entry.c.from_team_id, player.c.key,
               player.c.position, player.c.overall)
        .join(player, player.c.id == portal_entry.c.player_id)
        .where(portal_entry.c.season == meta.season, portal_entry.c.status == OPEN)
        .order_by(player.c.overall.desc(), player.c.id)).all()
    if not entrants:
        return
    leaving = select(portal_entry.c.player_id).where(portal_entry.c.season == meta.season)
    depth: dict[tuple[int, str], list[int]] = defaultdict(list)
    size: dict[int, int] = defaultdict(int)
    for tid, position, overall in conn.execute(
            select(player.c.team_id, player.c.position, player.c.overall).where(
                player.c.status == "active", player.c.team_id.is_not(None), college_player(),
                player.c.last_season > meta.season, player.c.id.not_in(leaving))):
        depth[(int(tid), position)].append(int(overall))
        size[int(tid)] += 1
    for tid, position, overall in conn.execute(
            select(portal_entry.c.to_team_id, player.c.position, player.c.overall)
            .join(player, player.c.id == portal_entry.c.player_id)
            .where(portal_entry.c.season == meta.season,
                   portal_entry.c.to_team_id.is_not(None))):
        depth[(int(tid), position)].append(int(overall))
        size[int(tid)] += 1
    for v in depth.values():
        v.sort(reverse=True)
    rules = load_world().roster
    room_cap = rules.max_players - 16  # leave room for a freshman class
    offers: dict[int, set[int]] = defaultdict(set)
    shares: dict[int, int] = defaultdict(int)
    for r in conn.execute(select(portal_offer).where(portal_offer.c.season == meta.season)):
        offers[int(r.player_id)].add(int(r.team_id))
        if r.status in ("open", "accepted"):
            shares[int(r.team_id)] += int(r.revenue_share)
    programs = sorted((t for t in teams.by_key.values()
                       if t.level == "FBS" and t.id != user_id), key=lambda t: t.key)
    made: dict[int, int] = defaultdict(int)
    counts = _counts()
    rows = []
    for e in entrants:
        pid, position, overall = int(e.player_id), e.position, int(e.overall)
        rng = derive_random(meta.seed, "portal-bids", e.key, meta.season, day.isoformat())
        ranked = sorted(programs, key=lambda t: (-(t.prestige + normal(rng, 0, 8)), t.key))
        bidders = len(offers[pid])
        w = worth(position, overall)
        for t in ranked:
            if bidders >= p.bidders:
                break
            if t.id == e.from_team_id or t.id in offers[pid] or made[t.id] >= p.max_bids:
                continue
            line = depth[(t.id, position)]
            if len(line) >= p.depth and overall <= line[p.depth - 1]:
                continue
            if size[t.id] >= room_cap:
                continue
            amount = w * (p.offer_base + p.offer_per_prestige * t.prestige) * (
                1 + uniform(rng, -p.offer_spread, p.offer_spread))
            share = round(amount * (1 - p.nil_share))
            nil = min(round(amount * p.nil_share), nil_available(conn, t.id, meta.season))
            if shares[t.id] + share > spend_target(meta.season + 1, t.prestige):
                continue
            role = "starter" if len([o for o in line if o >= overall]) < counts.get(
                position, 1) else "rotation"
            rows.append({"season": meta.season, "player_id": pid, "team_id": t.id,
                         "kind": "transfer", "revenue_share": share, "nil": nil, "role": role,
                         "date": day.isoformat(), "status": "open"})
            offers[pid].add(t.id)
            shares[t.id] += share
            made[t.id] += 1
            bidders += 1
    if rows:
        conn.execute(portal_offer.insert(), rows)


def decide_round(conn: Connection, meta: CareerMeta, teams: Teams, day: date, *, last: bool,
                 desk: NewsDesk) -> int:
    """Players whose day has come (everyone, at the ``last`` round) choose. Returns how many
    committed."""
    c = load_money().portal.choose
    user = teams.by_key[meta.team]
    due = conn.execute(
        select(portal_entry, player.c.key, player.c.position, player.c.overall,
               player.c.home_state, player.c.first_name, player.c.last_name)
        .join(player, player.c.id == portal_entry.c.player_id)
        .where(portal_entry.c.season == meta.season, portal_entry.c.status == OPEN,
               *(() if last else (portal_entry.c.decides <= day.isoformat(),)))
        .order_by(player.c.id)).all()
    if not due:
        return 0
    ids = [int(r.player_id) for r in due]
    bids: dict[int, list[Any]] = defaultdict(list)
    for r in conn.execute(select(portal_offer).where(
            portal_offer.c.season == meta.season, portal_offer.c.kind == "transfer",
            portal_offer.c.status == "open", portal_offer.c.player_id.in_(ids))
            .order_by(portal_offer.c.team_id)):
        bids[int(r.player_id)].append(r)
    attrs = {int(r[0]): dict(zip(ATTRIBUTE_KEYS, (int(v) for v in r[1:]), strict=True))
             for r in conn.execute(select(player_attr.c.player_id,
                                          *(player_attr.c[k] for k in ATTRIBUTE_KEYS))
                                   .where(player_attr.c.player_id.in_(ids)))}
    schemes = {int(r.team_id): (r.offense, r.defense) for r in conn.execute(select(team_scheme))}
    places = _places(conn, teams)
    committed = 0
    for e in due:
        pid = int(e.player_id)
        options = bids.get(pid, [])
        roster_full = False
        if not options:
            if last:
                conn.execute(update(portal_entry).where(
                    portal_entry.c.season == meta.season, portal_entry.c.player_id == pid)
                    .values(status=UNSIGNED))
            continue
        w = max(1, worth(e.position, int(e.overall)))
        home = places.get(e.home_state or "") or places.get(f"team:{e.from_team_id}")

        def score(o: Any, *, e: Any = e, w: int = w, home: Any = home) -> float:
            t = teams.by_id[int(o.team_id)]
            rng = derive_random(meta.seed, "portal-choose", e.key, t.key, meta.season)
            money = max(1, int(o.revenue_share) + int(o.nil))
            fit = player_fit(e.position, int(e.overall), attrs.get(int(e.player_id), {}),
                             schemes.get(t.id))
            fit_term = 0.0 if fit is None or fit["fit"] is None else (fit["fit"] - 50) / 50
            there = places.get(f"team:{t.id}")
            far = miles(home, there) / 1000 if home and there else 0.0
            role = {"starter": c.starter, "rotation": c.rotation}.get(o.role or "", 0.0)
            return (c.money * math.log2(money / w) + role + c.prestige * t.prestige / 100
                    - c.distance * far + c.fit * fit_term + normal(rng, 0, c.sd))

        ranked = sorted(options, key=lambda o: (-score(o), int(o.team_id)))
        chosen = None
        for o in ranked:
            if int(o.team_id) == user.id and _roster_next(conn, meta.season, user.id) \
                    >= load_money().portal.roster_max:
                roster_full = True
                continue
            chosen = o
            break
        if chosen is None:
            if last:
                conn.execute(update(portal_entry).where(
                    portal_entry.c.season == meta.season, portal_entry.c.player_id == pid)
                    .values(status=UNSIGNED))
            continue
        _commit(conn, meta, e, chosen, day)
        committed += 1
        to = teams.by_id[int(chosen.team_id)]
        name = f"{e.position} {e.first_name} {e.last_name}"
        if to.id == user.id:
            desk.post(day.isoformat(), "portal", user, f"{name} commits to {user.school}",
                      f"{name} ({e.overall}) is transferring to {user.school}.")
        elif int(e.from_team_id) == user.id:
            desk.post(day.isoformat(), "portal", user, f"{name} commits to {to.school}",
                      f"{name}, who left {user.school}, is transferring to {to.school}.")
        elif roster_full:
            desk.post(day.isoformat(), "portal", user, f"{name} goes elsewhere",
                      f"Your roster was full, so {name} committed to {to.school}.")
    return committed


def _commit(conn: Connection, meta: CareerMeta, e: Any, chosen: Any, day: date) -> None:
    pid, tid = int(e.player_id), int(chosen.team_id)
    nil = spend_nil(conn, tid, meta.season, int(chosen.nil))
    conn.execute(update(portal_entry).where(portal_entry.c.season == meta.season,
                                            portal_entry.c.player_id == pid)
                 .values(status=COMMITTED, to_team_id=tid, committed=day.isoformat()))
    conn.execute(update(portal_offer).where(portal_offer.c.season == meta.season,
                                            portal_offer.c.player_id == pid)
                 .values(status="declined"))
    conn.execute(update(portal_offer).where(portal_offer.c.season == meta.season,
                                            portal_offer.c.player_id == pid,
                                            portal_offer.c.team_id == tid)
                 .values(status="accepted", nil=nil))


def _places(conn: Connection, teams: Teams) -> dict[str, tuple[float, float]]:
    """Where a player is from: his home state (the mean of its schools' locations) or, as
    "team:<id>", a school."""
    from cfbcoach.persistence.schema import team as team_table

    by_state: dict[str, list[tuple[float, float]]] = defaultdict(list)
    out: dict[str, tuple[float, float]] = {}
    for r in conn.execute(select(team_table.c.id, team_table.c.state, team_table.c.latitude,
                                 team_table.c.longitude)):
        point = (float(r.latitude), float(r.longitude))
        by_state[r.state].append(point)
        out[f"team:{r.id}"] = point
    for state, points in by_state.items():
        out[state] = (sum(a for a, _ in points) / len(points),
                      sum(b for _, b in points) / len(points))
    return out


# --- The rollover -------------------------------------------------------------------------------


def sign_transfers(conn: Connection, done: int) -> tuple[int, int]:
    """At the rollover into ``done + 1``: committed transfers join their teams (with the pay
    they were promised) and unsigned entrants leave. Kept retention promises become next
    season's pay. Returns (signed, gone)."""
    year = done + 1
    rows = conn.execute(select(portal_entry).where(portal_entry.c.season == done)).all()
    taken: dict[int, set[int]] = defaultdict(set)
    for tid, jersey in conn.execute(select(player.c.team_id, player.c.jersey).where(
            player.c.status == "active", player.c.team_id.is_not(None), college_player())):
        if jersey is not None:
            taken[int(tid)].add(int(jersey))
    signed = gone = 0
    for e in sorted(rows, key=lambda r: int(r.player_id)):
        if e.status == COMMITTED and e.to_team_id is not None:
            tid = int(e.to_team_id)
            jersey = conn.execute(select(player.c.jersey).where(
                player.c.id == e.player_id)).scalar()
            if jersey is None or int(jersey) in taken[tid]:
                jersey = next((n for n in range(1, 100) if n not in taken[tid]), None)
            if jersey is not None:
                taken[tid].add(int(jersey))
            conn.execute(update(player).where(player.c.id == e.player_id)
                         .values(team_id=tid, jersey=jersey))
            conn.execute(update(portal_entry).where(portal_entry.c.season == done,
                                                    portal_entry.c.player_id == e.player_id)
                         .values(status=SIGNED))
            signed += 1
        elif e.status in (OPEN, UNSIGNED):
            conn.execute(update(player).where(player.c.id == e.player_id)
                         .values(team_id=None, status="departed"))
            conn.execute(update(portal_entry).where(portal_entry.c.season == done,
                                                    portal_entry.c.player_id == e.player_id)
                         .values(status=UNSIGNED))
            gone += 1
    promises = []
    for o in conn.execute(select(portal_offer).where(portal_offer.c.season == done,
                                                    portal_offer.c.status == "accepted")):
        on_team = conn.execute(select(player.c.team_id).where(
            player.c.id == o.player_id, player.c.status == "active")).scalar()
        if on_team is not None and int(on_team) == int(o.team_id):
            promises.append({"season": year, "player_id": int(o.player_id),
                             "team_id": int(o.team_id), "revenue_share": int(o.revenue_share),
                             "nil": int(o.nil), "role": o.role,
                             "source": "portal" if o.kind == "transfer" else "retention"})
    conn.execute(player_pay.delete().where(player_pay.c.season == year))
    if promises:
        conn.execute(player_pay.insert(), promises)
    return signed, gone


def portal_view(conn: Connection, meta: CareerMeta, teams: Teams, today: date, *,
                position: str | None = None, status: str | None = None,
                min_overall: int | None = None, limit: int = 200) -> dict[str, Any]:
    """docs/SEASON.md's PortalOut: the window and its entrants (filtered, best first), with the
    user's offers."""
    user_id = teams.by_key[meta.team].id
    query = (select(portal_entry, player.c.first_name, player.c.last_name, player.c.position,
                    player.c.overall, player.c.last_season, player.c.home_state)
             .join(player, player.c.id == portal_entry.c.player_id)
             .where(portal_entry.c.season == meta.season))
    if position:
        query = query.where(player.c.position == position)
    if status:
        query = query.where(portal_entry.c.status == status)
    if min_overall is not None:
        query = query.where(player.c.overall >= min_overall)
    rows = conn.execute(query.order_by(player.c.overall.desc(), player.c.id).limit(limit)).all()
    ids = [int(r.player_id) for r in rows]
    counts: dict[int, int] = defaultdict(int)
    mine: dict[int, Any] = {}
    for bid in conn.execute(select(portal_offer).where(
            portal_offer.c.season == meta.season, portal_offer.c.kind == "transfer",
            portal_offer.c.player_id.in_(ids))):
        counts[int(bid.player_id)] += 1
        if int(bid.team_id) == user_id:
            mine[int(bid.player_id)] = bid
    entrants = []
    for r in rows:
        o = mine.get(int(r.player_id))
        entrants.append({
            "id": int(r.player_id), "first_name": r.first_name, "last_name": r.last_name,
            "position": r.position, "overall": int(r.overall),
            "seasons_left": max(0, int(r.last_season) - meta.season),
            "home_state": r.home_state, "from": teams.by_id[int(r.from_team_id)].key,
            "reason": r.reason, "status": r.status,
            "to": None if r.to_team_id is None else teams.by_id[int(r.to_team_id)].key,
            "decides": r.decides, "offers": counts[int(r.player_id)],
            "worth": worth(r.position, int(r.overall)),
            "my_offer": None if o is None else {"revenue_share": int(o.revenue_share),
                                                "nil": int(o.nil), "role": o.role,
                                                "status": o.status}})
    return {"window": window_state(conn, meta, today), "entrants": entrants}


def portal_counts(conn: Connection, season: int) -> Mapping[str, int]:
    return {s: int(n) for s, n in conn.execute(
        select(portal_entry.c.status, func.count()).where(portal_entry.c.season == season)
        .group_by(portal_entry.c.status))}

