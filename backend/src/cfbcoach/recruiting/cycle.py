"""The recruiting cycle: a class's weekly steps from the season's start to National Signing Day.

**Each week** (Sundays; recruiting.yaml):
1. *Visits:* the user's official visits whose home game has been played sway the visitor by the
   result (a big win most); unofficial visits add a smaller boost.
2. *Programs manage their boards.* An AI program recruits toward a class sized to its roster,
   by position: it adds prospects from the window of national ranks its prestige can reach
   (nearer ones likelier), offers its best targets and pulls offers where it's full, and hosts
   its keenest targets on its home game's weekend. (The user's assistant has its own week
   first: recruiting/assistant.py's ``run_week``, called by hooks.run_until.)
3. *Effort:* each program spends its staff's hours on its board (the user's as he planned them:
   calls, texts, coach visits; an AI program's by priority, more for its top targets and
   prestige-weighted). Interest grows with effort, appeal and the staff's skill, and fades without
   effort; an open offer adds a little every week.
4. *Decisions:* readiness grows; a ready prospect commits to the offer he values most if it is
   good enough and clearly ahead; a committed one may flip to a much better offer or decommit when
   his commitment sours. A program never takes more than its class cap.

**The early signing period** (its last day) signs most commitments; **National Signing Day** signs
the rest, prospects still open take their best offer, AI programs short of their minimum sign the
best left, and those still unsigned leave the game.

A step works on a ``Board``: the class, every program's interest rows, offers and visits, loaded
once and written back once. Every draw comes from a stream keyed by the class, the step's date
and the prospect or program.
"""

import json
import math
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy import Connection, bindparam, select, update

from cfbcoach.core.rng import chance, derive_random, normal, pick_weighted
from cfbcoach.defs.recruiting import FACTORS, RecruitingDefs, load_recruiting
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.persistence.schema import game, news
from cfbcoach.recruiting import interest as model
from cfbcoach.recruiting.interest import miles
from cfbcoach.recruiting.programs import (
    Program,
    fetch,
    home_results,
    load_programs,
    result_factor,
    starters,
)
from cfbcoach.recruiting.tables import (
    COMMITTED,
    ENROLLED,
    GONE,
    OPEN,
    SIGNED,
    recruit,
    recruit_event,
    recruit_interest,
    recruit_offer,
    recruit_visit,
)

OFFERED, PULLED, ACCEPTED, DECLINED = "open", "pulled", "accepted", "declined"
SCHEDULED, DONE, CANCELLED = "scheduled", "done", "cancelled"
FINAL = (SIGNED, ENROLLED, GONE)
# Prospects' scheme fits by (prospect, playbook): fixed, so kept between steps. The keys hold what
# the values depend on, not just the content key: another career's class reuses the keys.
_FITS: dict[tuple[str, str, int, str, str], int | None] = {}
# The weighted sum of the factors that hold all season, and the weights' total, by prospect,
# program and the program's state (``Program.signature``, its pipeline in his state and his
# position coach): kept between steps.
_STATIC: dict[tuple[object, ...], tuple[float, float]] = {}
# Proximity by campus and home state: fixed.
_NEAR: dict[tuple[str, float, float, str], float] = {}
_PT, _WIN = FACTORS.index("playing_time"), FACTORS.index("winning")
_DYNAMIC = (_PT, _WIN)


@dataclass
class Prospect:
    id: int
    key: str
    name: str
    position: str
    state: str
    stars: int
    rating: float | None
    rank: int
    grade: float
    overall: int
    ratings_json: str
    weights: tuple[float, ...]
    pace: float
    readiness: float
    status: str
    team_id: int | None
    committed_on: str | None
    signed_on: str | None
    changed: bool = False
    _ratings: dict[str, int] | None = None

    def ratings(self) -> dict[str, int]:
        if self._ratings is None:
            self._ratings = dict(zip(ATTRIBUTE_KEYS, json.loads(self.ratings_json), strict=True))
        return self._ratings


@dataclass
class Row:
    """A program's interest row for a prospect."""

    recruit_id: int
    team_id: int
    interest: float
    on_board: bool
    added_on: str
    last_points: float = 0.0
    knowledge: float = 0.0
    calls: int = 0
    texts: int = 0
    coach_visit: bool = False
    coach_visits: int = 0
    view: float = 0.0  # the program's read of his grade (its scouts' error included)
    new: bool = False
    changed: bool = False


@dataclass
class Offer:
    recruit_id: int
    team_id: int
    made_on: str
    status: str
    new: bool = False
    changed: bool = False


@dataclass
class Visit:
    id: int | None
    recruit_id: int
    team_id: int
    kind: str
    game_id: int | None
    date: str
    status: str
    boost: float | None = None
    changed: bool = False


