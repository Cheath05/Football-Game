"""The Front office pages (docs/NFL.md, N4b; api/nfl_gm.py): the user's club at a glance (the cap
now and in the years to come, contracts, needs, what waits for him, his assistant), one player and
everything that can be done with him, what an offer would do, free agency with his bids, and
trades. Read only: what changes something is nfl/gm_actions.py's."""

import statistics
from collections import Counter
from datetime import date
from typing import Any

from sqlalchemy import Connection, func, select

from cfbcoach.career.meta import CareerError, CareerMeta, read_career
from cfbcoach.career.queries import NotFound
from cfbcoach.core.rng import derive_random, normal
from cfbcoach.defs.nfl_gm import AREAS, Area
from cfbcoach.nfl import contracts as deals
from cfbcoach.nfl import market, squads
from cfbcoach.nfl.calendar import nfl_calendar
from cfbcoach.nfl.contracts import Contract, Terms
from cfbcoach.nfl.front_queries import KINDS, _moves
from cfbcoach.nfl.gm import GmState, open_office, read_gm, rookie_bill
from cfbcoach.nfl.gm_trades import finds, offer_of, picks_of, tradeable
from cfbcoach.nfl.office import (
    ACTIVE,
    PRACTICE,
    RESERVE,
    Activate,
    FranchiseTag,
    FrontOffice,
    InjuredReserve,
    Pick,
    PickUpOption,
    PracticeSquad,
    Pro,
    Promote,
    Release,
    ReSign,
    Restructure,
    Sign,
    Trade,
    Verdict,
    money,
    read_meta,
)
from cfbcoach.nfl.offseason import next_step
from cfbcoach.nfl.state import read_state
from cfbcoach.nfl.tables import nfl_dead_money, nfl_transaction
from cfbcoach.nfl.trades import (
    evaluate_trade,
    pick_points,
    player_points,
    short_side,
    user_gets,
    user_sends,
    worth_words,
)
from cfbcoach.nfl.user import user_club
from cfbcoach.nfl.user_stops import UserStop, pending, trouble
from cfbcoach.persistence.schema import player

AREA_LABELS: dict[Area, tuple[str, str]] = {
    "contracts": ("Contracts", "Options, re-signings, the franchise tag, and cuts to meet the cap"),
    "free_agency": ("Free agency", "Bids in each wave"),
    "trades": ("Trades", "Trades in the spring and before the deadline"),
    "squads": ("Squad", "Camp, the final cutdown, waivers, the practice squad and weekly moves"),
    "draft": ("Draft", "Your picks and the undrafted signings")}


class Desk:
    """The user's club, its state and the league as he acts in it, read once for a page."""

    def __init__(self, conn: Connection) -> None:
        self.conn = conn
        self.meta: CareerMeta = read_career(conn)
        club = user_club(conn, self.meta)
        if club is None:
            raise NotFound("you don't run an NFL team")
        if not read_meta(conn):
            raise NotFound("this career's NFL has no front offices yet: they come with its next "
                           "step")
        self.club: int = club
        self.state: GmState = read_gm(conn, self.meta)
        self.office: FrontOffice = open_office(conn, self.meta, club, self.state)
        self.today = date.fromisoformat(self.meta.game_date)

    @property
    def team(self) -> dict[str, Any]:
        return self.office.teams.by_id[self.club].brief()

    def step(self) -> tuple[date, str] | None:
        league = read_state(self.conn, self.meta.season)
        return None if league is None else next_step(self.conn, self.meta, league)


# --- Shared shapes --------------------------------------------------------------------------------


def person(p: Pro) -> dict[str, Any]:
    return {"id": p.id, "name": p.name, "position": p.position}


def deal_of(office: FrontOffice, c: Contract) -> dict[str, Any]:
    now, after = c.dead(office.year, late=office.late, earned=office.earned)
    return {"kind": c.kind, "label": KINDS.get(c.kind, c.kind), "start": c.start, "end": c.end,
            "years": c.years, "years_left": c.years_left(office.year), "average": c.average,
            "total": c.total, "guaranteed": c.guaranteed_total, "hit": c.hit(office.year),
            "dead": now + after, "signed": c.signed}


def verdict_of(v: Verdict) -> dict[str, Any]:
    reason = v.reason
    return {"ok": v.ok, "reason": None if reason is None else sentence(reason),
            "cap_now": v.cap_change, "cap_next": v.cap_next, "dead": v.dead_money,
            "room_after": v.room_after}


def sentence(text: str) -> str:
    return text[:1].upper() + text[1:] + ("" if text.endswith((".", "?", "!")) else ".")


def row_of(office: FrontOffice, p: Pro) -> dict[str, Any]:
    return {"player": person(p), "overall": p.overall, "age": office.age(p),
            "years_pro": p.years_pro, "slot": p.slot, "injury_weeks": p.injury_weeks,
            "contract": None if p.contract is None else deal_of(office, p.contract)}


