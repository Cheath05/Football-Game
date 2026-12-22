"""The NFL's headlines (Home's NFL news section, season.yaml's ``news``): a few a week (the week's
biggest results: upsets by the power rankings, blowouts, shootouts, ties and big games; division
titles and playoff berths as they are clinched), the playoff field, every playoff result and the
Super Bowl's champion."""

import json
from collections.abc import Sequence
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.career.meta import CareerMeta
from cfbcoach.defs.nfl_season import load_nfl_season
from cfbcoach.nfl.calendar import NflCalendar
from cfbcoach.nfl.state import NflState
from cfbcoach.nfl.tables import nfl_game, nfl_player_game_stat
from cfbcoach.nfl.teams import NflTeams
from cfbcoach.persistence.schema import player

ORDINAL = {1: "1st", 2: "2nd", 3: "3rd"}


def _score(r: Any) -> str:
    hi, lo = max(r.home_score, r.away_score), min(r.home_score, r.away_score)
    return f"{hi}-{lo}" + (" in overtime" if r.overtimes else "")


def _post(conn: Connection, day: str, season: int, team_id: int | None, headline: str,
          body: str) -> None:
    from cfbcoach.nfl.season import post

    post(conn, day, season, team_id, headline, body)


def week_stories(conn: Connection, meta: CareerMeta, teams: NflTeams, state: NflState, week: int,
                 day: str) -> None:
    """The week's biggest results, and the clinches."""
    from cfbcoach.nfl.season import power

    cfg = load_nfl_season().news
    season = meta.season
    before = {row.team: row.rank for row in power(conn, meta, teams, through_week=week - 1)}
    rows = conn.execute(select(nfl_game).where(
        nfl_game.c.season == season, nfl_game.c.week == week, nfl_game.c.kind == "regular",
        nfl_game.c.status == "final").order_by(nfl_game.c.key)).all()
    stories: list[tuple[float, int | None, str, str]] = []
    for r in rows:
        home, away = teams.by_id[r.home_id], teams.by_id[r.away_id]
        if r.home_score == r.away_score:
            stories.append((50.0, None, f"{away.name} and {home.name} tie, {r.home_score}-"
                                        f"{r.away_score}",
                            f"Neither side could win it in overtime in week {week}."))
            continue
        win, lose = (home, away) if r.home_score > r.away_score else (away, home)
        margin = abs(r.home_score - r.away_score)
        gap = before.get(win.key, 16) - before.get(lose.key, 16)
        if week > 1 and gap >= cfg.upset_power:
            stories.append((30.0 + gap, win.id,
                            f"The {win.nickname} stun the {lose.nickname}, {_score(r)}",
                            f"No. {before[win.key]} in the power rankings beat No. "
                            f"{before[lose.key]} in week {week}."))
        elif margin >= cfg.blowout:
            stories.append((20.0 + margin / 2, win.id,
                            f"The {win.nickname} rout the {lose.nickname}, {_score(r)}",
                            f"A {margin}-point win in week {week}."))
        elif r.home_score + r.away_score >= cfg.shootout:
            stories.append((15.0 + (r.home_score + r.away_score) / 10, win.id,
                            f"The {win.nickname} outlast the {lose.nickname}, {_score(r)}",
                            f"{r.home_score + r.away_score} points in week {week}."))
    stories += _big_games(conn, [int(r.id) for r in rows], teams, cfg.big_games, week)
    stories.sort(key=lambda s: -s[0])
    for _, team_id, headline, body in stories[:cfg.per_week]:
        _post(conn, day, season, team_id, headline, body)
    _clinches(conn, meta, teams, state, day)


def _big_games(conn: Connection, game_ids: Sequence[int], teams: NflTeams,
               bars: dict[str, float], week: int) -> list[tuple[float, int | None, str, str]]:
    """Game lines past season.yaml's ``big_games`` bars."""
    if not game_ids:
        return []
    out: list[tuple[float, int | None, str, str]] = []
    rows = conn.execute(select(nfl_player_game_stat, player.c.first_name, player.c.last_name)
                        .join(player, player.c.id == nfl_player_game_stat.c.player_id)
                        .where(nfl_player_game_stat.c.game_id.in_(list(game_ids)))
                        .order_by(nfl_player_game_stat.c.game_id,
                                  nfl_player_game_stat.c.player_id)).all()
    checks = (("passing", "yds", "pass_yds", "passing yards"),
              ("rushing", "yds", "rush_yds", "rushing yards"),
              ("receiving", "yds", "rec_yds", "receiving yards"),
              ("defense", "sacks", "sacks", "sacks"))
    for r in rows:
        name = f"{r.first_name} {r.last_name}"
        t = teams.by_id.get(int(r.team_id))
        for group, stat, bar, words in checks:
            raw = getattr(r, group)
            if raw is None or bar not in bars:
                continue
            value = float(json.loads(raw).get(stat, 0))
            if value >= bars[bar]:
                shown = f"{value:g}"
                club = f" of the {t.nickname}" if t is not None else ""
                out.append((10.0 + value / bars[bar] * 10, t.id if t else None,
                            f"{name} has {shown} {words}",
                            f"{name}{club} had {shown} {words} in week {week}."))
    return out


