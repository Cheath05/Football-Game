"""The user's job in the NFL (docs/NFL.md, N4a; coach.yaml in data/config/leagues/nfl): the owner's
expected wins and goals, the hot seat, his verdict, the seasons in the coach's history, and the job
offers between the two leagues.

The coach himself (career/coach.py's ``CoachState``: reputation, contract, history, offers) is the
same man in both leagues. Career/coach.py hands over to here while he coaches in the NFL.

- **A season's bar** is set as it starts (``new_season``, July 1): the wins his roster's rating is
  worth against the league's, and its place among the 32, which picks his goals. Kept in the
  ``game_meta`` row ``nfl-user``, with what the season's loop has to remember.
- **The verdict and the jobs** (``nfl_jobs``): the day after the regular season. The owner of a club
  out of the playoffs may fire him; clubs that did worse than their rosters look for a coach; in
  coach mode, clubs and colleges offer him a job. A college coach (coach mode) hears from the NFL
  once his own season is over. Offers close ``days`` later (``nfl_offers``).
- **Taking an offer** (``move``) works between and inside both leagues: the old job is left as it
  should be, ``meta.league`` and ``meta.team`` change, and his first season there is the next one.
- **The season's end** (``season_end``): after the Super Bowl, the season's entry in his history and
  what it does to his reputation.
"""

from datetime import date, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, func, select, update

from cfbcoach.career import coach as coaching
from cfbcoach.career.coach import CoachSeason, CoachState, Contract, GoalResult, Offer
from cfbcoach.career.goals import Goal, GoalProgress, heat, last_heat, settled
from cfbcoach.career.meta import CareerError, CareerMeta, write_career
from cfbcoach.career.news import NewsDesk
from cfbcoach.career.sim import Simulator
from cfbcoach.career.teams import TeamRow, Teams, load_teams_info
from cfbcoach.core.rng import chance, derive_random, randint
from cfbcoach.defs.coach import load_coach
from cfbcoach.defs.nfl_coach import NflGoalRuleDef, load_nfl_coach
from cfbcoach.nfl import club as clubs
from cfbcoach.nfl import gm
from cfbcoach.nfl.standings import WLT, NflStandings
from cfbcoach.nfl.state import NflState, read_state
from cfbcoach.nfl.tables import nfl_game
from cfbcoach.nfl.teams import NflTeam, NflTeams, load_nfl_teams
from cfbcoach.persistence.schema import (
    depth_chart,
    game_meta,
    staff,
    staff_history,
    team_state,
)

KEY = "nfl-user"
VERDICT, CLOSING = "nfl_jobs", "nfl_offers"
KINDS = frozenset({VERDICT, CLOSING})
ROUND_NAMES = {"wild-card": "the Wild Card round", "divisional": "the Divisional Round",
               "conference": "the conference championship", "super-bowl": "the Super Bowl"}


class UserSeason(BaseModel):
    """What one season keeps for the user (the ``nfl-user`` row)."""

    model_config = ConfigDict(extra="ignore")

    season: int
    expected: float | None = None  # the owner's expected wins (an NFL user's season)
    rank: int | None = None  # his roster's place in the league as it started
    game_day: str | None = None  # the day Continue stopped on for his game
    seen: list[str] = Field(default_factory=list)  # front-office stops made (nfl/user_stops.py)
    verdict: bool = False
    closes: str | None = None  # the offers' last day, while some are open
    ended: bool = False  # the season is in his history
    college_on: bool = False  # college football's season has kicked off (an NFL user's loop)


def read_season(conn: Connection, season: int) -> UserSeason:
    raw = conn.execute(select(game_meta.c.value).where(game_meta.c.key == KEY)).scalar()
    if raw is not None:
        found = UserSeason.model_validate_json(raw)
        if found.season == season:
            return found
    return UserSeason(season=season)


def write_season(conn: Connection, s: UserSeason) -> None:
    conn.execute(game_meta.delete().where(game_meta.c.key == KEY))
    conn.execute(game_meta.insert(), [{"key": KEY, "value": s.model_dump_json()}])


# --- The bar --------------------------------------------------------------------------------------


def expected_wins(teams: NflTeams) -> dict[str, float]:
    """The wins each club's roster is worth over a season, by its rating against the league's."""
    e = load_nfl_coach().expected
    rated = {k: float(t.overall or 0) for k, t in teams.by_key.items()}
    mean = sum(rated.values()) / max(1, len(rated))
    return {k: round(max(e.low, min(e.high, e.even + e.per_point * (o - mean))), 1)
            for k, o in rated.items()}


