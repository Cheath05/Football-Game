"""What the career pages read (docs/SEASON.md, "API"): the dashboard, a schedule, the scoreboard,
standings, polls and a game's report. Each returns the contract's shape as plain dicts; the API
validates them. Standings and records are worked out from ``game`` rows when asked.

Ranks shown beside teams are AP ranks: the latest poll on the dashboard and schedules, and on
the scoreboard the poll going into that week.
"""

import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import Connection, or_, select

from cfbcoach.career.meta import CareerError, CareerMeta, read_career
from cfbcoach.career.news import section_of
from cfbcoach.career.polls import latest_week, season_results
from cfbcoach.career.store import read_report
from cfbcoach.career.teams import TeamRow, Teams, load_teams_info, priors
from cfbcoach.core.rng import derive_seed
from cfbcoach.defs.season import load_season_config
from cfbcoach.persistence.schema import (
    STAT_GROUPS,
    game,
    news,
    player_game_stat,
    poll,
    team_game_stat,
    team_scheme,
)
from cfbcoach.persistence.schema import team as team_table
from cfbcoach.season.rankings import power_ratings
from cfbcoach.season.results import GameResult
from cfbcoach.season.standings import conference_standings

TIER_ORDER = {"P4": 0, "G6": 1, "IND": 2, "FCS": 3}
POLLS = ("ap", "coaches", "cfp")
TEAM_STAT_KEYS = (
    "first_downs", "first_downs_rush", "first_downs_pass", "first_downs_penalty", "plays",
    "total_yards", "yards_per_play", "rush_att", "rush_yds", "rush_td", "pass_comp", "pass_att",
    "pass_yds", "pass_td", "pass_int", "sacked", "sacked_yds", "third_conv", "third_att",
    "fourth_conv", "fourth_att", "red_zone_att", "red_zone_td", "penalties", "penalty_yds",
    "fumbles", "fumbles_lost", "turnovers", "punts", "punt_yds", "kick_returns",
    "kick_return_yds", "punt_returns", "punt_return_yds", "fg_made", "fg_att", "xp_made",
    "xp_att", "two_made", "two_att", "possession_seconds")
# How a rebuilt report orders each group's lines (the engine's own order isn't stored).
_LINE_ORDER = {"passing": ("att", "yds"), "rushing": ("car", "yds"), "receiving": ("rec", "yds"),
               "defense": ("tkl", "sacks"), "kicking": ("pts", "fga"),
               "punting": ("punts", "yds"), "returns": ("kr", "pr")}


class NotFound(CareerError):
    pass


class NotPlayed(CareerError):
    pass


@dataclass(frozen=True)
class Record:
    wins: int = 0
    losses: int = 0
    conf_wins: int = 0
    conf_losses: int = 0

    @property
    def overall(self) -> str:
        return f"{self.wins}-{self.losses}"

    @property
    def conference(self) -> str:
        return f"{self.conf_wins}-{self.conf_losses}"


@dataclass(frozen=True)
class ApPoll:
    season: int
    week: int
    ranks: dict[int, int]  # team id -> rank, the 25 ranked teams


def ap_poll(conn: Connection, season: int, week: int | None = None) -> ApPoll | None:
    """The AP poll going into ``week`` of ``season`` (the latest at or before it; with no week,
    the season's latest). Before the season's first poll, last season's final one, so a top-25
    team keeps its "#12" until the new season's poll is out. Two small queries."""
    for year, upto in ((season, week), (season - 1, None)):
        query = select(poll.c.week).where(poll.c.season == year, poll.c.poll == "ap")
        if upto is not None:
            query = query.where(poll.c.week <= upto)
        found = conn.execute(query.order_by(poll.c.week.desc()).limit(1)).scalar()
        if found is None:
            continue
        ranks = {int(tid): int(rank) for tid, rank in conn.execute(
            select(poll.c.team_id, poll.c.rank).where(
                poll.c.season == year, poll.c.poll == "ap", poll.c.week == found,
                poll.c.rank.is_not(None)))}
        return ApPoll(season=year, week=int(found), ranks=ranks)
    return None


