"""The FBS programs as recruiting sees them during a season: where they are, their prestige and its
rank, staff, scheme, winning, conference, pipelines, next season's returning players by position,
and the class so far; and from those what each wants (a class of a target size, by position) and
which prospects it can hope to land (a window of national ranks by its prestige rank)."""

from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, and_, func, inspect, select

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.loader import load_world
from cfbcoach.defs.management import load_management
from cfbcoach.defs.recruiting import RecruitingDefs
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.persistence.schema import (
    conference,
    facility,
    finance,
    game,
    membership,
    player,
    staff,
    team,
    team_scheme,
    team_season,
)
from cfbcoach.world.generate import load_generation
from cfbcoach.world.leagues import college_player


@dataclass
class Program:
    id: int
    key: str
    school: str
    prestige: int
    prestige_rank: int  # 1 = the FBS's highest
    state: str
    region: str
    latitude: float
    longitude: float
    tier: str  # P4, G6 or IND
    conference_prestige: float  # its conference's average
    capacity: int | None
    offense: str | None
    defense: str | None
    head_coach: float  # the head coach's mean rating
    coach_development: dict[str, float]  # position -> his position coach's development
    coach_recruiting: dict[str, float]  # position -> his position coach's recruiting
    staff_skill: float  # hours and effect: 1 at a staff of 60s
    last_pct: float | None  # last season's win percentage
    wins: int  # this season so far
    games: int
    pipeline: Counter[str]  # players on the roster from each state
    returning: dict[str, list[int]]  # position -> next season's returning overalls, sorted
    returning_count: int
    class_overalls: dict[str, list[int]] = field(default_factory=lambda: defaultdict(list))
    class_count: int = 0
    is_user: bool = False
    max_players: int = 105  # roster.yaml's
    # The user's roster plan (career/rosterplan.py): next season's players counted on by
    # position before the class (likely departures out, transfers in), and the starting places
    # it fills from the portal.
    planned: dict[str, int] | None = None
    reserved: dict[str, int] = field(default_factory=dict)
    facilities: float | None = None  # M8: the mean facility level (1-10)
    collective: float | None = None  # M8: the NIL collective against the FBS's biggest (0-1)

    @property
    def signature(self) -> tuple[object, ...]:
        """What the season-long factors read of the program (prestige, coaches, scheme,
        conference, money), so a change makes them be worked out again."""
        return (self.prestige, self.head_coach, self.offense, self.defense, self.tier,
                self.conference_prestige, self.capacity, self.facilities, self.collective,
                self.latitude, self.longitude)

    def cap(self, defs: RecruitingDefs) -> int:
        """Signees this class at most: the class cap, and never past the roster maximum."""
        room = self.max_players - self.returning_count
        return max(0, min(defs.rules.programs.class_cap, room))

    def target(self, defs: RecruitingDefs) -> int:
        """The class an AI program recruits toward."""
        p = defs.rules.programs
        have = sum(self.planned.values()) if self.planned is not None else self.returning_count
        wanted = p.target_roster - have
        return max(0, min(self.cap(defs), max(p.class_min, wanted)))

    def needs(self, defs: RecruitingDefs) -> dict[str, int]:
        """Places still wanted at each position: toward the ideal roster (the typical roster's
        shape at the target size, at least each position's floor); any left of the target class
        spread by that shape."""
        ideal = ideal_roster(defs.rules.programs.target_roster)
        left = self.target(defs) - self.class_count
        if left <= 0:
            return {}
        before = self.planned if self.planned is not None else {
            p: len(v) for p, v in self.returning.items()}
        have = {p: before.get(p, 0) + self.reserved.get(p, 0) + len(self.class_overalls.get(p, ()))
                for p in POSITION_KEYS}
        need = {p: max(0, ideal[p] - have[p]) for p in POSITION_KEYS}
        total = sum(need.values())
        if total > left:  # the furthest short first
            out: Counter[str] = Counter()
            for _ in range(left):
                p = max(POSITION_KEYS, key=lambda k: (need[k] - out[k] * 1.0) / max(1, ideal[k]))
                out[p] += 1
            return {p: n for p, n in out.items() if n}
        extra = left - total
        for _ in range(extra):  # beyond the needs: by the shape
            p = max(POSITION_KEYS, key=lambda k: ideal[k] - have[k] - need[k] + 0.001 * ideal[k])
            need[p] += 1
        return {p: n for p, n in need.items() if n}

    def window(self, defs: RecruitingDefs) -> tuple[int, int]:
        """The national ranks it recruits among."""
        w = defs.rules.programs.window
        typical = self.prestige_rank * w.per_rank
        low = max(1, int((typical - w.low_offset) * w.low_factor))
        return low, int(typical * w.high_factor + w.high_plus)