def ranking(teams: NflTeams) -> list[NflTeam]:
    """The clubs by roster rating, best first."""
    return sorted(teams.by_key.values(), key=lambda t: (-(t.overall or 0), t.key))


def new_season(conn: Connection, meta: CareerMeta) -> None:
    """The season's bar for an NFL user, once its rosters are set (July 1, or the career's
    start), and the owner's goals in the news."""
    if meta.league != "nfl":
        return
    teams = load_nfl_teams(conn, meta.season)
    s = UserSeason(season=meta.season, expected=expected_wins(teams)[meta.team],
                   rank=1 + [t.key for t in ranking(teams)].index(meta.team))
    write_season(conn, s)
    state = coaching.read_coach(conn)
    if state is None or state.status != "employed":
        return
    me = teams.by_key[meta.team]
    listed = "; ".join(g.text for g in season_goals(meta, teams, s))
    clubs.post(conn, meta, me.id, meta.game_date, f"The owner's goals for {meta.season}",
               f"{listed}. Meeting them cools your seat and lifts your reputation; missing them "
               "heats it. Track them on Home and the Coach page.")


def _season(conn: Connection, meta: CareerMeta, teams: NflTeams) -> UserSeason:
    """The season's row with its bar (worked out from today's rosters when it was never set)."""
    s = read_season(conn, meta.season)
    if s.expected is None or s.rank is None:
        s = s.model_copy(update={"expected": expected_wins(teams)[meta.team],
                                 "rank": 1 + [t.key for t in ranking(teams)].index(meta.team)})
    return s


# --- The goals ------------------------------------------------------------------------------------


def season_goals(meta: CareerMeta, teams: NflTeams, s: UserSeason) -> list[Goal]:
    """The owner's goals for the club this season, from its place in the league as it started."""
    cfg = load_nfl_coach().goals
    me = teams.by_key[meta.team]
    rank, used = s.rank or 16, set()
    out: list[Goal] = []

    def goal(r: NflGoalRuleDef) -> Goal:
        if r.kind == "wins":
            n = max(cfg.wins_lowest, min(cfg.wins_highest, round(s.expected or 8.5)))
            return Goal(r.kind, f"Win {n} games", target=n)
        if r.kind == "super_bowl":
            return Goal(r.kind, "Reach the Super Bowl")
        if r.kind == "division_title":
            return Goal(r.kind, f"Win the {me.division}", target=1)
        if r.kind == "division_top":
            return Goal(r.kind, f"Finish in the top {r.top} of the {me.division}", target=r.top)
        if r.kind == "division_record":
            return Goal(r.kind, f"Win {r.target} games in the division", target=r.target)
        if r.kind == "playoffs":
            return Goal(r.kind, "Make the playoffs")
        return Goal(r.kind, "Outscore your opponents over the season")

    for r in cfg.rules:
        if len(out) >= cfg.most:
            break
        if r.kind not in used and r.best_rank <= rank <= r.worst_rank:
            out.append(goal(r))
            used.add(r.kind)
    return out


class _Now:
    """What the goals read about the club's season, once."""

    def __init__(self, conn: Connection, meta: CareerMeta, teams: NflTeams) -> None:
        from cfbcoach.nfl.season import standings

        self.teams, self.me = teams, teams.by_key[meta.team]
        self.table: NflStandings = standings(conn, meta, teams)
        self.record = self.table.records[self.me.key]
        self.all: WLT = self.record.overall
        self.state = read_state(conn, meta.season)
        rows = conn.execute(select(nfl_game).where(
            nfl_game.c.season == meta.season, (nfl_game.c.home_id == self.me.id)
            | (nfl_game.c.away_id == self.me.id)).order_by(nfl_game.c.date)).all()
        self.regular = [r for r in rows if r.kind == "regular"]
        self.left = sum(r.status != "final" for r in self.regular)
        self.playoffs = [r for r in rows if r.kind == "playoff"]
        self.over = bool(self.state and self.state.seeds)  # the regular season is
        self.seeds = self.state.seeds.get(self.me.conference, []) if self.state else []
        self.place = 1 + self.table.division_order(self.me.division).index(self.me.key)

    @property
    def out(self) -> bool:
        """Whether his season is over (no playoffs, a playoff loss, or the title)."""
        if not self.over:
            return False
        if self.me.key not in self.seeds:
            return True
        lost = any(r.status == "final" and (r.home_score > r.away_score) != (
            r.home_id == self.me.id) for r in self.playoffs)
        return lost or bool(self.state and self.state.done)