class View:
    """One request's reading of the career: its meta, teams and the season's results."""

    def __init__(self, conn: Connection, season: int | None = None) -> None:
        self.conn = conn
        self.meta: CareerMeta = read_career(conn)
        self.season = self.meta.season if season is None else season
        self.teams: Teams = load_teams_info(conn, self.meta.season)
        self.results: list[GameResult] = season_results(conn, self.season, self.teams)

    def records(self, through_week: int | None = None) -> dict[str, Record]:
        tally: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
        for r in self.results:
            if through_week is not None and r.week > through_week:
                continue
            for team_key in (r.home, r.away):
                won = r.winner == team_key
                t = tally[team_key]
                t[0 if won else 1] += 1
                if r.conference:
                    t[2 if won else 3] += 1
        return {k: Record(*v) for k, v in tally.items()}

    def ap_ranks(self, week: int | None = None) -> dict[str, int]:
        """AP ranks from the poll going into ``week`` (the latest at or before it), or the
        latest poll; before the season's first poll, last season's final one (``ap_poll``)."""
        found = ap_poll(self.conn, self.season, week)
        if found is None:
            return {}
        return {self.teams.by_id[tid].key: rank for tid, rank in found.ranks.items()
                if tid in self.teams.by_id}

    def poll_ranks(self, key: str, week: int) -> dict[str, int]:
        return {self.teams.by_id[tid].key: int(rank) for tid, rank in self.conn.execute(
            select(poll.c.team_id, poll.c.rank).where(
                poll.c.season == self.season, poll.c.poll == key, poll.c.week == week,
                poll.c.rank.is_not(None)))}

    def ranked(self, t: TeamRow, ranks: Mapping[str, int],
               records: Mapping[str, Record]) -> dict[str, Any]:
        """docs/SEASON.md's RankedTeam."""
        return {**t.brief(), "rank": ranks.get(t.key),
                "record": records.get(t.key, Record()).overall}

    def line(self, row: Any, ranks: Mapping[str, int],
             records: Mapping[str, Record]) -> dict[str, Any]:
        """docs/SEASON.md's GameLine."""
        home, away = self.teams.by_id[row.home_id], self.teams.by_id[row.away_id]
        return {"game_id": row.id, "season": row.season, "week": row.week, "date": row.date,
                "kind": row.kind, "name": row.name, "neutral": bool(row.neutral),
                "conference_game": bool(row.conference_game), "status": row.status,
                "home": {**self.ranked(home, ranks, records), "score": row.home_score},
                "away": {**self.ranked(away, ranks, records), "score": row.away_score},
                "overtimes": int(row.overtimes or 0)}

    def games(self, *conditions: Any) -> list[Any]:
        return list(self.conn.execute(select(game).where(game.c.season == self.season,
                                                         *conditions)
                                      .order_by(game.c.week, game.c.date, game.c.key)))

    def team(self, key: str) -> TeamRow:
        found = self.teams.by_key.get(key)
        if found is None and self.meta.league == "nfl" and key == self.meta.team:
            return self.teams.by_key[key]  # his NFL club (career/teams.py)
        if found is None:
            raise NotFound(f"no team {key!r}")
        return found


# --- The routes' answers ----------------------------------------------------------------------


def dashboard(conn: Connection) -> dict[str, Any]:
    view = View(conn)
    if view.meta.league == "nfl":
        return _pro_dashboard(view)
    meta = view.meta
    user = view.team(meta.team)
    records = view.records()
    ap = view.ap_ranks()
    ranks = {key: _latest_rank(view, key, user.key) for key in POLLS}
    mine = view.games(or_(game.c.home_id == user.id, game.c.away_id == user.id))
    upcoming = [r for r in mine if r.status == "scheduled"]
    played = [r for r in mine if r.status == "final"]
    latest_ap = latest_week(conn, view.season, "ap")
    top = []
    if latest_ap is not None:
        for tid, _rank in conn.execute(select(poll.c.team_id, poll.c.rank).where(
                poll.c.season == view.season, poll.c.poll == "ap", poll.c.week == latest_ap,
                poll.c.rank.is_not(None)).order_by(poll.c.rank)):
            top.append(view.ranked(view.teams.by_id[tid], ap, records))
    items = _news_sections(conn, meta, user,
                           frozenset(t.id for t in view.teams.by_id.values()
                                     if t.conference == user.conference))
    return {
        "career": meta.model_dump(),
        "team": {**view.ranked(user, ap, records),
                 "conference_record": records.get(user.key, Record()).conference,
                 "ranks": ranks},
        "next_game": view.line(upcoming[0], ap, records) if upcoming else None,
        "last_game": view.line(played[-1], ap, records) if played else None,
        "top25": top,
        "standings": _tables(view, [user.conference], records, ap)[0],
        "news": items,
        "coach": _coach_brief(conn, meta, view.teams),
        "game_day": bool(upcoming) and game_day_game(conn) == upcoming[0].id,
    }


