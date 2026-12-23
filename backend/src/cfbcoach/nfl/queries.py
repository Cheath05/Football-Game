"""The NFL pages' answers (api/nfl.py; docs/NFL.md "What's built", N2b): the scoreboard, a team's
season, the standings with the power rankings, the playoff picture and bracket with the Super
Bowl's history, a game's box score, the awards and All-Pro teams, the NFL's leaders, and Home's
"Around the NFL"."""

import json
from collections import defaultdict
from datetime import date
from typing import Any

from sqlalchemy import Connection, func, or_, select

from cfbcoach.career.meta import CareerMeta, read_career
from cfbcoach.career.queries import _LINE_ORDER, TEAM_STAT_KEYS, NotFound, NotPlayed
from cfbcoach.defs.nfl_season import load_nfl_season
from cfbcoach.history.config import load_history
from cfbcoach.history.leaders import _line, _shown
from cfbcoach.history.stats import flat
from cfbcoach.nfl import favorite, replays, watch
from cfbcoach.nfl import season as nfl_season
from cfbcoach.nfl.awards import ALL_PRO, AWARDS
from cfbcoach.nfl.calendar import nfl_calendar
from cfbcoach.nfl.standings import NflStandings
from cfbcoach.nfl.state import read_state
from cfbcoach.nfl.stats import passer_rating, season_lines
from cfbcoach.nfl.tables import nfl_award, nfl_game, nfl_player_game_stat, nfl_team_game_stat
from cfbcoach.nfl.teams import NflTeam, NflTeams, has_nfl, load_nfl_teams
from cfbcoach.persistence.schema import STAT_GROUPS, champion, player

CONFERENCE_NAMES = {"afc": "AFC", "nfc": "NFC"}
ROUND_LABELS = {"wild-card": "Wild Card", "divisional": "Divisional",
                "conference": "Conference Championships"}
PLACES = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}


class NoNfl(NotFound):
    """The career's world has no NFL (built with ``--no-nfl``)."""


class NflView:
    """One request's reading of an NFL season."""

    def __init__(self, conn: Connection, season: int | None = None) -> None:
        if not has_nfl(conn):
            raise NoNfl("this career's world has no NFL")
        self.conn = conn
        self.meta: CareerMeta = read_career(conn)
        self.season = self.meta.season if season is None else season
        self.teams: NflTeams = load_nfl_teams(conn, self.season)
        self.records = nfl_season.records(conn, self.season, self.teams)
        self.state = read_state(conn, self.season)
        self._seeds: dict[str, int] | None = None
        # What can be watched: the coming game day's games (live), and the finished ones whose
        # setup was kept (again): docs/LIVE.md, "NFL games".
        coming = watch.game_day(conn, self.meta, self.state) \
            if self.season == self.meta.season else None
        self.coming = None if coming is None else coming.isoformat()
        self.again = replays.kept(conn, self.season)

    def watchable(self, r: Any) -> str | None:
        """"live", "again" or None."""
        if r.status == "final":
            return "again" if int(r.id) in self.again else None
        return "live" if r.date == self.coming else None

    def seeds(self) -> dict[str, int]:
        """Each playoff team's seed (once the regular season is over)."""
        if self._seeds is None:
            got = self.state.seeds if self.state is not None else {}
            self._seeds = {k: i for conf in got.values() for i, k in enumerate(conf, start=1)}
        return self._seeds

    def team(self, key: str) -> NflTeam:
        found = self.teams.by_key.get(key)
        if found is None:
            raise NotFound(f"no NFL team {key!r}")
        return found

    def side(self, t: NflTeam, score: int | None) -> dict[str, Any]:
        return {**t.brief(), "rank": None, "record": self.records.get(t.key, "0-0"),
                "score": score, "seed": self.seeds().get(t.key)}

    def line(self, r: Any) -> dict[str, Any]:
        """A GameLine (docs/SEASON.md), as the college pages show one, plus the NFL's round,
        site and seeds."""
        home, away = self.teams.by_id[r.home_id], self.teams.by_id[r.away_id]
        return {"league": "nfl", "game_id": int(r.id), "season": int(r.season),
                "week": int(r.week),
                "date": r.date, "kind": r.kind, "round": r.round, "name": r.name,
                "neutral": bool(r.neutral), "site": r.site,
                "conference_game": bool(r.conference_game),
                "division_game": bool(r.division_game), "status": r.status,
                "home": self.side(home, r.home_score), "away": self.side(away, r.away_score),
                "overtimes": int(r.overtimes or 0), "watch": self.watchable(r)}

    def games(self, *conditions: Any) -> list[Any]:
        return list(self.conn.execute(select(nfl_game).where(nfl_game.c.season == self.season,
                                                             *conditions)
                                      .order_by(nfl_game.c.week, nfl_game.c.date,
                                                nfl_game.c.key)))

    def standings(self) -> NflStandings:
        return nfl_season.standings(self.conn, self.meta, self.teams, self.season)

    def note(self) -> str | None:
        if self.state is None:
            return None
        return self.state.note

    def seasons(self) -> list[int]:
        found: list[int] = list(self.conn.execute(select(nfl_game.c.season).distinct()).scalars())
        return sorted({int(s) for s in found} | {self.meta.season}, reverse=True)


