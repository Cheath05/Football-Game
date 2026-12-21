"""The user's weekly practice, players' morale and teams' chemistry (docs/SEASON.md, "M6";
management.yaml's ``practice`` and ``morale``).

**Practice** happens before each of the user's games. Its focus:
- adds a few points to his coordinators' play-calling for that game (call quality, never a
  player's ability: "tactics change choices, never ability");
- gives his young players development points; every ``points_per_overall`` is an overall point
  (never past his potential), so ratings move slowly over a season;
- risks a practice injury now and then, and scales how long his in-game injuries last.

**Morale** (0-100) moves after every game for every FBS player: winning or losing, playing time
against what he expects (a player among his position's best on the team expects to start), and
his head coach's discipline; it drifts back toward ``start``. Low morale feeds the transfer
portal (M8).

**Chemistry** (0-100): the share of last season's starters who are back, set at the rollover.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from sqlalchemy import Connection, bindparam, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from cfbcoach.career.depth import read_depth
from cfbcoach.career.meta import CareerError, CareerMeta
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.sim import Coordinators
from cfbcoach.career.teams import TeamRow
from cfbcoach.core.rng import chance, derive_random, randint
from cfbcoach.defs.loader import load_world
from cfbcoach.defs.management import FocusDef, load_management
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.persistence.schema import player, player_attr, player_state, staff, team_state
from cfbcoach.world.generate import shift_to
from cfbcoach.world.leagues import college_player

PRACTICE_INJURY = "practice injury"


# --- The focus ----------------------------------------------------------------------------------


def focus_of(conn: Connection, team_id: int) -> str:
    cfg = load_management().practice
    value = conn.execute(select(team_state.c.practice)
                         .where(team_state.c.team_id == team_id)).scalar()
    return value if value in cfg.options else cfg.default


def set_focus(conn: Connection, team_id: int, focus: str) -> None:
    cfg = load_management().practice
    if focus not in cfg.options:
        raise CareerError(f"no practice focus {focus!r}: one of {', '.join(cfg.options)}")
    conn.execute(update(team_state).where(team_state.c.team_id == team_id)
                 .values(practice=focus))


def practice_view(conn: Connection, team_id: int) -> dict[str, Any]:
    """docs/SEASON.md's PracticeOut."""
    cfg = load_management().practice
    return {"focus": focus_of(conn, team_id),
            "options": [{"key": k, **o.model_dump()} for k, o in cfg.options.items()]}


def with_focus(calls: Coordinators, focus: FocusDef) -> Coordinators:
    """The coordinators' play-calling for the week's game."""
    oc, dc, st = calls
    return (max(0, min(100, oc + focus.oc)), max(0, min(100, dc + focus.dc)),
            max(0, min(100, st + focus.st)))


def practice_week(conn: Connection, meta: CareerMeta, user: TeamRow, day: str,
                  desk: NewsDesk) -> None:
    """The week's practice before the user's game on ``day``: development points for the young
    players, and maybe a practice injury."""
    cfg = load_management().practice
    focus = cfg.options[focus_of(conn, user.id)]
    rows = conn.execute(
        select(player.c.id, player.c.key, player.c.first_name, player.c.last_name,
               player.c.position, player.c.overall, player.c.potential,
               player.c.enrolled_season, player_state.c.dev_points, player_state.c.injury_weeks)
        .outerjoin(player_state, player_state.c.player_id == player.c.id)
        .where(player.c.team_id == user.id, player.c.status == "active")
        .order_by(player.c.id)).all()
    points = cfg.points_per_week * focus.development
    gains, grown = [], []
    for r in rows:
        if meta.season - int(r.enrolled_season) + 1 > cfg.young_years or (r.injury_weeks or 0):
            continue
        total = float(r.dev_points or 0.0) + points
        if total >= cfg.points_per_overall and int(r.overall) < int(r.potential):
            total -= cfg.points_per_overall
            grown.append(r)
        gains.append({"player_id": r.id, "dev_points": round(total, 3)})
    _upsert(conn, gains, "dev_points")
    _grow(conn, grown)

    rng = derive_random(meta.seed, "practice", meta.season, user.key, day)
    healthy = [r for r in rows if not (r.injury_weeks or 0)]
    if healthy and chance(rng, min(1.0, cfg.practice_injury_chance * focus.injury)):
        hurt = healthy[randint(rng, 0, len(healthy) - 1)]
        weeks = randint(rng, *cfg.practice_injury_weeks)
        _upsert(conn, [{"player_id": hurt.id, "injury": PRACTICE_INJURY,
                        "injury_weeks": weeks}], "injury", "injury_weeks")
        desk.post(day, "injury", user,
                  f"{hurt.first_name} {hurt.last_name} hurt in practice",
                  f"{user.school} {hurt.position} {hurt.first_name} {hurt.last_name} was hurt "
                  f"in practice and will miss {weeks} game{'s' if weeks != 1 else ''}.")