def _games(n: int) -> str:
    return f"{n} {'game' if n == 1 else 'games'}"


def _place(n: int) -> str:
    return {1: "1st", 2: "2nd", 3: "3rd"}.get(n, f"{n}th")


def _judge(now: _Now, g: Goal, expected: float) -> GoalProgress:
    w, left, started = now.all.w, now.left, now.all.games > 0
    even = expected / max(1, len(now.regular) or 17)
    Status = Literal["on_track", "behind"]

    def on(ok: bool) -> Status:
        return "on_track" if ok else "behind"

    if g.kind == "wins":
        n, text = g.target or 0, f"{w} of {g.target} wins"
        if w >= n:
            return GoalProgress(g, "met", text)
        if now.over or w + left < n:
            return GoalProgress(g, "missed", text)
        if not started:
            return GoalProgress(g, "not_started", f"{n} wins needed, {_games(left)} to play")
        return GoalProgress(g, on(w + left * even >= n - 0.5), f"{text}, {_games(left)} left")
    if g.kind == "playoffs":
        if now.over:
            made = now.me.key in now.seeds
            return GoalProgress(g, "met" if made else "missed",
                                f"The No. {now.seeds.index(now.me.key) + 1} seed" if made
                                else f"Out at {now.all.text()}")
        if not started:
            return GoalProgress(g, "not_started", "Seven clubs a conference get in")
        seeds = now.table.seeds(now.me.conference)
        inside = now.me.key in seeds
        return GoalProgress(g, on(inside), f"The No. {seeds.index(now.me.key) + 1} seed today"
                            if inside else "Outside the top seven today")
    if g.kind in ("division_title", "division_top"):
        top = g.target or 1
        text = f"{_place(now.place)} in the {now.me.division}"
        if now.over:
            return GoalProgress(g, "met" if now.place <= top else "missed", text)
        if not started:
            return GoalProgress(g, "not_started", "No games played yet")
        return GoalProgress(g, on(now.place <= top), text)
    if g.kind == "division_record":
        n, d = g.target or 3, now.record.division
        to_come = sum(r.status != "final" and bool(r.division_game) for r in now.regular)
        text = f"{d.w} of {n} wins in the division"
        if d.w >= n:
            return GoalProgress(g, "met", text)
        if now.over or d.w + to_come < n:
            return GoalProgress(g, "missed", text)
        if not d.games:
            return GoalProgress(g, "not_started", f"{_games(to_come)} in the division to play")
        return GoalProgress(g, on(d.w + 0.5 * to_come >= n), f"{text}, {to_come} left")
    if g.kind == "super_bowl":
        if any(r.round == "super-bowl" for r in now.playoffs):
            return GoalProgress(g, "met", "In the Super Bowl")
        if now.out:
            return GoalProgress(g, "missed", "No Super Bowl this season")
        if not started:
            return GoalProgress(g, "not_started", "The season hasn't started")
        if now.over:
            return GoalProgress(g, "on_track", "Still in the playoffs")
        inside = now.me.key in now.table.seeds(now.me.conference)[:4]
        return GoalProgress(g, on(inside), f"{now.all.text()}, {_place(now.place)} in the "
                                           f"{now.me.division}")
    diff = now.record.points_for - now.record.points_against
    text = f"{'+' if diff > 0 else ''}{diff} points"
    if now.over:
        return GoalProgress(g, "met" if diff > 0 else "missed", text)
    if not started:
        return GoalProgress(g, "not_started", "No games played yet")
    return GoalProgress(g, on(diff > 0), text)


def progress(conn: Connection, meta: CareerMeta, state: CoachState) -> list[GoalProgress]:
    """This season's goals and how they stand, while he coaches the club this season."""
    if state.status != "employed" or state.since > meta.season:
        return []
    teams = load_nfl_teams(conn, meta.season)
    s = _season(conn, meta, teams)
    now = _Now(conn, meta, teams)
    return [_judge(now, g, s.expected or 8.5) for g in season_goals(meta, teams, s)]


# --- The hot seat ---------------------------------------------------------------------------------


def _last(state: CoachState, meta: CareerMeta) -> CoachSeason | None:
    return next((h for h in reversed(state.history)
                 if h.season == meta.season - 1 and h.team == meta.team), None)