def week_label(week: int, rows: list[Any], season: int) -> str:
    rounds = {r.round for r in rows if r.round}
    if not rounds:
        return f"Week {week}"
    if "super-bowl" in rounds:
        return nfl_calendar(season).super_bowl_name
    return ROUND_LABELS.get(next(iter(rounds)), "Playoffs")


def game_of_the_week(view: NflView, rows: list[Any]) -> int | None:
    """The week's best game (season.yaml's ``game_of_week``): the two best teams by the power
    rankings going into it, less when they're far apart. None for a round of one game."""
    if len(rows) < 2:
        return None
    cfg = load_nfl_season().game_of_week
    rating = {r.team: r.rating for r in nfl_season.power(
        view.conn, view.meta, view.teams, int(rows[0].week) - 1, view.season)}

    def worth(r: Any) -> float:
        home = rating.get(view.teams.by_id[r.home_id].key, 0.0)
        away = rating.get(view.teams.by_id[r.away_id].key, 0.0)
        together = (home + away) / 2 - cfg.gap * abs(home - away)
        return float(together + (cfg.division if r.division_game else 0.0))

    return int(min(rows, key=lambda r: (-worth(r), r.key)).id)


def scoreboard(conn: Connection, season: int | None = None,
               week: int | None = None) -> dict[str, Any]:
    view = NflView(conn, season)
    by_week: dict[int, list[Any]] = defaultdict(list)
    for r in view.games():
        by_week[int(r.week)].append(r)
    if not by_week:
        return {"season": view.season, "week": None, "weeks": [], "games": [], "byes": [],
                "coming": None, "game_of_week": None, "favorite": view.meta.settings.nfl_team,
                "note": view.note(), "seasons": view.seasons()}
    played = [w for w, rows in by_week.items() if any(g.status == "final" for g in rows)]
    chosen = week if week is not None else (max(played) if played else min(by_week))
    if chosen not in by_week:
        raise NotFound(f"no NFL games in week {chosen} of {view.season}")
    playing = {tid for g in by_week[chosen] for tid in (g.home_id, g.away_id)}
    byes = [] if any(g.kind == "playoff" for g in by_week[chosen]) else [
        t.brief() for t in view.teams.by_id.values() if t.id not in playing]
    weeks = [{"week": w, "label": week_label(w, rows, view.season),
              "date": min(g.date for g in rows), "played": w in played}
             for w, rows in sorted(by_week.items())]
    coming = next((g for rows in by_week.values() for g in rows if g.date == view.coming
                   and g.status == "scheduled"), None)
    return {"season": view.season, "week": chosen, "weeks": weeks,
            "games": [view.line(r) for r in by_week[chosen]], "byes": byes,
            # the coming game day (its games can be watched) and the week's best game
            "coming": None if coming is None else {"date": coming.date, "week": int(coming.week)},
            "game_of_week": game_of_the_week(view, by_week[chosen]),
            "favorite": view.meta.settings.nfl_team,
            "note": view.note(), "seasons": view.seasons()}


