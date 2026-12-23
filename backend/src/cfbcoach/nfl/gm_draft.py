"""The user's draft room (docs/NFL.md, N4b): the board as his scouts see it, the clock, his picks
and the trades clubs offer for them, and the undrafted players he wants.

His scouts grade every prospect as an AI club's do (``DraftRoom.view``: the league's board, seen a
little differently by each club), and see ranges for how good he is and may become, never the true
numbers. He picks on a draft day (nfl/offseason.py's step for it finishes what he leaves), from the
players the college game would have drafted anyway (``DraftRoom.pool``): whoever picks whom, the
same players leave college football."""

import math
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.career.meta import CareerError
from cfbcoach.career.potential import load_potential
from cfbcoach.career.teams import load_teams_info
from cfbcoach.core.rng import derive_random, normal
from cfbcoach.defs.nfl_front import interpolate
from cfbcoach.history.stats import line_text, season_flats
from cfbcoach.nfl.calendar import nfl_calendar
from cfbcoach.nfl.draft import DraftRoom, Prospect, finish_rounds
from cfbcoach.nfl.gm import LogLine
from cfbcoach.nfl.gm_actions import _at_work
from cfbcoach.nfl.gm_views import Desk, needs, pick_row, trade_answer
from cfbcoach.nfl.office import Pick, Refused, Trade
from cfbcoach.nfl.trades import evaluate_trade, pick_points, worth_words
from cfbcoach.persistence.schema import player

DRAFT_STEPS = ("nfl_draft", "nfl_draft_end")
MAX_WISHES = 18  # undrafted players the user can list: some go elsewhere before his turn


def room_of(d: Desk) -> DraftRoom:
    """The draft as far as it has gone, the user's club picking for itself."""
    return DraftRoom.load(d.conn, d.office, d.meta, d.club)


def last_round(d: Desk) -> int | None:
    """On a draft day, the last round played today (None: it isn't one)."""
    step = d.step()
    if step is None or step[1] not in DRAFT_STEPS or step[0] > d.today:
        return None
    done = sum(str(s).startswith("draft-") for s in d.office.meta.get("steps", []))
    rounds = d.office.defs.draft.day_rounds
    return rounds[min(done, len(rounds) - 1)]


# --- What his scouts see --------------------------------------------------------------------------


def scouted(d: Desk, room: DraftRoom, p: Prospect, potential: int) -> dict[str, Any]:
    """A prospect as the user's scouts see him: a grade, and ranges for his overall now, his
    potential and what he would be in the NFL next season."""
    s = d.office.gm.scouting
    cfg = load_potential().other
    rng = derive_random(d.office.seed, "nfl-gm-scout", room.year, d.club, p.key)
    now = p.overall + normal(rng, 0.0, s.overall_sd)
    low, high = max(40, round(now - s.half_width)), min(99, round(now + s.half_width))
    peak = max(potential, p.overall) + normal(rng, 0.0, cfg.error_sd)
    best_low = max(low, min(99, math.floor(peak - cfg.half_width)))
    best_high = max(high, best_low, min(99, math.ceil(peak + cfg.half_width)))
    points = d.office.defs.rookie_scale.points
    scale = points.get(p.position, points["default"])
    return {"grade": round(min(99.0, s.grade * room.view(d.club, p)), 1), "overall": [low, high],
            "potential": [best_low, best_high],
            "as_pro": [round(interpolate(scale, low)), round(interpolate(scale, high))]}


def _potentials(conn: Connection, ids: list[int]) -> dict[int, int]:
    out: dict[int, int] = {}
    for i in range(0, len(ids), 900):
        out |= {int(p): int(v) for p, v in conn.execute(select(player.c.id, player.c.potential)
                                                        .where(player.c.id.in_(ids[i:i + 900])))}
    return out


# --- The page -------------------------------------------------------------------------------------


