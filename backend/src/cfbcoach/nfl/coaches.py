"""The user's coordinators in the NFL (docs/NFL.md, N4a): the offensive, defensive and special teams
coordinators of his club, and the coaches looking for that work.

They are ``staff`` rows of status "nfl", which is how college football's staffs, carousel and pay
(status "active") never see them; a coach out of a job has no team. The game knows no coaches of the
AI's clubs, whose play-calling is the engine's standard. Ratings, favourite playbooks and pay are
made as a college program of coach.yaml's ``staff.level`` would hire (career/staff.py's
``make_coach``).

A coordinator's play-calling sets how well the plays are chosen, never how well they are played."""

from typing import Any

from sqlalchemy import Connection, func, select, update

from cfbcoach.career.meta import CareerError, CareerMeta
from cfbcoach.career.sim import Coordinators, Simulator
from cfbcoach.career.staff import Books, book_lists, coach_out, make_coach
from cfbcoach.core.rng import chance, derive_random, randint
from cfbcoach.defs.management import load_management
from cfbcoach.defs.nfl_coach import load_nfl_coach
from cfbcoach.persistence.schema import staff, staff_history, team, team_state

STATUS = "nfl"
ROLES = ("OC", "DC", "STC")


def _books(conn: Connection, meta: CareerMeta, sim: Simulator) -> Books:
    return book_lists(sim.playbook_scores(conn, [meta.team], season=meta.season))


def _rows(conn: Connection, club: int | None) -> list[Any]:
    at = staff.c.team_id.is_(None) if club is None else staff.c.team_id == club
    return list(conn.execute(select(staff).where(at, staff.c.status == STATUS)
                             .order_by(staff.c.id)))


def start(conn: Connection, meta: CareerMeta, club: int, sim: Simulator) -> None:
    """The user's first staff at ``club``, and the pool of coaches looking for work."""
    cfg, books = load_nfl_coach().staff, _books(conn, meta, sim)
    have = {r.role for r in _rows(conn, club)}
    rows = [make_coach(meta.seed, f"nfl-staff-{meta.season}-{meta.team}-{role.lower()}", role,
                       cfg.level, books, team_id=club) for role in ROLES if role not in have]
    if rows:
        conn.execute(staff.insert(), [r | {"status": STATUS} for r in rows if not conn.execute(
            select(staff.c.id).where(staff.c.key == r["key"])).first()])
    top_up(conn, meta, books)


def top_up(conn: Connection, meta: CareerMeta, books: Books) -> None:
    """The pool, filled back up for the season."""
    cfg = load_nfl_coach().staff
    short = cfg.free_agents - len(_rows(conn, None))
    n = 0
    fresh: list[dict[str, Any]] = []
    while len(fresh) < short:
        key = f"nfl-staff-{meta.season}-fa-{n:03d}"
        n += 1
        if conn.execute(select(staff.c.id).where(staff.c.key == key)).first() is None:
            fresh.append(make_coach(meta.seed, key, ROLES[n % len(ROLES)], cfg.level, books,
                                    team_id=None) | {"status": STATUS})
    if fresh:
        conn.execute(staff.insert(), fresh)


def leave(conn: Connection, club: int) -> None:
    """The user's staff goes with him: back to the pool."""
    conn.execute(update(staff).where(staff.c.team_id == club, staff.c.status == STATUS)
                 .values(team_id=None))


def calls(conn: Connection, club: int) -> Coordinators:
    """(OC, DC, special teams) play-calling, an empty job's ``vacant_rating``."""
    vacant = load_management().staff.vacant_rating
    by_role = {r.role: int(r.play_calling) for r in _rows(conn, club)}
    return (by_role.get("OC", vacant), by_role.get("DC", vacant), by_role.get("STC", vacant))


def by_role(conn: Connection, club: int) -> dict[str, Any]:
    return {r.role: r for r in _rows(conn, club)}


def _budget(conn: Connection, club: int) -> tuple[int, int]:
    """(the budget, what the staff costs)."""
    budget = conn.execute(select(team_state.c.staff_budget)
                          .where(team_state.c.team_id == club)).scalar() or 0
    paid = conn.execute(select(func.sum(staff.c.salary)).where(
        staff.c.team_id == club, staff.c.status == STATUS)).scalar() or 0
    return int(budget), int(paid)


def staff_view(conn: Connection, club: int) -> dict[str, Any]:
    """docs/SEASON.md's StaffOut with the club's three jobs."""
    roles = load_management().staff.roles
    here = by_role(conn, club)
    budget, paid = _budget(conn, club)
    return {"budget": budget, "payroll": paid, "room": budget - paid,
            "coaches": [{"role": r, "role_name": roles[r].name,
                         "coach": coach_out(here[r]) if r in here else None} for r in ROLES]}


