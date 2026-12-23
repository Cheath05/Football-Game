"""A user who runs an NFL front office, for the tests (docs/NFL.md, N4b): he answers every stop of
nfl/user_stops.py through the same functions the pages call, and tries plenty that should be
refused. After each move the club must be as legal as before and the cap right to the dollar.

``watching`` puts him into a career's loop: the career stays a college one (its college side needs
its own team), and ``user_club`` answers with his NFL club. ``play_on`` plays a real NFL career
through its own loop (career/pro_loop.py)."""

import random
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date
from typing import Any

import pytest
from sqlalchemy import Connection

from cfbcoach.career.loop import advance
from cfbcoach.career.meta import CareerError, CareerMeta, read_career, write_career
from cfbcoach.career.queries import NotFound
from cfbcoach.nfl import front_queries, gm_actions, gm_draft, gm_views, user_stops
from cfbcoach.nfl import gm as gm_module
from cfbcoach.nfl import season as nfl_season
from cfbcoach.nfl.contracts import Terms
from cfbcoach.nfl.gm import load_office
from cfbcoach.nfl.gm_trades import finds
from cfbcoach.nfl.health import illegal
from cfbcoach.nfl.office import FrontOffice, Trade
from cfbcoach.nfl.user_stops import UserStop


def cap_by_hand(office: FrontOffice, club: int) -> int:
    """The club's cap charge added up from scratch."""
    hits = [(c.hit(office.year), c.bonus_in(office.year)) for i in office.rosters[club]
            if (c := office.pros[i].contract) is not None]
    dead = office.dead[(office.year, club)]
    if not office.offseason:
        return dead + sum(h for h, _ in hits)
    hits.sort(reverse=True)
    top = office.defs.cap.top
    return dead + sum(h for h, _ in hits[:top]) + sum(b for _, b in hits[top:])