# --- The front office -----------------------------------------------------------------------------


def front_office(conn: Connection) -> dict[str, Any]:
    """The Front office page."""
    d = Desk(conn)
    office, club = d.office, d.club
    pros = sorted((office.pros[i] for i in office.rosters[club]),
                  key=lambda p: (-(p.contract.hit(office.year) if p.contract else 0), -p.overall,
                                 p.id))
    rows = []
    for p in pros:
        row = row_of(office, p)
        row["expiring"] = p.contract is not None and p.contract.end == office.year \
            and p.contract.kind != "practice"
        row["option"] = market.option_due(office, p)
        rows.append(row)
    slots = Counter(p.slot for p in pros)
    dead = [{"player": None if r.player_id is None else {
                "id": int(r.player_id), "name": f"{r.first_name} {r.last_name}",
                "position": r.position}, "season": int(r.season), "amount": int(r.amount),
             "reason": r.reason} for r in _dead_rows(conn, club, office.year)]
    return {
        "team": d.team, "date": d.meta.game_date, "season": office.year,
        "offseason": office.offseason, "phase": _phase(d),
        "years": _years(office, club),
        "roster": {"active": slots[ACTIVE], "limit": office.roster_limit(),
                   "practice": slots[PRACTICE], "practice_limit": office.defs.roster.practice,
                   "reserve": slots[RESERVE]},
        "todo": todo(d), "coming": _coming(d), "needs": needs(office, club), "players": rows,
        "dead": dead, "picks": [pick_row(office, k) for k in picks_of(office, club)],
        "tag": {"open": office.tag_window, "used": office.tagged(club) is not None},
        "rookies": rookie_bill(conn, office, club),
        "assistant": assistant(d.state)}


def _dead_rows(conn: Connection, club: int, year: int) -> list[Any]:
    return list(conn.execute(
        select(nfl_dead_money, player.c.first_name, player.c.last_name, player.c.position)
        .outerjoin(player, player.c.id == nfl_dead_money.c.player_id)
        .where(nfl_dead_money.c.team_id == club, nfl_dead_money.c.season >= year)
        .order_by(nfl_dead_money.c.season, nfl_dead_money.c.amount.desc(), nfl_dead_money.c.id)))


def _years(office: FrontOffice, club: int) -> list[dict[str, Any]]:
    """The cap this league year and the three after it. The coming years count every deal signed
    so far; next year's limit has the room this one would carry over."""
    d = office.defs
    cap, rollover = office.caps.get((office.year, club), (d.cap.cap(office.year), 0))
    out = [{"season": office.year, "cap": cap, "rollover": rollover, "limit": cap + rollover,
            "committed": office.used(club), "dead": office.dead[(office.year, club)],
            "room": office.room(club), "players": len(office.rosters[club]),
            "top": d.cap.top if office.offseason else None}]
    for y in range(office.year + 1, office.year + 4):
        cap = d.cap.cap(y)
        carried = min(max(0, office.room(club)), round(d.cap.rollover_max * cap)) \
            if y == office.year + 1 else 0
        owed = office.committed(club, y)
        signed = sum(1 for i in office.rosters[club] if (c := office.pros[i].contract) is not None
                     and c.end >= y)
        out.append({"season": y, "cap": cap, "rollover": carried, "limit": cap + carried,
                    "committed": owed, "dead": office.dead[(y, club)],
                    "room": cap + carried - owed, "players": signed, "top": None})
    return out


def pick_row(office: FrontOffice, k: Pick) -> dict[str, Any]:
    return {"id": k.id, "year": k.year, "round": k.round, "overall": k.overall,
            "from": None if k.original == k.team else office.teams.by_id[k.original].abbr,
            "compensatory": k.compensatory, "text": office.pick_name(k)}


def needs(office: FrontOffice, club: int) -> list[dict[str, Any]]:
    """Each position against the league: the starters' mean overall, the league's, how many the
    club has and how many are signed for next year; the biggest needs first."""
    r = office.defs.roster
    out = []
    for position, n in office.defs.starters.items():
        if n == 0:
            continue
        levels = {t: _level(office, t, position, n) for t in office.rosters}
        rank = 1 + sum(v > levels[club] for v in levels.values())
        men = [p for p in office.depth(club, position) if p.slot != PRACTICE]
        signed = sum(1 for p in men if p.contract is not None and p.contract.end > office.year)
        short = len(men) < r.plan[position]
        word = "need" if rank >= 25 or short and rank >= 17 else "thin" if short or rank >= 20 \
            else "strong" if rank <= 8 else "fine"
        out.append({"position": position, "starters": n, "level": round(levels[club], 1),
                    "league": round(statistics.mean(levels.values()), 1), "rank": rank,
                    "count": len(men), "plan": r.plan[position], "signed_next": signed,
                    "grade": word,
                    "best": None if not men else person(men[0]) | {"overall": men[0].overall}})
    order = {"need": 0, "thin": 1, "fine": 2, "strong": 3}
    return sorted(out, key=lambda x: (order[str(x["grade"])], x["position"] in ("K", "P", "LS"),
                                      -int(str(x["rank"]))))


