"""The user's coaching career (docs/SEASON.md, "M9 coach career"; data/config/coach.yaml).

The state is the ``game_meta`` row ``coach``:
- **Reputation** (0-100) moves at each season's end with wins against the athletic director's
  expectation, titles, the playoff, bowls, the recruiting class and player development (at the
  rollover).
- **The contract:** years, salary and buyout. The AD extends a coach in good standing near its
  end.
- **The hot seat** (0-100): this season's projected wins against the AD's expected wins (M8's
  finance row), last season's shortfall at this school, reputation, and a first-season grace.
  It shows on Home.
- **Firing** (coach mode, or classic with ``allow_firing``): the day after the regular season,
  before the carousel. Heat at or above ``fire_from`` risks it. The school pays the buyout, the
  job joins the carousel, and the coach is out of work until he takes a new one (or retires,
  which ends the career with a summary).
- **Offers** (coach mode): in the same step, openings that fit his reputation (a step up if he
  is employed) offer him their job. They are held open until the day before the early signing
  period. Accepting moves the career to the new school: ``meta.team`` changes, his old staff
  stays behind (M6), some of his old recruits decommit (M7), and his old job joins the
  carousel. Offers not taken go to AI coaches when they expire.
- **History:** each season's school, record, titles, bowls and playoff, and what happened.

In the NFL (``meta.league`` "nfl") the same coach answers to a club's owner: nfl/job.py has his hot
seat, goals, verdict, offers and seasons, and the functions here hand over to it. The history, the
record and the titles of both leagues are one career's (``CoachSeason.league``).
"""

import json
from datetime import date
from typing import Any, ClassVar, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializationInfo,
    SerializerFunctionWrapHandler,
    model_serializer,
)
from sqlalchemy import Connection, select, update

from cfbcoach.career.meta import CareerError, CareerMeta, League, write_career
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.teams import TeamRow, Teams
from cfbcoach.core.rng import chance, derive_random
from cfbcoach.defs.coach import load_coach
from cfbcoach.defs.management import load_management
from cfbcoach.persistence.schema import (
    depth_chart,
    finance,
    game,
    game_meta,
    staff,
    team_season,
    team_state,
)

COACH_KEY = "coach"
Status = Literal["employed", "unemployed", "retired"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")

    years: int
    salary: int  # US cents a year
    signed: int  # the season it was signed


class _BothLeagues(BaseModel):
    """A record whose NFL fields are stored only when they say something: a college career's
    ``coach`` row stays what it was before the NFL had jobs."""

    model_config = ConfigDict(extra="forbid")
    NFL_ONLY: ClassVar[frozenset[str]] = frozenset()

    @model_serializer(mode="wrap")
    def _stored(self, handler: SerializerFunctionWrapHandler, info: SerializationInfo
                ) -> dict[str, Any]:
        out: dict[str, Any] = handler(self)
        if info.mode == "json":
            fields = type(self).model_fields
            out = {k: v for k, v in out.items()
                   if k not in self.NFL_ONLY or v != fields[k].default}
        return out


class Offer(_BothLeagues):
    NFL_ONLY = frozenset({"league"})

    team: str
    school: str
    prestige: int
    salary: int
    years: int
    expires: str  # date
    status: Literal["open", "accepted", "declined", "expired"] = "open"
    league: League = "ncaa"


class GoalResult(BaseModel):
    """One of the AD's goals for a season, as it ended (career/goals.py)."""

    model_config = ConfigDict(extra="forbid")

    kind: str
    text: str
    met: bool
    progress: str = ""


class CoachSeason(_BothLeagues):
    NFL_ONLY = frozenset({"league", "ties", "division_champion", "playoff_seed", "playoff_wins",
                          "playoff_result", "champion"})

    season: int
    team: str
    school: str
    wins: int
    losses: int
    conf_wins: int = 0
    conf_losses: int = 0
    expected_wins: float | None = None
    conference_champion: bool = False
    bowl: str | None = None
    bowl_result: str | None = None
    cfp_seed: int | None = None
    cfp_result: str | None = None
    ap_rank: int | None = None
    reputation: float  # after the season
    outcome: Literal["coached", "fired", "left"] = "coached"
    note: str | None = None
    goals: list[GoalResult] = Field(default_factory=list)  # the AD's, and which were met
    # In the NFL, ``conf_wins`` and ``conf_losses`` are the division's and
    # ``conference_champion`` the AFC's or NFC's.
    league: League = "ncaa"
    ties: int = 0
    division_champion: bool = False
    playoff_seed: int | None = None
    playoff_wins: int = 0
    playoff_result: str | None = None
    champion: bool = False  # the Super Bowl


class CoachState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Status = "employed"
    reputation: float
    contract: Contract | None
    since: int  # the season he started at his school
    history: list[CoachSeason] = Field(default_factory=list)
    offers: list[Offer] = Field(default_factory=list)
    offers_season: int | None = None  # the season of the offers (held jobs)


# --- Reading and writing ------------------------------------------------------------------------


def read_coach(conn: Connection) -> CoachState | None:
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == COACH_KEY)).scalar()
    return None if raw is None else CoachState.model_validate(json.loads(raw))