def _clinches(conn: Connection, meta: CareerMeta, teams: NflTeams, state: NflState,
              day: str) -> None:
    """Division titles and playoff berths, once they are certain (whatever the tiebreakers)."""
    from cfbcoach.nfl.season import standings

    table = standings(conn, meta, teams)
    left: dict[str, int] = {k: 0 for k in teams.by_key}
    for h, a in conn.execute(select(nfl_game.c.home_id, nfl_game.c.away_id).where(
            nfl_game.c.season == meta.season, nfl_game.c.kind == "regular",
            nfl_game.c.status == "scheduled")):
        left[teams.by_id[h].key] += 1
        left[teams.by_id[a].key] += 1

    def points(k: str) -> float:
        rec = table.records[k].overall
        return rec.w + 0.5 * rec.t

    for conf, divisions in teams.conferences.items():
        members = [k for d in divisions for k in teams.divisions[d]]
        for k in members:
            t = teams.by_key[k]
            rivals = [o for o in teams.divisions[t.division] if o != k]
            division = all(points(o) + left[o] < points(k) for o in rivals)
            chasers = [o for o in members if o != k and points(o) + left[o] >= points(k)]
            berth = division or len(chasers) <= 3
            had = state.clinched.get(k)
            if division and had != "division":
                state.clinched[k] = "division"
                _post(conn, day, meta.season, t.id, f"The {t.nickname} clinch the {t.division}",
                      f"{t.name} ({table.records[k].overall.text()}) have won the {t.division}.")
            elif berth and had is None:
                state.clinched[k] = "playoffs"
                _post(conn, day, meta.season, t.id,
                      f"The {t.nickname} clinch a playoff spot",
                      f"{t.name} ({table.records[k].overall.text()}) are in the "
                      f"{conf.upper()} playoffs.")


def field_story(conn: Connection, meta: CareerMeta, teams: NflTeams, state: NflState,
                day: str) -> None:
    """The playoff field, once the regular season is over."""
    for conf in ("afc", "nfc"):
        seeds = state.seeds.get(conf, [])
        if not seeds:
            continue
        top = teams.by_key[seeds[0]]
        listed = ", ".join(f"{i}. {teams.by_key[k].name}" for i, k in enumerate(seeds, start=1))
        _post(conn, day, meta.season, top.id,
              f"The {top.nickname} are the {conf.upper()}'s top seed",
              f"The {conf.upper()} playoff field: {listed}. Only the top seed has a bye.")


def playoff_story(conn: Connection, meta: CareerMeta, teams: NflTeams, game_id: int,
                  day: str) -> list[str]:
    """A playoff result (the Super Bowl's story comes with the champion)."""
    r = conn.execute(select(nfl_game).where(nfl_game.c.id == game_id)).first()
    if r is None or r.round == "super-bowl":
        return []
    home, away = teams.by_id[r.home_id], teams.by_id[r.away_id]
    win, lose = (home, away) if r.home_score > r.away_score else (away, home)
    verb = "win the" if r.round == "conference" else "beat the"
    if r.round == "conference":
        headline = f"The {win.nickname} win the {win.conference.upper()} title"
        body = f"{win.name} beat {lose.name} {_score(r)} and go to the Super Bowl."
    else:
        headline = f"The {win.nickname} {verb} {lose.nickname} in the {r.name}"
        body = f"{win.name} beat {lose.name} {_score(r)}."
    _post(conn, day, meta.season, win.id, headline, body)
    return []


def champion_story(conn: Connection, meta: CareerMeta, teams: NflTeams, final: Any,
                   calendar: NflCalendar, day: str) -> str:
    home, away = teams.by_id[final.home_id], teams.by_id[final.away_id]
    win, lose = (home, away) if final.home_score > final.away_score else (away, home)
    headline = f"The {win.name} win {calendar.super_bowl_name}"
    site = calendar.super_bowl_site
    _post(conn, day, meta.season, win.id, headline,
          f"{win.name} beat {lose.name} {_score(final)} at {site.stadium} to become the "
          f"{meta.season} NFL champions.")
    return headline