def candidates(conn: Connection, role: str) -> list[dict[str, Any]]:
    if role not in ROLES:
        raise CareerError(f"no staff role {role!r} to hire for")
    rows = [r for r in _rows(conn, None) if r.role == role]
    return [coach_out(r) for r in sorted(rows, key=lambda r: (-int(r.play_calling), r.id))]


def _history(conn: Connection, meta: CareerMeta, r: Any, club: int, event: str,
             note: str | None = None) -> None:
    conn.execute(staff_history.insert(), [{"staff_id": r.id, "season": meta.season,
                                           "team_id": club, "role": r.role, "event": event,
                                           "note": note}])


def hire(conn: Connection, meta: CareerMeta, club: int, staff_id: int) -> dict[str, Any]:
    from cfbcoach.nfl.club import post

    r = conn.execute(select(staff).where(staff.c.id == staff_id,
                                         staff.c.status == STATUS)).first()
    if r is None:
        raise CareerError(f"no coach {staff_id}")
    name = f"{r.first_name} {r.last_name}"
    if r.team_id is not None:
        raise CareerError(f"{name} isn't a free agent")
    if r.role in by_role(conn, club):
        raise CareerError(f"your {r.role} job isn't open: fire him first")
    budget, paid = _budget(conn, club)
    if r.salary > budget - paid:
        raise CareerError(f"his salary (${r.salary // 100:,}) is more than the budget's room "
                          f"(${max(0, budget - paid) // 100:,})")
    conn.execute(update(staff).where(staff.c.id == staff_id).values(team_id=club))
    _history(conn, meta, r, club, "hired")
    role = load_management().staff.roles[r.role].name.lower()
    post(conn, meta, club, meta.game_date, f"{name} is your new {role}",
         f"You hire {name} as {role}.")
    return coach_out(conn.execute(select(staff).where(staff.c.id == staff_id)).one(),
                     team_key=meta.team)


def fire(conn: Connection, meta: CareerMeta, club: int, staff_id: int) -> None:
    from cfbcoach.nfl.club import post

    r = conn.execute(select(staff).where(staff.c.id == staff_id, staff.c.team_id == club,
                                         staff.c.status == STATUS)).first()
    if r is None:
        raise CareerError(f"coach {staff_id} isn't on your staff")
    conn.execute(update(staff).where(staff.c.id == staff_id).values(team_id=None))
    _history(conn, meta, r, club, "fired")
    role = load_management().staff.roles[r.role].name.lower()
    post(conn, meta, club, meta.game_date, f"You fire {r.first_name} {r.last_name}",
         f"{r.first_name} {r.last_name} is out as {role}. Hire a new one on the Staff page.")


def after_season(conn: Connection, meta: CareerMeta, club: int | None, sim: Simulator) -> None:
    """Once the user's NFL season is over: everyone is a year older, the best may leave to be
    head coaches, contracts run on, the oldest retire and the pool is filled up."""
    from cfbcoach.nfl.club import post

    cfg = load_nfl_coach().staff
    car, roles = load_management().staff.carousel, load_management().staff.roles
    conn.execute(update(staff).where(staff.c.status == STATUS).values(age=staff.c.age + 1))
    for r in _rows(conn, None):
        if r.age >= car.pool_retire_age:
            conn.execute(update(staff).where(staff.c.id == r.id).values(status="retired"))
    if club is not None:
        for r in _rows(conn, club):
            _history(conn, meta, r, club, "coached")
            rng = derive_random(meta.seed, "nfl-staff-leaves", r.key, meta.season)
            old = r.age >= car.retire_age and chance(rng, car.retire_chance)
            hired = int(r.play_calling) >= cfg.leave_rating and chance(rng, cfg.leave_chance)
            if not old and not hired:
                years = int(r.contract_years) - 1
                conn.execute(update(staff).where(staff.c.id == r.id).values(
                    contract_years=years if years > 0 else randint(
                        rng, *load_management().staff.contract_years)))
                continue
            conn.execute(update(staff).where(staff.c.id == r.id).values(team_id=None,
                                                                        status="retired"))
            role = roles[r.role].name.lower()
            name = f"{r.first_name} {r.last_name}"
            _history(conn, meta, r, club, "retired" if old else "left",
                     None if old else "hired as a head coach")
            post(conn, meta, club, meta.game_date,
                 f"{name} retires" if old else f"{name} leaves to be a head coach",
                 f"Your {role} is gone. Hire a new one on the Staff page.")
    club_key = conn.execute(select(team.c.key).where(team.c.key == meta.team)).scalar()
    if club_key is not None:
        top_up(conn, meta.model_copy(update={"season": meta.season + 1}),
               _books(conn, meta, sim))