def write_coach(conn: Connection, state: CoachState) -> None:
    conn.execute(game_meta.delete().where(game_meta.c.key == COACH_KEY))
    conn.execute(game_meta.insert(), [{"key": COACH_KEY, "value": state.model_dump_json()}])


def salary_for(prestige: int) -> int:
    lo, hi = load_management().staff.roles["HC"].salary
    share = max(0, min(100, prestige)) / 100
    return round((lo + (hi - lo) * share * share) / 1_000_000) * 1_000_000


def start_coach(conn: Connection, meta: CareerMeta, teams: Teams) -> CoachState:
    """A new career's coach (or an older save's, the first time it's read)."""
    c = load_coach()
    t = teams.by_key[meta.team]
    rep = (c.reputation.coach_start if meta.mode == "coach"
           else c.reputation.classic_base + c.reputation.classic_per_prestige * t.prestige)
    years = c.contract.years.coach if meta.mode == "coach" else c.contract.years.classic
    state = CoachState(reputation=round(rep, 1), since=meta.season,
                       contract=Contract(years=years, salary=salary_for(t.prestige),
                                         signed=meta.season))
    conn.execute(update(staff).where(staff.c.is_user.is_(True))
                 .values(salary=state.contract.salary if state.contract else 0))
    write_coach(conn, state)
    return state


def ensure_coach(conn: Connection, meta: CareerMeta, teams: Teams) -> CoachState:
    return read_coach(conn) or start_coach(conn, meta, teams)


def employed(conn: Connection) -> bool:
    state = read_coach(conn)
    return state is None or state.status == "employed"


def require_job(conn: Connection) -> None:
    """``CareerError`` while the user has no job."""
    state = read_coach(conn)
    if state is not None and state.status != "employed":
        raise CareerError("you're not coaching a team: take a job offer first")


def firing_on(meta: CareerMeta) -> bool:
    return meta.mode == "coach" or meta.settings.allow_firing


# --- The hot seat -------------------------------------------------------------------------------


def _record(conn: Connection, season: int, team_id: int, *,
            conference: bool = False) -> tuple[int, int, int]:
    """(wins, losses, regular-season games scheduled) this season; or in its conference games."""
    wins = losses = total = 0
    query = select(game).where(game.c.season == season, game.c.kind == "regular",
                               (game.c.home_id == team_id) | (game.c.away_id == team_id))
    if conference:
        query = query.where(game.c.conference_game.is_(True))
    for r in conn.execute(query):
        total += 1
        if r.status != "final":
            continue
        home = r.home_id == team_id
        won = (r.home_score > r.away_score) == home
        wins += won
        losses += not won
    return wins, losses, total


def expected_wins(conn: Connection, season: int, team_id: int) -> float:
    value = conn.execute(select(finance.c.expected_wins).where(
        finance.c.season == season, finance.c.team_id == team_id)).scalar()
    return float(value) if value is not None else 6.0


def _goal_items(conn: Connection, meta: CareerMeta, teams: Teams, state: CoachState, *,
                final: bool = False) -> list[Any]:
    """This season's goals and their progress, while he coaches the school this season."""
    from cfbcoach.career import goals

    if state.status != "employed" or state.since > meta.season:
        return []
    return goals.progress(conn, meta, teams, final=final)


def _last_goals(state: CoachState, meta: CareerMeta) -> CoachSeason | None:
    """Last season at this school, if he coached it."""
    return next((h for h in reversed(state.history)
                 if h.season == meta.season - 1 and h.team == meta.team), None)