def _row(view: NflView, table: NflStandings, key: str, clinched: dict[str, str]
         ) -> dict[str, Any]:
    rec = table.records[key]
    return {"team": view.team(key).brief(), "w": rec.overall.w, "l": rec.overall.l,
            "t": rec.overall.t, "pct": round(rec.overall.pct, 3), "record": rec.overall.text(),
            "division": rec.division.text(), "conference": rec.conference.text(),
            "home": rec.home.text(), "away": rec.away.text(), "pf": rec.points_for,
            "pa": rec.points_against, "diff": rec.points_for - rec.points_against,
            "streak": rec.streak, "seed": view.seeds().get(key),
            "clinched": clinched.get(key)}


def standings(conn: Connection, season: int | None = None) -> dict[str, Any]:
    """Each conference's divisions in order (the NFL's tiebreakers), its seeds as they stand,
    and the power rankings."""
    view = NflView(conn, season)
    table = view.standings()
    clinched = view.state.clinched if view.state is not None else {}
    final = bool(view.state and view.state.seeds)
    conferences = []
    for conf, divisions in view.teams.conferences.items():
        seeds = table.seeds(conf)
        conferences.append({
            "key": conf, "name": CONFERENCE_NAMES.get(conf, conf.upper()),
            "divisions": [{"name": d, "rows": [_row(view, table, k, clinched)
                                               for k in table.division_order(d)]}
                          for d in divisions],
            "seeds": [{"seed": i, "team": view.team(k).brief(),
                       "record": table.records[k].overall.text(),
                       "division_winner": i <= 4} for i, k in enumerate(seeds, start=1)]})
    return {"season": view.season, "seasons": view.seasons(), "final": final,
            "conferences": conferences, "power": power(view), "note": view.note()}


def power(view: NflView) -> list[dict[str, Any]]:
    weeks = nfl_season.weeks_played(view.conn, view.season)
    before = {r.team: r.rank for r in nfl_season.power(
        view.conn, view.meta, view.teams, weeks[-1] - 1 if weeks else None,
        view.season)} if len(weeks) > 1 else {}
    return [{"rank": r.rank, "team": view.team(r.team).brief(), "rating": r.rating,
             "record": view.records.get(r.team, "0-0"), "previous": before.get(r.team)}
            for r in nfl_season.power(view.conn, view.meta, view.teams, None, view.season)]


def playoffs(conn: Connection, season: int | None = None) -> dict[str, Any]:
    """The playoff picture (the seeds as they stand, or as they were set), the bracket by round,
    the champion and the Super Bowl's winners in this career."""
    view = NflView(conn, season)
    calendar = nfl_calendar(view.season)
    table = view.standings()
    provisional = not (view.state and view.state.seeds)
    seeds = view.state.seeds if view.state and view.state.seeds else {
        c: table.seeds(c) for c in view.teams.conferences}
    rounds = []
    for key in ("wild-card", "divisional", "conference", "super-bowl"):
        rows = view.games(nfl_game.c.round == key)
        rnd = calendar.round(key)
        rounds.append({"key": key, "name": calendar.super_bowl_name if key == "super-bowl"
                       else ROUND_LABELS[key], "dates": [d.isoformat() for d in rnd.days],
                       "games": [view.line(r) for r in rows]})
    site = calendar.super_bowl_site
    champ = conn.execute(select(champion.c.team_id).where(
        champion.c.season == view.season, champion.c.kind == nfl_season.NEWS_KIND)).scalar()
    return {"season": view.season, "seasons": view.seasons(), "provisional": provisional,
            "seeds": {c: [{"seed": i, "team": view.team(k).brief(),
                           "record": table.records[k].overall.text()}
                          for i, k in enumerate(keys, start=1)] for c, keys in seeds.items()},
            "rounds": rounds,
            "super_bowl": {"name": calendar.super_bowl_name, "number": calendar.super_bowl_number,
                           "date": calendar.super_bowl.isoformat(), "stadium": site.stadium,
                           "city": f"{site.city}, {site.state}"},
            "champion": None if champ is None else view.teams.by_id[int(champ)].brief(),
            "mvp": _award_rows(conn, view, view.season, "sb_mvp")[:1],
            "history": history(conn), "note": view.note()}


