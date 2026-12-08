"""Coaching staffs (docs/SEASON.md, "M6: staff"): every FBS team's head coach (the user, or the
AI's), coordinators, position coaches, recruiting coordinator and strength coach, and a pool of
free agents; data/config/management.yaml's ``staff``.

- A new career gets a full staff for every FBS team, rated by the program's prestige, and a
  free-agent pool. A team's staff budget is what its assistants cost, plus a margin.
- The coordinators' play-calling feeds the engine (TeamInput's ``oc``, ``dc`` and ``st``; an
  empty job plays at ``vacant_rating``); position coaches and the strength coach feed players'
  development at the rollover.
- **The carousel** (the day after selection day, before the portal): coaches age; old ones
  retire; AI head coaches with losing seasons can be fired; good coordinators and position
  coaches get poached by bigger programs; open head jobs go to top coordinators or free agents;
  AI teams fill every other opening from the pool. The user's team is never filled for him:
  its openings, and any of its coaches who leave, are in the news.
- The user hires free agents into his open jobs, within his budget, and fires his assistants.
- AI teams choose the playbooks that fit their rosters, leaning to their coordinators' favourite
  ones, and choose again when a coordinator changes.

Every draw comes from a stream keyed by the coach's key (or the team's) and the season.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from sqlalchemy import Connection, bindparam, func, select, update

from cfbcoach.career.meta import CareerError, CareerMeta
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.sim import Coordinators, Simulator
from cfbcoach.career.teams import TeamRow, Teams
from cfbcoach.core.rng import chance, derive_random, normal, randint
from cfbcoach.defs.management import ROLES, StaffDef, load_management
from cfbcoach.persistence.schema import (
    staff,
    staff_history,
    team,
    team_scheme,
    team_season,
    team_state,
)
from cfbcoach.world.generate import load_names

SKILLS = ("play_calling", "development", "recruiting", "discipline")
COORDINATORS = ("OC", "DC", "STC")
SALARY_STEP = 1_000_000  # salaries are rounded to $10,000 (in cents)
Books = tuple[Sequence[str], Sequence[str]]  # the offensive and defensive playbook keys


# --- Making coaches -----------------------------------------------------------------------------


def salary_for(cfg: StaffDef, role: str, rating: int) -> int:
    """What a coach of ``role`` asks for, from his role's skill rating: the role's range, steeper
    toward the top (cents a year)."""
    lo, hi = cfg.roles[role].salary
    bottom, top = cfg.salary_curve
    q = max(0.0, min(1.0, (rating - bottom) / (top - bottom)))
    return round((lo + (hi - lo) * q * q) / SALARY_STEP) * SALARY_STEP


def skill_of(cfg: StaffDef, row: Any) -> int:
    """A coach's rating in his role's own skill."""
    value: int = getattr(row, cfg.roles[row.role].skill) if not isinstance(row, dict) \
        else row[cfg.roles[row["role"]].skill]
    return int(value)


def make_coach(seed: int, key: str, role: str, prestige: float, books: Books, *,
               team_id: int | None, offense: str | None = None,
               defense: str | None = None) -> dict[str, Any]:
    """A new coach's row (no id): ratings around his program's level, his role's skill higher;
    favourite playbooks ``offense``/``defense`` or drawn."""
    cfg = load_management().staff
    names = load_names()
    r = cfg.ratings
    rng = derive_random(seed, "staff", key)
    first = names.first[randint(rng, 0, len(names.first) - 1)]
    last = names.last[randint(rng, 0, len(names.last) - 1)]
    mean = r.base + r.per_prestige * prestige
    skill = cfg.roles[role].skill
    ratings = {s: max(r.low, min(r.high, round(normal(rng, mean + (r.skill_boost if s == skill
                                                                    else 0.0), r.sd))))
               for s in SKILLS}
    drawn_offense = books[0][randint(rng, 0, len(books[0]) - 1)] if books[0] else None
    drawn_defense = books[1][randint(rng, 0, len(books[1]) - 1)] if books[1] else None
    age = randint(rng, *cfg.age)
    years = randint(rng, *cfg.contract_years)
    return {"key": key, "first_name": first, "last_name": last, "team_id": team_id, "role": role,
            "is_user": False, **ratings, "offense": offense or drawn_offense,
            "defense": defense or drawn_defense, "age": age,
            "salary": salary_for(cfg, role, ratings[skill]), "contract_years": years,
            "status": "active"}


def book_lists(scores: Mapping[str, tuple[Mapping[str, float], Mapping[str, float]]]) -> Books:
    """The offensive and defensive playbooks the fit scores cover, sorted."""
    offense = sorted({b for o, _ in scores.values() for b in o})
    defense = sorted({b for _, d in scores.values() for b in d})
    return offense, defense


def generate_staffs(conn: Connection, meta: CareerMeta, teams: Teams, books: Books,
                    schemes: Mapping[str, tuple[str, str]]) -> None:
    """A new career's staffs: every FBS team's fourteen coaches (the user as his team's head
    coach), the free-agent pool and every FBS team's ``team_state``."""
    cfg = load_management().staff
    m = load_management()
    rows: list[dict[str, Any]] = []
    fbs = sorted((t for t in teams.by_key.values() if t.level == "FBS"), key=lambda t: t.key)
    for t in fbs:
        offense, defense = schemes.get(t.key, (None, None))
        for role in ROLES:
            row = make_coach(meta.seed, f"staff-{meta.season}-{t.key}-{role.lower()}", role,
                             t.prestige, books, team_id=t.id,
                             offense=offense if role in ("HC", "OC") else None,
                             defense=defense if role in ("HC", "DC") else None)
            if role == "HC" and t.key == meta.team:
                first, _, last = meta.coach.partition(" ")
                row.update(first_name=first, last_name=last or first, is_user=True,
                           **dict.fromkeys(SKILLS, cfg.user_head_coach))
                row["salary"] = salary_for(cfg, "HC", cfg.user_head_coach)
            rows.append(row)
    rows.extend(_free_agents(meta.seed, meta.season, cfg.free_agents, books))
    conn.execute(staff.insert(), rows)
    payroll = _payrolls(conn)
    conn.execute(team_state.insert(), [
        {"team_id": t.id, "staff_budget": _budget(cfg, payroll.get(t.id, 0)),
         "chemistry": m.morale.chemistry_new,
         "practice": m.practice.default if t.key == meta.team else None} for t in fbs])