def hot_seat(conn: Connection, meta: CareerMeta, teams: Teams,
             state: CoachState | None = None) -> dict[str, Any]:
    """docs/SEASON.md's HotSeat for the user at his school."""
    from cfbcoach.career import goals

    state = state or ensure_coach(conn, meta, teams)
    if meta.league == "nfl":
        from cfbcoach.nfl import job

        return job.hot_seat(conn, meta, state)
    c = load_coach().hot_seat
    t = teams.by_key[meta.team]
    wins, losses, total = _record(conn, meta.season, t.id)
    if state.since > meta.season:  # hired for next season: this one's record isn't his
        wins = losses = 0
        total = max(total, 1)
    expected = expected_wins(conn, meta.season, t.id)
    played = wins + losses
    projected = wins + (total - played) * (expected / total if total else 0.0)
    short = expected - projected
    last = _last_goals(state, meta)
    last_short = 0.0 if last is None or last.expected_wins is None else max(
        0.0, last.expected_wins - last.wins)
    # The AD's goals (coach.yaml's goals.effects): this season's as they stand, and last
    # season's verdict here.
    goal_heat = goals.heat(_goal_items(conn, meta, teams, state))
    last_goal_heat = 0.0 if last is None or not last.goals else goals.last_heat(
        sum(g.met for g in last.goals), sum(not g.met for g in last.goals))
    heat = (c.base + c.per_win_short * short + c.last_season * last_short
            - c.reputation * (state.reputation - 50)
            - (c.first_season if state.since == meta.season else 0.0)
            + goal_heat + last_goal_heat)
    heat = max(0.0, min(100.0, heat))
    goal = conn.execute(select(finance.c.goal).where(finance.c.season == meta.season,
                                                     finance.c.team_id == t.id)).scalar()
    return {"value": round(heat), "label": c.label(heat), "expected_wins": expected,
            "goal": goal, "wins": wins, "losses": losses, "projected_wins": round(projected, 1),
            "firing": firing_on(meta) and state.status == "employed",
            "goals_heat": round(goal_heat, 1), "last_goals_heat": round(last_goal_heat, 1)}


def goals_view(conn: Connection, meta: CareerMeta, teams: Teams,
               state: CoachState) -> dict[str, Any] | None:
    """The AD's goals this season (with progress), and last season's verdict here."""
    from cfbcoach.career import goals

    if state.status != "employed":
        return None
    if meta.league == "nfl":
        from cfbcoach.nfl import job

        return job.goals_view(conn, meta, state)
    e = load_coach().goals.effects
    items = _goal_items(conn, meta, teams, state)
    last = _last_goals(state, meta)
    return {"season": meta.season, "school": meta.school,
            "starts_next_season": state.since > meta.season,
            "goals": [p.out() for p in items],
            "heat": round(goals.heat(items), 1),
            "last": None if last is None or not last.goals else {
                "season": last.season, "met": sum(g.met for g in last.goals),
                "total": len(last.goals),
                "heat": round(goals.last_heat(sum(g.met for g in last.goals),
                                              sum(not g.met for g in last.goals)), 1)},
            "effects": {"heat_per_missed": e.heat_per_missed, "heat_per_met": e.heat_per_met,
                        "heat_cap": e.heat_cap, "reputation_per_met": e.reputation_per_met,
                        "reputation_per_missed": e.reputation_per_missed}}


def _goal_results(conn: Connection, meta: CareerMeta, teams: Teams, state: CoachState, *,
                  final: bool) -> list[GoalResult]:
    """The goals' verdict: at the season's end, or when he's fired (what isn't met by then is
    missed)."""
    from cfbcoach.career import goals

    return [GoalResult(kind=p.goal.kind, text=p.goal.text, met=p.status == "met",
                       progress=p.progress)
            for p in goals.settled(_goal_items(conn, meta, teams, state, final=final))]


# --- The day after the regular season: firing and offers ---------------------------------------