@dataclass
class Board:
    """A class's recruiting state for a run of steps."""

    defs: RecruitingDefs
    seed: int
    season: int  # the season recruiting happens in
    class_year: int
    user_id: int
    auto: bool  # the assistant runs the user's board
    programs: dict[int, Program]
    prospects: dict[int, Prospect]
    rows: dict[tuple[int, int], Row]
    offers: dict[tuple[int, int], Offer]
    visits: list[Visit]
    events: list[dict[str, Any]] = field(default_factory=list)
    news: list[tuple[str, int | None, str, str]] = field(default_factory=list)  # date, team...
    by_team: dict[int, dict[int, Row]] = field(default_factory=lambda: defaultdict(dict))
    offers_to: dict[int, dict[int, Offer]] = field(default_factory=lambda: defaultdict(dict))
    offers_by: dict[int, dict[int, Offer]] = field(default_factory=lambda: defaultdict(dict))
    by_position: dict[str, list[Prospect]] = field(default_factory=lambda: defaultdict(list))
    _appeal: dict[tuple[int, int], float] = field(default_factory=dict)
    _program: dict[int, dict[str, float]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for (rid, tid), row in self.rows.items():
            self.by_team[tid][rid] = row
        for (rid, tid), o in self.offers.items():
            self.offers_to[rid][tid] = o
            self.offers_by[tid][rid] = o
        for p in sorted(self.prospects.values(), key=lambda p: p.rank):
            self.by_position[p.position].append(p)
        self._starters = starters()
        for r in self.prospects.values():
            if r.status in (COMMITTED, SIGNED) and r.team_id in self.programs:
                prog = self.programs[r.team_id]
                prog.class_count += 1
                prog.class_overalls[r.position].append(r.overall)

    @property
    def user(self) -> Program:
        return self.programs[self.user_id]

    # --- Appeal -----------------------------------------------------------------------------

    def forget(self) -> None:
        """Drop the appeal cache (between steps: results and classes change)."""
        self._appeal.clear()
        self._program.clear()

    def _program_factors(self, p: Program) -> dict[str, float]:
        found = self._program.get(p.id)
        if found is None:
            cfg = self.defs.rules.interest
            found = {"winning": model.winning_factor(cfg, p.last_pct, p.wins, p.games),
                     "conference": model.conference_factor(cfg, p.conference_prestige),
                     "facilities": model.facilities_factor(cfg, p.capacity, p.prestige,
                                                           p.facilities),
                     "nil": model.nil_factor(cfg, p.tier, p.prestige, p.collective)}
            self._program[p.id] = found
        return found

    def _proximity(self, p: Program, state: str) -> float:
        key = (p.key, p.latitude, p.longitude, state)
        found = _NEAR.get(key)
        if found is None:
            home = self.defs.states[state]
            found = model.proximity_factor(
                self.defs.rules.interest,
                miles(home.lat, home.lon, p.latitude, p.longitude), home.region == p.region)
            _NEAR[key] = found
        return found

    def fit(self, r: Prospect, p: Program) -> int | None:
        from cfbcoach.career.fit import scheme_fit, side_of

        side = side_of(r.position)
        book = p.offense if side == "offense" else p.defense if side == "defense" else None
        if book is None:
            return None
        # His content key alone isn't enough: another career's class (another seed or world) uses
        # the same keys for other players.
        key = (r.key, r.position, r.overall, r.ratings_json, book)
        if key not in _FITS:
            if len(_FITS) > 100_000:
                _FITS.clear()
            _FITS[key] = scheme_fit(r.position, r.overall, r.ratings(), book)
        return _FITS[key]

    def factors(self, r: Prospect, p: Program) -> dict[str, float]:
        cfg = self.defs.rules.interest
        return {
            "prestige": model.prestige_factor(cfg, p.prestige, r.rank),
            "proximity": self._proximity(p, r.state),
            "pipeline": model.pipeline_factor(cfg, p.pipeline.get(r.state, 0)),
            "playing_time": model.playing_time_factor(
                cfg, r.overall, self._starters.get(r.position, 1),
                p.returning.get(r.position, []), p.class_overalls.get(r.position, [])),
            "coaches": model.coaches_factor(cfg, p.head_coach,
                                            p.coach_development.get(r.position, 50.0)),
            "scheme_fit": model.scheme_factor(cfg, self.fit(r, p)),
            **self._program_factors(p),
        }

    def appeal(self, r: Prospect, p: Program) -> float:
        """``model.appeal`` of ``factors``, quicker: the factors that hold all season (all but
        playing time and winning) are summed once per process and program state."""
        key = (r.id, p.id)
        found = self._appeal.get(key)
        if found is None:
            cfg = self.defs.rules.interest
            dev = p.coach_development.get(r.position, 50.0)
            static_key = (r.key, r.position, r.state, r.rank, r.weights, p.key, p.signature,
                          p.pipeline.get(r.state, 0), dev)
            static = _STATIC.get(static_key)
            if static is None:
                factors = self.factors(r, p)
                w = r.weights
                static = (sum(w[i] * factors[f] for i, f in enumerate(FACTORS)
                              if i not in _DYNAMIC), sum(w))
                if len(_STATIC) > 200_000:
                    _STATIC.clear()
                _STATIC[static_key] = static
            pt = model.playing_time_factor(
                cfg, r.overall, self._starters.get(r.position, 1),
                p.returning.get(r.position, []), p.class_overalls.get(r.position, []))
            win = self._program_factors(p)["winning"]
            found = (static[0] + r.weights[_PT] * pt + r.weights[_WIN] * win) / static[1]
            self._appeal[key] = found
        return found

    # --- Rows and offers --------------------------------------------------------------------

    def row(self, r: Prospect, p: Program, day: str) -> Row:
        """The program's row for him, made (on its board) if new."""
        found = self.rows.get((r.id, p.id))
        if found is None:
            found = Row(r.id, p.id, self.defs.rules.interest.start * self.appeal(r, p), True,
                        day, view=self.view(r, p), new=True)
            self.rows[(r.id, p.id)] = found
            self.by_team[p.id][r.id] = found
        elif not found.on_board:
            found.on_board, found.changed = True, True
        return found

    def offer(self, r: Prospect, p: Program, day: str) -> None:
        o = self.offers.get((r.id, p.id))
        if o is not None and o.status in (OFFERED, ACCEPTED):
            return
        row = self.row(r, p, day)
        row.interest = model.boosted(row.interest, self.defs.rules.interest.offer_boost,
                                     self.appeal(r, p))
        row.changed = True
        if o is None:
            o = Offer(r.id, p.id, day, OFFERED, new=True)
            self.offers[(r.id, p.id)] = o
            self.offers_to[r.id][p.id] = o
            self.offers_by[p.id][r.id] = o
        else:
            o.status, o.made_on, o.changed = OFFERED, day, True

    def pull(self, o: Offer) -> None:
        if o.status == OFFERED:
            o.status, o.changed = PULLED, True

    def open_offers(self, rid: int) -> dict[int, Offer]:
        return {t: o for t, o in self.offers_to.get(rid, {}).items()
                if o.status in (OFFERED, ACCEPTED)}

    def view(self, r: Prospect, p: Program) -> float:
        """The program's read of his grade: the services' plus its scouts' error."""
        row = self.rows.get((r.id, p.id))
        if row is not None:
            return row.view
        noise = normal(derive_random(self.seed, "recruit-eye", self.class_year, p.key, r.key))
        return r.grade + self.defs.rules.programs.scouting_noise * noise

    def priority(self, r: Prospect, p: Program) -> float:
        """How much a program wants him: its read of his grade, plus his appeal (how likely it
        is to land him)."""
        return self.view(r, p) + self.appeal(r, p)

    # --- Commitments ------------------------------------------------------------------------

    def _join(self, r: Prospect, p: Program) -> None:
        p.class_count += 1
        p.class_overalls[r.position].append(r.overall)

    def _leave(self, r: Prospect) -> None:
        p = self.programs.get(r.team_id or -1)
        if p is not None:
            p.class_count -= 1
            p.class_overalls[r.position].remove(r.overall)

    def commit(self, r: Prospect, p: Program, day: str, *, signed: bool = False) -> None:
        was = self.programs.get(r.team_id or -1) if r.status == COMMITTED else None
        if was is not None:
            self._leave(r)
            old = self.offers.get((r.id, was.id))
            if old is not None and old.status == ACCEPTED:
                old.status, old.changed = OFFERED, True
        self._join(r, p)
        r.status, r.team_id, r.committed_on, r.changed = COMMITTED, p.id, day, True
        o = self.offers.get((r.id, p.id))
        if o is not None:
            o.status, o.changed = ACCEPTED, True
        kind = "flip" if was is not None else "commit"
        self.events.append({"recruit_id": r.id, "team_id": p.id, "date": day, "kind": kind,
                            "note": None if was is None else was.key})
        self._story(r, p, day, kind, was)
        if signed:
            self.sign(r, day)

    def decommit(self, r: Prospect, day: str) -> None:
        p = self.programs.get(r.team_id or -1)
        self._leave(r)
        o = self.offers.get((r.id, r.team_id or -1))
        if o is not None and o.status == ACCEPTED:
            o.status, o.changed = OFFERED, True
        self.events.append({"recruit_id": r.id, "team_id": r.team_id, "date": day,
                            "kind": "decommit", "note": None})
        r.status, r.team_id, r.committed_on, r.changed = OPEN, None, None, True
        r.readiness = min(r.readiness, 0.7)
        if p is not None:
            self._story(r, p, day, "decommit", None)

    def sign(self, r: Prospect, day: str) -> None:
        r.status, r.signed_on, r.changed = SIGNED, day, True
        self.events.append({"recruit_id": r.id, "team_id": r.team_id, "date": day,
                            "kind": "sign", "note": None})

    def _story(self, r: Prospect, p: Program, day: str, kind: str, was: Program | None) -> None:
        mine = self.user_id in (p.id, was.id if was is not None else -1)
        if not mine and not (r.stars == 5 and kind in ("commit", "flip")):
            return
        stars = f"{r.stars}-star " if r.stars else ""
        who = f"{stars}{r.position} {r.name}"
        if kind == "commit":
            headline = f"{who} commits to {p.school}"
        elif kind == "flip":
            headline = f"{who} flips from {was.school if was else '?'} to {p.school}"
        else:
            headline = f"{who} decommits from {p.school}"
        body = (f"{r.name} ({r.state}) is the No. {r.rank} prospect in the class of "
                f"{self.class_year}.")
        self.news.append((day, self.user_id if mine else None, headline, body))


# --- Loading and saving ---------------------------------------------------------------------------


def load_board(conn: Connection, *, seed: int, season: int, user_key: str, auto: bool,
               defs: RecruitingDefs | None = None, user_only: bool = False) -> Board:
    """The class's recruiting state. ``user_only``: of the programs' boards, only the user's
    (Home's to-do card reads his board and nothing else; never step or save such a board)."""
    defs = defs or load_recruiting()
    class_year = season + 1
    programs = load_programs(conn, defs, season, user_key)
    # 0 while the user coaches in the NFL: every program's recruiting is then the AI's.
    user_id = next((p.id for p in programs.values() if p.is_user), 0)
    from cfbcoach.career.rosterplan import cached

    plan = cached(conn, season)  # the user's roster plan: his needs
    if plan is not None and user_id:
        programs[user_id].planned = {k: int(v) for k, v in plan["planned"].items()}
        programs[user_id].reserved = {k: int(v) for k, v in plan.get("from_portal", {}).items()}
    wm = defs.rules.prospects.what_matters
    prospects = {}
    weights: dict[str, tuple[float, ...]] = {}
    for (rid, key, first, last, position, state, stars, rating, rank, grade, overall, ratings,
         matters, pace, readiness, status, team_id, committed_on, signed_on) in \
            fetch(conn, "SELECT id, key, first_name, last_name, position, home_state, stars, "
                  "rating, national_rank, grade, overall, ratings, matters, pace, readiness, "
                  "status, team_id, committed_on, signed_on FROM recruit WHERE class_year = ?",
                  (class_year,)):
        if matters not in weights:
            weights[matters] = model.weights_for(wm, json.loads(matters))
        prospects[rid] = Prospect(rid, key, f"{first} {last}", position, state, stars, rating,
                                  rank, grade, overall, ratings, weights[matters], pace,
                                  readiness, status, team_id, committed_on, signed_on)
    in_class = select(recruit.c.id).where(recruit.c.class_year == class_year)
    # The hot reads go straight to the driver: thousands of rows every week.
    rows = {(rid, tid): Row(rid, tid, interest, bool(on), added, points, knowledge, calls, texts,
                            bool(visit), visits_, view)
            for rid, tid, interest, on, added, points, knowledge, calls, texts, visit, visits_, view
            in fetch(
                conn, "SELECT i.recruit_id, i.team_id, i.interest, i.on_board, i.added_on, "
                "i.last_points, i.knowledge, i.calls, i.texts, i.coach_visit, i.coach_visits, "
                "i.view FROM recruit_interest i JOIN recruit r ON r.id = i.recruit_id "
                "WHERE r.class_year = ?" + (" AND i.team_id = ?" if user_only else ""),
                (class_year, user_id) if user_only else (class_year,))}
    offers = {(int(r.recruit_id), int(r.team_id)): Offer(
        int(r.recruit_id), int(r.team_id), r.made_on, r.status)
        for r in conn.execute(select(recruit_offer)
                              .where(recruit_offer.c.recruit_id.in_(in_class)))}
    visits = [Visit(int(r.id), int(r.recruit_id), int(r.team_id), r.kind, r.game_id, r.date,
                    r.status, r.boost)
              for r in conn.execute(select(recruit_visit)
                                    .where(recruit_visit.c.recruit_id.in_(in_class))
                                    .order_by(recruit_visit.c.id))]
    return Board(defs, seed, season, class_year, user_id, auto, programs, prospects, rows,
                 offers, visits)


def _bulk_update(conn: Connection, table: str, keys: tuple[str, ...], columns: tuple[str, ...],
                 rows: list[tuple[Any, ...]]) -> None:
    """Many rows' ``columns`` at once: into a temporary table, then one UPDATE ... FROM (a
    row-by-row UPDATE costs several times as much for the thousands written each week)."""
    temp = f"_bulk_{table}"
    names = keys + columns
    conn.exec_driver_sql(f"CREATE TEMP TABLE IF NOT EXISTS {temp} ({', '.join(names)})")
    conn.exec_driver_sql(f"DELETE FROM {temp}")
    conn.exec_driver_sql(f"INSERT INTO {temp} VALUES ({', '.join('?' * len(names))})", rows)
    sets = ", ".join(f"{c} = {temp}.{c}" for c in columns)
    match = " AND ".join(f"{table}.{k} = {temp}.{k}" for k in keys)
    conn.exec_driver_sql(f"UPDATE {table} SET {sets} FROM {temp} WHERE {match}")
    conn.exec_driver_sql(f"DELETE FROM {temp}")


def save_board(conn: Connection, board: Board, headlines: list[str] | None = None) -> None:
    changed = [r for r in board.prospects.values() if r.changed]
    if changed:
        _bulk_update(conn, "recruit", ("id",),
                     ("status", "team_id", "readiness", "committed_on", "signed_on"),
                     [(r.id, r.status, r.team_id, r.readiness, r.committed_on, r.signed_on)
                      for r in changed])
        for r in changed:
            r.changed = False

    def row_values(x: Row) -> dict[str, Any]:
        # Full precision: a later step must see exactly what this one left.
        return {"interest": x.interest, "on_board": x.on_board,
                "last_points": x.last_points, "knowledge": x.knowledge,
                "calls": x.calls, "texts": x.texts, "coach_visit": x.coach_visit,
                "coach_visits": x.coach_visits, "view": x.view}

    new_rows = [x for x in board.rows.values() if x.new]
    if new_rows:
        conn.execute(recruit_interest.insert(), [
            {"recruit_id": x.recruit_id, "team_id": x.team_id, "added_on": x.added_on,
             **row_values(x)} for x in new_rows])
    old_rows = [x for x in board.rows.values() if x.changed and not x.new]
    if old_rows:
        _bulk_update(conn, "recruit_interest", ("recruit_id", "team_id"),
                     ("interest", "on_board", "last_points", "knowledge", "calls", "texts",
                      "coach_visit", "coach_visits"),
                     [(x.recruit_id, x.team_id, x.interest, x.on_board, x.last_points,
                       x.knowledge, x.calls, x.texts, x.coach_visit, x.coach_visits)
                      for x in old_rows])
    for x in new_rows + old_rows:
        x.new = x.changed = False
    new_offers = [o for o in board.offers.values() if o.new]
    if new_offers:
        conn.execute(recruit_offer.insert(), [
            {"recruit_id": o.recruit_id, "team_id": o.team_id, "made_on": o.made_on,
             "status": o.status, "nil": 0} for o in new_offers])
    old_offers = [o for o in board.offers.values() if o.changed and not o.new]
    if old_offers:
        conn.execute(update(recruit_offer).where(
            recruit_offer.c.recruit_id == bindparam("rid"),
            recruit_offer.c.team_id == bindparam("tid")).values(
            status=bindparam("st"), made_on=bindparam("mo")),
            [{"rid": o.recruit_id, "tid": o.team_id, "st": o.status, "mo": o.made_on}
             for o in old_offers])
    for o in new_offers + old_offers:
        o.new = o.changed = False
    new_visits = [v for v in board.visits if v.id is None]
    if new_visits:
        conn.execute(recruit_visit.insert(), [
            {"recruit_id": v.recruit_id, "team_id": v.team_id, "kind": v.kind,
             "game_id": v.game_id, "date": v.date, "status": v.status, "boost": v.boost}
            for v in new_visits])
        for v in new_visits:  # their ids, for a later save of the same board
            v.id = -1
    old_visits = [v for v in board.visits if v.changed and v.id is not None and v.id > 0]
    if old_visits:
        conn.execute(update(recruit_visit).where(recruit_visit.c.id == bindparam("vid"))
                     .values(status=bindparam("st"), boost=bindparam("bo")),
                     [{"vid": v.id, "st": v.status, "bo": v.boost} for v in old_visits])
    for v in board.visits:
        v.changed = False
    if board.events:
        conn.execute(recruit_event.insert(), board.events)
        board.events.clear()
    if board.news:
        conn.execute(news.insert(), [
            {"date": d, "season": board.season, "kind": "recruiting", "team_id": tid,
             "headline": h, "body": b} for d, tid, h, b in board.news])
        if headlines is not None:
            headlines.extend(h for _, _, h, _ in board.news)
        board.news.clear()


# --- A week ---------------------------------------------------------------------------------------


def ai_week(board: Board, day: date) -> bool:
    """Whether AI programs work their boards this Sunday: every ``programs.every_weeks`` weeks
    (by the date, so it never depends on where a run of steps started), each time with that
    many weeks of effort. The user's board, visits and decisions are weekly."""
    every = board.defs.rules.programs.every_weeks
    return (day.toordinal() // 7) % every == 0


def week(conn: Connection, board: Board, day: date) -> None:
    """One weekly step, on Sunday ``day`` (the games of the week before it are played)."""
    board.forget()
    stamp = day.isoformat()
    every = board.defs.rules.programs.every_weeks
    ai = ai_week(board, day)
    _user_visits(conn, board, stamp)
    played = home_results(conn, board.season,
                          (day - timedelta(days=7 * every - 1)).isoformat(), stamp)
    for p in sorted(board.programs.values(), key=lambda p: p.key):
        if not p.is_user and ai:  # the user's board: his plan, or the assistant's (run_week)
            manage(board, p, stamp, played.get(p.id))
    effort(board, stamp, ai=ai)
    decisions(board, stamp)


def _visit_counts(board: Board) -> tuple[Counter[int], set[tuple[int, int]]]:
    official: Counter[int] = Counter()
    seen: set[tuple[int, int]] = set()
    for v in board.visits:
        if v.kind == "official" and v.status != CANCELLED:
            official[v.recruit_id] += 1
            seen.add((v.recruit_id, v.team_id))
    return official, seen


def _user_visits(conn: Connection, board: Board, stamp: str) -> None:
    """The user's scheduled visits that are due: official ones once their game is played."""
    cfg = board.defs.rules.visits
    games = {int(g.id): g for g in conn.execute(
        select(game.c.id, game.c.status, game.c.home_id, game.c.home_score, game.c.away_score)
        .where(game.c.id.in_([v.game_id for v in board.visits if v.game_id is not None
                              and v.status == SCHEDULED])))}
    for v in board.visits:
        if v.status != SCHEDULED:
            continue
        r, p = board.prospects[v.recruit_id], board.programs.get(v.team_id)
        if p is None or (r.status in FINAL and r.team_id != v.team_id):
            v.status, v.changed = CANCELLED, True
            continue
        if v.kind == "official":
            g = games.get(v.game_id or -1)
            if g is None or g.status != "final":
                continue
            factor = result_factor(board.defs, g.home_score, g.away_score)
            boost = cfg.official.boost * factor
        elif v.date <= stamp:
            boost = cfg.unofficial.boost
        else:
            continue
        row = board.row(r, p, stamp)
        before = row.interest
        row.interest = model.boosted(row.interest, boost, board.appeal(r, p))
        row.changed = True
        v.status, v.boost, v.changed = DONE, round(row.interest - before, 2), True


def manage(board: Board, p: Program, stamp: str, home_game: tuple[int, int, int] | None) -> None:
    """An AI program's week of board work: drop the prospects gone elsewhere, add targets where
    its board is thin, offer its best and pull offers where it's full, host official visits."""
    mine = board.by_team.get(p.id, {})
    for rid, row in mine.items():
        r = board.prospects[rid]
        if row.on_board and r.status in FINAL and r.team_id != p.id:
            row.on_board, row.changed = False, True
    needs = p.needs(board.defs)
    if needs:
        _add_targets(board, p, needs, stamp)
    _offers(board, p, needs, stamp)
    if home_game is not None:
        _host(board, p, stamp, home_game)


def _live(board: Board, p: Program, r: Prospect) -> bool:
    """Still worth recruiting: open, or committed (not signed) elsewhere."""
    return r.status == OPEN or (r.status == COMMITTED and r.team_id != p.id)


def _add_targets(board: Board, p: Program, needs: dict[str, int], stamp: str) -> None:
    d = board.defs.rules.programs
    mine = board.by_team.get(p.id, {})
    on_board: Counter[str] = Counter(
        board.prospects[rid].position for rid, row in mine.items()
        if row.on_board and board.prospects[rid].status == OPEN)  # the still available
    low, high = p.window(board.defs)
    typical = max(1.0, p.prestige_rank * d.window.per_rank)
    rng = derive_random(board.seed, "recruit-board", board.class_year, stamp, p.key)
    for position in sorted(needs):
        wanted = math.ceil(needs[position] * d.board_factor) - on_board[position]
        if wanted <= 0:
            continue
        pool = [r for r in board.by_position.get(position, ())
                if low <= r.rank <= high and r.status == OPEN and r.id not in mine]
        weights = [(1.0 + 2.0 * board._proximity(p, r.state)) / (1.0 + r.rank / typical)
                   for r in pool]
        for _ in range(min(wanted, len(pool))):
            i = pick_weighted(rng, range(len(pool)), weights)
            board.row(pool[i], p, stamp)
            weights[i] = 0.0
            if sum(weights) <= 0:
                break


def _offers(board: Board, p: Program, needs: dict[str, int], stamp: str) -> None:
    d = board.defs.rules.programs
    out: dict[str, list[Offer]] = defaultdict(list)
    for rid, o in board.offers_by.get(p.id, {}).items():
        if o.status == OFFERED:
            out[board.prospects[rid].position].append(o)
    for position, offers in out.items():
        if position not in needs:  # full there: pull the offers to those not committed to it
            for o in offers:
                board.pull(o)
    if not needs:
        return
    mine = board.by_team.get(p.id, {})
    by_position: dict[str, list[Prospect]] = defaultdict(list)
    for rid, row in mine.items():
        r = board.prospects[rid]
        if row.on_board and r.status == OPEN and r.position in needs:
            by_position[r.position].append(r)
    for position in sorted(needs):
        wanted = math.ceil(needs[position] * d.offer_factor)
        # Offers to those committed elsewhere stand (a flip), but don't fill the quota.
        have = sum(1 for o in out.get(position, ())
                   if o.status == OFFERED and board.prospects[o.recruit_id].status == OPEN)
        if have >= wanted:
            continue
        candidates = sorted((r for r in by_position.get(position, ())
                             if (r.id, p.id) not in board.offers
                             or board.offers[(r.id, p.id)].status not in (OFFERED, ACCEPTED)),
                            key=lambda r: (-board.priority(r, p), r.rank))
        for r in candidates[:wanted - have]:
            board.offer(r, p, stamp)


def _host(board: Board, p: Program, stamp: str, home_game: tuple[int, int, int]) -> None:
    """Official visits to its home game just played, for its keenest targets."""
    cfg = board.defs.rules.visits.official
    official, seen = _visit_counts(board)
    factor = result_factor(board.defs, home_game[1], home_game[2])
    keen = []
    for rid, row in board.by_team.get(p.id, {}).items():
        r = board.prospects[rid]
        if (row.on_board and row.interest >= cfg.min_interest and _live(board, p, r)
                and (rid, p.id) not in seen and official[rid] < cfg.max_per_recruit):
            keen.append(r)
    picks = sorted(keen, key=lambda r: (-board.priority(r, p), r.rank))[:cfg.per_game]
    for r in picks:
        row = board.rows[(r.id, p.id)]
        before = row.interest
        row.interest = model.boosted(row.interest, cfg.boost * factor, board.appeal(r, p))
        row.changed = True
        board.visits.append(Visit(None, r.id, p.id, "official", home_game[0], stamp, DONE,
                                  round(row.interest - before, 2)))


def ai_points(board: Board, p: Program) -> float:
    """An AI program's effort points a week: prestige-weighted hours, times its staff's skill."""
    d = board.defs.rules.programs
    low, high = d.hours
    return (low + (high - low) * p.prestige / 100) * d.points_per_hour * p.staff_skill


def user_budget(board: Board) -> float:
    """The user's hours a week."""
    return board.defs.rules.actions.hours * board.user.staff_skill


def _ai_spread(board: Board, p: Program, total: float) -> dict[int, float]:
    d = board.defs.rules.programs
    targets = [board.prospects[rid] for rid, row in board.by_team.get(p.id, {}).items()
               if row.on_board and board.prospects[rid].status not in FINAL]
    if not targets:
        return {}
    targets.sort(key=lambda r: (-board.priority(r, p), r.rank))
    top = max(1, round(len(targets) * d.top_share))
    weights = {}
    for n, r in enumerate(targets):
        w = 2.0 if n < top else 1.0
        if r.status == COMMITTED and r.team_id != p.id:
            w *= d.elsewhere_effort
        elif r.status == COMMITTED:
            w *= 0.5  # keep a commitment warm
        weights[r.id] = w
    whole = sum(weights.values())
    return {rid: total * w / whole for rid, w in weights.items()}


def user_points(board: Board, row: Row) -> float:
    a = board.defs.rules.actions
    return (row.calls * a.calls.points + row.texts * a.texts.points
            + (a.coach_visit.points if row.coach_visit else 0.0))


def effort(board: Board, stamp: str, *, ai: bool = True) -> None:
    """Programs' effort on their boards, and interest fading where there's none: the user's
    every week, AI programs' on their weeks (``ai``), that many weeks at once."""
    cfg = board.defs.rules.interest
    scouting = board.defs.rules.scouting
    every = board.defs.rules.programs.every_weeks
    for p in board.programs.values():
        if not p.is_user and not ai:
            continue
        weeks = 1 if p.is_user else every
        manual = p.is_user  # his own plan, or the one the assistant made for him
        spread = {} if manual else _ai_spread(board, p, ai_points(board, p))
        for rid, row in board.by_team.get(p.id, {}).items():
            r = board.prospects[rid]
            if r.status in FINAL:
                continue
            points = user_points(board, row) if manual else spread.get(rid, 0.0) * weeks
            if not row.on_board:
                points = 0.0
            skill = p.staff_skill * (1 + board.defs.rules.actions.staff.position_per_point
                                     * (p.coach_recruiting.get(r.position, 60.0) - 60))
            ap = board.appeal(r, p)
            row.interest = model.grow(cfg, row.interest, points, ap, skill, weeks)
            o = board.offers.get((rid, p.id))
            if o is not None and o.status in (OFFERED, ACCEPTED):
                row.interest = min(100.0, row.interest + cfg.offer_weekly * weeks)
            row.last_points = points
            if manual:
                if row.calls > 0:
                    row.knowledge = min(1.0, row.knowledge + scouting.contact)
                if row.coach_visit:
                    row.coach_visit = False
                    row.coach_visits += 1
            row.changed = True


def decisions(board: Board, stamp: str) -> None:
    """Prospects get readier; the ready commit, the committed may flip or decommit."""
    d = board.defs.rules.decision
    for r in sorted(board.prospects.values(), key=lambda r: r.rank):
        if r.status not in (OPEN, COMMITTED):
            continue
        r.readiness += r.pace
        r.changed = True
        if r.status == OPEN:
            if r.readiness < 1:
                continue
            values = _values(board, r)
            if not values:
                continue
            ranked = sorted(values.items(), key=lambda kv: (-kv[1], kv[0]))
            best_id, best = ranked[0]
            second = ranked[1][1] if len(ranked) > 1 else 0.0
            # Ready, he takes a good offer that's clearly best; readier still, his best.
            if r.readiness >= d.force_readiness or (best >= d.commit_min
                                                    and best - second >= d.margin):
                board.commit(r, board.programs[best_id], stamp)
            continue
        values = _values(board, r)
        current = values.get(r.team_id or -1)
        if current is None:
            continue
        others = {t: v for t, v in values.items() if t != r.team_id}
        rival = max(sorted(others), key=lambda t: others[t]) if others else None
        tempted = rival is not None and others[rival] > current + d.flip_margin
        if not tempted and current >= d.decommit_below:
            continue
        rng = derive_random(board.seed, "recruit-decision", board.class_year, stamp, r.key)
        flip_roll, drop_roll = chance(rng, d.flip_chance), chance(rng, d.decommit_chance)
        if tempted and flip_roll and rival is not None:
            board.commit(r, board.programs[rival], stamp)
        elif current < d.decommit_below and drop_roll:
            board.decommit(r, stamp)


def _values(board: Board, r: Prospect) -> dict[int, float]:
    """What each of his standing offers is worth to him, from programs with room (and his own)."""
    d = board.defs.rules.decision
    out = {}
    for tid in board.open_offers(r.id):
        p = board.programs.get(tid)
        if p is None:
            continue
        mine = r.status == COMMITTED and r.team_id == tid
        if not mine and p.class_count >= p.cap(board.defs):
            continue
        row = board.rows.get((r.id, tid))
        out[tid] = model.value(d, row.interest if row else 0.0, board.appeal(r, p), mine)
    return out


# --- Signing -------------------------------------------------------------------------------------


def early_signing(board: Board, day: date) -> None:
    """The early period's last day: most commitments sign."""
    stamp = day.isoformat()
    share = board.defs.rules.signing.early_share
    for r in sorted(board.prospects.values(), key=lambda r: r.rank):
        if r.status == COMMITTED:
            rng = derive_random(board.seed, "recruit-early", board.class_year, r.key)
            if chance(rng, share):
                board.sign(r, stamp)


def signing_day(board: Board, day: date) -> None:
    """National Signing Day: commitments sign, the open take their best offer, AI programs short
    of their minimum sign the best left, and the rest leave the game."""
    stamp = day.isoformat()
    board.forget()
    for r in sorted(board.prospects.values(), key=lambda r: r.rank):
        if r.status == COMMITTED:
            board.sign(r, stamp)
    for r in sorted(board.prospects.values(), key=lambda r: r.rank):
        if r.status != OPEN:
            continue
        values = _values(board, r)
        if values:
            best = max(sorted(values), key=lambda t: values[t])
            board.commit(r, board.programs[best], stamp, signed=True)
    if board.defs.rules.signing.late_fill:
        _late_fill(board, stamp)
    for r in board.prospects.values():
        if r.status == OPEN:
            r.status, r.changed = GONE, True
    for o in board.offers.values():
        if o.status == OFFERED:
            o.status, o.changed = DECLINED, True


def _late_fill(board: Board, stamp: str) -> None:
    minimum = board.defs.rules.programs.class_min
    for p in sorted(board.programs.values(), key=lambda p: (p.prestige_rank, p.key)):
        if p.is_user and not board.auto:
            continue
        short = min(minimum, p.cap(board.defs)) - p.class_count
        if short <= 0:
            continue
        low, _ = p.window(board.defs)
        needs = p.needs(board.defs)
        left = sorted((r for r in board.prospects.values()
                       if r.status == OPEN and r.rank >= low),
                      key=lambda r: (r.position not in needs, r.rank))
        for r in left[:short]:
            board.commit(r, p, stamp, signed=True)


def class_points(ratings: Iterable[float | None], sigma: float, base: float) -> float:
    """247-style class points: each signee's rating x 100 less ``base``, best first, weighted by
    a Gaussian on his place."""
    values = sorted((v for v in ratings if v is not None), reverse=True)
    return round(sum(max(0.0, v * 100 - base) * math.exp(-(n ** 2) / (2 * sigma ** 2))
                     for n, v in enumerate(values)), 2)