def _pro_dashboard(view: View) -> dict[str, Any]:
    from cfbcoach.nfl.home import dashboard as pro
    from cfbcoach.nfl.teams import load_nfl_teams

    conn, meta = view.conn, view.meta
    ap, records = view.ap_ranks(), view.records()
    top = [view.ranked(view.teams.by_key[k], ap, records)
           for k, _ in sorted(ap.items(), key=lambda kv: kv[1])[:25]]
    clubs = load_nfl_teams(conn, meta.season)
    rivals = clubs.divisions[clubs.division_of(meta.team)]
    items = _news_sections(conn, meta, view.team(meta.team),
                           frozenset(clubs.by_key[k].id for k in rivals))
    return pro(conn, top, items)


NEWS_PER_SECTION = 8  # Home keeps this many of each section's newest
NEWS_LOOK_BACK = 120  # of the season's newest items


def _news_sections(conn: Connection, meta: CareerMeta, user: TeamRow,
                   conference_ids: frozenset[int]) -> list[dict[str, Any]]:
    """The season's newest news, up to NEWS_PER_SECTION a section, each with its section;
    newest first. ``favorite`` marks what's about the user's favourite NFL team."""
    from cfbcoach.nfl import favorite

    fav = favorite.favorite(conn, meta)
    taken: Counter[str] = Counter()
    out = []
    for n in conn.execute(select(news.c.date, news.c.kind, news.c.team_id, news.c.headline,
                                 news.c.body).where(news.c.season == meta.season)
                          .order_by(news.c.date.desc(), news.c.id.desc())
                          .limit(NEWS_LOOK_BACK)):
        section = section_of(n.kind, n.team_id, user.id, conference_ids, meta.league)
        if taken[section] < NEWS_PER_SECTION:
            taken[section] += 1
            out.append({"date": n.date, "kind": n.kind, "section": section,
                        "headline": n.headline, "body": n.body,
                        "favorite": section == "nfl"
                        and favorite.is_about(fav, n.team_id, n.headline)})
    return out


def game_day_game(conn: Connection) -> int | None:
    """The user's game when Continue stopped on its day, still to play (watch it or sim it)."""
    from cfbcoach.career.postseason import read_state

    meta = read_career(conn)
    if meta.league == "nfl":
        from cfbcoach.career import pro_loop

        return pro_loop.game_day_game(conn, meta)
    day = read_state(conn, meta.season).extra.get("game_day")
    if not day:
        return None
    teams = load_teams_info(conn, meta.season)
    user = teams.by_key[meta.team].id
    found = conn.execute(select(game.c.id).where(
        game.c.season == meta.season, game.c.date == day, game.c.status == "scheduled",
        or_(game.c.home_id == user, game.c.away_id == user))).scalar()
    return None if found is None else int(found)


def _coach_brief(conn: Connection, meta: Any, teams: Any) -> dict[str, Any]:
    """The coach on Home: status, reputation, the hot seat and open offers."""
    from cfbcoach.career import coach

    state = coach.ensure_coach(conn, meta, teams)
    return {"status": state.status, "reputation": round(state.reputation, 1),
            "hot_seat": coach.hot_seat(conn, meta, teams, state)
            if state.status == "employed" else None,
            "offers": len(coach.open_offers(state))}


def _latest_rank(view: View, key: str, team_key: str) -> int | None:
    week = latest_week(view.conn, view.season, key)
    return None if week is None else view.poll_ranks(key, week).get(team_key)


def schedule(conn: Connection, team_key: str | None = None,
             season: int | None = None) -> dict[str, Any]:
    view = View(conn, season)
    if view.meta.league == "nfl" and team_key in (None, view.meta.team):
        from cfbcoach.nfl.queries import team_season

        pro = team_season(conn, view.meta.team, season)
        return {"team": pro["team"], "season": pro["season"], "games": pro["games"]}
    t = view.team(team_key or view.meta.team)
    records, ranks = view.records(), view.ap_ranks()
    rows = view.games(or_(game.c.home_id == t.id, game.c.away_id == t.id))
    return {"team": view.ranked(t, ranks, records), "season": view.season,
            "games": [view.line(r, ranks, records) for r in rows]}


