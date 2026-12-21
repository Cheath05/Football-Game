"""The portal assistant (money.yaml's ``plan``): from the roster plan (career/rosterplan.py), whom
to keep with a retention offer and how much, whom to let go, and which portal entrants to chase.
Switched off it suggests, with its reasons; switched on it acts: its retention offers as the
window opens (before anyone enters), its offers to entrants at every round.

- **Keep:** a returner at least ``retain_min`` likely to enter whom the plan needs: he'd start
  next season, or his position is short of its ideal depth. The most important first (starters,
  then the best), offered his worth x ``retain_pay`` (never less than he's paid now) and a
  starting role if he'd start, while the retention offers stay within ``retain_budget`` of next
  season's cap.
- **Let go:** the rest of those at risk: the plan has enough at the position without them, or the
  budget is spent. Players likely to declare for the draft are noted: money doesn't keep them.
- **Chase:** while the window is open and after it closes, as long as entrants are still deciding
  (the decision rounds), for each starting place the plan fills from the portal, the best
  undecided entrants at the position at least the starters' level less
  ``target_margin`` (``offers_per_place`` of them a place), offered his worth x ``offer_pay``
  (the portal's ``nil_share`` of it NIL, while the collective has it) and a starting role.
"""

import json
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.career import portal
from cfbcoach.career.meta import CareerError, CareerMeta
from cfbcoach.career.rosterplan import roster_plan
from cfbcoach.career.teams import Teams
from cfbcoach.defs.money import load_money
from cfbcoach.money.finance import nil_available
from cfbcoach.money.pay import cap, pay_of, worth
from cfbcoach.persistence.schema import game_meta, player, portal_entry, portal_offer

STATE_KEY = "portal_assistant"
CHASING = ("open", "deciding")  # the window's states when entrants can still be offered


def is_auto(conn: Connection) -> bool:
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == STATE_KEY)).scalar()
    return bool(raw is not None and json.loads(raw).get("auto"))


def set_auto(conn: Connection, auto: bool) -> None:
    conn.execute(game_meta.delete().where(game_meta.c.key == STATE_KEY))
    conn.execute(game_meta.insert(), [{"key": STATE_KEY, "value": json.dumps({"auto": auto})}])


def _seasons(n: int) -> str:
    return f"{n} season{'s' if n != 1 else ''} left"


def advice(conn: Connection, meta: CareerMeta, teams: Teams, today: date,
           plan: dict[str, Any] | None = None) -> dict[str, Any]:
    """docs/SEASON.md's PortalAssistantOut: the plan's keep, let-go and chase lists."""
    cfg = load_money().plan
    season = meta.season
    user = teams.by_key[meta.team]
    plan = plan or roster_plan(conn, meta, teams)
    window = portal.window_state(conn, meta, today)
    offers = {int(r.player_id): r for r in conn.execute(select(portal_offer).where(
        portal_offer.c.season == season, portal_offer.c.team_id == user.id))}
    pay = pay_of(conn, season, [user.id])
    cap_next = cap(season + 1)
    budget = round(cap_next * cfg.retain_budget)
    used = sum(int(o.revenue_share) for o in offers.values() if o.kind == "retention")
    share, nil_out, _ = portal._next_commitments(conn, season, user.id, open_offers=True)
    keep: list[dict[str, Any]] = []
    let_go: list[dict[str, Any]] = []
    candidates: list[tuple[int, int, dict[str, Any], str, str | None]] = []
    for p in plan["positions"]:
        counted = sorted((x["overall"] for x in p["returning"] if x["counted"]), reverse=True)
        counted += [x["overall"] for x in p["transfers"]]
        counted.sort(reverse=True)
        short = p["projected"] < p["ideal"]
        level = p["level"]
        for x in p["returning"]:
            if x["portal"] < cfg.retain_min and x["draft"] < 0.5:
                continue
            who = {"id": x["id"], "first_name": x["first_name"], "last_name": x["last_name"],
                   "position": p["position"], "overall": x["overall"],
                   "seasons_left": x["seasons_left"], "chance": x["portal"]}
            if x["draft"] >= 0.5:
                let_go.append({**who, "reason": f"Likely to declare for the NFL Draft "
                               f"({round(x['draft'] * 100)}%): money won't keep him"})
                continue
            others = list(counted)
            if x["counted"]:
                others.remove(x["overall"])
            ahead = sum(1 for o in others if o > x["overall"])
            starts = ahead < p["starters"]
            good = level is None or x["overall"] >= level - cfg.starter_margin
            in_class = len(p["commits"])
            if starts:
                # Whoever starts for us is kept: the plan counts him. One below the FBS
                # starters' level comes after the good starters, and the portal looks for
                # an upgrade as well.
                why = (f"Keep: starting {p['position']}, {_seasons(x['seasons_left'])}, "
                       + ("no replacement in the class" if not in_class else
                          f"{in_class} {p['position']} commit{'s' if in_class != 1 else ''} "
                          "behind him")
                       + ("" if good else f"; below the FBS starters' {level:.0f} OVR, so "
                          "the portal looks for an upgrade too"))
                candidates.append((0 if good else 1, -x["overall"], who, why, "starter"))
            elif short:
                why = (f"Keep: {p['position']} is {p['ideal'] - p['projected']} short of its "
                       f"ideal depth ({p['ideal']}); {_seasons(x['seasons_left'])}")
                candidates.append((1, -x["overall"], who, why, None))
            else:
                let_go.append({**who, "reason": f"Let go: {ahead} {p['position']}"
                               f"{'s' if ahead != 1 else ''} ahead of him next season, and "
                               f"{p['projected']} for {p['ideal']} places"})
    for _, _, who, why, role in sorted(candidates, key=lambda c: (c[0], c[1], c[2]["id"])):
        w = worth(who["position"], who["overall"])
        now = pay.get(who["id"], 0)
        amount = max(now, round(w * cfg.retain_pay))
        o = offers.get(who["id"])
        if o is not None and o.kind == "retention":
            keep.append({**who, "revenue_share": int(o.revenue_share), "nil": int(o.nil),
                         "role": o.role, "worth": w, "reason": why, "offered": True})
            continue
        if used + amount > budget or share + amount > cap_next:
            let_go.append({**who, "reason": "Let go: the retention budget "
                           f"(${budget / 100:,.0f}) is spent on players the plan needs more"})
            continue
        used += amount
        share += amount
        keep.append({**who, "revenue_share": amount, "nil": 0, "role": role, "worth": w,
                     "reason": why, "offered": False})
    targets = _targets(conn, meta, user.id, plan, offers, cap_next - share,
                       nil_available(conn, user.id, season) - nil_out) \
        if window["state"] in CHASING else []
    return {"auto": is_auto(conn), "window": window["state"],
            "retention_budget": budget, "retention_used": used,
            "keep": keep if window["state"] == "before" else [],
            "let_go": let_go if window["state"] == "before" else [],
            "targets": targets,
            "needs": {p["position"]: {"portal": p["from_portal"],
                                      "high_school": p["from_high_school"]}
                      for p in plan["positions"] if p["from_portal"] or p["from_high_school"]}}