def _free_agents(seed: int, season: int, count: int, books: Books,
                 start: int = 0) -> list[dict[str, Any]]:
    prestige = load_management().staff.free_agent_prestige
    return [make_coach(seed, f"staff-{season}-fa-{n:03d}", ROLES[n % len(ROLES)], prestige,
                       books, team_id=None) for n in range(start, start + count)]


def _budget(cfg: StaffDef, payroll: int) -> int:
    return round(payroll * (1 + cfg.budget_margin) / SALARY_STEP) * SALARY_STEP


def _payrolls(conn: Connection) -> dict[int, int]:
    """Each team's assistants' salaries (the head coach's isn't in the staff budget)."""
    return {int(tid): int(total) for tid, total in conn.execute(
        select(staff.c.team_id, func.sum(staff.c.salary)).where(
            staff.c.team_id.is_not(None), staff.c.status == "active", staff.c.role != "HC")
        .group_by(staff.c.team_id))}


# --- What staffs do -----------------------------------------------------------------------------


def coordinators(conn: Connection, keys: Iterable[str]) -> dict[str, Coordinators]:
    """The engine's coordinator ratings for teams ``keys`` that have a staff: (OC, DC, special
    teams) play-calling, ``vacant_rating`` for an empty job. Teams without a staff (FCS) are
    left out, so the engine's default applies."""
    cfg = load_management().staff
    wanted = sorted(set(keys))
    ids = {int(r.id): r.key for r in conn.execute(
        select(team.c.id, team.c.key).where(team.c.key.in_(wanted)))}
    staffed: set[int] = set(conn.execute(select(team_state.c.team_id).where(
        team_state.c.team_id.in_(list(ids)))).scalars())
    calls: dict[int, dict[str, int]] = defaultdict(dict)
    for tid, role, rating in conn.execute(
            select(staff.c.team_id, staff.c.role, staff.c.play_calling).where(
                staff.c.team_id.in_(list(staffed)), staff.c.role.in_(COORDINATORS),
                staff.c.status == "active")):
        calls[int(tid)][role] = int(rating)
    v = cfg.vacant_rating
    return {ids[tid]: (calls[tid].get("OC", v), calls[tid].get("DC", v), calls[tid].get("STC", v))
            for tid in sorted(staffed)}