def scoreboard(conn: Connection, season: int | None = None,
               week: int | None = None) -> dict[str, Any]:
    view = View(conn, season)
    rows = view.games()
    by_week: dict[int, list[Any]] = defaultdict(list)
    for r in rows:
        by_week[int(r.week)].append(r)
    if not by_week:
        raise NotFound(f"no games in {view.season}")
    # The latest week with a result (a game day's games can be played apart: the user's first).
    played = [w for w, games in by_week.items() if any(g.status == "final" for g in games)]
    chosen = week if week is not None else (max(played) if played else min(by_week))
    if chosen not in by_week:
        raise NotFound(f"no games in week {chosen} of {view.season}")
    ranks, records = view.ap_ranks(chosen), view.records(chosen)
    lines = [view.line(r, ranks, records) for r in by_week[chosen]]

    def order(line: dict[str, Any]) -> tuple[int, int, int, str, int]:
        sides = (line["home"], line["away"])
        fbs = any(s["level"] == "FBS" for s in sides)
        ranked = [s["rank"] for s in sides if s["rank"] is not None]
        return (0 if fbs else 1, -len(ranked), min(ranked, default=99), line["date"],
                line["game_id"])

    weeks = [{"week": w, "label": _week_label(w, games), "date": min(g.date for g in games),
              "played": w in played} for w, games in sorted(by_week.items())]
    return {"season": view.season, "week": chosen, "weeks": weeks,
            "games": sorted(lines, key=order)}


def _week_label(week: int, games: Sequence[Any]) -> str:
    """"Week 5" while the regular season lasts; then what the week holds."""
    kinds = {g.kind for g in games}
    if "regular" in kinds and "title" not in kinds:
        return f"Week {week}"
    if "title" in kinds:
        return "Championships"
    if any(g.kind == "cfp" and g.key.endswith("-final-1") for g in games):
        return "CFP Final"
    first = min(date.fromisoformat(g.date) for g in games)
    return f"Bowls, {first:%b} {first.day}"


def standings(conn: Connection, season: int | None = None,
              conference_key: str | None = None) -> dict[str, Any]:
    view = View(conn, season)
    if conference_key is not None:
        if conference_key not in view.teams.conference_names:
            raise NotFound(f"no conference {conference_key!r}")
        keys = [conference_key]
    else:
        keys = sorted((k for k, tier in view.teams.conference_tiers.items() if tier != "FCS"),
                      key=lambda k: (TIER_ORDER[view.teams.conference_tiers[k]],
                                     _short_name(view, k)))
    return {"season": view.season,
            "tables": _tables(view, keys, view.records(), view.ap_ranks())}


def _short_name(view: View, conference_key: str) -> str:
    for t in view.teams.by_key.values():
        if t.conference == conference_key:
            return t.conference_name
    return view.teams.conference_names[conference_key]


def _tables(view: View, keys: Sequence[str], records: Mapping[str, Record],
            ranks: Mapping[str, int]) -> list[dict[str, Any]]:
    """Standings tables, ranked by the conferences' tiebreakers (season/standings.py), with
    the power rating as the last word before the draw."""
    rules = load_season_config().scheduling.conference_rules(view.season)
    power = power_ratings(priors(view.teams), view.results, load_season_config().rankings.power)
    tables = []
    for key in keys:
        members = [t.key for t in view.teams.members(key)]
        rule = rules.get(key)
        divisions = rule.divisions if rule is not None and rule.games > 0 else None
        rows = conference_standings(members, view.results, divisions=divisions, ratings=power,
                                    draw_seed=derive_seed(view.meta.seed, "standings",
                                                          view.season, key))
        group = set(members)
        started = any(r.conference and r.home in group and r.away in group
                      for r in view.results)
        tables.append({
            "conference": key, "name": _short_name(view, key),
            # Conference records rank the table once its conference games start (season/
            # standings.py); before that, overall records.
            "ordered_by": "conference" if started else "overall",
            "rows": [{"team": view.ranked(view.teams.by_key[r.team], ranks, records),
                      "conf_w": r.conference_wins, "conf_l": r.conference_losses,
                      "w": r.wins, "l": r.losses, "pf": r.points_for, "pa": r.points_against,
                      "streak": r.streak, "division": r.division} for r in rows]})
    return tables