def _level(office: FrontOffice, team: int, position: str, n: int) -> float:
    best = [p.overall for p in office.depth(team, position) if p.slot != PRACTICE][:n]
    best += [market.REPLACEMENT] * (n - len(best))
    return sum(best) / n


def assistant(state: GmState) -> dict[str, Any]:
    return {"areas": [{"key": a, "label": AREA_LABELS[a][0], "about": AREA_LABELS[a][1],
                       "on": state.runs(a)} for a in AREAS],
            "log": [line.model_dump() for line in reversed(state.log)]}


def _phase(d: Desk) -> str:
    """Where the club is in its year, in a few words."""
    office, steps = d.office, d.office.meta.get("steps", [])
    if office.waves_on:
        n = sum(str(s).startswith("wave-") for s in steps)
        return f"Free agency: {n} of {len(office.defs.free_agency.waves)} waves done"
    if office.offseason and office.year > d.meta.season:
        return "After the draft" if office.meta.get("drafted") == office.year \
            else "Before the draft"
    if office.offseason:
        return "Training camp"
    if "tags" in steps:
        return "Free agency is next"
    if "retirements" in steps:
        return "The franchise tag window"
    if d.state.wire:
        return "The waiver wire is open"
    if (step := d.step()) is not None and step[1] == "nfl_retirements":
        return "The season is over"
    return "In the season" if office.week else "The season starts soon"


_KIND_WORDS = {
    "nfl_cutdown": "Final cutdown to 53 players", "nfl_waivers": "Waiver claims are settled",
    "nfl_deadline": "Trade deadline", "nfl_retirements": "Players retire",
    "nfl_resign": "Clubs re-sign their own", "nfl_tags": "Franchise tag window closes",
    "nfl_free_agency": "The new league year: free agency's first wave",
    "nfl_wave": "Free agency's next wave", "nfl_trades_spring": "Spring trades",
    "nfl_draft": "The NFL Draft", "nfl_draft_end": "The NFL Draft's last day"}


def _coming(d: Desk) -> list[dict[str, Any]]:
    """The front offices' next dates."""
    dates = nfl_calendar(d.meta.season).dates
    step = d.step()
    out = [] if step is None else [{"date": step[0].isoformat(), "text": _KIND_WORDS[step[1]]}]
    for key, words in (("trade_deadline", "Trade deadline"),
                       ("franchise_tag_opens", "Franchise tag window opens"),
                       ("franchise_tag_closes", "Franchise tag window closes"),
                       ("free_agency", "Free agency opens"), ("draft_opens", "The NFL Draft")):
        if dates[key] > d.today and all(x["date"] != dates[key].isoformat() for x in out):
            out.append({"date": dates[key].isoformat(), "text": words})
    out.append({"date": date(d.meta.season + 1, 7, 1).isoformat(),
                "text": "Rookies report and camp opens"})
    return sorted(out, key=lambda x: x["date"])[:5]


def stop_row(s: UserStop, now: bool = True) -> dict[str, Any]:
    return {"key": s.key, "label": s.label, "day": (s.due or s.day).isoformat(), "page": s.page,
            "detail": s.detail, "area": s.area, "now": now}


def todo(d: Desk) -> list[dict[str, Any]]:
    """One list of what needs the user: what is due next (whatever its date), and what is wrong or
    left open now."""
    step = d.step()
    until = max(d.today, step[0]) if step is not None else d.today
    out = [stop_row(s) for s in pending(d.conn, d.meta, until)]
    office, club = d.office, d.club

    def add(key: str, label: str, detail: str, page: str, area: str) -> None:
        if all(x["key"] != key for x in out):
            out.append({"key": key, "label": label, "day": None, "page": page, "detail": detail,
                        "area": area, "now": True})

    wrong = trouble(office, club)
    if wrong and not any(x["area"] == "squads" for x in out):
        add("trouble", "Your squad breaks a rule", wrong, "/nfl/office?tab=contracts",
            "contracts" if office.room(club) < 0 else "squads")
    if not office.offseason and not d.state.runs("squads") and not d.state.wire:
        well = [p for i in sorted(office.rosters[club]) if (p := office.pros[i]).slot == RESERVE
                and p.injury_weeks == 0]
        if well:
            add("activate", "Back from injury", ", ".join(f"{p.position} {p.name}" for p in well)
                + " can come off injured reserve.", "/nfl/office?tab=contracts", "squads")
        hurt = [p for p in office.active(club) if p.injury_weeks >= office.defs.roster.ir_weeks]
        if hurt:
            add("reserve", "Out for weeks", ", ".join(
                f"{p.position} {p.name} ({p.injury_weeks} weeks)" for p in hurt)
                + " could go on injured reserve, which frees a place.",
                "/nfl/office?tab=contracts", "squads")
        n = len(office.active(club))
        squad = sum(office.pros[i].slot == PRACTICE for i in office.rosters[club])
        if n < office.roster_limit() - 3:
            add("short", "Room on the roster", f"You have {n} of 53 players.",
                "/nfl/market", "squads")
        if squad < office.defs.roster.practice - 4:
            add("practice", "Room on the practice squad", f"{squad} of "
                f"{office.defs.roster.practice} places are filled.", "/nfl/market?view=practice",
                "squads")
    if office.offseason and office.year == d.meta.season and not d.state.runs("squads"):
        n = len(office.active(club))
        if n < office.defs.roster.active:
            add("short", "Room on the roster", f"You have {n} players and need 53 by the final "
                "cutdown.", "/nfl/market", "squads")
    return out