def development_boosts(conn: Connection) -> dict[int, dict[str, float]]:
    """Each staffed team's growth multiplier by position: its position coach's development above
    60, and the strength coach's for everyone (management.yaml)."""
    cfg = load_management().staff
    ratings: dict[int, dict[str, int]] = defaultdict(dict)
    for tid, role, dev in conn.execute(select(staff.c.team_id, staff.c.role, staff.c.development)
                                       .where(staff.c.team_id.is_not(None),
                                              staff.c.status == "active")):
        ratings[int(tid)][role] = int(dev)
    out: dict[int, dict[str, float]] = {}
    for tid, by_role in ratings.items():
        strength = cfg.strength_per_point * (by_role.get("SC", 60) - 60)
        boosts: dict[str, float] = {}
        for role, positions in cfg.groups.items():
            coach = cfg.development_per_point * (by_role.get(role, 50) - 60)
            for position in positions:
                boosts[position] = max(0.0, 1.0 + coach + strength)
        out[tid] = boosts
    return out


def choose_schemes(conn: Connection, sim: Simulator, keys: Sequence[str], *, season: int,
                   scores: Mapping[str, tuple[Mapping[str, float], Mapping[str, float]]]
                   | None = None) -> None:
    """Teams ``keys`` pick the playbooks that fit their rosters best, a coordinator's favourite
    counting ``scheme_preference`` more (the head coach's, with no coordinator). A team's game
    plan is kept."""
    if not keys:
        return
    cfg = load_management().staff
    if scores is None:
        scores = sim.playbook_scores(conn, keys, season=season)
    ids = {r.key: int(r.id) for r in conn.execute(select(team.c.id, team.c.key)
                                                  .where(team.c.key.in_(list(keys))))}
    likes: dict[int, dict[str, Any]] = defaultdict(dict)
    for r in conn.execute(select(staff.c.team_id, staff.c.role, staff.c.offense, staff.c.defense)
                          .where(staff.c.team_id.in_(list(ids.values())),
                                 staff.c.role.in_(("HC", "OC", "DC")),
                                 staff.c.status == "active")):
        likes[int(r.team_id)][r.role] = r
    plans = {int(r.team_id): r.plan for r in conn.execute(select(team_scheme))}
    for key in sorted(keys):
        tid = ids[key]
        offense_fit, defense_fit = scores[key]
        coach = likes[tid]
        oc = coach.get("OC") or coach.get("HC")
        dc = coach.get("DC") or coach.get("HC")

        def pick(fits: Mapping[str, float], liked: str | None) -> str:
            return max(sorted(fits), key=lambda b: fits[b] + (cfg.scheme_preference
                                                              if b == liked else 0.0))

        offense = pick(offense_fit, oc.offense if oc is not None else None)
        defense = pick(defense_fit, dc.defense if dc is not None else None)
        conn.execute(team_scheme.delete().where(team_scheme.c.team_id == tid))
        conn.execute(team_scheme.insert(), [{"team_id": tid, "offense": offense,
                                             "defense": defense, "plan": plans.get(tid, "{}")}])


