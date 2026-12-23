"""The athletic director's goals for each season (coach.yaml's ``goals``): two to four clear
targets set from the program as the season begins, their progress as it goes, and the verdict at
its end.

The goals are worked out, not stored: they come from what is fixed for a season once it starts
(the program's prestige, which drifts only at the rollover; the AD's expected wins, the finance
row; its conference; the rivals on its schedule), so reading them on any day of the season gives
the same goals. Their verdict is stored with the season in the coach's history
(``CoachSeason.goals``), so a later season can look back at it.

A goal's status: ``met`` or ``missed`` once settled; before that ``on_track`` or ``behind`` once
there is evidence to judge it by, and until then ``not_started`` (no game of the kind it counts
played yet) or ``in_progress`` (a recruiting class too young to judge as behind), or ``open`` (a
rivalry game still to play). Only ``on_track`` and ``behind`` count on the hot seat before the
end. They feed the hot seat (coach.py), bounded either way:
met goals cool it, missed ones heat it, and during the season goals still in play count by
``in_play_share``. At the season's end each goal met or missed moves reputation a little.
"""

import math
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal, Protocol

from sqlalchemy import Connection, func, select

from cfbcoach.career.meta import CareerMeta
from cfbcoach.career.postseason import (
    cfp_bracket,
    cfp_override,
    conference_champions,
    read_state,
    season_view,
)
from cfbcoach.career.teams import TeamRow, Teams
from cfbcoach.defs.coach import GoalEffectsDef, GoalRuleDef, GoalsDef, load_coach
from cfbcoach.defs.postseason import load_postseason
from cfbcoach.defs.season import load_season_config
from cfbcoach.persistence.schema import finance, game, poll

Status = Literal["met", "missed", "on_track", "behind", "open", "not_started", "in_progress"]
SETTLED = ("met", "missed")


class HasEffects(Protocol):
    """The goals' settings of either league (coach.yaml, or leagues/nfl/coach.yaml)."""

    @property
    def effects(self) -> GoalEffectsDef: ...


@dataclass(frozen=True)
class Goal:
    kind: str
    text: str  # "Win 8 games"
    target: int | None = None  # wins, a place in the conference or the class rankings
    opponent: str | None = None  # the rival's key


@dataclass(frozen=True)
class GoalProgress:
    goal: Goal
    status: Status
    progress: str  # "6 of 8 wins"

    def out(self) -> dict[str, Any]:
        return {"kind": self.goal.kind, "text": self.goal.text, "status": self.status,
                "progress": self.progress}


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _expected(conn: Connection, season: int, team_id: int) -> float:
    value = conn.execute(select(finance.c.expected_wins).where(
        finance.c.season == season, finance.c.team_id == team_id)).scalar()
    return float(value) if value is not None else 6.0


def _plays_conference_games(t: TeamRow, season: int) -> bool:
    if t.tier in ("IND", "FCS"):
        return False
    rule = load_season_config().scheduling.conference_rules(season).get(t.conference)
    return rule is not None and rule.games > 0


def _rival(conn: Connection, t: TeamRow, teams: Teams, season: int, within: int) -> TeamRow | None:
    """The rival he must beat: the most prestigious one on this season's schedule, no more than
    ``within`` below his own program."""
    keys = [r.teams[1] if r.teams[0] == t.key else r.teams[0]
            for r in load_season_config().rivalries if t.key in r.teams]
    rivals = [teams.by_key[k] for k in keys if k in teams.by_key
              and teams.by_key[k].prestige >= t.prestige - within]
    if not rivals:
        return None
    scheduled = {int(h) if int(h) != t.id else int(a) for h, a in conn.execute(
        select(game.c.home_id, game.c.away_id).where(
            game.c.season == season, game.c.kind == "regular",
            (game.c.home_id == t.id) | (game.c.away_id == t.id)))}
    playing = [r for r in rivals if r.id in scheduled]
    return min(playing, key=lambda r: (-r.prestige, r.key)) if playing else None


def _fits(rule: GoalRuleDef, prestige: int) -> bool:
    return rule.min_prestige <= prestige <= rule.max_prestige