def hot_seat(conn: Connection, meta: CareerMeta, state: CoachState) -> dict[str, Any]:
    """docs/SEASON.md's HotSeat for the user at his club (a tie is half a win)."""
    cfg = load_nfl_coach()
    c, effects = cfg.hot_seat, cfg.goals
    teams = load_nfl_teams(conn, meta.season)
    s = _season(conn, meta, teams)
    now = _Now(conn, meta, teams)
    expected = s.expected or cfg.expected.even
    w, l_, t = now.all.w, now.all.l, now.all.t
    if state.since > meta.season:  # hired for next season: this record isn't his
        w = l_ = t = 0
    total = max(1, len(now.regular) or 17)
    projected = w + t / 2 + (total - w - l_ - t) * expected / total
    last = _last(state, meta)
    last_short = 0.0 if last is None or last.expected_wins is None else max(
        0.0, last.expected_wins - last.wins - last.ties / 2)
    goal_heat = heat(progress(conn, meta, state), effects)
    before = 0.0 if last is None or not last.goals else last_heat(
        sum(g.met for g in last.goals), sum(not g.met for g in last.goals), effects)
    value = (c.base + c.per_win_short * (expected - projected) + c.last_season * last_short
             - c.reputation * (state.reputation - 50)
             - (c.first_season if state.since == meta.season else 0.0) + goal_heat + before)
    value = max(0.0, min(100.0, value))
    goals = season_goals(meta, teams, s)
    return {"value": round(value), "label": c.label(value), "expected_wins": expected,
            "goal": goals[0].text if goals else None, "wins": w, "losses": l_, "ties": t,
            "projected_wins": round(projected, 1),
            "firing": coaching.firing_on(meta) and state.status == "employed",
            "goals_heat": round(goal_heat, 1), "last_goals_heat": round(before, 1)}


def goals_view(conn: Connection, meta: CareerMeta, state: CoachState) -> dict[str, Any] | None:
    """The owner's goals this season (with progress), and last season's verdict here."""
    if state.status != "employed":
        return None
    cfg = load_nfl_coach().goals
    e = cfg.effects
    items = progress(conn, meta, state)
    last = _last(state, meta)
    return {"season": meta.season, "school": meta.school,
            "starts_next_season": state.since > meta.season,
            "goals": [p.out() for p in items], "heat": round(heat(items, cfg), 1),
            "last": None if last is None or not last.goals else {
                "season": last.season, "met": sum(g.met for g in last.goals),
                "total": len(last.goals),
                "heat": round(last_heat(sum(g.met for g in last.goals),
                                        sum(not g.met for g in last.goals), cfg), 1)},
            "effects": {"heat_per_missed": e.heat_per_missed, "heat_per_met": e.heat_per_met,
                        "heat_cap": e.heat_cap, "reputation_per_met": e.reputation_per_met,
                        "reputation_per_missed": e.reputation_per_missed}}


# --- The seasons in his history -------------------------------------------------------------------


def _entry(conn: Connection, meta: CareerMeta, state: CoachState, *,
           outcome: Literal["coached", "fired", "left"] = "coached",
           note: str | None = None) -> CoachSeason:
    """The club's season as his history keeps it. The record is the regular season's."""
    teams = load_nfl_teams(conn, meta.season)
    now, s = _Now(conn, meta, teams), _season(conn, meta, teams)
    seeded = now.me.key in now.seeds
    result, won = None, 0
    for r in now.playoffs:
        if r.status != "final":
            continue
        home = r.home_id == now.me.id
        ours, theirs = (r.home_score, r.away_score) if home else (r.away_score, r.home_score)
        won += ours > theirs
        if r.round == "super-bowl":
            result = "Won the Super Bowl" if ours > theirs else "Lost the Super Bowl"
        else:
            result = f"{'Won' if ours > theirs else 'Lost'} in {ROUND_NAMES[r.round]}"
    if seeded and result is None:
        result = "In the playoffs"
    goals = [GoalResult(kind=p.goal.kind, text=p.goal.text, met=p.status == "met",
                        progress=p.progress) for p in settled(progress(conn, meta, state))]
    final = next((r for r in now.playoffs if r.round == "super-bowl"), None)
    return CoachSeason(
        season=meta.season, league="nfl", team=now.me.key, school=now.me.name, wins=now.all.w,
        losses=now.all.l, ties=now.all.t, conf_wins=now.record.division.w,
        conf_losses=now.record.division.l, expected_wins=s.expected,
        conference_champion=final is not None,
        division_champion=now.over and now.place == 1,
        playoff_seed=now.seeds.index(now.me.key) + 1 if seeded else None,
        playoff_wins=won, playoff_result=result,
        champion=result == "Won the Super Bowl", reputation=state.reputation, outcome=outcome,
        note=note, goals=goals)