# --- The user's staff -------------------------------------------------------------------------


def coach_out(row: Any, *, team_key: str | None = None) -> dict[str, Any]:
    """docs/SEASON.md's Coach."""
    cfg = load_management().staff
    return {"id": row.id, "first_name": row.first_name, "last_name": row.last_name,
            "role": row.role, "role_name": cfg.roles[row.role].name, "is_user": bool(row.is_user),
            "team": team_key, **{s: int(getattr(row, s)) for s in SKILLS},
            "skill": cfg.roles[row.role].skill, "offense": row.offense, "defense": row.defense,
            "age": row.age, "salary": row.salary, "contract_years": row.contract_years}


def team_staff(conn: Connection, team_id: int) -> dict[str, Any]:
    """docs/SEASON.md's StaffOut: the team's coaches by role (null: an opening), its budget,
    payroll and room."""
    by_role = {r.role: r for r in conn.execute(select(staff).where(
        staff.c.team_id == team_id, staff.c.status == "active").order_by(staff.c.id))}
    budget = conn.execute(select(team_state.c.staff_budget)
                          .where(team_state.c.team_id == team_id)).scalar() or 0
    payroll = _payrolls(conn).get(team_id, 0)
    return {"budget": int(budget), "payroll": payroll, "room": int(budget) - payroll,
            "coaches": [{"role": role, "role_name": load_management().staff.roles[role].name,
                         "coach": None if role not in by_role else coach_out(by_role[role])}
                        for role in ROLES]}


def candidates(conn: Connection, role: str, limit: int = 30) -> list[dict[str, Any]]:
    """Free agents for ``role``, best in its skill first."""
    cfg = load_management().staff
    if role not in cfg.roles or role == "HC":
        raise CareerError(f"no staff role {role!r} to hire for")
    rows = sorted(conn.execute(select(staff).where(
        staff.c.team_id.is_(None), staff.c.role == role, staff.c.status == "active")),
        key=lambda r: (-skill_of(cfg, r), r.id))
    return [coach_out(r) for r in rows[:limit]]


def hire(conn: Connection, meta: CareerMeta, staff_id: int, desk: NewsDesk,
         teams: Teams) -> dict[str, Any]:
    """The user hires free agent ``staff_id`` into his team's open job for his role, at his
    asking salary, if the budget has room. Returns the coach."""
    me = teams.by_key[meta.team]
    row = conn.execute(select(staff).where(staff.c.id == staff_id)).first()
    if row is None or row.status != "active":
        raise CareerError(f"no coach {staff_id}")
    if row.team_id is not None:
        raise CareerError(f"{row.first_name} {row.last_name} isn't a free agent")
    if row.role == "HC":
        raise CareerError("you are the head coach")
    taken = conn.execute(select(staff.c.id).where(staff.c.team_id == me.id,
                                                  staff.c.role == row.role,
                                                  staff.c.status == "active")).first()
    if taken is not None:
        raise CareerError(f"your {row.role} job isn't open: fire him first")
    room = team_staff(conn, me.id)["room"]
    if row.salary > room:
        raise CareerError(f"his salary (${row.salary // 100:,}) is more than the budget's room "
                          f"(${max(0, room) // 100:,})")
    conn.execute(update(staff).where(staff.c.id == staff_id).values(team_id=me.id))
    _history(conn, [(staff_id, meta.season, me.id, row.role, "hired", None)])
    desk.post(meta.game_date, "staff", me, f"{me.school} hires {row.first_name} {row.last_name}",
              f"{row.first_name} {row.last_name} is the new "
              f"{load_management().staff.roles[row.role].name.lower()} at {me.school}.")
    return coach_out(conn.execute(select(staff).where(staff.c.id == staff_id)).one(),
                     team_key=me.key)