# --- One player -----------------------------------------------------------------------------------


def _preview(kind: str, label: str, about: str, v: Verdict) -> dict[str, Any]:
    return {"kind": kind, "label": label, "about": about} | verdict_of(v)


def player_sheet(conn: Connection, player_id: int) -> dict[str, Any]:
    """A pro as the user deals with him: his deal by year, what he wants, and every action with
    what it would do to the cap or why it can't be done."""
    d = Desk(conn)
    office = _bidding_office(d) if _before_open(d) else d.office
    p = d.office.pros.get(player_id)
    if p is None:
        raise NotFound("he isn't in the NFL")
    c = p.contract
    mine = p.team == d.club
    years = []
    if c is not None:
        for y in range(max(c.start, d.office.year), c.end + 1):
            now, after = c.dead(y, late=d.office.late if y == d.office.year else False,
                                earned=d.office.earned if y == d.office.year else 0.0)
            years.append({"season": y, "base": c.base_in(y), "bonus": c.bonus_in(y),
                          "guaranteed": c.guaranteed_in(y), "hit": c.hit(y), "dead": now + after})
    out: dict[str, Any] = row_of(d.office, p) | {
        "season": d.office.year, "mine": mine,
        "club": None if p.team is None else d.office.teams.by_id[p.team].brief(),
        "market": d.office.market(p, d.office.year + (1 if mine else 0)), "years": years,
        "actions": _actions(d, p) if mine else [], "deal": None, "bid": None}
    if mine and c is not None and c.end == d.office.year and c.kind != "practice":
        note = f"{p.name} would like to see what free agency brings: staying costs more." \
            if d.office.tests_the_market(p) else None
        out["deal"] = {"kind": "resign", "note": note} | _asking(d.office, p)
    elif not mine:
        q = office.pros[player_id]
        kind = signing_kind(d, office, q)
        if kind is not None:
            out["deal"] = {"kind": kind, "note": None} | _asking(office, q)
        bid = next((b for b in d.state.bids if b.player == player_id), None)
        out["bid"] = None if bid is None else bid.model_dump()
        if p.team is None:
            out["actions"] = _signing_actions(d, p)
    return out


def _actions(d: Desk, p: Pro) -> list[dict[str, Any]]:
    office, club, c = d.office, d.club, p.contract
    if c is None:
        return []
    out = []
    if p.slot == PRACTICE:
        out.append(_preview("promote", "Promote", "To the active roster, on the minimum",
                            office.propose(Promote(club, p.id))))
    if p.slot == RESERVE:
        out.append(_preview("activate", "Activate", "Back to the active roster",
                            office.propose(Activate(club, p.id))))
    if p.slot == ACTIVE and not office.offseason and p.injury_weeks > 0:
        out.append(_preview("reserve", "Injured reserve", "Off the 53 until he is fit",
                            office.propose(InjuredReserve(club, p.id))))
    if market.option_due(office, p):
        out.append(_preview("option", "Pick up his option",
                            f"{c.end + 1} at {money(office.option_price(p.position))}, guaranteed",
                            office.propose(PickUpOption(club, p.id))))
    if office.tag_window and c.end == office.year and c.kind != "practice":
        out.append(_preview("tag", "Franchise tag",
                            f"{office.year + 1} at {money(office.tag_for(p))}, guaranteed",
                            office.propose(FranchiseTag(club, p.id))))
    if c.years_left(office.year) >= 2 and c.kind != "practice":
        out.append(_preview("restructure", "Restructure",
                            "Salary into bonus: room now, more to pay later",
                            office.propose(Restructure(club, p.id))))
    release = office.propose(Release(club, p.id))
    waived = p.years_pro < office.defs.waivers_seasons and c.kind != "practice"
    out.append(_preview("release", "Release", "Other clubs can claim him off waivers first"
                        if waived else "A free agent at once", release)
               | {"june": _june(office, c)})
    return out