def rankings(conn: Connection, season: int | None = None, week: int | None = None,
             poll_key: str = "ap") -> dict[str, Any]:
    if poll_key not in POLLS:
        raise NotFound(f"no poll {poll_key!r}: ap, coaches or cfp")
    view = View(conn, season)
    found: list[int] = list(conn.execute(select(poll.c.week).distinct().where(
        poll.c.season == view.season, poll.c.poll == poll_key).order_by(poll.c.week))
        .scalars())
    weeks = [int(w) for w in found]
    if not weeks:
        return {"season": view.season, "week": week if week is not None else 0,
                "poll": poll_key, "weeks": [], "week_labels": {}, "rows": [], "others": []}
    chosen = week if week is not None else weeks[-1]
    if chosen not in weeks:
        raise NotFound(f"no {poll_key} poll for week {chosen}")
    earlier = [w for w in weeks if w < chosen]
    previous = view.poll_ranks(poll_key, earlier[-1]) if earlier else {}
    ap = view.ap_ranks(chosen)
    records = view.records(chosen - 1)  # the poll comes out before that week's games
    rows = conn.execute(select(poll.c.rank, poll.c.team_id, poll.c.points, poll.c.first_place)
                        .where(poll.c.season == view.season, poll.c.poll == poll_key,
                               poll.c.week == chosen)).all()
    committee = poll_key == "cfp"
    ranked = sorted((r for r in rows if r.rank is not None), key=lambda r: r.rank)
    others = sorted((r for r in rows if r.rank is None), key=lambda r: (-(r.points or 0),
                                                                          r.team_id))
    return {
        "season": view.season, "week": chosen, "poll": poll_key, "weeks": weeks,
        "week_labels": poll_labels(weeks, final=_season_over(view)),
        "rows": [{"rank": int(r.rank), "team": view.ranked(view.teams.by_id[r.team_id], ap,
                                                            records),
                  "points": None if committee else r.points,
                  "first_place": None if committee else r.first_place,
                  "previous": previous.get(view.teams.by_id[r.team_id].key)} for r in ranked],
        "others": [{"team": view.teams.by_id[r.team_id].brief(), "points": int(r.points or 0)}
                   for r in others],
    }


def poll_labels(weeks: Sequence[int], *, final: bool) -> dict[int, str]:
    """What the pages call each poll: "Preseason" (week 0), "Week 5", and "Final" for the last
    one once the regular season is over."""
    labels = {w: "Preseason" if w == 0 else f"Week {w}" for w in weeks}
    if final and weeks and weeks[-1] != 0:
        labels[weeks[-1]] = "Final"
    return labels


def _season_over(view: View) -> bool:
    from cfbcoach.career.postseason import college_phase

    return view.season < view.meta.season or college_phase(view.conn, view.meta) == "offseason"


def game_report(conn: Connection, game_id: int) -> dict[str, Any]:
    """The stored report of a user's game; otherwise one rebuilt from the box scores and
    player lines, with no plays, drives or scoring."""
    meta = read_career(conn)
    row = conn.execute(select(game).where(game.c.id == game_id)).first()
    if row is None:
        raise NotFound(f"no game {game_id}")
    if row.status != "final":
        raise NotPlayed(f"game {game_id} hasn't been played yet")
    stored = read_report(conn, game_id)
    if stored is not None:
        return stored
    teams = load_teams_info(conn, meta.season)
    home, away = teams.by_id[row.home_id], teams.by_id[row.away_id]
    schemes = {tid: (off, dfn) for tid, off, dfn in conn.execute(
        select(team_scheme.c.team_id, team_scheme.c.offense, team_scheme.c.defense)
        .where(team_scheme.c.team_id.in_([home.id, away.id])))}
    periods = json.loads(row.periods) if row.periods else {"home": [], "away": []}
    stats = {tid: json.loads(raw) for tid, raw in conn.execute(
        select(team_game_stat.c.team_id, team_game_stat.c.stats)
        .where(team_game_stat.c.game_id == game_id))}
    lines: dict[int, dict[str, list[dict[str, Any]]]] = {
        home.id: {g: [] for g in STAT_GROUPS}, away.id: {g: [] for g in STAT_GROUPS}}
    for r in conn.execute(select(player_game_stat).where(player_game_stat.c.game_id == game_id)):
        for g in STAT_GROUPS:
            raw = getattr(r, g)
            if raw is not None and r.team_id in lines:
                lines[r.team_id][g].append(json.loads(raw))
    for by_group in lines.values():
        for g, group_lines in by_group.items():
            first, second = _LINE_ORDER[g]
            group_lines.sort(key=lambda line: (-line.get(first, 0), -line.get(second, 0),
                                               line.get("name", "")))

    def team_line(t: TeamRow, side: str) -> dict[str, Any]:
        offense, defense = schemes.get(t.id, ("", ""))
        return {"key": t.key, "school": t.school, "nickname": t.nickname, "abbr": t.abbr,
                "color_primary": t.color_primary, "color_secondary": t.color_secondary,
                "level": t.level, "score": row.home_score if side == "home" else row.away_score,
                "periods": periods.get(side, []), "offense": offense, "defense": defense}

    zero = dict.fromkeys(TEAM_STAT_KEYS, 0)
    return {
        "version": 1, "key": row.key, "seed": meta.seed, "season": row.season,
        "neutral": bool(row.neutral), "home": team_line(home, "home"),
        "away": team_line(away, "away"), "overtimes": int(row.overtimes or 0),
        "winner": "home" if row.home_score > row.away_score else "away",
        "team_stats": {"home": stats.get(home.id, zero), "away": stats.get(away.id, zero)},
        "players": {"home": lines[home.id], "away": lines[away.id]},
        "scoring": [], "drives": [], "plays": [], "injuries": [],
    }