def fetch(conn: Connection, sql: str, params: tuple[Any, ...] = ()) -> Sequence[Any]:
    """Every row of a read, straight from the database driver: recruiting reads thousands of
    rows a week, and fetching them one by one through SQLAlchemy costs more than the work."""
    cursor = conn.connection.cursor()
    try:
        cursor.execute(sql, params)
        return cursor.fetchall()
    finally:
        cursor.close()


def ideal_roster(size: int) -> dict[str, int]:
    """The typical roster's shape (generation.yaml) at ``size`` players, each position at least
    its floor (roster.yaml), one long snapper."""
    return dict(_ideal(size, config_dir()))


@cache
def _ideal(size: int, _root: Path) -> tuple[tuple[str, int], ...]:
    shape = load_generation().roster_shape
    floor = load_world().roster.floor
    total = sum(shape.values()) + 1
    return tuple((p, max(floor[p], 1 if p == "LS" else round(shape.get(p, 0) * size / total)))
                 for p in POSITION_KEYS)


def starters() -> dict[str, int]:
    """Starters a team has at each position (the team rating's lineup; a fullback and long
    snapper besides)."""
    out = {p: 1 for p in POSITION_KEYS}
    for unit in load_world().roster.lineup.values():
        out.update(unit)
    return out


def position_coach_role() -> dict[str, str]:
    """Each position's coach (management.yaml's groups)."""
    return {p: role for role, positions in load_management().staff.groups.items()
            for p in positions}