def season_end(conn: Connection, meta: CareerMeta) -> None:
    """After the Super Bowl: the season he finished at his club, and his reputation's move."""
    s = read_season(conn, meta.season)
    state = coaching.read_coach(conn)
    if s.ended or state is None:
        return
    s.ended = True
    write_season(conn, s)
    if state.status != "employed" or state.since > meta.season:
        return
    r, effects = load_nfl_coach().reputation, load_nfl_coach().goals.effects
    entry = _entry(conn, meta, state)
    met = sum(g.met for g in entry.goals)
    delta = (r.per_win_over * (entry.wins + entry.ties / 2 - (entry.expected_wins or entry.wins))
             + r.division_title * entry.division_champion
             + r.playoffs * (entry.playoff_seed is not None)
             + r.playoff_win * entry.playoff_wins
             + r.conference_title * entry.conference_champion
             + r.super_bowl * entry.champion
             + effects.reputation_per_met * met
             - effects.reputation_per_missed * (len(entry.goals) - met))
    delta = max(-r.max_change, min(r.max_change, delta))
    state.reputation = round(max(0.0, min(100.0, state.reputation + delta)), 1)
    entry.reputation = state.reputation
    state.history.append(entry)
    coaching.write_coach(conn, state)


# --- The verdict, the openings and the offers -----------------------------------------------------


def next_step(conn: Connection, meta: CareerMeta, state: NflState) -> tuple[date, str] | None:
    """The job market's next step this season, or None. An NFL user's is the day after the
    regular season; a college coach's (coach mode only) waits until his own season is over."""
    if not state.scheduled:
        return None
    nfl = meta.league == "nfl"
    if not nfl and meta.mode != "coach":
        return None
    s = read_season(conn, meta.season)
    if s.closes is not None:
        return date.fromisoformat(s.closes), CLOSING
    if s.verdict or not state.seeds:
        return None
    coach = coaching.read_coach(conn)
    if coach is None or coach.status == "retired":
        return None
    if not nfl:
        from cfbcoach.career.postseason import read_state as college_state

        if not college_state(conn, meta.season).done:
            return None
    last = conn.execute(select(func.max(nfl_game.c.date)).where(
        nfl_game.c.season == meta.season, nfl_game.c.kind == "regular")).scalar()
    return date.fromisoformat(str(last)) + timedelta(days=1), VERDICT


def run_step(conn: Connection, meta: CareerMeta, sim: Simulator, day: date, kind: str
             ) -> list[str]:
    """Run ``nfl_jobs`` or ``nfl_offers`` (not committed). Returns the headlines."""
    s = read_season(conn, meta.season)
    today = max(day, date.fromisoformat(meta.game_date))
    stamp = meta.model_copy(update={"game_date": today.isoformat()})
    desk = NewsDesk(conn, meta.season)
    if kind == CLOSING:
        s.closes = None
        write_season(conn, s)
        coaching.expire_offers(conn, stamp, load_teams_info(conn, meta.season), desk, sim)
        return []
    s.verdict = True
    write_season(conn, s)
    fired = meta.league == "nfl" and _verdict(conn, stamp, desk)
    offers = _offers(conn, stamp, today)
    if offers:
        s.closes = (today + timedelta(days=load_nfl_coach().jobs.days)).isoformat()
        write_season(conn, s)
        names = ", ".join(o.school for o in offers)
        closes = date.fromisoformat(s.closes)
        desk.post(today.isoformat(), "coach", None,
                  f"Job offer{'s' if len(offers) != 1 else ''} for {meta.coach}",
                  f"{names} {'want' if len(offers) != 1 else 'wants'} you as head coach. Decide "
                  f"by {closes:%B} {closes.day}.")
    return desk.headlines if fired or offers else []


def waiting(conn: Connection) -> bool:
    """Whether the job market has something for the user to decide (Continue stops)."""
    state = coaching.read_coach(conn)
    return bool(coaching.open_offers(state)) or (state is not None
                                                 and state.status == "unemployed")