def draft_room(conn: Connection, position: str | None = None, view: str = "board"
               ) -> dict[str, Any]:
    """The Draft room: the clock and the picks, the board (``view`` "undrafted": those nobody
    took), his needs and picks, and what clubs offer for the pick he is on."""
    d = Desk(conn)
    office, year = d.office, d.meta.season + 1
    dates = nfl_calendar(d.meta.season).dates
    out: dict[str, Any] = {
        "team": d.team, "year": year, "opens": dates["draft_opens"].isoformat(),
        "closes": dates["draft_closes"].isoformat(), "date": d.meta.game_date,
        "assistant": d.state.runs("draft"), "status": "early", "today": None, "clock": None,
        "picks": [], "mine": [], "needs": [], "view": view, "position": position, "counts": {},
        "board": [], "left": 0, "offers": [], "wishes": [], "wish_limit": office.defs.draft.udfa}
    if office.year < year:
        return out
    room = room_of(d)
    if not room.made and all(k.overall is None for k in room.coming):
        return out
    today = last_round(d)
    over = office.meta.get("drafted") == year
    clock = room.on_clock
    live = today is not None and clock is not None and clock.round <= today
    out["status"] = "over" if over else "live" if live else "day_over" if today is not None \
        else "set"
    out["today"] = today
    college = load_teams_info(conn, d.meta.season)

    def pick_out(k: Pick) -> dict[str, Any]:
        p = room.everyone.get(k.player) if k.player is not None else None
        return pick_row(office, k) | {
            "round_pick": k.round_pick, "team": office.teams.by_id[k.team].brief(),
            "mine": k.team == d.club, "player": None if p is None else person_of(p)}

    every = sorted([*room.made, *room.coming], key=lambda k: k.overall or 0)
    out["picks"] = [pick_out(k) for k in every]
    out["mine"] = [pick_out(k) for k in every if k.team == d.club]
    if clock is not None and not over:
        upcoming = next((k for k in room.coming if k.team == d.club), None)
        out["clock"] = pick_out(clock) | {
            "yours": clock.team == d.club,
            "until_you": None if upcoming is None else room.coming.index(upcoming),
            "last_today": live and all(k.team != d.club or k.round > (today or 0)
                                       for k in room.coming)}
    out["needs"] = needs(office, d.club)
    wanted = {str(n["position"]): str(n["grade"]) for n in out["needs"]}
    pool = room.left if view == "undrafted" or over else room.pool()
    rank = {p.id: n for n, p in enumerate(pool, start=1)}
    drafted = room.drafted[d.club]
    counts: dict[str, int] = {}
    for p in pool:
        counts[p.position] = counts.get(p.position, 0) + 1
    ranked = sorted((p for p in pool if position is None or p.position == position),
                    key=lambda p: (-room.view(d.club, p), p.id))[: office.gm.scouting.board]
    potential = _potentials(conn, [p.id for p in ranked])
    flats, games, _ = season_flats(conn, d.meta.season, ("regular", "title", "bowl", "cfp"))
    first = clock.overall if clock is not None else None
    for p in ranked:
        school = college.by_id.get(p.college)
        line = line_text(p.position, flats[p.id]) if p.id in flats else ""
        out["board"].append({
            "player": person_of(p), "college": None if school is None else school.brief(),
            "rank": rank[p.id], "stats": line, "games": games.get(p.id, 0),
            "expected": None if first is None or view == "undrafted" else first + rank[p.id] - 1,
            "need": wanted.get(p.position), "taken_there": drafted[p.position],
            "wanted": p.id in d.state.undrafted} | scouted(d, room, p, potential[p.id]))
    out["counts"], out["left"] = counts, len(pool)
    out["wishes"] = [person_of(room.everyone[i]) for i in d.state.undrafted if i in room.everyone]
    if live and clock is not None and clock.team == d.club:
        out["offers"] = [_offer_out(d, t) for t in clock_offers(d, room, clock)]
        best = max(pool[: office.defs.draft.look], key=lambda p: (room.score(d.club, p), -p.id))
        out["advice"] = {"player": person_of(best), "text": f"Your scouts would take "
                         f"{best.position} {best.name}."}
    return out


def person_of(p: Prospect) -> dict[str, Any]:
    return {"id": p.id, "name": p.name, "position": p.position}


def _offer_out(d: Desk, t: Trade) -> dict[str, Any]:
    office = d.office
    return {"club": office.teams.by_id[t.other].brief(), "picks": list(t.picks),
            "other_picks": list(t.other_picks),
            "send": office.assets((), t.picks), "get": office.assets((), t.other_picks),
            "worth": worth_words(office, sum(pick_points(office, office.picks[k])
                                             for k in t.other_picks)),
            "answer": trade_answer(office, t)}