def season_goals(conn: Connection, meta: CareerMeta, teams: Teams,
                 cfg: GoalsDef | None = None) -> list[Goal]:
    """The AD's goals for the user's school this season."""
    cfg = cfg or load_coach().goals
    t = teams.by_key[meta.team]
    conference = _plays_conference_games(t, meta.season)
    used: set[str] = set()
    out: list[Goal] = []
    for rule in cfg.rules:
        if len(out) >= cfg.most:
            break
        kind = rule.kind
        family = "conference" if kind in ("conference_title", "conference_top") else kind
        if family in used or not _fits(rule, t.prestige):
            continue
        goal: Goal | None = None
        if kind == "wins":
            n = round(_expected(conn, meta.season, t.id) + rule.offset)
            n = max(cfg.wins_lowest, min(cfg.wins_highest, n))
            goal = Goal(kind, f"Win {n} games", target=n)
        elif kind == "playoff":
            goal = Goal(kind, "Make the College Football Playoff")
        elif kind == "bowl":
            goal = Goal(kind, "Reach a bowl game", target=cfg.bowl_wins)
        elif kind == "conference_title" and conference:
            goal = Goal(kind, f"Win the {t.conference_name}", target=1)
        elif kind == "conference_top" and conference:
            size = len(teams.members(t.conference))
            top = rule.top if rule.top is not None else math.ceil((rule.share or 0.5) * size)
            top = max(1, min(size, top))
            goal = (Goal("conference_title", f"Win the {t.conference_name}", target=1)
                    if top == 1 else
                    Goal(kind, f"Finish in the top {top} of the {t.conference_name}",
                         target=top))
        elif kind == "rival":
            rival = _rival(conn, t, teams, meta.season, rule.within)
            if rival is not None:
                goal = Goal(kind, f"Beat {rival.school}", opponent=rival.key)
        elif kind == "recruiting":
            goal = Goal(kind, f"Sign a top-{rule.top or 30} recruiting class",
                        target=rule.top or 30)
        if goal is not None:
            out.append(goal)
            used.add(family)
    return out


# --- Progress -----------------------------------------------------------------------------------


class _Season:
    """What the goals read about the user's season, worked out once."""

    def __init__(self, conn: Connection, meta: CareerMeta, teams: Teams, final: bool) -> None:
        self.conn, self.meta, self.teams = conn, meta, teams
        self.team = teams.by_key[meta.team]
        self.state = read_state(conn, meta.season)
        self.done = final or self.state.done  # the season is over: every goal is settled
        tid = self.team.id
        self.wins = self.losses = self.left = self.regular = self.conference_played = 0
        self.kinds: set[str] = set()
        self.games: list[Any] = list(conn.execute(select(game).where(
            game.c.season == meta.season, (game.c.home_id == tid) | (game.c.away_id == tid))
            .order_by(game.c.date, game.c.id)))
        for g in self.games:
            self.kinds.add(str(g.kind))
            self.regular += g.kind == "regular"
            if g.status != "final":
                self.left += 1
                continue
            won = (g.home_score > g.away_score) == (g.home_id == tid)
            self.wins += won
            self.losses += not won
            self.conference_played += bool(g.conference_game) and g.kind == "regular"
        self.regular_over = meta.phase in ("postseason", "offseason") or self.done
        self.started = self.wins + self.losses > 0 or self.regular_over  # any evidence yet
        self._view: Any = None

    @property
    def view(self) -> Any:
        if self._view is None:
            self._view = season_view(self.conn, self.meta, self.teams)
        return self._view

    def projected(self) -> float:
        expected = _expected(self.conn, self.meta.season, self.team.id)
        per_game = expected / self.regular if self.regular else 0.5
        return self.wins + self.left * min(1.0, per_game)


def _latest_rank(conn: Connection, season: int, kind: str, team_id: int) -> int | None:
    week = conn.execute(select(func.max(poll.c.week)).where(
        poll.c.season == season, poll.c.poll == kind)).scalar()
    if week is None:
        return None
    rank = conn.execute(select(poll.c.rank).where(
        poll.c.season == season, poll.c.poll == kind, poll.c.week == week,
        poll.c.team_id == team_id)).scalar()
    return None if rank is None else int(rank)


def _class_rank(conn: Connection, class_year: int, team_id: int) -> tuple[int | None, int]:
    """The team's class rank by points (None: no one in it) and its size."""
    from cfbcoach.recruiting.queries import IN_CLASS, class_points
    from cfbcoach.recruiting.tables import recruit

    by_team: dict[int, list[float | None]] = {}
    for tid, rating in conn.execute(select(recruit.c.team_id, recruit.c.rating).where(
            recruit.c.class_year == class_year, recruit.c.status.in_(IN_CLASS),
            recruit.c.team_id.is_not(None))):
        by_team.setdefault(int(tid), []).append(None if rating is None else float(rating))
    if team_id not in by_team:
        return None, 0
    points = {tid: class_points(r) for tid, r in by_team.items()}
    mine = points[team_id]
    return 1 + sum(1 for tid, p in points.items() if p > mine), len(by_team[team_id])


def _games(n: int) -> str:
    return f"{n} {'game' if n == 1 else 'games'}"