def _verdict(conn: Connection, meta: CareerMeta, desk: NewsDesk) -> bool:
    """The owner's verdict. A club in the playoffs keeps its coach. True when he's fired."""
    state = coaching.read_coach(conn)
    if state is None or state.status != "employed" or state.since > meta.season \
            or not coaching.firing_on(meta):
        return False
    c = load_nfl_coach().hot_seat
    now = _Now(conn, meta, load_nfl_teams(conn, meta.season))
    if now.me.key in now.seeds:
        return False
    value = hot_seat(conn, meta, state)["value"]
    if value < c.fire_from:
        return False
    p = c.fire_chance_at_100 * (value - c.fire_from) / max(1.0, 100 - c.fire_from)
    if not chance(derive_random(meta.seed, "nfl-fired", meta.season, meta.team), p):
        return False
    fire(conn, meta, state, desk)
    return True


def fire(conn: Connection, meta: CareerMeta, state: CoachState, desk: NewsDesk) -> None:
    r = load_nfl_coach().reputation
    me = load_nfl_teams(conn, meta.season).by_key[meta.team]
    entry = _entry(conn, meta, state, outcome="fired")
    record = f"{entry.wins}-{entry.losses}" + (f"-{entry.ties}" if entry.ties else "")
    entry.note = f"fired after a {record} season"
    state.reputation = round(max(0.0, min(100.0, state.reputation + r.fired)), 1)
    entry.reputation = state.reputation
    state.history.append(entry)
    state.status, state.contract = "unemployed", None
    coaching.write_coach(conn, state)
    clubs.leave(conn, me.id)
    headline = f"The {me.nickname} fire {meta.coach}"
    clubs.post(conn, meta, me.id, meta.game_date, headline,
               f"The {me.name} have fired head coach {meta.coach} after a {record} season.")
    desk.headlines.append(headline)


def salary(reputation: float) -> int:
    """What a club pays a coach of this reputation, US cents a year."""
    low, high = load_nfl_coach().contract.salary
    share = max(0.0, min(1.0, (reputation - 40) / 55))
    return round((low + (high - low) * share) / 25_000_000) * 25_000_000


def openings(conn: Connection, meta: CareerMeta, teams: NflTeams) -> list[NflTeam]:
    """The clubs looking for a coach after this regular season: out of the playoffs, a losing
    record, and fewer wins than their rosters promised."""
    from cfbcoach.nfl.season import standings

    j = load_nfl_coach().jobs
    table, bar = standings(conn, meta, teams), expected_wins(teams)
    state = read_state(conn, meta.season)
    inside = {k for ks in (state.seeds if state else {}).values() for k in ks}
    out = []
    for key, t in sorted(teams.by_key.items()):
        rec = table.records[key].overall
        short = bar[key] - rec.w - rec.t / 2
        if key in inside or key == meta.team or rec.pct >= j.fire_below or short <= 0:
            continue
        if chance(derive_random(meta.seed, "nfl-opening", meta.season, key),
                  min(j.fire_most, j.fire_per_win_short * short)):
            out.append(t)
    return out


def _offers(conn: Connection, meta: CareerMeta, day: date) -> list[Offer]:
    """The jobs offered to the user (coach mode), NFL clubs' first. Written to his state when
    there are any."""
    state = coaching.read_coach(conn)
    if meta.mode != "coach" or state is None or state.status == "retired":
        return []
    j, years = load_nfl_coach().jobs, load_nfl_coach().contract.years.new_job
    teams = load_nfl_teams(conn, meta.season)
    working = state.status == "employed"
    nfl = meta.league == "nfl"
    if nfl and working:
        s = read_state(conn, meta.season)
        if s is not None and any(meta.team in ks for ks in s.seeds.values()):
            return []  # his season isn't over: nobody calls
    order = [t.key for t in ranking(teams)]
    mine = teams.by_key[meta.team].overall or 0 if nfl else 0
    expires = (day + timedelta(days=j.days)).isoformat()
    out: list[Offer] = []
    for t in sorted(openings(conn, meta, teams), key=lambda t: order.index(t.key)):
        share = 1 - order.index(t.key) / max(1, len(order) - 1)
        bar = j.bar[0] + (j.bar[1] - j.bar[0]) * share + (0 if nfl else j.from_college)
        if state.reputation < bar or (nfl and working and (t.overall or 0) < mine + j.step_up):
            continue
        if len(out) < j.max and chance(derive_random(
                meta.seed, "nfl-job-offer", meta.season, t.key), j.chance):
            out.append(Offer(team=t.key, school=t.name, league="nfl",
                             prestige=round(100 * share), salary=salary(state.reputation),
                             years=years, expires=expires))
    if nfl:
        out += _college_offers(conn, meta, state, expires, working)
    if out:
        state.offers, state.offers_season = out, meta.season
        coaching.write_coach(conn, state)
    return out