def fire(conn: Connection, meta: CareerMeta, staff_id: int, desk: NewsDesk, teams: Teams) -> None:
    """The user fires one of his assistants, who joins the free agents (M8 adds buyouts)."""
    me = teams.by_key[meta.team]
    row = conn.execute(select(staff).where(staff.c.id == staff_id)).first()
    if row is None or row.team_id != me.id or row.status != "active":
        raise CareerError(f"coach {staff_id} isn't on your staff")
    if row.is_user:
        raise CareerError("you can't fire yourself")
    conn.execute(update(staff).where(staff.c.id == staff_id).values(team_id=None))
    _history(conn, [(staff_id, meta.season, me.id, row.role, "fired", None)])
    desk.post(meta.game_date, "staff", me, f"{me.school} fires {row.first_name} {row.last_name}",
              f"{me.school} has let {load_management().staff.roles[row.role].name.lower()} "
              f"{row.first_name} {row.last_name} go.")


def _history(conn: Connection, rows: Sequence[tuple[int, int, int | None, str, str,
                                                    str | None]]) -> None:
    if rows:
        conn.execute(staff_history.insert(), [
            {"staff_id": s, "season": season, "team_id": t, "role": role, "event": event,
             "note": note} for s, season, t, role, event, note in rows])


def history_of(conn: Connection, staff_id: int) -> list[dict[str, Any]]:
    keys = {int(r.id): r.key for r in conn.execute(select(team.c.id, team.c.key))}
    return [{"season": r.season, "team": None if r.team_id is None else keys[int(r.team_id)],
             "role": r.role, "event": r.event, "note": r.note}
            for r in conn.execute(select(staff_history).where(
                staff_history.c.staff_id == staff_id).order_by(staff_history.c.id))]


# --- The carousel -----------------------------------------------------------------------------