def _wins(s: _Season, g: Goal) -> GoalProgress:
    n = g.target or 0
    text = f"{s.wins} of {n} wins"
    if s.wins >= n:
        return GoalProgress(g, "met", text)
    if s.done or (s.state.cfp is not None and s.wins + s.left < n):
        return GoalProgress(g, "missed", text)
    if not s.started:
        return GoalProgress(g, "not_started", f"{n} wins needed, {_games(s.left)} to play")
    status: Status = "on_track" if s.projected() >= n - 0.25 else "behind"
    return GoalProgress(g, status, f"{text}, {s.left} {'game' if s.left == 1 else 'games'} left"
                        if s.left else text)


def _bowl(s: _Season, g: Goal) -> GoalProgress:
    if s.kinds & {"bowl", "cfp"}:
        return GoalProgress(g, "met", "In the postseason")
    if s.state.cfp is not None or s.done:
        return GoalProgress(g, "missed", f"{s.wins}-{s.losses}: no bowl")
    n = g.target or 6
    if s.wins >= n:
        return GoalProgress(g, "on_track", f"Bowl-eligible at {s.wins}-{s.losses}")
    if not s.started:
        return GoalProgress(g, "not_started", f"{n} wins make a team bowl-eligible")
    status: Status = "on_track" if s.projected() >= n - 0.25 else "behind"
    return GoalProgress(g, status, f"{s.wins} wins: {n} make a team bowl-eligible")


def _playoff(s: _Season, g: Goal) -> GoalProgress:
    if s.state.cfp is not None:
        found = cfp_bracket(s.conn, s.meta.season, s.teams, s.state)
        if found is not None and s.team.key in found[0].teams:
            return GoalProgress(g, "met", "In the playoff")
        return GoalProgress(g, "missed", "Left out of the playoff")
    size = load_postseason().cfp.format_for(s.meta.season, cfp_override(s.meta)).teams
    cfp = _latest_rank(s.conn, s.meta.season, "cfp", s.team.id)
    ap = _latest_rank(s.conn, s.meta.season, "ap", s.team.id)
    if not s.started:  # a preseason ranking is no result
        where = f"#{ap} in the preseason AP poll" if ap is not None else "Season not started"
        return GoalProgress(g, "not_started", f"{where} ({size} teams get in)")
    if cfp is not None:
        return GoalProgress(g, "on_track" if cfp <= size else "behind",
                            f"#{cfp} in the CFP rankings ({size} teams get in)")
    if ap is not None:
        return GoalProgress(g, "on_track" if ap <= size else "behind",
                            f"#{ap} in the AP poll ({size} teams get in)")
    return GoalProgress(g, "behind", f"Unranked ({size} teams get in)")


def _standing(s: _Season) -> int:
    order: list[str] = s.view.standings(s.team.conference)
    return order.index(s.team.key) + 1 if s.team.key in order else len(order)


def _conference_title(s: _Season, g: Goal) -> GoalProgress:
    conf = s.team.conference
    title = [r for r in s.conn.execute(select(game).where(
        game.c.season == s.meta.season, game.c.kind == "title",
        game.c.key.like(f"%-title-{conf}")))]
    if title:
        r = title[0]
        teams_in = {s.teams.by_id[r.home_id].key, s.teams.by_id[r.away_id].key}
        if s.team.key not in teams_in:
            return GoalProgress(g, "missed", f"Not in the {s.team.conference_name} title game")
        if r.status == "final":
            won = (r.home_score > r.away_score) == (r.home_id == s.team.id)
            return GoalProgress(g, "met" if won else "missed",
                                "Won the title game" if won else "Lost the title game")
        return GoalProgress(g, "on_track", f"In the {r.name or 'title game'}")
    place = _standing(s)
    if s.regular_over:
        champs = conference_champions(s.conn, s.view)
        won = champs.get(conf) == s.team.key
        return GoalProgress(g, "met" if won else "missed",
                            "Conference champions" if won
                            else f"{_ordinal(place)} in the {s.team.conference_name}")
    if not s.conference_played:
        return GoalProgress(g, "not_started", "No conference games played yet")
    status: Status = "on_track" if place <= 2 else "behind"
    return GoalProgress(g, status, f"{_ordinal(place)} in the {s.team.conference_name}")


def _conference_top(s: _Season, g: Goal) -> GoalProgress:
    place, top = _standing(s), g.target or 1
    text = f"{_ordinal(place)} in the {s.team.conference_name} (top {top} needed)"
    if s.regular_over:
        return GoalProgress(g, "met" if place <= top else "missed", text)
    if not s.conference_played:
        return GoalProgress(g, "not_started", f"No conference games played yet (top {top} needed)")
    return GoalProgress(g, "on_track" if place <= top else "behind", text)