def _targets(conn: Connection, meta: CareerMeta, user_id: int, plan: dict[str, Any],
             offers: dict[int, Any], room: int, nil_room: int) -> list[dict[str, Any]]:
    cfg = load_money().plan
    nil_share = load_money().portal.nil_share
    places = {p["position"]: (p["from_portal"], p["level"]) for p in plan["positions"]
              if p["from_portal"]}
    if not places:
        return []
    out = []
    rows = conn.execute(
        select(player.c.id, player.c.first_name, player.c.last_name, player.c.position,
               player.c.overall, portal_entry.c.from_team_id, portal_entry.c.decides)
        .join(portal_entry, portal_entry.c.player_id == player.c.id)
        .where(portal_entry.c.season == meta.season, portal_entry.c.status == portal.OPEN,
               portal_entry.c.from_team_id != user_id, player.c.position.in_(sorted(places)))
        .order_by(player.c.overall.desc(), player.c.id)).all()
    taken: dict[str, int] = {}
    for r in rows:
        n, level = places[r.position]
        if taken.get(r.position, 0) >= n * cfg.offers_per_place:
            continue
        if level is not None and int(r.overall) < level - cfg.target_margin:
            continue
        taken[r.position] = taken.get(r.position, 0) + 1
        w = worth(r.position, int(r.overall))
        o = offers.get(int(r.id))
        amount = round(w * cfg.offer_pay)
        nil = min(round(amount * nil_share), max(0, nil_room))
        share = amount - nil
        item = {"id": int(r.id), "first_name": r.first_name, "last_name": r.last_name,
                "position": r.position, "overall": int(r.overall), "worth": w,
                "decides": r.decides, "role": "starter",
                "reason": f"Offer: {r.position} needs {n} starter{'s' if n != 1 else ''} the "
                          f"roster can't supply; {r.overall} OVR, worth ${w / 100:,.0f}"}
        if o is not None:
            out.append({**item, "revenue_share": int(o.revenue_share), "nil": int(o.nil),
                        "offered": True})
            continue
        if share > room:
            continue
        room -= share
        nil_room -= nil
        out.append({**item, "revenue_share": share, "nil": nil, "offered": False})
    return out


def before_window(conn: Connection, meta: CareerMeta, teams: Teams, day: date) -> int:
    """Switched on, as the window opens (before anyone enters): its retention offers. Returns
    how many it made."""
    if not is_auto(conn):
        return 0
    user_id = teams.by_key[meta.team].id
    a = advice(conn, meta, teams, day - timedelta(days=1))  # the window not open yet
    made = 0
    for k in a["keep"]:
        if k["offered"]:
            continue
        try:
            portal._check_money(conn, meta, user_id, k["revenue_share"], k["nil"], k["role"])
        except CareerError:
            continue
        conn.execute(portal_offer.insert(), [{
            "season": meta.season, "player_id": k["id"], "team_id": user_id,
            "kind": "retention", "revenue_share": k["revenue_share"], "nil": k["nil"],
            "role": k["role"], "date": day.isoformat(), "status": "accepted"}])
        made += 1
    return made


def each_round(conn: Connection, meta: CareerMeta, teams: Teams, day: date) -> int:
    """Switched on, at every round (the window's and the decision rounds after it closes, while
    entrants are undecided): its offers to entrants. Returns how many."""
    if not is_auto(conn) or portal.window_state(conn, meta, day)["state"] not in CHASING:
        return 0
    made = 0
    for t in advice(conn, meta, teams, day)["targets"]:
        if t["offered"]:
            continue
        try:
            portal.offer(conn, meta, teams, t["id"], revenue_share=t["revenue_share"],
                         nil=t["nil"], role=t["role"], today=day)
        except CareerError:
            continue
        made += 1
    return made