def history(conn: Connection) -> list[dict[str, Any]]:
    """Every Super Bowl played in this career, newest first."""
    out = []
    finals = conn.execute(select(nfl_game).where(nfl_game.c.round == "super-bowl",
                                                 nfl_game.c.status == "final")
                          .order_by(nfl_game.c.season.desc())).all()
    for r in finals:
        teams = load_nfl_teams(conn, int(r.season))
        home, away = teams.by_id[r.home_id], teams.by_id[r.away_id]
        win, lose = (home, away) if r.home_score > r.away_score else (away, home)
        hi, lo = max(r.home_score, r.away_score), min(r.home_score, r.away_score)
        out.append({"season": int(r.season), "name": r.name, "game_id": int(r.id),
                    "champion": win.brief(), "runner_up": lose.brief(),
                    "score": f"{hi}-{lo}" + (" (OT)" if r.overtimes else ""), "site": r.site})
    return out


def team_season(conn: Connection, team_key: str, season: int | None = None) -> dict[str, Any]:
    """An NFL team's season: its record and place, its division, its games and its stats."""
    view = NflView(conn, season)
    t = view.team(team_key)
    table = view.standings()
    order = table.division_order(t.division)
    clinched = view.state.clinched if view.state is not None else {}
    rows = view.games(or_(nfl_game.c.home_id == t.id, nfl_game.c.away_id == t.id))
    played = [r for r in rows if r.status == "final"]
    totals: dict[str, float] = defaultdict(float)
    raws: list[str] = list(conn.execute(select(nfl_team_game_stat.c.stats).where(
        nfl_team_game_stat.c.team_id == t.id,
        nfl_team_game_stat.c.game_id.in_([int(r.id) for r in played]))).scalars())
    for raw in raws:
        for k, v in json.loads(raw).items():
            if isinstance(v, int | float):
                totals[k] += float(v)
    n = len(played)
    points_for = sum(r.home_score if r.home_id == t.id else r.away_score for r in played)
    points_against = sum(r.away_score if r.home_id == t.id else r.home_score for r in played)
    stats = []
    if n:
        def per(key: str) -> float:
            return round(totals.get(key, 0.0) / n, 1)
        stats = [
            {"key": "points", "label": "Points per game", "value": round(points_for / n, 1)},
            {"key": "allowed", "label": "Points allowed per game",
             "value": round(points_against / n, 1)},
            {"key": "total_yards", "label": "Yards per game", "value": per("total_yards")},
            {"key": "pass_yds", "label": "Passing yards per game", "value": per("pass_yds")},
            {"key": "rush_yds", "label": "Rushing yards per game", "value": per("rush_yds")},
            {"key": "turnovers", "label": "Turnovers", "value": totals.get("turnovers", 0.0)},
            {"key": "sacked", "label": "Sacks allowed", "value": totals.get("sacked", 0.0)},
        ]
    leaders = _team_leaders(conn, view, t)
    place = order.index(t.key) + 1
    return {"team": view.side(t, None), "season": view.season, "seasons": view.seasons(),
            "record": view.records.get(t.key, "0-0"),
            "place": f"{PLACES.get(place, f'{place}th')} in the {t.division}",
            "seed": view.seeds().get(t.key), "clinched": clinched.get(t.key),
            "division": {"name": t.division,
                         "rows": [_row(view, table, k, clinched) for k in order]},
            "games": [view.line(r) for r in rows], "stats": stats, "leaders": leaders,
            "note": view.note()}