def evaluate(conn: Connection, meta: CareerMeta, teams: Teams, desk: NewsDesk,
             day: date) -> bool:
    """The AD's verdict after the regular season. True if the user was fired."""
    state = ensure_coach(conn, meta, teams)
    if state.status != "employed" or not firing_on(meta):
        return False
    c = load_coach()
    heat = hot_seat(conn, meta, teams, state)["value"]
    if heat < c.hot_seat.fire_from:
        return False
    p = c.hot_seat.fire_chance_at_100 * (heat - c.hot_seat.fire_from) / max(
        1.0, 100 - c.hot_seat.fire_from)
    if not chance(derive_random(meta.seed, "fired", meta.season, meta.team), p):
        return False
    fire_user(conn, meta, teams, state, desk, day)
    return True


def fire_user(conn: Connection, meta: CareerMeta, teams: Teams, state: CoachState,
              desk: NewsDesk, day: date) -> None:
    from cfbcoach.money.finance import post

    c = load_coach()
    t = teams.by_key[meta.team]
    wins, losses, _ = _record(conn, meta.season, t.id)
    buyout = 0
    if state.contract is not None:
        buyout = round(state.contract.salary * state.contract.years * c.contract.buyout_share)
        if buyout:
            post(conn, meta.season, t.id, day, "buyout", -buyout, f"{meta.coach}'s buyout")
    results = _goal_results(conn, meta, teams, state, final=False)
    state.history.append(_season_entry(conn, meta, t, state, outcome="fired",
                                       note=f"fired after a {wins}-{losses} regular season"))
    state.history[-1].goals = results
    state.reputation = _clamp(state.reputation + c.reputation.fired)
    state.history[-1].reputation = state.reputation
    state.status, state.contract = "unemployed", None
    conn.execute(update(staff).where(staff.c.is_user.is_(True)).values(team_id=None))
    conn.execute(depth_chart.delete().where(depth_chart.c.team_id == t.id))
    write_coach(conn, state)
    desk.post(day.isoformat(), "coach", t, f"{t.school} fires {meta.coach}",
              f"{t.school} has fired head coach {meta.coach} after a {wins}-{losses} season. "
              f"The school pays a ${buyout / 100:,.0f} buyout.")


def make_offers(conn: Connection, meta: CareerMeta, teams: Teams, openings: list[TeamRow],
                desk: NewsDesk, day: date, expires: date) -> set[int]:
    """Openings that offer the user their job (coach mode). Returns the team ids held open."""
    if meta.mode != "coach":
        return set()
    state = ensure_coach(conn, meta, teams)
    if state.status == "retired":
        return set()
    o = load_coach().offers
    here = teams.by_key[meta.team].prestige
    fits = [t for t in sorted(openings, key=lambda t: (-t.prestige, t.key))
            if t.key != meta.team and t.prestige <= state.reputation + o.above_reputation
            and (state.status != "employed" or t.prestige >= here + o.step_up)]
    chosen = [t for t in fits
              if chance(derive_random(meta.seed, "job-offer", meta.season, t.key), o.chance)]
    chosen = chosen[:o.max]
    years = load_coach().contract.years.new_job
    state.offers = [Offer(team=t.key, school=t.school, prestige=t.prestige,
                          salary=salary_for(t.prestige), years=years,
                          expires=expires.isoformat()) for t in chosen]
    state.offers_season = meta.season
    write_coach(conn, state)
    if chosen:
        names = ", ".join(t.school for t in chosen)
        desk.post(day.isoformat(), "coach", None,
                  f"Job offer{'s' if len(chosen) != 1 else ''} for {meta.coach}",
                  f"{names} {'want' if len(chosen) != 1 else 'wants'} you as head coach. "
                  f"Decide by {expires:%B} {expires.day}.")
    return {t.id for t in chosen}


def open_offers(state: CoachState | None) -> list[Offer]:
    return [] if state is None else [o for o in state.offers if o.status == "open"]