def carousel(conn: Connection, meta: CareerMeta, done: int, teams: Teams, books: Books,
             desk: NewsDesk, records: Mapping[int, tuple[int, int]] | None = None, *,
             user_employed: bool = True,
             hold: Callable[[list[TeamRow]], set[int]] | None = None) -> set[str]:
    """The coaching carousel after season ``done``'s regular season (this module's docstring;
    ``records``: each team's wins and losses, by default its team season). With the user out of
    work, his old team is an AI one. ``hold`` is shown the open head jobs and returns those to
    keep open (the user's job offers). Returns the AI teams whose offensive or defensive
    coordinator (or head coach) changed."""
    cfg = load_management().staff
    car = cfg.carousel
    seed, year = meta.seed, done + 1
    user = teams.by_key[meta.team]
    user_id = user.id if user_employed else -1
    by_id = teams.by_id
    prestige = {t.id: t.prestige for t in teams.by_key.values()}
    names = {t.id: t.school for t in teams.by_key.values()}
    changed: set[int] = set()
    events: list[tuple[int, int, int | None, str, str, str | None]] = []
    stamp = meta.game_date

    def role_name(role: str) -> str:
        return cfg.roles[role].name.lower()

    def leave(row: Any, event: str, note: str | None = None, *, retire: bool = False) -> None:
        conn.execute(update(staff).where(staff.c.id == row.id).values(
            team_id=None, status="retired" if retire else "active"))
        events.append((row.id, done, row.team_id, row.role, event, note))
        if row.team_id is not None:
            changed.add(int(row.team_id))

    # Every employed coach coached the season; everyone ages, contracts run down.
    for r in conn.execute(select(staff).where(staff.c.team_id.is_not(None),
                                              staff.c.status == "active").order_by(staff.c.id)):
        events.append((r.id, done, r.team_id, r.role, "coached", None))
    conn.execute(update(staff).where(staff.c.status == "active").values(age=staff.c.age + 1))
    conn.execute(update(staff).where(staff.c.team_id.is_not(None), staff.c.status == "active")
                 .values(contract_years=staff.c.contract_years - 1))

    # Retirements (free agents too, sooner).
    for r in _active(conn):
        if r.is_user:
            continue
        age_limit = car.retire_age if r.team_id is not None else car.pool_retire_age
        if r.age < age_limit and r.team_id is not None:
            continue
        rng = derive_random(seed, "retire", r.key, year)
        if r.team_id is None:
            if r.age >= car.pool_retire_age:
                leave(r, "retired", retire=True)
            continue
        if chance(rng, min(1.0, car.retire_chance * (r.age - car.retire_age + 1))):
            leave(r, "retired", retire=True)
            if r.team_id == user_id:
                desk.post(stamp, "staff", user, f"{r.first_name} {r.last_name} retires",
                          f"Your {role_name(r.role)} {r.first_name} {r.last_name} has retired. "
                          "Hire a replacement on the Staff page.")

    # AI head coaches after losing seasons.
    if records is None:
        records = {int(t): (int(w), int(l_)) for t, w, l_ in conn.execute(
            select(team_season.c.team_id, team_season.c.wins, team_season.c.losses)
            .where(team_season.c.season == done))}
    for r in _active(conn, roles=("HC",)):
        if r.is_user or r.team_id is None:
            continue
        wins, losses = records.get(int(r.team_id), (0, 0))
        pct = wins / (wins + losses) if wins + losses else 0.5
        if pct < car.fire_win_pct and chance(derive_random(seed, "fire", r.key, year),
                                             car.fire_chance):
            school = names[int(r.team_id)]
            leave(r, "fired", f"{wins}-{losses}")
            desk.post(stamp, "staff", by_id[int(r.team_id)],
                      f"{school} fires head coach {r.first_name} {r.last_name}",
                      f"{school} moves on from {r.first_name} {r.last_name} after a "
                      f"{wins}-{losses} season.")

    # Contracts that ran out: AI teams keep most; the user's are renewed.
    for r in _active(conn):
        if r.team_id is None or r.is_user or r.contract_years > 0:
            continue
        rng = derive_random(seed, "renew", r.key, year)
        years = randint(rng, *cfg.contract_years)
        if r.team_id == user_id or chance(rng, car.renew_chance):
            conn.execute(update(staff).where(staff.c.id == r.id).values(contract_years=years))
            if r.team_id == user_id:
                desk.post(stamp, "staff", user,
                          f"{r.first_name} {r.last_name} signs a new contract",
                          f"Your {role_name(r.role)} signs on for {years} more "
                          f"season{'s' if years != 1 else ''}.")
        else:
            leave(r, "left", "contract ended")

    # Good assistants are poached by bigger programs (whose own man joins the pool).
    ranked = sorted((t for t in teams.by_key.values() if t.level == "FBS"),
                    key=lambda t: (-t.prestige, t.key))
    for r in _active(conn):
        if r.team_id is None or r.role == "HC" or skill_of(cfg, r) < car.poach_rating:
            continue
        rng = derive_random(seed, "poach", r.key, year)
        if not chance(rng, car.coordinator_leave_chance):
            continue
        bigger = [t for t in ranked if t.prestige > prestige[int(r.team_id)] + 5
                  and t.id != user_id]
        if not bigger:
            continue
        to = bigger[randint(rng, 0, len(bigger) - 1)]
        old = conn.execute(select(staff).where(staff.c.team_id == to.id, staff.c.role == r.role,
                                               staff.c.status == "active")).first()
        if old is not None:
            leave(old, "replaced")
        source = int(r.team_id)
        leave(r, "poached", to.key)
        _join(conn, seed, r, to.id, year, events, changed)
        if source == user_id:
            desk.post(stamp, "staff", user,
                      f"{to.school} hires away {r.first_name} {r.last_name}",
                      f"Your {role_name(r.role)} {r.first_name} {r.last_name} leaves for "
                      f"{to.school}. Hire a replacement on the Staff page.")

    # Open head jobs, biggest programs first (those offered to the user held open): top
    # coordinators elsewhere, then free agents.
    openings = [t for t in ranked if t.id != user_id and _holder(conn, t.id, "HC") is None]
    held = hold(openings) if hold is not None else set()
    for t in openings:
        if t.id not in held:
            _hire_head(conn, seed, done, t, teams, user_id, books, desk, stamp, events, changed)

    # Every other AI opening, from the pool (or a new coach when it runs dry).
    _fill_openings(conn, seed, year, ranked, user_id, books, events, changed)
    if user_employed:
        for role in ROLES[1:]:
            if _holder(conn, user_id, role) is None:
                desk.post(stamp, "staff", user, f"{user.school} needs a {role_name(role)}",
                          f"The {role_name(role)} job is open. Hire one on the Staff page.")

    # The pool, topped back up.
    pool_size = conn.execute(select(func.count()).select_from(staff).where(
        staff.c.team_id.is_(None), staff.c.status == "active")).scalar() or 0
    if pool_size < cfg.free_agents:
        fresh = _free_agents(seed, year, cfg.free_agents - int(pool_size), books)
        conn.execute(staff.insert(), fresh)
    _history(conn, events)
    return {by_id[t].key for t in changed if t in by_id and t != user_id}