def _team_leaders(conn: Connection, view: NflView, t: NflTeam) -> list[dict[str, Any]]:
    """The team's leading passer, rusher, receiver and tackler this season."""
    totals, games, line_team = season_lines(conn, view.season)
    picks = (("Passing", "pass_yds", "yds"), ("Rushing", "rush_yds", "yds"),
             ("Receiving", "rec_yds", "yds"), ("Defense", "tkl", "tkl"))
    mine = {pid: flat(g) for pid, g in totals.items() if line_team.get(pid) == t.id}
    out = []
    names = {}
    if mine:
        names = {int(r.id): (f"{r.first_name} {r.last_name}", r.position) for r in conn.execute(
            select(player.c.id, player.c.first_name, player.c.last_name, player.c.position)
            .where(player.c.id.in_(sorted(mine))))}
    cfg = {d.group: d for d in load_history().leaders.stats}
    for group, key, _ in picks:
        best = max(mine.items(), key=lambda kv: (kv[1].get(key, 0.0), -kv[0]), default=None)
        if best is None or best[1].get(key, 0.0) <= 0 or best[0] not in names:
            continue
        pid, f = best
        name, position = names[pid]
        d = cfg.get(group)
        out.append({"group": group, "player": {"id": pid, "name": name, "position": position},
                    "value": f[key], "shown": f"{f[key]:,.0f}" if float(f[key]).is_integer()
                    else f"{f[key]:,.1f}",
                    "line": _line(d, f, games[pid]) if d is not None else ""})
    return out


def game_report(conn: Connection, game_id: int) -> dict[str, Any]:
    """An NFL game's report, rebuilt from its box score and player lines (no plays, except in
    the games of the user's own club)."""
    row = conn.execute(select(nfl_game).where(nfl_game.c.id == game_id)).first()
    if row is None:
        raise NotFound(f"no NFL game {game_id}")
    if row.status != "final":
        raise NotPlayed(f"NFL game {game_id} hasn't been played yet")
    meta = read_career(conn)
    teams = load_nfl_teams(conn, int(row.season))
    home, away = teams.by_id[row.home_id], teams.by_id[row.away_id]
    periods = json.loads(row.periods) if row.periods else {"home": [], "away": []}
    stats = {tid: json.loads(raw) for tid, raw in conn.execute(
        select(nfl_team_game_stat.c.team_id, nfl_team_game_stat.c.stats)
        .where(nfl_team_game_stat.c.game_id == game_id))}
    lines: dict[int, dict[str, list[dict[str, Any]]]] = {
        home.id: {g: [] for g in STAT_GROUPS}, away.id: {g: [] for g in STAT_GROUPS}}
    for r in conn.execute(select(nfl_player_game_stat)
                          .where(nfl_player_game_stat.c.game_id == game_id)):
        for g in STAT_GROUPS:
            raw = getattr(r, g)
            if raw is not None and r.team_id in lines:
                lines[r.team_id][g].append(json.loads(raw))
    for by_group in lines.values():
        for g, group_lines in by_group.items():
            first, second = _LINE_ORDER[g]
            group_lines.sort(key=lambda line: (-line.get(first, 0), -line.get(second, 0),
                                               line.get("name", "")))
    records = nfl_season.records(conn, int(row.season), teams)

    def team_line(t: NflTeam, side: str) -> dict[str, Any]:
        return {"key": t.key, "school": t.school, "nickname": t.nickname, "abbr": t.abbr,
                "color_primary": t.color_primary, "color_secondary": t.color_secondary,
                "level": "NFL", "score": row.home_score if side == "home" else row.away_score,
                "periods": periods.get(side, []), "offense": "", "defense": "", "rank": None,
                "record": records.get(t.key)}

    zero = dict.fromkeys(TEAM_STAT_KEYS, 0)
    # A game the user coached keeps its whole report: its plays, drives and scoring too.
    whole = replays.report(conn, int(row.season), game_id) or {}
    again = game_id in replays.kept(conn, int(row.season))
    tie = row.home_score == row.away_score
    return {
        "version": 1, "key": row.key, "seed": meta.seed, "season": int(row.season),
        "league": "nfl", "name": row.name, "week": int(row.week), "date": row.date,
        "site": row.site, "neutral": bool(row.neutral), "home": team_line(home, "home"),
        "away": team_line(away, "away"), "overtimes": int(row.overtimes or 0),
        "winner": None if tie else "home" if row.home_score > row.away_score else "away",
        "team_stats": {"home": stats.get(home.id, zero), "away": stats.get(away.id, zero)},
        "players": {"home": lines[home.id], "away": lines[away.id]},
        **{k: whole.get(k, []) for k in ("scoring", "drives", "plays", "injuries")},
        "watchable": again,
        "watch_note": None if again else replays.why_not(row, meta.season),
    }