def accept(conn: Connection, meta: CareerMeta, teams: Teams, team_key: str, desk: NewsDesk,
           sim: Any) -> CareerMeta:
    """Take an offer: the career moves to the new school."""
    from cfbcoach.career.depth import fill_depth
    from cfbcoach.career.staff import fill_head_job

    state = ensure_coach(conn, meta, teams)
    offer = next((o for o in open_offers(state) if o.team == team_key), None)
    if offer is None:
        raise CareerError(f"no open offer from {team_key!r}")
    if "nfl" in (meta.league, offer.league):
        from cfbcoach.nfl import job

        return job.move(conn, meta, teams, offer, desk, sim)
    new = teams.by_key[team_key]
    old = teams.by_key[meta.team]
    day = date.fromisoformat(meta.game_date)
    if state.status == "employed":
        wins, losses, _ = _record(conn, meta.season, old.id)
        state.history.append(_season_entry(conn, meta, old, state, outcome="left",
                                           note=f"left for {new.school} after {wins}-{losses}"))
        conn.execute(depth_chart.delete().where(depth_chart.c.team_id == old.id))
        _decommits(conn, meta, old)
    conn.execute(update(staff).where(staff.c.is_user.is_(True))
                 .values(team_id=new.id, salary=offer.salary, contract_years=offer.years))
    for o in state.offers:
        if o.status == "open":
            o.status = "accepted" if o.team == team_key else "declined"
    # Offers come after the regular season: his first season there is the next one.
    state.status, state.since = "employed", meta.season + 1
    state.contract = Contract(years=offer.years, salary=offer.salary, signed=meta.season)
    write_coach(conn, state)
    moved = meta.model_copy(update={"team": new.key, "school": new.school, "abbr": new.abbr})
    write_career(conn, moved)
    if conn.execute(select(team_state.c.team_id).where(team_state.c.team_id == new.id)).first():
        conn.execute(update(team_state).where(team_state.c.team_id == new.id)
                     .values(practice=load_management().practice.default))
    books = _books(conn, sim, moved)
    seed_meta = moved
    for o in state.offers:
        if o.status == "declined":
            fill_head_job(conn, seed_meta, teams.by_key[o.team], books, desk, user_id=new.id)
    if old.id != new.id and not _has_head_coach(conn, old.id):
        fill_head_job(conn, seed_meta, old, books, desk, user_id=new.id)
    fill_depth(conn, sim, new.key, season=meta.season)
    desk.post(day.isoformat(), "coach", new, f"{new.school} hires {meta.coach}",
              f"{meta.coach} is the new head coach of the {new.school} {new.nickname}: "
              f"{offer.years} years at ${offer.salary / 100:,.0f} a year.")
    return moved


def decline(conn: Connection, meta: CareerMeta, teams: Teams, team_key: str, desk: NewsDesk,
            sim: Any) -> None:
    from cfbcoach.career.staff import fill_head_job

    state = ensure_coach(conn, meta, teams)
    offer = next((o for o in open_offers(state) if o.team == team_key), None)
    if offer is None:
        raise CareerError(f"no open offer from {team_key!r}")
    offer.status = "declined"
    write_coach(conn, state)
    if offer.league == "nfl" or _has_head_coach(conn, teams.by_key[team_key].id):
        return  # nobody else to find: only the user was asked
    user_id = teams.by_key[meta.team].id if state.status == "employed" else None
    fill_head_job(conn, meta, teams.by_key[team_key], _books(conn, sim, meta), desk,
                  user_id=user_id)


def expire_offers(conn: Connection, meta: CareerMeta, teams: Teams, desk: NewsDesk,
                  sim: Any) -> None:
    """The day before the early signing period: offers not taken go to AI coaches."""
    waiting = [o.team for o in open_offers(read_coach(conn))]
    for key in waiting:
        decline(conn, meta, teams, key, desk, sim)
    state = read_coach(conn)
    if state is not None and waiting:
        for o in state.offers:
            if o.team in waiting:
                o.status = "expired"
        write_coach(conn, state)


def retire(conn: Connection, meta: CareerMeta, teams: Teams) -> dict[str, Any]:
    """End the career (only while out of work)."""
    state = ensure_coach(conn, meta, teams)
    if state.status == "employed":
        raise CareerError("you're still coaching: a career ends when you're out of work")
    state.status = "retired"
    write_coach(conn, state)
    return summary(state)


# --- The season's end and the rollover -----------------------------------------------------------