def load_programs(conn: Connection, defs: RecruitingDefs, season: int, user_key: str
                  ) -> dict[int, Program]:
    """Every FBS program, for ``season``'s recruiting (the class enrolling at season + 1)."""
    a = defs.rules.actions.staff
    rows = conn.execute(
        select(team.c.id, team.c.key, team.c.school, team.c.prestige, team.c.state,
               team.c.latitude, team.c.longitude, team.c.capacity, conference.c.key.label("conf"),
               conference.c.tier)
        .join(membership, and_(membership.c.team_id == team.c.id, membership.c.season == season))
        .join(conference, conference.c.id == membership.c.conference_id)
        .where(team.c.level == "FBS").order_by(team.c.key)).all()
    conf_prestige: dict[str, list[int]] = defaultdict(list)
    for r in rows:
        conf_prestige[r.conf].append(int(r.prestige))
    ranked = sorted(rows, key=lambda r: (-int(r.prestige), r.key))
    rank = {r.id: n for n, r in enumerate(ranked, start=1)}
    schemes = {int(r.team_id): (r.offense, r.defense) for r in conn.execute(select(team_scheme))}
    coach_of = position_coach_role()
    by_team: dict[int, dict[str, tuple[float, float, float]]] = defaultdict(dict)
    for s in conn.execute(select(staff.c.team_id, staff.c.role, staff.c.play_calling,
                                 staff.c.development, staff.c.recruiting, staff.c.discipline)
                          .where(staff.c.team_id.is_not(None), staff.c.status == "active")):
        mean = (s.play_calling + s.development + s.recruiting + s.discipline) / 4
        by_team[int(s.team_id)][s.role] = (float(mean), float(s.development),
                                          float(s.recruiting))
    last = {int(r.team_id): r.wins / max(1, r.wins + r.losses) for r in conn.execute(
        select(team_season.c.team_id, team_season.c.wins, team_season.c.losses)
        .where(team_season.c.season == season - 1))}
    wins: Counter[int] = Counter()
    games: Counter[int] = Counter()
    for g in conn.execute(select(game.c.home_id, game.c.away_id, game.c.home_score,
                                 game.c.away_score)
                          .where(game.c.season == season, game.c.status == "final")):
        for tid, won in ((g.home_id, g.home_score > g.away_score),
                         (g.away_id, g.away_score > g.home_score)):
            games[int(tid)] += 1
            wins[int(tid)] += bool(won)
    pipeline: dict[int, Counter[str]] = defaultdict(Counter)
    returning: dict[int, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for tid, home_state, position, overall, last_season in fetch(
            conn, "SELECT team_id, home_state, position, overall, last_season FROM player "
            "WHERE status = 'active' AND team_id IS NOT NULL"):
        if home_state:
            pipeline[tid][home_state] += 1
        if last_season > season:
            returning[tid][position].append(overall)
    levels, nil = _money(conn, season)
    out: dict[int, Program] = {}
    for r in rows:
        tid = int(r.id)
        coaches = by_team.get(tid, {})
        hc = coaches.get("HC", (50.0, 50.0, 60.0))
        rc = coaches.get("RC", (50.0, 50.0, 60.0))
        skill = 1 + a.per_point * (a.rc_share * (rc[2] - 60) + a.hc_share * (hc[2] - 60))
        back = returning.get(tid, {})
        for values in back.values():
            values.sort()
        state = r.state
        offense, defense = schemes.get(tid, (None, None))
        out[tid] = Program(
            id=tid, key=r.key, school=r.school, prestige=int(r.prestige), prestige_rank=rank[tid],
            state=state, region=defs.states[state].region if state in defs.states else "",
            latitude=float(r.latitude), longitude=float(r.longitude), tier=r.tier,
            conference_prestige=sum(conf_prestige[r.conf]) / len(conf_prestige[r.conf]),
            capacity=r.capacity, offense=offense, defense=defense, head_coach=hc[0],
            coach_development={p: coaches.get(role, (50.0, 50.0, 60.0))[1]
                               for p, role in coach_of.items()},
            coach_recruiting={p: coaches.get(role, (50.0, 50.0, 60.0))[2]
                              for p, role in coach_of.items()},
            staff_skill=max(0.5, skill), last_pct=last.get(tid), wins=wins[tid],
            games=games[tid], pipeline=pipeline.get(tid, Counter()),
            returning={p: list(v) for p, v in back.items()},
            returning_count=sum(len(v) for v in back.values()), is_user=r.key == user_key,
            max_players=load_world().roster.max_players, facilities=levels.get(tid),
            collective=nil.get(tid))
    return out


def _money(conn: Connection, season: int) -> tuple[dict[int, float], dict[int, float]]:
    """M8's facilities (each program's mean level) and NIL collectives (against the biggest);
    empty in a career without money."""
    if not inspect(conn).has_table("facility"):
        return {}, {}
    levels: dict[int, list[int]] = defaultdict(list)
    for tid, level in conn.execute(select(facility.c.team_id, facility.c.level)):
        levels[int(tid)].append(int(level))
    pools = {int(tid): int(pool) for tid, pool in conn.execute(
        select(finance.c.team_id, finance.c.nil_collective).where(finance.c.season == season))}
    top = max(pools.values(), default=0)
    return ({t: sum(v) / len(v) for t, v in levels.items()},
            {t: v / top for t, v in pools.items()} if top > 0 else {})


def home_results(conn: Connection, season: int, start: str, end: str
                 ) -> dict[int, tuple[int, int, int]]:
    """FBS teams' home games played from ``start`` to ``end`` (ISO dates, both included): team
    id -> (game id, its points, the opponent's). Neutral sites aren't home games."""
    out: dict[int, tuple[int, int, int]] = {}
    for g in conn.execute(select(game.c.id, game.c.home_id, game.c.home_score, game.c.away_score)
                          .where(game.c.season == season, game.c.status == "final",
                                 game.c.neutral.is_(False), game.c.date >= start,
                                 game.c.date <= end).order_by(game.c.date, game.c.id)):
        out[int(g.home_id)] = (int(g.id), int(g.home_score), int(g.away_score))
    return out


def user_home_games(conn: Connection, season: int, team_id: int, after: str,
                    before: str) -> list[tuple[int, str, int]]:
    """The user's scheduled home games from ``after`` to ``before``: (game id, date, opponent)."""
    return [(int(g.id), str(g.date), int(g.away_id)) for g in conn.execute(
        select(game.c.id, game.c.date, game.c.away_id).where(
            game.c.season == season, game.c.home_id == team_id, game.c.neutral.is_(False),
            game.c.status == "scheduled", game.c.date >= after, game.c.date <= before)
        .order_by(game.c.date))]


def result_factor(defs: RecruitingDefs, ours: int | None, theirs: int | None) -> float:
    """How a game sways a visitor: a big win most, a big loss least."""
    r = defs.rules.visits.results
    if ours is None or theirs is None:
        return r.no_game
    margin = ours - theirs
    if margin >= r.big_margin:
        return r.big_win
    if margin > 0:
        return r.win
    return r.big_loss if -margin >= r.big_margin else r.loss


def roster_counts(conn: Connection) -> dict[int, int]:
    """Active players on each team now."""
    return {int(t): int(n) for t, n in conn.execute(
        select(player.c.team_id, func.count()).where(
            player.c.status == "active", player.c.team_id.is_not(None), college_player())
        .group_by(player.c.team_id))}