def _hire_head(conn: Connection, seed: int, done: int, t: TeamRow, teams: Teams, user_id: int,
               books: Books, desk: NewsDesk, stamp: str,
               events: list[tuple[int, int, int | None, str, str, str | None]],
               changed: set[int]) -> None:
    """Fill ``t``'s open head job: a top coordinator from a program not much bigger (he may say
    no), else the best free agent, else a new coach."""
    cfg = load_management().staff
    car = cfg.carousel
    year = done + 1
    prestige = {x.id: x.prestige for x in teams.by_key.values()}
    hired = None
    pool = sorted(_active(conn, roles=("OC", "DC")), key=lambda r: (-int(r.play_calling), r.id))
    for r in pool:
        if (r.team_id is None or r.team_id == t.id or int(r.play_calling) < car.poach_rating
                or prestige[int(r.team_id)] > t.prestige + 10):
            continue
        if chance(derive_random(seed, "head-job", r.key, t.key, year), car.poach_chance):
            source = int(r.team_id)
            conn.execute(update(staff).where(staff.c.id == r.id).values(team_id=None, role="HC"))
            events.append((r.id, done, source, r.role, "poached", t.key))
            changed.add(source)
            hired = r
            if source == user_id:
                user = teams.by_id[user_id]
                desk.post(stamp, "staff", user,
                          f"{r.first_name} {r.last_name} is {t.school}'s new head coach",
                          f"Your {cfg.roles[r.role].name.lower()} {r.first_name} {r.last_name} "
                          f"leaves to be the head coach at {t.school}. Hire a replacement on "
                          "the Staff page.")
            break
    if hired is None:
        hired = _best_free(conn, cfg, "HC") or _new_coach(conn, seed, year, t, "HC", books)
    _join(conn, seed, hired, t.id, year, events, changed, role="HC")
    desk.post(stamp, "staff", t, f"{t.school} hires {hired.first_name} {hired.last_name}",
              f"{hired.first_name} {hired.last_name} is the new head coach at {t.school}.")


def _fill_openings(conn: Connection, seed: int, year: int, ranked: Sequence[TeamRow],
                   user_id: int, books: Books,
                   events: list[tuple[int, int, int | None, str, str, str | None]],
                   changed: set[int]) -> None:
    cfg = load_management().staff
    for t in ranked:
        if t.id == user_id:
            continue
        for role in ROLES[1:]:
            if _holder(conn, t.id, role) is None:
                hired = _best_free(conn, cfg, role) or _new_coach(conn, seed, year, t, role, books)
                _join(conn, seed, hired, t.id, year, events, changed)