def season_end_coach(conn: Connection, meta: CareerMeta, teams: Teams) -> None:
    """The season's entry for the school he finished it at, and his reputation's move."""
    state = ensure_coach(conn, meta, teams)
    if state.status != "employed" or state.since > meta.season:
        return  # out of work, or he took this job after its regular season
    from cfbcoach.career import goals

    t = teams.by_key[meta.team]
    entry = _season_entry(conn, meta, t, state)
    entry.goals = _goal_results(conn, meta, teams, state, final=True)
    r = load_coach().reputation
    delta = r.per_win_over * (entry.wins - (entry.expected_wins or entry.wins))
    if entry.conference_champion:
        delta += r.conference_title
    if entry.cfp_seed is not None:
        delta += r.playoff
        delta += r.playoff_win * _cfp_wins(conn, meta.season, t.id)
    if entry.cfp_result == "champion":
        delta += r.national_title
    if entry.bowl is not None:
        delta += r.bowl + (r.bowl_win if entry.bowl_result == "W" else 0.0)
    delta += r.recruiting_per_star * (_class_stars(conn, meta.season + 1, t.id) - 3.0)
    delta += goals.reputation_change(sum(g.met for g in entry.goals),
                                     sum(not g.met for g in entry.goals))
    delta = max(-r.max_change, min(r.max_change, delta))
    state.reputation = _clamp(state.reputation + delta)
    entry.reputation = round(state.reputation, 1)
    state.history.append(entry)
    write_coach(conn, state)


def at_rollover(conn: Connection, meta: CareerMeta, development: float | None) -> None:
    """A year off his contract (extended when he's in good standing); his players' growth."""
    state = read_coach(conn)
    if state is None:
        return
    c = load_coach()
    if development is not None and state.status == "employed":
        state.reputation = _clamp(state.reputation + c.reputation.development * development)
    if state.contract is not None:
        state.contract.years = max(0, state.contract.years - 1)
        below, when, extension = (c.contract.extend_below, c.contract.extend_when,
                                  c.contract.extension)
        if meta.league == "nfl":
            from cfbcoach.defs.nfl_coach import load_nfl_coach

            n = load_nfl_coach().contract
            below, when, extension = n.extend_below, n.extend_when, n.extension
        if state.contract.years <= below and state.reputation >= when:
            state.contract.years += extension
    state.offers = []
    write_coach(conn, state)


def summary(state: CoachState) -> dict[str, Any]:
    seasons = state.history
    return {"seasons": len({h.season for h in seasons}),
            "wins": sum(h.wins for h in seasons), "losses": sum(h.losses for h in seasons),
            "ties": sum(h.ties for h in seasons),
            "conference_titles": sum(h.conference_champion for h in seasons),
            "super_bowls": sum(h.champion for h in seasons),
            "division_titles": sum(h.division_champion for h in seasons),
            "nfl_playoffs": sum(h.playoff_seed is not None for h in seasons),
            "nfl_playoff_wins": sum(h.playoff_wins for h in seasons),
            # his record in each league, once he has coached in the NFL
            "leagues": [_league_record(seasons, k) for k in ("ncaa", "nfl")
                        if any(h.league == k for h in seasons)]
            if any(h.league == "nfl" for h in seasons) else [],
            "bowls": sum(h.bowl is not None for h in seasons),
            "bowl_wins": sum(h.bowl_result == "W" for h in seasons),
            "playoffs": sum(h.cfp_seed is not None for h in seasons),
            "national_titles": sum(h.cfp_result == "champion" for h in seasons),
            "schools": list(dict.fromkeys(h.school for h in seasons)),
            "fired": sum(h.outcome == "fired" for h in seasons)}


def _league_record(seasons: list[CoachSeason], league: str) -> dict[str, Any]:
    mine = [h for h in seasons if h.league == league]
    return {"league": league, "name": "NFL" if league == "nfl" else "College",
            "seasons": len({h.season for h in mine}), "wins": sum(h.wins for h in mine),
            "losses": sum(h.losses for h in mine), "ties": sum(h.ties for h in mine),
            "titles": sum(h.champion if league == "nfl" else h.cfp_result == "champion"
                          for h in mine),
            "teams": list(dict.fromkeys(h.school for h in mine))}


def coach_view(conn: Connection, meta: CareerMeta, teams: Teams) -> dict[str, Any]:
    """docs/SEASON.md's CoachOut."""
    state = ensure_coach(conn, meta, teams)
    c = state.contract
    share = load_coach().contract.buyout_share
    return {"name": meta.coach, "mode": meta.mode, "league": meta.league,
            "status": state.status,
            "team": meta.team if state.status == "employed" else None,
            "school": meta.school if state.status == "employed" else None,
            "reputation": round(state.reputation, 1),
            "contract": None if c is None else {
                "years": c.years, "salary": c.salary,
                "buyout": round(c.salary * c.years * share)},
            "hot_seat": hot_seat(conn, meta, teams, state) if state.status == "employed"
            else None,
            "firing": firing_on(meta), "offers": [o.model_dump() for o in open_offers(state)],
            "history": [h.model_dump() for h in reversed(state.history)],
            "summary": summary(state),
            "goals": goals_view(conn, meta, teams, state)}