def _grow(conn: Connection, rows: Sequence[Any]) -> None:
    """One overall point each, the ratings moved to reach it exactly."""
    if not rows:
        return
    from cfbcoach.ratings.overall import load_overall

    model = load_overall()
    cols = [player_attr.c[k] for k in ATTRIBUTE_KEYS]
    attrs = {int(r[0]): [float(v) for v in r[1:]] for r in conn.execute(
        select(player_attr.c.player_id, *cols)
        .where(player_attr.c.player_id.in_([r.id for r in rows])))}
    overall_rows, attr_rows = [], []
    for r in rows:
        ratings = shift_to(model, r.position, attrs[int(r.id)], int(r.overall) + 1)
        overall = model.overall(r.position, ratings)
        overall_rows.append({"pid": r.id, "overall": overall,
                             "potential": max(int(r.potential), overall)})
        attr_rows.append({"pid": r.id, **dict(zip(ATTRIBUTE_KEYS, ratings, strict=True))})
    conn.execute(update(player).where(player.c.id == bindparam("pid"))
                 .values(overall=bindparam("overall"), potential=bindparam("potential")),
                 overall_rows)
    conn.execute(update(player_attr).where(player_attr.c.player_id == bindparam("pid"))
                 .values({k: bindparam(k) for k in ATTRIBUTE_KEYS}), attr_rows)


def recovered(injuries: Iterable[Mapping[str, Any]], side: str,
              focus: FocusDef) -> list[dict[str, Any]]:
    """The game's injuries, the ``side`` team's lasting as its practice focus allows."""
    out = []
    for injury in injuries:
        weeks = int(injury["weeks"])
        if injury["team"] == side and weeks > 0 and focus.recovery != 1.0:
            injury = {**injury, "weeks": max(1, round(weeks * focus.recovery))}
        out.append(dict(injury))
    return out


def _upsert(conn: Connection, rows: Sequence[Mapping[str, Any]], *columns: str) -> None:
    """Set ``columns`` of players' ``player_state`` rows, making the rows that don't exist."""
    if not rows:
        return
    stmt = sqlite_insert(player_state)
    conn.execute(stmt.on_conflict_do_update(
        index_elements=[player_state.c.player_id],
        set_={c: stmt.excluded[c] for c in columns}), [dict(r) for r in rows])


# --- Morale -------------------------------------------------------------------------------------


def _counts() -> dict[str, int]:
    return {p: n for unit in load_world().roster.lineup.values() for p, n in unit.items()}