def _college_offers(conn: Connection, meta: CareerMeta, state: CoachState, expires: str,
                    working: bool) -> list[Offer]:
    """Colleges that would change coaches for him: the biggest programs his reputation reaches."""
    c = load_nfl_coach().jobs.college
    teams = load_teams_info(conn, meta.season)
    p = c.working_chance if working else c.chance
    fits = [t for t in sorted((t for t in teams.by_key.values() if t.level == "FBS"),
                              key=lambda t: (-t.prestige, t.key))
            if t.prestige <= state.reputation + c.above_reputation
            and (not working or t.prestige >= c.working_prestige)][:c.pool]
    out = [Offer(team=t.key, school=t.school, prestige=t.prestige,
                 salary=coaching.salary_for(t.prestige),
                 years=load_coach().contract.years.new_job, expires=expires)
           for t in fits if chance(derive_random(meta.seed, "nfl-college-offer", meta.season,
                                                 t.key), p)]
    return out[:c.max]


# --- Moving ---------------------------------------------------------------------------------------


def move(conn: Connection, meta: CareerMeta, teams: Teams, offer: Offer, desk: NewsDesk,
         sim: Simulator) -> CareerMeta:
    """Take ``offer`` when the NFL is on either side of the move. His first season there is the
    next one. Returns the career's meta (written)."""
    state = coaching.ensure_coach(conn, meta, teams)
    where = offer.school
    if state.status == "employed":
        _leave(conn, meta, teams, state, f"left for {where}", desk, sim)
    turned_down = [o for o in state.offers if o.status == "open" and o is not offer]
    for o in turned_down:
        o.status = "declined"
    offer.status = "accepted"
    state.status, state.since = "employed", meta.season + 1
    state.contract = Contract(years=offer.years, salary=offer.salary, signed=meta.season)
    coaching.write_coach(conn, state)
    s = read_season(conn, meta.season)
    s.closes, s.college_on = None, True
    s.seen = []  # his new club's decisions are new to him
    write_season(conn, s)
    if offer.league == "nfl":
        t = load_nfl_teams(conn, meta.season).by_key[offer.team]
        moved = meta.model_copy(update={"league": "nfl", "team": t.key, "school": t.name,
                                        "abbr": t.abbr})
        write_career(conn, moved)
        clubs.take_over(conn, moved, sim)
        headline = f"The {t.nickname} hire {meta.coach}"
        clubs.post(conn, moved, t.id, meta.game_date, headline,
                   f"{meta.coach} is the new head coach and general manager of the {t.name}: "
                   f"{offer.years} years at ${offer.salary / 100:,.0f} a year."
                   + ("" if gm.ran_one(conn) else " Your assistant GM runs the front office until "
                      "you take it over, under Front office."))
    else:
        moved = _to_college(conn, meta, teams, teams.by_key[offer.team], offer, desk, sim)
    gm.new_job(conn, moved)
    if meta.league == "ncaa" or offer.league == "ncaa":
        from cfbcoach.career.staff import fill_head_job

        books = coaching._books(conn, sim, moved)
        user_id = teams.by_key[offer.team].id if offer.league == "ncaa" else None
        jobs = [teams.by_key[o.team] for o in turned_down if o.league == "ncaa"]
        if meta.league == "ncaa" and meta.team != offer.team:
            jobs.append(teams.by_key[meta.team])
        for t_ in jobs:
            fill_head_job(conn, moved, t_, books, desk, user_id=user_id)
    from cfbcoach.career.pro_loop import settle

    return settle(conn, moved)


def _leave(conn: Connection, meta: CareerMeta, teams: Teams, state: CoachState, note: str,
           desk: NewsDesk, sim: Simulator) -> None:
    """Out of his job for another: the season in his history, and the old team without him."""
    done = next((h for h in state.history if h.season == meta.season and h.team == meta.team),
                None)
    if done is not None:  # the season is over and already there
        done.outcome, done.note = "left", note
    elif state.since <= meta.season:
        if meta.league == "nfl":
            state.history.append(_entry(conn, meta, state, outcome="left", note=note))
        else:
            state.history.append(coaching._season_entry(conn, meta, teams.by_key[meta.team],
                                                        state, outcome="left", note=note))
    if meta.league == "nfl":
        clubs.leave(conn, teams.by_key[meta.team].id)
        return
    old = teams.by_key[meta.team]
    conn.execute(depth_chart.delete().where(depth_chart.c.team_id == old.id))
    coaching._decommits(conn, meta, old)
    conn.execute(update(staff).where(staff.c.is_user.is_(True)).values(team_id=None))