# --- Helpers ------------------------------------------------------------------------------------


def _clamp(x: float) -> float:
    return round(max(0.0, min(100.0, x)), 1)


def _season_entry(conn: Connection, meta: CareerMeta, t: TeamRow, state: CoachState, *,
                  outcome: Literal["coached", "fired", "left"] = "coached",
                  note: str | None = None) -> CoachSeason:
    ts = conn.execute(select(team_season).where(team_season.c.season == meta.season,
                                                team_season.c.team_id == t.id)).first()
    if ts is not None and outcome == "coached":
        return CoachSeason(
            season=meta.season, team=t.key, school=t.school, wins=ts.wins, losses=ts.losses,
            conf_wins=ts.conf_wins, conf_losses=ts.conf_losses,
            expected_wins=expected_wins(conn, meta.season, t.id),
            conference_champion=bool(ts.conference_champion), bowl=ts.bowl,
            bowl_result=ts.bowl_result, cfp_seed=ts.cfp_seed, cfp_result=ts.cfp_result,
            ap_rank=ts.ap_rank, reputation=state.reputation, outcome=outcome, note=note)
    wins, losses, _ = _record(conn, meta.season, t.id)
    conf_wins, conf_losses, _ = _record(conn, meta.season, t.id, conference=True)
    return CoachSeason(season=meta.season, team=t.key, school=t.school, wins=wins,
                       losses=losses, conf_wins=conf_wins, conf_losses=conf_losses,
                       expected_wins=expected_wins(conn, meta.season, t.id),
                       reputation=state.reputation, outcome=outcome, note=note)


def _cfp_wins(conn: Connection, season: int, team_id: int) -> int:
    n = 0
    for r in conn.execute(select(game).where(
            game.c.season == season, game.c.kind == "cfp", game.c.status == "final",
            (game.c.home_id == team_id) | (game.c.away_id == team_id))):
        n += (r.home_score > r.away_score) == (r.home_id == team_id)
    return n


def _class_stars(conn: Connection, class_year: int, team_id: int) -> float:
    """The average stars of the class signed or committed to the team (3.0 when none)."""
    try:
        from cfbcoach.recruiting.tables import COMMITTED, SIGNED, recruit

        stars: list[int] = list(conn.execute(select(recruit.c.stars).where(
            recruit.c.class_year == class_year, recruit.c.team_id == team_id,
            recruit.c.status.in_((COMMITTED, SIGNED)))).scalars())
    except Exception:  # noqa: BLE001 - recruiting's tables may not be there (an older save)
        return 3.0
    return sum(stars) / len(stars) if stars else 3.0


def _decommits(conn: Connection, meta: CareerMeta, old: TeamRow) -> None:
    """Some of the recruits committed to his old school decommit."""
    try:
        from cfbcoach.recruiting import cycle
        from cfbcoach.recruiting.tables import COMMITTED

        board = cycle.load_board(conn, seed=meta.seed, season=meta.season, user_key=old.key,
                                 auto=True)
    except Exception:  # noqa: BLE001 - no class being recruited
        return
    p = load_coach().offers.decommit_chance
    for r in sorted(board.prospects.values(), key=lambda r: r.id):
        if r.status == COMMITTED and r.team_id == old.id and chance(
                derive_random(meta.seed, "coach-decommit", r.key, meta.season), p):
            board.decommit(r, meta.game_date)
    cycle.save_board(conn, board)


def _has_head_coach(conn: Connection, team_id: int) -> bool:
    return conn.execute(select(staff.c.id).where(staff.c.team_id == team_id,
                                                 staff.c.role == "HC",
                                                 staff.c.status == "active")).first() is not None


def _books(conn: Connection, sim: Any, meta: CareerMeta) -> Any:
    from cfbcoach.career.staff import book_lists

    return book_lists(sim.playbook_scores(conn, [meta.team], season=meta.season))