def _award_rows(conn: Connection, view: NflView, season: int, award: str) -> list[dict[str, Any]]:
    rows = conn.execute(select(nfl_award, player.c.first_name, player.c.last_name,
                               player.c.position)
                        .join(player, player.c.id == nfl_award.c.player_id)
                        .where(nfl_award.c.season == season, nfl_award.c.award == award)
                        .order_by(nfl_award.c.rank, nfl_award.c.slot,
                                  nfl_award.c.player_id)).all()
    out = []
    for r in rows:
        t = view.teams.by_id.get(int(r.team_id))
        out.append({"rank": int(r.rank), "slot": r.slot,
                    "player": {"id": int(r.player_id), "name": f"{r.first_name} {r.last_name}",
                               "position": r.position},
                    "team": None if t is None else t.brief(), "line": r.line or ""})
    return out


def awards(conn: Connection, season: int | None = None) -> dict[str, Any]:
    """The season's awards with their finalists, and the All-Pro teams."""
    view = NflView(conn, season)
    out = []
    for key, name in AWARDS.items():
        rows = _award_rows(conn, view, view.season, key)
        if rows:
            out.append({"key": key, "name": name, "winner": rows[0], "finalists": rows[1:]})
    pros = _award_rows(conn, view, view.season, ALL_PRO)
    teams = [{"team": n, "players": [r for r in pros if r["rank"] == n]}
             for n in sorted({r["rank"] for r in pros})]
    calendar = nfl_calendar(view.season)
    return {"season": view.season, "seasons": view.seasons(), "awards": out, "all_pro": teams,
            "all_pro_date": calendar.all_pro.isoformat(),
            "honors_date": calendar.honors.isoformat()}


def leaders(conn: Connection, season: int | None = None) -> dict[str, Any]:
    """The NFL's leaders, as the Leaders page shows the FBS's (its LeadersOut, no
    conferences)."""
    view = NflView(conn, season)
    cfg = load_nfl_season().leaders
    stats = load_history().leaders.stats
    totals, games, line_team = season_lines(conn, view.season)
    team_games = nfl_season.games_by_team(conn, view.season)
    pool = [(pid, line_team[pid], flat(g)) for pid, g in totals.items()
            if line_team.get(pid) in view.teams.by_id]
    lists = []
    wanted: set[int] = set()
    for d in stats:
        rows = []
        for pid, tid, f in pool:
            if d.key == "pass_rating":
                if f["pass_att"] < max(1.0, cfg.rating_attempts * team_games[tid]):
                    continue
                value = passer_rating(f["pass_comp"], f["pass_att"], f["pass_yds"],
                                      f["pass_td"], f["pass_int"])
            else:
                value = f.get(d.key, 0.0)
            if value > 0:
                rows.append((value, pid, tid, f))
        rows.sort(key=lambda r: (-r[0], r[1]))
        top = rows[:cfg.shown]
        wanted |= {pid for _, pid, _, _ in top}
        lists.append((d, top))
    people = {int(r.id): {"id": int(r.id), "name": f"{r.first_name} {r.last_name}",
                          "position": r.position}
              for r in conn.execute(select(player.c.id, player.c.first_name, player.c.last_name,
                                           player.c.position)
                                    .where(player.c.id.in_(sorted(wanted))))} if wanted else {}
    categories = []
    for d, top in lists:
        categories.append({"key": d.key, "label": d.label, "group": d.group, "leaders": [
            {"rank": i, "player": people[pid], "team": view.teams.by_id[tid].brief(),
             "value": round(value, 1), "shown": _shown(d, value), "line": _line(d, f, games[pid])}
            for i, (value, pid, tid, f) in enumerate(top, start=1)]})
    return {"season": view.season, "seasons": view.seasons(),
            "current": view.season == view.meta.season, "conference": None, "conferences": [],
            "min_rating_attempts": cfg.rating_attempts, "categories": categories}