def clock_offers(d: Desk, room: DraftRoom, clock: Pick) -> list[Trade]:
    """Clubs picking a little later that would move up to the user's pick: each fears that the man
    it wants most will be gone by its own turn, and pays with that pick and another."""
    office = d.office
    price = pick_points(office, clock) / (1 + office.defs.trades.margin)
    keen: list[tuple[float, int, Pick]] = []
    seen = {d.club}
    for n, k in enumerate(room.coming[2:24], start=2):
        if k.team in seen:
            continue
        seen.add(k.team)
        target = room.best(k.team)
        place = room.pool().index(target)
        if place < n:  # likely gone by then
            keen.append((room.score(k.team, target) - room.view(k.team, room.pool()[
                min(n, len(room.pool()) - 1)]), k.team, k))
    out: list[Trade] = []
    for _, t, own in sorted(keen, key=lambda x: (-x[0], x[1])):
        if len(out) >= office.gm.scouting.clock_offers:
            break
        rest = price - pick_points(office, own)
        extra = [(pick_points(office, k), k.id) for k in office.picks.values()
                 if k.team == t and k.player is None and k.id != own.id
                 and k.year <= room.year + 1 and pick_points(office, k) <= rest]
        if not extra:
            continue
        worth, other = max(extra)
        if worth < 0.6 * rest:
            continue
        deal = Trade(d.club, t, picks=(clock.id,), other_picks=(own.id, other))
        if evaluate_trade(office, deal).ok:
            out.append(deal)
    return out


# --- What he does ---------------------------------------------------------------------------------


def _live(d: Desk) -> tuple[DraftRoom, int]:
    today = last_round(d)
    if today is None:
        raise CareerError("the draft room opens on the day of the draft")
    if d.state.runs("draft"):
        raise CareerError("your assistant runs the draft: take it back first to pick yourself")
    return room_of(d), today


def pick(conn: Connection, player_id: int) -> str:
    """The user's pick, when he is on the clock."""
    with _at_work(conn) as d:
        room, today = _live(d)
        clock = room.on_clock
        if clock is None or clock.round > today:
            raise Refused("today's rounds are over")
        made = room.choose(d.club, player_id)
        p = room.everyone[player_id]
        return f"With pick {made.overall} you take {p.position} {p.name}."


def go_on(conn: Connection, to: str) -> str:
    """Play the draft on: the "next" pick, to "mine" (his next pick, or the day's end), or let the
    assistant "finish" the day, his picks made too."""
    with _at_work(conn) as d:
        room, today = _live(d)
        clock = room.on_clock
        if clock is None or clock.round > today:
            raise Refused("today's rounds are over")
        before = len(room.made)
        if to == "finish":
            n = finish_rounds(room, d.club, today)
            mine = [room.everyone[k.player] for k in room.made[before:]
                    if k.team == d.club and k.player is not None]
            names = ", ".join(f"{p.position} {p.name}" for p in mine)
            text = f"Your assistant made {n} {'pick' if n == 1 else 'picks'}: {names}." if n \
                else "The day's rounds are over: you had no picks left in them."
            if n:
                d.state.log.append(LogLine(date=d.office.day.isoformat(), area="draft", text=text))
            return text
        if clock.team == d.club:
            raise Refused("you are on the clock: make your pick, or trade it")
        if to == "next":
            room.run(today, picks=1)
            last = room.made[-1]
            p = room.everyone[last.player or 0]
            return f"{last.overall}. {d.office.name(last.team)}: {p.position} {p.name}."
        up = room.run(today)
        n = len(room.made) - before
        return f"{n} {'pick' if n == 1 else 'picks'} made. " + (
            "You are on the clock." if up is not None else "The day's rounds are over.")


def wish(conn: Connection, player_ids: list[int]) -> str:
    """The undrafted players he wants, the best first: each club signs one a round when the rookies
    report, the worst records first, so some may be gone."""
    with _at_work(conn) as d:
        if d.office.meta.get("drafted") != d.meta.season + 1:
            raise CareerError("undrafted players sign once the draft is over")
        room = room_of(d)
        there = {p.id for p in room.left}
        ids = [i for i in dict.fromkeys(player_ids) if i in there]
        if len(ids) > MAX_WISHES:
            raise CareerError(f"list {MAX_WISHES} players at most: a club signs up to "
                              f"{d.office.defs.draft.udfa}")
        d.state.undrafted = ids
        return f"{len(ids)} {'player' if len(ids) == 1 else 'players'} on your list."


__all__ = ["draft_room", "go_on", "pick", "wish"]