class GmPlayer:
    """``act``: what he does at a stop. He plays sensibly, and pokes at the rules besides."""

    def __init__(self, club: int, seed: int = 1, pokes: int = 0) -> None:
        self.club, self.rng, self.pokes = club, random.Random(seed), pokes
        self.done: Counter[str] = Counter()
        self.refused: Counter[str] = Counter()
        self.stops: list[UserStop] = []
        self.problems: list[str] = []
        self.looped: list[str] = []  # the stops the career's own loop made (``play_on``)

    # --- One move, checked --------------------------------------------------------------------

    def try_(self, conn: Connection, what: str, do: Callable[[], str]) -> str | None:
        """Do it, in its own savepoint as a request is; check the club after. None: refused."""
        meta = read_career(conn)
        before = load_office(conn, meta)
        room, active = before.room(self.club), len(before.active(self.club))
        try:
            with conn.begin_nested():
                said = do()
        except (CareerError, NotFound) as no:
            self.refused[what] += 1
            assert str(no)
            return None
        self.done[what] += 1
        after = load_office(conn, meta)
        where = f"{meta.game_date} {what}"
        if after.used(self.club) != cap_by_hand(after, self.club):
            self.problems.append(f"{where}: the cap is wrong")
        if after.room(self.club) < min(0, room):
            self.problems.append(f"{where}: {room} of room became {after.room(self.club)}")
        if len(after.active(self.club)) > max(active, after.roster_limit()):
            self.problems.append(f"{where}: {len(after.active(self.club))} players")
        self.problems += [f"{where}: {p}" for p in illegal(after)
                          if after.teams.by_id[self.club].abbr + ":" not in p]
        if not said:
            self.problems.append(f"{where}: nothing said")
        return said

    # --- What he does at a stop ---------------------------------------------------------------

    def act(self, conn: Connection, stop: UserStop) -> None:
        self.stops.append(stop)
        what = stop.key.split("-")[0]
        getattr(self, f"_{what}", lambda _: None)(conn)
        for _ in range(self.pokes):
            self.poke(conn)

    def _mine(self, conn: Connection) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = gm_views.front_office(conn)["players"]
        return rows

    def _resign(self, conn: Connection) -> None:
        for r in self._mine(conn):
            pid = r["player"]["id"]
            if r["option"] and r["overall"] >= 76:
                self.try_(conn, "option", lambda p=pid: gm_actions.move(conn, p, "option"))
        up = sorted((r for r in self._mine(conn) if r["expiring"]), key=lambda r: -r["overall"])
        for r in up[:6]:
            self._deal(conn, r["player"]["id"], gm_actions.resign, "resign")

    def _deal(self, conn: Connection, pid: int, do: Any, what: str, more: float = 1.0) -> None:
        deal = gm_views.player_sheet(conn, pid)["deal"]
        if deal is None:
            return
        t = deal["terms"]
        terms = Terms(t["years"], round(t["average"] * more) + 1000, t["bonus"], t["guaranteed"])
        said = gm_views.quote(conn, pid, terms)
        made = self.try_(conn, what, lambda: do(conn, pid, terms))
        if (made is not None) != said["ok"]:
            self.problems.append(f"{what} {pid}: the quote said {said['ok']}: {said['reason']}")

    def _tag(self, conn: Connection) -> None:
        up = sorted((r for r in self._mine(conn) if r["expiring"]), key=lambda r: -r["overall"])
        for r in up[:2]:  # the second is refused: one tag a year
            pid = r["player"]["id"]
            self.try_(conn, "tag", lambda p=pid: gm_actions.move(conn, p, "tag"))

    def _wave(self, conn: Connection) -> None:
        needs = [n["position"] for n in gm_views.front_office(conn)["needs"][:5]]
        for position in needs:
            agents = gm_views.free_agency(conn, position)["players"]
            for a in agents[:2]:
                self._deal(conn, a["player"]["id"], gm_actions.offer, "bid",
                           self.rng.uniform(1.0, 1.15))
        self._trade(conn)

    def _offer(self, conn: Connection) -> None:
        for o in gm_views.trade_room(conn)["offers"]:
            if o["status"] == "open":
                self.try_(conn, "offer", lambda i=o["id"]: gm_actions.answer_offer(
                    conn, i, self.rng.random() < 0.6))

    def _trade(self, conn: Connection) -> None:
        """Ask a club what it wants for one of its good players, and pay it."""
        d = gm_views.Desk(conn)
        others = [t for t in d.office.rosters if t != self.club]
        other = self.rng.choice(others)
        men = gm_views.trade_room(conn, d.office.teams.by_id[other].key)["theirs"]["players"]
        p = self.rng.choice(men[2:14])["player"]["id"]
        found = finds(d.office, Trade(self.club, other, other_players=(p,)))
        if found:
            deal = self.rng.choice(found)
            made = self._make(conn, "trade", deal)
            if made is None:
                self.problems.append(f"{found} was refused")

    def _make(self, conn: Connection, what: str, deal: Trade) -> str | None:
        return self.try_(conn, what, lambda: gm_actions.propose_trade(conn, lambda _: deal))

    def _draft(self, conn: Connection) -> None:
        for _ in range(60):
            page = gm_draft.draft_room(conn)
            if page["status"] != "live":
                break
            if not page["clock"]["yours"]:
                self.try_(conn, "go", lambda: gm_draft.go_on(conn, self.rng.choice(
                    ("next", "mine", "mine"))))
            elif page["offers"] and self.rng.random() < 0.4:
                o = page["offers"][0]
                deal = Trade(self.club, next(t.id for t in gm_views.Desk(
                    conn).office.teams.by_id.values() if t.key == o["club"]["key"]),
                    picks=tuple(o["picks"]), other_picks=tuple(o["other_picks"]))
                self._make(conn, "move down", deal)
            else:
                pid = self.rng.choice(page["board"][:6])["player"]["id"]
                self.try_(conn, "pick", lambda p=pid: gm_draft.pick(conn, p))

    def _undrafted(self, conn: Connection) -> None:
        board = gm_draft.draft_room(conn, view="undrafted")["board"]
        self.try_(conn, "wish", lambda: gm_draft.wish(
            conn, [p["player"]["id"] for p in board[:12]]))

    def _rookies(self, conn: Connection) -> None:
        """Make room for the draft picks: the biggest hits restructured until they fit."""
        for r in sorted(self._mine(conn), key=lambda r: -(r["contract"] or {"hit": 0})["hit"])[:8]:
            bill = gm_views.front_office(conn)["rookies"]
            if bill is None or bill["room_after"] >= 0:
                break
            pid = r["player"]["id"]
            self.try_(conn, "restructure",
                      lambda p=pid: gm_actions.move(conn, p, "restructure"))

    def _cutdown(self, conn: Connection) -> None:
        rows = sorted(self._mine(conn), key=lambda r: r["overall"])
        for r in rows[: max(0, len(rows) - 53) // 2]:  # the other half is left to his assistant
            pid = r["player"]["id"]
            self.try_(conn, "release", lambda p=pid: gm_actions.move(conn, p, "release"))

    def _waivers(self, conn: Connection) -> None:
        last = min(self._mine(conn), key=lambda r: r["overall"])["player"]["id"]
        for r in gm_views.free_agency(conn, view="waivers")["players"][:3]:
            pid = r["player"]["id"]
            self.try_(conn, "claim", lambda p=pid: gm_actions.claim(conn, p, last))
        for r in gm_views.free_agency(conn, view="practice")["players"][:20]:
            pid = r["player"]["id"]
            self.try_(conn, "squad", lambda p=pid: gm_actions.want_for_squad(conn, p, True))

    def _squad(self, conn: Connection) -> None:
        for r in self._mine(conn):
            pid = r["player"]["id"]
            if r["slot"] == "reserve" and r["injury_weeks"] == 0:
                self.try_(conn, "activate", lambda p=pid: gm_actions.move(conn, p, "activate"))
            elif r["slot"] == "active" and r["injury_weeks"] >= 4:
                self.try_(conn, "reserve", lambda p=pid: gm_actions.move(conn, p, "reserve"))
        self.try_(conn, "assist", lambda: gm_actions.assist(conn, "squads"))

    # --- Poking at the rules --------------------------------------------------------------------

    def poke(self, conn: Connection) -> None:
        """Any move at all, sensible or not."""
        rng = self.rng
        kind = rng.choice(("move", "move", "move", "sign", "sign", "trade", "gift", "resign",
                           "restructure", "restructure", "assist"))
        office = gm_views.Desk(conn).office
        mine = sorted(office.rosters[self.club])
        free = sorted(office.free, key=lambda i: -office.pros[i].overall)
        pid = rng.choice(mine)
        if kind == "move":
            what = rng.choice(sorted(gm_actions.MOVES))
            who = rng.choice([pid, rng.choice(free[:80])]) if free else pid
            self.try_(conn, f"poke {what}", lambda: gm_actions.move(conn, who, what))
        elif kind == "restructure":
            self.try_(conn, "poke restructure", lambda: gm_actions.move(conn, pid, "restructure"))
        elif kind == "sign" and free:
            who = rng.choice(free[:60])
            terms = Terms(rng.randint(1, 5), rng.choice(
                (800_000, office.market(office.pros[who]), 2 * office.market(office.pros[who]))),
                rng.random(), rng.random())
            self.try_(conn, "poke sign", lambda: gm_actions.offer(conn, who, terms))
        elif kind == "resign":
            terms = Terms(rng.randint(1, 5), 2 * office.market(office.pros[pid]), rng.random(),
                          rng.random())
            self.try_(conn, "poke resign", lambda: gm_actions.resign(conn, pid, terms))
        elif kind == "trade":
            self._trade(conn)
        elif kind == "gift":  # everything he has for something: too many players, too much money
            other = rng.choice([t for t in office.rosters if t != self.club])
            theirs = rng.sample(sorted(office.rosters[other]), 3)
            some = rng.sample(mine, min(len(mine), rng.randint(1, 4)))
            deal = Trade(self.club, other, tuple(some), (), tuple(theirs), ())
            self._make(conn, "poke gift", deal)
        elif kind == "assist":
            area = rng.choice(("contracts", "free_agency", "squads"))
            self.try_(conn, "poke assist", lambda: gm_actions.assist(conn, area))


@contextmanager
def as_user(club: int | None) -> Iterator[None]:
    """``user_club`` answers ``club`` wherever the front office asks."""
    with pytest.MonkeyPatch.context() as mp:
        for module in (gm_module, gm_views, user_stops, front_queries):
            mp.setattr(module, "user_club", lambda _conn, _meta: club)
        yield


@contextmanager
def on_day(conn: Connection, day: date) -> Iterator[CareerMeta]:
    """The career's date moved to ``day`` for a moment, as a stop of the loop does."""
    meta = read_career(conn)
    moved = meta.model_copy(update={"game_date": max(meta.game_date, day.isoformat())})
    write_career(conn, moved)
    yield moved
    write_career(conn, meta)


@contextmanager
def watching(gm: GmPlayer, act: bool = True,
             after: Callable[[Connection, date, str], None] | None = None) -> Iterator[None]:
    """The career's loop stops for ``gm`` before each NFL event, once for each stop's key."""
    run, seen = nfl_season.run_event, set[str]()

    def stopping(conn: Connection, meta: CareerMeta, sim: Any, day: date, kind: str) -> list[str]:
        for _ in range(12):
            with on_day(conn, date.fromisoformat(meta.game_date)) as now:
                new = [s for s in user_stops.pending(conn, now, day) if s.key not in seen]
            if not new:
                break
            seen.add(new[0].key)
            if new[0].day > max(day, date.fromisoformat(meta.game_date)):
                gm.problems.append(f"{new[0].key} stops past {day}")
            with on_day(conn, new[0].day):
                if act:
                    gm.act(conn, new[0])
                else:
                    gm.stops.append(new[0])
        out = run(conn, meta, sim, day, kind)
        if after is not None:
            after(conn, day, kind)
        return out

    with as_user(gm.club), pytest.MonkeyPatch.context() as mp:
        mp.setattr(nfl_season, "run_event", stopping)
        yield


def play_on(conn: Connection, gm: GmPlayer, sim: Any, *, act: bool, until: str | None = None,
            after: Callable[[Connection], None] | None = None) -> None:
    """An NFL user's own career a Continue at a time, to ``until`` (None: until nothing is left
    of the season). Each time the loop stops he answers what waits for him, once (``act``)."""
    seen, idle = {s.key for s in gm.stops}, 0
    for _ in range(150):
        before = read_career(conn)
        if until is not None and before.game_date >= until:
            return
        result = advance(conn, "week", **({"sim": sim} if sim is not None else {}))
        now = read_career(conn)
        for stop in user_stops.pending(conn, now, date.fromisoformat(now.game_date)):
            if stop.key in seen:
                continue
            seen.add(stop.key)
            if stop.label in result.headlines:
                gm.looped.append(stop.key)
            if act:
                gm.act(conn, stop)
            else:
                gm.stops.append(stop)
        conn.commit()
        if after is not None:
            after(conn)
        still = now.game_date == before.game_date and not result.headlines
        idle = idle + 1 if still and not result.user_game_ids else 0
        if idle == 2:  # (once: an event of that same day that made no news)
            return
    raise AssertionError("the season never ended")