def current_ranks(conn: Connection) -> dict[str, Any]:
    """docs/SEASON.md's RanksOut: the AP top 25 as it stands, by team key, for the "#12" before
    a ranked team's name wherever a page shows one. The season's latest poll; before its first,
    last season's final one."""
    meta = read_career(conn)
    found = ap_poll(conn, meta.season)
    if found is None:
        return {"season": meta.season, "week": None, "label": None, "ranks": {}}
    keys = {int(r.id): str(r.key) for r in conn.execute(
        select(team_table.c.id, team_table.c.key).where(team_table.c.id.in_(list(found.ranks))))}
    found_weeks: list[int] = list(conn.execute(select(poll.c.week).distinct().where(
        poll.c.season == found.season, poll.c.poll == "ap").order_by(poll.c.week)).scalars())
    weeks = [int(w) for w in found_weeks]
    from cfbcoach.career.postseason import college_phase

    over = found.season < meta.season or college_phase(conn, meta) == "offseason"
    label = poll_labels(weeks, final=over).get(found.week, f"Week {found.week}")
    if found.season != meta.season:
        label = f"{found.season} {label.lower()}"
    return {"season": found.season, "week": found.week, "label": label,
            "ranks": {keys[tid]: rank for tid, rank in sorted(found.ranks.items(),
                                                               key=lambda item: item[1])
                      if tid in keys}}


def game_ranks(conn: Connection, game_id: int) -> dict[str, int | None]:
    """Both teams' AP ranks going into a game's week (the poll its scoreboard shows)."""
    row = conn.execute(select(game.c.season, game.c.week, game.c.home_id, game.c.away_id)
                       .where(game.c.id == game_id)).first()
    if row is None:
        return {"home": None, "away": None}
    found = ap_poll(conn, int(row.season), int(row.week))
    ranks = found.ranks if found is not None else {}
    return {"home": ranks.get(int(row.home_id)), "away": ranks.get(int(row.away_id))}


def game_lines(conn: Connection, game_ids: Sequence[int]) -> list[dict[str, Any]]:
    """GameLines for the given games (an advance's user games), in that order."""
    if not game_ids:
        return []
    if read_career(conn).league == "nfl":
        return _pro_lines(conn, game_ids)
    view = View(conn)
    records, ranks = view.records(), view.ap_ranks()
    rows = {r.id: r for r in view.games(game.c.id.in_(list(game_ids)))}
    return [view.line(rows[i], ranks, records) for i in game_ids if i in rows]


def _pro_lines(conn: Connection, game_ids: Sequence[int]) -> list[dict[str, Any]]:
    from cfbcoach.nfl.queries import NflView
    from cfbcoach.nfl.tables import nfl_game

    rows = {int(r.id): r for r in conn.execute(
        select(nfl_game).where(nfl_game.c.id.in_(list(game_ids))))}
    views = {s: NflView(conn, s) for s in sorted({int(r.season) for r in rows.values()})}
    return [views[int(rows[i].season)].line(rows[i]) for i in game_ids if i in rows]


def openings_briefs(teams: Sequence[TeamRow]) -> list[dict[str, Any]]:
    return [t.brief() for t in teams]