def fill_head_job(conn: Connection, meta: CareerMeta, t: TeamRow, books: Books, desk: NewsDesk,
                  *, user_id: int | None) -> None:
    """Fill a head job held open for the user (an offer he turned down, or the job he left),
    and the openings that leaves behind."""
    from cfbcoach.career.teams import load_teams_info

    teams = load_teams_info(conn, meta.season)
    events: list[tuple[int, int, int | None, str, str, str | None]] = []
    changed: set[int] = set()
    uid = -1 if user_id is None else user_id
    if _holder(conn, t.id, "HC") is None:
        _hire_head(conn, meta.seed, meta.season, t, teams, uid, books, desk, meta.game_date,
                   events, changed)
    ranked = sorted((x for x in teams.by_key.values() if x.level == "FBS"),
                    key=lambda x: (-x.prestige, x.key))
    _fill_openings(conn, meta.seed, meta.season + 1, ranked, uid, books, events, changed)
    _history(conn, events)


def _active(conn: Connection, roles: Sequence[str] = ROLES) -> list[Any]:
    return list(conn.execute(select(staff).where(staff.c.status == "active",
                                                 staff.c.role.in_(roles)).order_by(staff.c.id)))


def _holder(conn: Connection, team_id: int, role: str) -> Any:
    return conn.execute(select(staff.c.id).where(staff.c.team_id == team_id, staff.c.role == role,
                                                 staff.c.status == "active")).first()


def _best_free(conn: Connection, cfg: StaffDef, role: str) -> Any:
    rows = conn.execute(select(staff).where(staff.c.team_id.is_(None), staff.c.role == role,
                                            staff.c.status == "active",
                                            staff.c.is_user.is_(False))).all()
    return min(rows, key=lambda r: (-skill_of(cfg, r), r.id)) if rows else None


def _new_coach(conn: Connection, seed: int, year: int, t: Any, role: str, books: Books) -> Any:
    key = f"staff-{year}-{t.key}-{role.lower()}"
    n = 1
    while conn.execute(select(staff.c.id).where(staff.c.key == key)).first() is not None:
        n += 1
        key = f"staff-{year}-{t.key}-{role.lower()}-{n}"
    conn.execute(staff.insert(), [make_coach(seed, key, role, t.prestige, books, team_id=None)])
    return conn.execute(select(staff).where(staff.c.key == key)).one()


def _join(conn: Connection, seed: int, row: Any, team_id: int, season: int,
          events: list[tuple[int, int, int | None, str, str, str | None]], changed: set[int],
          role: str | None = None) -> None:
    """``row`` joins ``team_id`` on a new contract at his asking salary."""
    cfg = load_management().staff
    role = role or row.role
    rating = int(getattr(row, cfg.roles[role].skill))
    years = randint(derive_random(seed, "contract", row.key, season), *cfg.contract_years)
    conn.execute(update(staff).where(staff.c.id == row.id).values(
        team_id=team_id, role=role, contract_years=years, salary=salary_for(cfg, role, rating)))
    events.append((row.id, season, team_id, role, "hired", None))
    if role in ("HC", "OC", "DC"):
        changed.add(team_id)


def rebudget(conn: Connection) -> None:
    """AI teams' budgets follow their payrolls (the user's stays: M8 sets money)."""
    cfg = load_management().staff
    user_ids: set[int] = set(conn.execute(select(staff.c.team_id).where(
        staff.c.is_user.is_(True), staff.c.team_id.is_not(None))).scalars())
    payroll = _payrolls(conn)
    rows = [{"tid": tid, "budget": _budget(cfg, total)} for tid, total in sorted(payroll.items())
            if tid not in user_ids]
    if rows:
        conn.execute(update(team_state).where(team_state.c.team_id == bindparam("tid"))
                     .values(staff_budget=bindparam("budget")), rows)