def _rival_goal(s: _Season, g: Goal) -> GoalProgress:
    rival = s.teams.by_key.get(g.opponent or "")
    games = [r for r in s.games if r.kind == "regular" and rival is not None
             and rival.id in (r.home_id, r.away_id)]
    if not games or rival is None:
        return GoalProgress(g, "open", "Not on the schedule")
    r = games[0]
    if r.status == "final":
        home = r.home_id == s.team.id
        mine, theirs = (r.home_score, r.away_score) if home else (r.away_score, r.home_score)
        won = mine > theirs
        return GoalProgress(g, "met" if won else "missed",
                            f"{'Won' if won else 'Lost'} {mine}-{theirs}")
    where = "vs" if r.neutral or r.home_id == s.team.id else "at"
    day = date.fromisoformat(str(r.date))
    return GoalProgress(g, "open", f"{day:%b} {day.day}, {where} {rival.school}")


def _recruiting(s: _Season, g: Goal) -> GoalProgress:
    """A class is judged behind only once it can be: from the early signing period, or once it
    has ``class_judged_at`` commits. Before that a class short of the mark is in progress (a
    class already inside it is on track)."""
    rank, size = _class_rank(s.conn, s.meta.season + 1, s.team.id)
    top = g.target or 30
    early = date.fromisoformat(s.meta.game_date) < _early_signing(s.meta)
    if rank is None:
        text = "No commitments yet"
        if s.done:
            return GoalProgress(g, "missed", text)
        return GoalProgress(g, "not_started" if early else "behind", text)
    text = f"#{rank} class, {size} {'commit' if size == 1 else 'commits'} (top {top} needed)"
    if s.done:
        return GoalProgress(g, "met" if rank <= top else "missed", text)
    if rank <= top:
        return GoalProgress(g, "on_track", text)
    young = early and size < load_coach().goals.class_judged_at
    return GoalProgress(g, "in_progress" if young else "behind", text)


def _early_signing(meta: CareerMeta) -> date:
    from cfbcoach.career.loop import career_calendar

    return career_calendar(meta).early_signing.start


_CHECKS = {"wins": _wins, "bowl": _bowl, "playoff": _playoff,
           "conference_title": _conference_title, "conference_top": _conference_top,
           "rival": _rival_goal, "recruiting": _recruiting}


def progress(conn: Connection, meta: CareerMeta, teams: Teams,
             goals: list[Goal] | None = None, *, final: bool = False) -> list[GoalProgress]:
    """Each goal's status and progress today (``final``: the season has just ended)."""
    goals = season_goals(conn, meta, teams) if goals is None else goals
    if not goals:
        return []
    s = _Season(conn, meta, teams, final)
    return [_CHECKS[g.kind](s, g) for g in goals]


def settled(items: list[GoalProgress]) -> list[GoalProgress]:
    """At the season's end (or a firing): anything not met counts as missed."""
    return [p if p.status in SETTLED else GoalProgress(p.goal, "missed", p.progress)
            for p in items]


def heat(items: list[GoalProgress], cfg: HasEffects | None = None) -> float:
    """This season's goals on the hot seat: + heats it, - cools it (bounded)."""
    e = (cfg or load_coach().goals).effects
    value = 0.0
    for p in items:
        if p.status == "missed":
            value += e.heat_per_missed
        elif p.status == "behind":
            value += e.in_play_share * e.heat_per_missed
        elif p.status == "met":
            value -= e.heat_per_met
        elif p.status == "on_track":
            value -= e.in_play_share * e.heat_per_met
    return max(-e.heat_cap, min(e.heat_cap, value))


def last_heat(met: int, missed: int, cfg: HasEffects | None = None) -> float:
    e = (cfg or load_coach().goals).effects
    return max(-e.last_cap, min(e.last_cap, e.last_missed * missed - e.last_met * met))


def reputation_change(met: int, missed: int, cfg: HasEffects | None = None) -> float:
    e = (cfg or load_coach().goals).effects
    return e.reputation_per_met * met - e.reputation_per_missed * missed


def announce(conn: Connection, meta: CareerMeta, teams: Teams, desk: Any) -> None:
    """The news as a season begins: the athletic director's goals for it."""
    from cfbcoach.career.coach import read_coach

    state = read_coach(conn)
    if state is not None and (state.status != "employed" or state.since > meta.season):
        return
    goals = season_goals(conn, meta, teams)
    if not goals:
        return
    t = teams.by_key[meta.team]
    listed = "; ".join(g.text for g in goals)
    desk.post(meta.game_date, "coach", t, f"The athletic director's goals for {meta.season}",
              f"{listed}. Meeting them cools your seat and lifts your reputation; missing them "
              f"heats it. Track them on Home and the Coach page.")