def around(conn: Connection) -> dict[str, Any] | None:
    """Home's "Around the NFL": the latest game day's results, the next games, the top of the
    power rankings and the latest champion. None when the world has no NFL."""
    if not has_nfl(conn):
        return None
    view = NflView(conn)
    last_day = conn.execute(select(func.max(nfl_game.c.date)).where(
        nfl_game.c.season == view.season, nfl_game.c.status == "final")).scalar()
    next_day = conn.execute(select(func.min(nfl_game.c.date)).where(
        nfl_game.c.season == view.season, nfl_game.c.status == "scheduled")).scalar()
    results = view.games(nfl_game.c.date == last_day) if last_day else []
    upcoming = view.games(nfl_game.c.date == next_day) if next_day else []
    label = None
    if results:
        week = int(results[0].week)
        label = week_label(week, view.games(nfl_game.c.week == week), view.season)
    champ = conn.execute(select(champion.c.season, champion.c.team_id).where(
        champion.c.kind == nfl_season.NEWS_KIND).order_by(champion.c.season.desc())).first()
    champion_out = None
    if champ is not None:
        teams = load_nfl_teams(conn, int(champ.season))
        champion_out = {"season": int(champ.season),
                        "team": teams.by_id[int(champ.team_id)].brief(),
                        "name": nfl_calendar(int(champ.season)).super_bowl_name}
    calendar = nfl_calendar(view.season)
    fav = view.teams.by_key.get(view.meta.settings.nfl_team or "")
    return {"season": view.season, "label": label, "date": last_day,
            "favorite": None if fav is None else favorite_card(view, fav),
            "results": [view.line(r) for r in results][:8],
            "next_date": next_day, "upcoming": [view.line(r) for r in upcoming][:4],
            "power": power(view)[:5], "champion": champion_out,
            "kickoff": calendar.kickoff.isoformat(), "super_bowl": calendar.super_bowl_name,
            "today": view.meta.game_date, "note": view.note(),
            "started": bool(results) or date.fromisoformat(view.meta.game_date)
            >= calendar.kickoff}


def favorite_card(view: NflView, t: NflTeam) -> dict[str, Any]:
    """The user's favourite team on the Around the NFL card: its record and place, last result and
    next game."""
    rows = sorted(view.games(or_(nfl_game.c.home_id == t.id, nfl_game.c.away_id == t.id)),
                  key=lambda r: r.date)
    played = [r for r in rows if r.status == "final"]
    ahead = [r for r in rows if r.status != "final"]
    place = view.standings().division_order(t.division).index(t.key) + 1
    return {"team": view.side(t, None),
            "place": f"{PLACES.get(place, f'{place}th')} in the {t.division}" if played else None,
            "last": view.line(played[-1]) if played else None,
            "next": view.line(ahead[0]) if ahead else None}


def favorite_choice(conn: Connection) -> dict[str, Any]:
    """Settings' favourite team: the one picked and the 32 to pick from, by city."""
    if not has_nfl(conn):
        raise NoNfl("this career's world has no NFL")
    meta = read_career(conn)
    teams = load_nfl_teams(conn, meta.season)
    return {"team": meta.settings.nfl_team if favorite.favorite(conn, meta) else None,
            "teams": [t.brief() for t in sorted(teams.by_key.values(), key=lambda t: t.name)]}