def _june(office: FrontOffice, c: Contract) -> dict[str, Any] | None:
    """The same cut before and after June 1, when that is still to come."""
    if office.late or not office.offseason and office.year == office.season:
        return None
    first, after = c.dead(office.year, late=False)
    now, later = c.dead(office.year, late=True)
    if not after and not later and first == now:
        return None
    return {"before": {"now": first, "next": 0}, "after": {"now": now, "next": later}}


def _signing_actions(d: Desk, p: Pro) -> list[dict[str, Any]]:
    office, club = d.office, d.club
    out = []
    if p.id in office.waivers:
        return [{"kind": "claim", "label": "Claim off waivers",
                 "about": "With his contract, if no club ahead of you in the line wants him",
                 "ok": True, "reason": None, "cap_now": 0, "cap_next": 0, "dead": 0,
                 "room_after": None}]
    out.append(_preview("minimum", "Sign for the minimum", "One year, nothing guaranteed",
                        office.propose(Sign(club, p.id))))
    if not office.offseason:
        out.append(_preview("practice", "Practice squad", "He can be promoted later",
                            office.propose(PracticeSquad(club, p.id))))
    return out


def signing_kind(d: Desk, office: FrontOffice, p: Pro) -> str | None:
    """How the user can get a player who isn't his: "bid" (the next wave), "sign" (now), or None
    (another club's)."""
    if p.team is not None or p.id in office.waivers:
        return None
    if _before_open(d) or office.waves_on and office.in_demand(p):
        return "bid"
    return "sign"


def _asking(office: FrontOffice, p: Pro) -> dict[str, Any]:
    terms = usual_deal(office, p)
    return {"wants": office.wants(p), "terms": terms_row(terms),
            "max_years": deals.max_years(p.position, office.age(p), office.defs),
            "floor": deals.minimum_salary(p.years_pro, office.year, office.defs)}


def terms_row(t: Terms) -> dict[str, Any]:
    return {"years": t.years, "average": t.average, "bonus": round(t.bonus_share, 3),
            "guaranteed": round(t.guaranteed_share, 3)}


def usual_deal(office: FrontOffice, p: Pro) -> Terms:
    """The deal a player like him usually signs, at the least he would take, in the round numbers
    the page's form has: whole percents, and tens of thousands of dollars."""
    season = office.year if p.team is None else office.year + 1
    average = office.wants(p)
    for _ in range(6):
        t = deals.usual_terms(p.position, office.age(p) + season - office.year, average, season,
                              0.5, office.defs)
        terms = Terms(t.years, _up(t.average, 10_000), _up(round(t.bonus_share * 1000), 10) / 1000,
                      _up(round(t.guaranteed_share * 1000), 10) / 1000)
        wants = office.wants(p, terms)
        if terms.average >= wants:
            break
        average = wants
    return terms