def _to_college(conn: Connection, meta: CareerMeta, teams: Teams, new: TeamRow, offer: Offer,
                desk: NewsDesk, sim: Simulator) -> CareerMeta:
    """The user's first day at a college: the head coach there makes way for him."""
    from cfbcoach.career.depth import fill_depth
    from cfbcoach.career.rosterplan import refresh
    from cfbcoach.defs.management import load_management

    was = conn.execute(select(staff).where(staff.c.team_id == new.id, staff.c.role == "HC",
                                           staff.c.status == "active",
                                           staff.c.is_user.is_(False))).first()
    if was is not None:
        conn.execute(update(staff).where(staff.c.id == was.id).values(team_id=None))
        conn.execute(staff_history.insert(), [{
            "staff_id": was.id, "season": meta.season, "team_id": new.id, "role": "HC",
            "event": "replaced", "note": f"by {meta.coach}"}])
    conn.execute(update(staff).where(staff.c.is_user.is_(True)).values(
        team_id=new.id, salary=offer.salary, contract_years=offer.years))
    moved = meta.model_copy(update={"league": "ncaa", "team": new.key, "school": new.school,
                                    "abbr": new.abbr})
    write_career(conn, moved)
    conn.execute(update(team_state).where(team_state.c.team_id == new.id)
                 .values(practice=load_management().practice.default))
    fill_depth(conn, sim, new.key, season=meta.season)
    refresh(conn, moved, force=True)
    desk.post(meta.game_date, "coach", new, f"{new.school} hires {meta.coach}",
              f"{meta.coach} is the new head coach of the {new.school} {new.nickname}: "
              f"{offer.years} years at ${offer.salary / 100:,.0f} a year.")
    return moved


# --- Starting in the NFL --------------------------------------------------------------------------


def career_openings(conn: Connection, season: int) -> list[NflTeam]:
    """Coach mode's first jobs: a few of the league's weakest clubs, the same for a world."""
    from cfbcoach.career.new import _world_seed

    c = load_nfl_coach().start
    pool = list(reversed(ranking(load_nfl_teams(conn, season))))[:c.pool]
    rng = derive_random(_world_seed(conn), "nfl-openings", season)
    picked = [pool.pop(randint(rng, 0, len(pool) - 1)) for _ in range(min(c.openings, len(pool)))]
    return sorted(picked, key=lambda t: t.name)


def start(conn: Connection, meta: CareerMeta, sim: Simulator,
          assistant: bool = False) -> CoachState:
    """A career that begins in the NFL (``meta`` written): the coach, his club and its staff, and
    the season's goals. He is on college football's books as a head coach without a team, so a
    college can hire him one day. ``assistant``: his assistant GM runs the front office."""
    from cfbcoach.career.staff import SKILLS
    from cfbcoach.defs.management import load_management

    cfg = load_nfl_coach()
    teams = load_nfl_teams(conn, meta.season)
    place = 1 + [t.key for t in ranking(teams)].index(meta.team)
    rep = (load_coach().reputation.coach_start if meta.mode == "coach" else
           cfg.start.classic_base + cfg.start.classic_per_rank * (len(teams.by_key) / 2 - place))
    years = cfg.contract.years.coach if meta.mode == "coach" else cfg.contract.years.classic
    state = CoachState(reputation=round(rep, 1), since=meta.season,
                       contract=Contract(years=years, salary=salary(rep), signed=meta.season))
    m = load_management().staff
    first, _, last = meta.coach.partition(" ")
    conn.execute(staff.insert(), [{
        "key": f"staff-{meta.season}-user", "first_name": first, "last_name": last or first,
        "team_id": None, "role": "HC", "is_user": True,
        **dict.fromkeys(SKILLS, m.user_head_coach), "offense": None, "defense": None, "age": 40,
        "salary": 0, "contract_years": 0, "status": "active"}])
    coaching.write_coach(conn, state)
    clubs.take_over(conn, meta, sim)
    gm.hand_over(conn, meta, assistant)
    new_season(conn, meta)
    return state


def check_start(conn: Connection, mode: str, key: str, season: int) -> NflTeam:
    """The club a new career asks for, checked (``CareerError``)."""
    found = load_nfl_teams(conn, season).by_key.get(key)
    if found is None:
        raise CareerError(f"{key!r} isn't an NFL club")
    if mode == "coach" and key not in {t.key for t in career_openings(conn, season)}:
        raise CareerError(f"the {found.nickname} aren't one of the openings")
    return found