def update_morale(conn: Connection, results: Mapping[int, bool], user_id: int, *,
                  season: int | None = None) -> None:
    """After a game day: every player of the FBS teams that played (``results``: team id ->
    won). The user's starters come from his depth chart, the AI's by overall. With ``season``,
    stars paid below their worth lose morale too (money.yaml's ``revenue_share``)."""
    if not results:
        return
    from cfbcoach.defs.money import load_money
    from cfbcoach.money.pay import pay_of, worth

    rs = load_money().revenue_share
    cfg = load_management().morale
    counts = _counts()
    teams = sorted(results)
    discipline = {int(t): int(d) for t, d in conn.execute(
        select(staff.c.team_id, staff.c.discipline).where(
            staff.c.team_id.in_(teams), staff.c.role == "HC", staff.c.status == "active"))}
    rows = conn.execute(
        select(player.c.id, player.c.team_id, player.c.position, player.c.overall,
               player_state.c.morale, player_state.c.injury_weeks)
        .outerjoin(player_state, player_state.c.player_id == player.c.id)
        .where(player.c.team_id.in_(teams), player.c.status == "active")
        .order_by(player.c.id)).all()
    by_spot: dict[tuple[int, str], list[Any]] = defaultdict(list)
    for r in rows:
        by_spot[(int(r.team_id), r.position)].append(r)
    pay = pay_of(conn, season, teams) if season is not None else None
    chart = read_depth(conn, user_id) if user_id in results else {}
    hurt = {r.id for r in rows if r.injury_weeks}
    user_starting = {i for position, ids in chart.items()
                     for i in [i for i in ids if i not in hurt][:counts.get(position, 0)]}
    out = []
    worths: dict[tuple[str, int], float] = {}  # worth by position and overall, worked out once
    for (tid, position), group in sorted(by_spot.items()):
        n = counts.get(position, 0)
        best = {r.id for r in sorted(group, key=lambda r: (-int(r.overall), r.id))[:n]}
        healthy = [r for r in group if not (r.injury_weeks or 0)]
        if tid == user_id and chart:
            starting = user_starting
        else:
            starting = {r.id for r in sorted(healthy, key=lambda r: (-int(r.overall), r.id))[:n]}
        swing = cfg.win if results[tid] else cfg.loss
        swing += cfg.coach_per_point * (discipline.get(tid, 60) - 60)
        for r in group:
            value = float(r.morale if r.morale is not None else cfg.start) + swing
            if r.id in starting:
                value += cfg.starter
            elif r.id in best and not (r.injury_weeks or 0):
                value += cfg.benched
            if pay is not None:
                spot = (r.position, int(r.overall))
                if spot not in worths:
                    worths[spot] = worth(r.position, int(r.overall), rs)
                w = worths[spot]
                paid = pay.get(int(r.id), 0)
                if w >= rs.stars and paid < rs.underpaid * w:
                    value -= rs.morale_per_week * (1 - paid / w)
            value += cfg.drift * (cfg.start - value)
            morale = max(0, min(100, round(value)))
            if morale != r.morale:  # only what changed is written
                out.append({"player_id": r.id, "morale": morale})
    _upsert(conn, out, "morale")


# --- Chemistry ----------------------------------------------------------------------------------


def starters(conn: Connection) -> dict[int, set[int]]:
    """Every FBS team's starters by overall (roster.yaml's lineup counts)."""
    counts = _counts()
    by_spot: dict[tuple[int, str], list[tuple[int, int]]] = defaultdict(list)
    for pid, tid, position, overall in conn.execute(
            select(player.c.id, player.c.team_id, player.c.position, player.c.overall)
            .where(player.c.status == "active", player.c.team_id.is_not(None), college_player())):
        by_spot[(int(tid), position)].append((-int(overall), int(pid)))
    out: dict[int, set[int]] = defaultdict(set)
    for (tid, position), group in by_spot.items():
        out[tid].update(pid for _, pid in sorted(group)[:counts.get(position, 0)])
    return dict(out)


def set_chemistry(conn: Connection, before: Mapping[int, set[int]]) -> None:
    """Each staffed team's chemistry: the share of ``before``'s starters still on it."""
    still: dict[int, int] = {int(r.id): int(r.team_id) for r in conn.execute(
        select(player.c.id, player.c.team_id).where(player.c.status == "active",
                                                    player.c.team_id.is_not(None),
                                                    college_player()))}
    rows = []
    for tid, ids in sorted(before.items()):
        if ids:
            back = sum(1 for i in ids if still.get(i) == tid)
            rows.append({"tid": tid, "chemistry": round(100 * back / len(ids))})
    if rows:
        conn.execute(update(team_state).where(team_state.c.team_id == bindparam("tid"))
                     .values(chemistry=bindparam("chemistry")), rows)