def _up(n: int, step: int) -> int:
    return -(-n // step) * step


# --- What an offer would do -----------------------------------------------------------------------


def contract_hits(office: FrontOffice, p: Pro, terms: Terms, start: int) -> list[dict[str, Any]]:
    c = deals.veteran(p.id, 0, terms, start=start, signed="",
                      years_pro=p.years_pro + max(0, start - office.season), defs=office.defs)
    return [{"season": y, "base": c.base_in(y), "bonus": c.bonus_in(y), "hit": c.hit(y),
             "dead": sum(c.dead(y, late=False))} for y in range(c.start, c.end + 1)]


def quote(conn: Connection, player_id: int, terms: Terms) -> dict[str, Any]:
    """What an offer to a free agent, or a new deal for one of the user's own, would do: each
    year's cap hit, whether the rules allow it, and what he is likely to say."""
    d = Desk(conn)
    p = d.office.pros.get(player_id)
    if p is None:
        raise NotFound("he isn't in the NFL")
    if p.team == d.club:
        v = d.office.propose(ReSign(d.club, player_id, terms))
        wants = d.office.wants(p, terms)
        return {"kind": "resign", "wants": wants, "answer": _own_answer(p, terms, wants),
                "hits": contract_hits(d.office, p, terms, d.office.year + 1)} | verdict_of(v)
    office = _bidding_office(d) if _before_open(d) else d.office
    q = office.pros[player_id]
    kind = signing_kind(d, office, q)
    if kind is None:
        raise CareerError(f"{p.name} isn't a free agent")
    v = _propose_bid(office, Sign(d.club, player_id, terms), kind)
    wants = office.wants(q, terms)
    number = wave_number(d)
    answer = _own_answer(q, terms, wants) if kind == "sign" or number is None else \
        bid_answer(office, number, q, terms, d.club)
    return {"kind": kind, "wants": wants, "answer": answer,
            "hits": contract_hits(office, q, terms, office.year)} | verdict_of(v)


def _propose_bid(office: FrontOffice, sign: Sign, kind: str) -> Verdict:
    office.hearing = kind == "bid"
    try:
        return office.propose(sign)
    finally:
        office.hearing = False


def _own_answer(p: Pro, terms: Terms, wants: int) -> dict[str, str]:
    if terms.average >= wants:
        return {"level": "yes", "text": f"{p.name} would sign."}
    return {"level": "no", "text": f"{p.name} wants about {money(wants)} a year for a deal like "
                                   "that."}


def bid_answer(office: FrontOffice, number: int, p: Pro, terms: Terms, club: int
               ) -> dict[str, str]:
    """What a free agent is likely to say in the next wave, as far as the user can tell: the other
    clubs' bids are only roughly known."""
    wants = office.wants(p, terms)
    if terms.average < wants:
        return {"level": "no", "text": f"He would refuse: he wants about {money(wants)} a year "
                                       "for a deal like that."}
    best = market.interest(office, number, p, market.budgets(office, number, club))
    if not best:
        return {"level": "yes", "text": "Very likely: no other club looks interested."}
    rng = derive_random(office.seed, "nfl-gm-rumour", office.year, number, p.key)
    off = 1 + normal(rng, 0.0, 0.03)
    heard, pays = best[0][0] * off, money(_coarse(best[0][2] * off))
    ratio = market.liking(office, club, terms.average) / heard
    if ratio >= 1.06:
        return {"level": "yes", "text": "Likely: your offer looks the best he will hear."}
    if ratio >= 0.99:
        return {"level": "maybe", "text": f"A close call: another club should bid about "
                f"{pays} a year."}
    return {"level": "unlikely", "text": f"Unlikely: another club should offer about {pays} a "
                                         "year."}


# --- Free agency ----------------------------------------------------------------------------------


def _before_open(d: Desk) -> bool:
    """The tag window has closed and free agency hasn't opened: bids for the first wave go in."""
    steps = d.office.meta.get("steps", [])
    return d.office.year == d.meta.season and "tags" in steps and "wave-0" not in steps


def _bidding_office(d: Desk) -> FrontOffice:
    """The league as the first wave will find it, contracts run out and the cap turned: worked out
    in memory only, never saved."""
    office = open_office(d.conn, d.meta, d.club, d.state)
    office.acting = None
    market.open_league_year(office, None if d.state.runs("contracts") else d.club)
    office.acting = d.club
    office.let_go.clear()
    office.day = nfl_calendar(d.meta.season).dates["free_agency"]
    return office


def wave_number(d: Desk) -> int | None:
    """The next wave of free agency (0: the first), or None outside it."""
    if _before_open(d):
        return 0
    if not d.office.waves_on:
        return None
    return sum(str(s).startswith("wave-") for s in d.office.meta.get("steps", []))


def free_agency(conn: Connection, position: str | None = None, view: str = "agents"
                ) -> dict[str, Any]:
    """The Free agency page: the players the user can bid for (or sign now), what each wants and
    who else is interested; his bids; and how the last wave went. ``view``: "agents", "practice"
    (men for a practice squad) or "waivers" (the wire at the cutdown)."""
    d = Desk(conn)
    before = _before_open(d)
    office = _bidding_office(d) if before else d.office
    number = wave_number(d)
    if view == "waivers":
        pool = [office.pros[i] for i in office.waivers
                if office.waivers[i].team_id != d.club]
    else:
        pool = [office.pros[i] for i in office.free if i not in office.waivers]
    if before:  # cuts other clubs may make aren't known: only deals that run out
        up = {i for i, p in d.office.pros.items() if p.team is None or (
            p.contract is not None and p.contract.end == d.office.year)}
        pool = [p for p in pool if p.id in up]
    if view == "practice":
        pool = [p for p in pool if p.years_pro <= 2 and p.position not in ("K", "P", "LS", "FB")]
        pool.sort(key=lambda p: (-_fuzzy_promise(office, d.club, p), p.id))
    else:
        pool.sort(key=lambda p: (-p.overall, p.id))
    counts = Counter(p.position for p in pool)
    shown = [p for p in pool if position is None or p.position == position][:80]
    bids = {b.player: b for b in d.state.bids}
    claims = {c.player: c for c in d.state.claims}
    budget = {} if number is None else market.budgets(office, number, d.club)
    last: dict[str, int] = office.meta.get("last_team") or {}
    rows = []
    for p in shown:
        kind = "claim" if view == "waivers" else signing_kind(d, office, p)
        row = {"player": person(p), "overall": p.overall, "age": office.age(p),
               "years_pro": p.years_pro, "market": office.market(p), "wants": office.wants(p),
               "how": kind, "interest": None,
               "last_team": _club(office, last.get(str(p.id))),
               "bid": None if p.id not in bids else bids[p.id].model_dump(),
               "claimed": p.id in claims, "wanted": p.id in d.state.squad, "contract": None}
        if view == "waivers":
            c = office.waivers[p.id]
            row["contract"] = deal_of(office, c)
            row["last_team"] = _club(office, c.team_id)
        elif kind == "bid" and number is not None:
            row["interest"] = _rumour(office, number, p, budget)
        rows.append(row)
    first = sum(next(iter(contract_hits(office, office.pros[b.player], b.terms, office.year)),
                     {"hit": 0})["hit"] for b in d.state.bids if b.player in office.pros)
    step = d.step()
    return {
        "team": d.team, "season": office.year, "view": view, "wave": number,
        "waves": len(office.defs.free_agency.waves),
        "next": None if step is None else {"date": step[0].isoformat(),
                                           "text": _KIND_WORDS[step[1]]},
        "opens": nfl_calendar(d.meta.season).dates["free_agency"].isoformat(),
        "assistant": d.state.runs("free_agency"), "squad_assistant": d.state.runs("squads"),
        "cap": {"room": office.room(d.club), "limit": office.limit(d.club), "bids": first,
                "after": office.room(d.club) - first},
        "roster": {"active": len(office.active(d.club)), "limit": office.roster_limit(),
                   "practice": sum(office.pros[i].slot == PRACTICE
                                   for i in office.rosters[d.club]),
                   "practice_limit": office.defs.roster.practice},
        "offseason": office.offseason, "wire": bool(d.state.wire), "position": position,
        "counts": dict(counts), "total": sum(counts.values()), "players": rows,
        "bids": [_bid_row(office, d, b) for b in d.state.bids if b.player in office.pros],
        "claims": [person(office.pros[c.player]) | {"drop": None if c.drop is None
                   or c.drop not in office.pros else person(office.pros[c.drop])}
                   for c in d.state.claims if c.player in office.pros],
        "squad": [person(office.pros[i]) for i in d.state.squad if i in office.pros],
        "results": [r.model_dump() | {"club": _club(office, r.club)}
                    for r in reversed(d.state.results) if r.season == office.year],
        "signings": _signings(conn, d)}


def _fuzzy_promise(office: FrontOffice, club: int, p: Pro) -> float:
    """A young player's promise as the user's staff see it: near the truth, never it."""
    rng = derive_random(office.seed, "nfl-gm-promise", office.year, club, p.key)
    return squads.keep_score(office, p) + normal(rng, 0.0, 1.5)


def _club(office: FrontOffice, team: int | None) -> dict[str, Any] | None:
    found = None if team is None else office.teams.by_id.get(team)
    return None if found is None else found.brief()


def _rumour(office: FrontOffice, number: int, p: Pro, budget: dict[int, int]) -> dict[str, Any]:
    """How many clubs look interested and roughly what the best of them would pay."""
    found = market.interest(office, number, p, budget)
    if not found:
        return {"clubs": 0, "low": None, "high": None}
    rng = derive_random(office.seed, "nfl-gm-rumour", office.year, number, p.key)
    middle = found[0][2] * (1 + normal(rng, 0.0, 0.03))
    return {"clubs": len(found), "low": _coarse(middle * 0.95), "high": _coarse(middle * 1.05)}


def _coarse(amount: float) -> int:
    step = 500_000 if amount >= 10_000_000 else 100_000
    return round(amount / step) * step


def _bid_row(office: FrontOffice, d: Desk, b: Any) -> dict[str, Any]:
    p = office.pros[b.player]
    number = wave_number(d)
    v = _propose_bid(office, Sign(d.club, p.id, b.terms), "bid")
    return {"player": person(p), "overall": p.overall, "age": office.age(p),
            "terms": terms_row(b.terms), "hits": contract_hits(office, p, b.terms, office.year),
            "answer": {"level": "no", "text": sentence(v.reason or "")} if not v.ok
            else bid_answer(office, number, p, b.terms, d.club) if number is not None
            else _own_answer(p, b.terms, office.wants(p, b.terms))}


def _signings(conn: Connection, d: Desk) -> list[dict[str, Any]]:
    """The biggest signings on the last day of free agency."""
    if not d.office.waves_on and d.office.meta.get("drafted") == d.office.year:
        return []
    last = conn.execute(select(func.max(nfl_transaction.c.date)).where(
        nfl_transaction.c.season == d.office.year, nfl_transaction.c.kind == "signed",
        nfl_transaction.c.minor.is_(False))).scalar()
    if last is None or not d.office.offseason or d.office.year == d.meta.season:
        return []
    found = _moves(conn, d.office.teams, nfl_transaction.c.season == d.office.year,
                   nfl_transaction.c.kind == "signed", nfl_transaction.c.date == last,
                   nfl_transaction.c.minor.is_(False), limit=200)
    return sorted(found, key=lambda m: -(m["amount"] or 0))[:12]


# --- Trades ---------------------------------------------------------------------------------------


def trade_room(conn: Connection, other_key: str | None = None) -> dict[str, Any]:
    """The Trades page: the clubs, both sides' players and picks (with roughly what each is worth
    in a trade), and the offers waiting."""
    d = Desk(conn)
    office = d.office
    other = next((t for t in office.teams.by_id.values() if t.key == other_key), None)
    if other_key is not None and (other is None or other.id == d.club):
        raise NotFound(f"no other NFL team {other_key!r}")
    closed = not office.offseason and office.meta.get("deadline") == office.season
    dates = nfl_calendar(d.meta.season).dates
    return {
        "team": d.team, "season": office.year, "assistant": d.state.runs("trades"),
        "open": not closed, "deadline": dates["trade_deadline"].isoformat(),
        "reopens": dates["free_agency"].isoformat() if closed else None,
        "room": office.room(d.club),
        "clubs": [t.brief() for t in sorted(office.teams.by_id.values(),
                                            key=lambda t: (t.school, t.nickname))
                  if t.id != d.club],
        "other": None if other is None else other.brief() | {"room": office.room(other.id)},
        "mine": assets(office, d.club, None if other is None else other.id, mine=True),
        "theirs": None if other is None else assets(office, other.id, other.id, mine=False),
        "offers": [offer_row(d, o) for o in reversed(d.state.offers)]}


def assets(office: FrontOffice, team: int, other: int | None, *, mine: bool) -> dict[str, Any]:
    def worth(p: Pro) -> float:
        if not mine:
            return user_gets(office, team, p)
        return user_sends(office, other, p) if other is not None else \
            0.0 if p.id in office.fresh else player_points(office, p)

    return {"players": [row_of(office, p) | {"worth": worth_words(office, worth(p)),
                                             "fresh": mine and p.id in office.fresh}
                        for p in tradeable(office, team)],
            "picks": [pick_row(office, k) | {"worth": worth_words(office, pick_points(office, k))}
                      for k in picks_of(office, team)]}


def offer_row(d: Desk, o: Any) -> dict[str, Any]:
    office = d.office
    trade = offer_of(office, d.club, o)
    return {"id": o.id, "date": o.date, "expires": o.expires, "status": o.status, "text": o.text,
            "club": _club(office, o.club), **_sides(office, trade),
            "answer": trade_answer(office, trade) if o.status == "open" else None}


def _sides(office: FrontOffice, t: Trade) -> dict[str, Any]:
    known = [k for k in t.picks if k in office.picks], [k for k in t.other_picks
                                                        if k in office.picks]
    return {"send": office.assets([i for i in t.players if i in office.pros], known[0]),
            "get": office.assets([i for i in t.other_players if i in office.pros], known[1])}


def trade_answer(office: FrontOffice, t: Trade) -> dict[str, Any]:
    """The other club's answer, and what the trade does to both caps."""
    said = evaluate_trade(office, t)
    v = office.propose(t)
    share = 1.0 if said.ok else 0.0 if said.gives <= 0 else min(0.99, max(
        0.0, said.gets / (said.gives * (1 + office.defs.trades.margin))))
    return {"accepts": said.ok, "said": said.reason, "share": round(share, 2)} | verdict_of(v)


def parse_trade(office: FrontOffice, club: int, other_key: str, players: list[int],
                picks: list[int], other_players: list[int], other_picks: list[int]) -> Trade:
    other = next((t for t in office.teams.by_id.values() if t.key == other_key), None)
    if other is None:
        raise NotFound(f"no NFL team {other_key!r}")
    return Trade(club, other.id, tuple(dict.fromkeys(players)), tuple(dict.fromkeys(picks)),
                 tuple(dict.fromkeys(other_players)), tuple(dict.fromkeys(other_picks)))


def asking_price(d: Desk, other_key: str, players: list[int], picks: list[int],
                 other_players: list[int], other_picks: list[int]) -> dict[str, Any]:
    """"What would you want for him?": what the user could add for the other club to say yes."""
    office = d.office
    if not other_players and not other_picks:
        raise CareerError("pick what you want from them first")
    want = parse_trade(office, d.club, other_key, players, picks, other_players, other_picks)
    found = finds(office, want)
    club = office.name(want.other)
    no = short_side(office, want)
    text = no or (f"The {club} would do it for any of these." if len(found) > 1
                  else f"The {club} would do it for this." if found
                  else f"The {club} don't see anything on your club that would do it.")
    return {"text": text, "packages": [{
        "players": list(t.players), "picks": list(t.picks), **_sides(office, t),
        "answer": trade_answer(office, t)} for t in found]}
