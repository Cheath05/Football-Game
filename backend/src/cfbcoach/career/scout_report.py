"""The scouting report before one of the user's games (docs/SEASON.md, "The weekly flow"): the
opponent's record, rank and latest results, its best players, its tendencies and a few tips from
the user's coordinators.

Tendencies come from the opponent's playbooks and game plan, weighed the way its coordinators
call plays (engine/coordinator.py's slider tilts, at a neutral down and distance), and from its
box scores this season once it has played weekly.yaml's ``min_games``: the season's numbers then
replace the playbook's guess where both say the same thing (how often it passes). The tips are
weekly.yaml's ``scouting.rules``, matched against ``METRICS``. Read only.
"""

import json
from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import Connection, or_, select

from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.career.potential import class_of
from cfbcoach.career.queries import NotFound, Record, View
from cfbcoach.career.scheme import plan_defaults
from cfbcoach.career.teams import TeamRow
from cfbcoach.career.weekly import next_user_game
from cfbcoach.defs.weekly import ScoutingDef, load_weekly
from cfbcoach.persistence.schema import (
    game,
    player,
    player_state,
    staff,
    team_game_stat,
    team_scheme,
)

# The opponent's numbers a tip can test; shares are percentages, the rest per game or per play.
METRICS = ("pass_share", "screen_share", "deep_share", "tempo", "points_per_game",
           "giveaways_per_game", "blitz_share", "two_high_share", "man_share", "press",
           "sacks_per_game", "run_ypc_allowed", "pass_ypa_allowed", "points_allowed_per_game")
SHARES = frozenset({"pass_share", "screen_share", "deep_share", "tempo", "blitz_share",
                    "two_high_share", "man_share", "press"})
COACHES = {"OC": "offensive coordinator", "DC": "defensive coordinator"}


def scouting_report(conn: Connection, game_id: int | None = None) -> dict[str, Any]:
    """docs/SEASON.md's ScoutingOut for ``game_id`` (by default the user's next game)."""
    cfg = load_weekly().scouting
    if read_career(conn).league == "nfl":
        from cfbcoach.nfl import gameday

        return gameday.scouting_report(conn, game_id)
    view = View(conn)
    meta = view.meta
    user = view.team(meta.team)
    if game_id is None:
        row = next_user_game(conn, meta, user.id)
        if row is None:
            raise NotFound("no game left to scout this season")
    else:
        row = conn.execute(select(game).where(game.c.id == game_id)).first()
        if row is None:
            raise NotFound(f"no game {game_id}")
        if user.id not in (row.home_id, row.away_id):
            raise CareerError("only your own games are scouted")
    them = view.teams.by_id[row.away_id if row.home_id == user.id else row.home_id]
    records, ranks = view.records(), view.ap_ranks()
    stats = _season_stats(conn, view, them, cfg)
    offense, defense, metrics = _tendencies(conn, them, cfg)
    metrics.update({k: v for k, v in stats.items() if k in METRICS and v is not None})
    if stats.get("pass_share") is not None:
        offense = [{**line, "value": f"{stats['pass_share']:.0f}% passes this season"}
                   if line["key"] == "pass_share" else line for line in offense]
    return {
        "game": view.line(row, ranks, records),
        "opponent": {**view.ranked(them, ranks, records),
                     "conference_record": records.get(them.key, Record()).conference},
        "recent": _recent(view, them, cfg.recent_games),
        "players": _best_players(conn, them, meta.season, cfg.top_players),
        "offense": offense,
        "defense": defense,
        "stats": stats if stats.get("games") else None,
        "suggestions": suggestions(conn, user.id, metrics, cfg),
    }


def _recent(view: View, them: TeamRow, n: int) -> list[dict[str, Any]]:
    """Its latest results, newest first: "W 31-24 vs Michigan"."""
    out = []
    played = [r for r in view.games(game.c.status == "final",
                                    or_(game.c.home_id == them.id, game.c.away_id == them.id))]
    for r in reversed(played[-n:] if n else []):
        home = r.home_id == them.id
        ours, theirs = (r.home_score, r.away_score) if home else (r.away_score, r.home_score)
        other = view.teams.by_id[r.away_id if home else r.home_id]
        out.append({"game_id": int(r.id), "result": "W" if ours > theirs else "L",
                    "score": f"{ours}-{theirs}",
                    "where": "vs" if home or r.neutral else "at", "opponent": other.brief()})
    return out


def _best_players(conn: Connection, them: TeamRow, season: int, n: int) -> list[dict[str, Any]]:
    rows = list(conn.execute(
        select(player.c.id, player.c.first_name, player.c.last_name, player.c.position,
               player.c.overall, player.c.jersey, player.c.enrolled_season, player.c.last_season)
        .where(player.c.team_id == them.id, player.c.status == "active")
        .order_by(player.c.overall.desc(), player.c.id).limit(n)))
    hurt = {int(r.player_id): r for r in conn.execute(
        select(player_state.c.player_id, player_state.c.injury, player_state.c.injury_weeks)
        .where(player_state.c.player_id.in_([int(r.id) for r in rows]),
               player_state.c.injury_weeks > 0))}
    return [{"id": int(r.id), "name": f"{r.first_name} {r.last_name}", "position": r.position,
             "overall": int(r.overall), "jersey": r.jersey,
             "class_label": class_of(int(r.enrolled_season), int(r.last_season),
                                     season)["class_label"],
             "injury": hurt[int(r.id)].injury if int(r.id) in hurt else None,
             "injury_weeks": int(hurt[int(r.id)].injury_weeks) if int(r.id) in hurt else 0}
            for r in rows]


def _season_stats(conn: Connection, view: View, them: TeamRow,
                  cfg: ScoutingDef) -> dict[str, Any]:
    """Its box scores this season, summed: per game, and what it allows."""
    games = {int(r.id): r for r in view.games(
        game.c.status == "final", or_(game.c.home_id == them.id, game.c.away_id == them.id))}
    boxes = conn.execute(select(team_game_stat.c.game_id, team_game_stat.c.team_id,
                                team_game_stat.c.stats)
                         .where(team_game_stat.c.game_id.in_(list(games))))
    return season_stats(games, boxes, them.id, cfg)


def season_stats(games: Mapping[int, Any], boxes: Iterable[Any], team_id: int,
                 cfg: ScoutingDef) -> dict[str, Any]:
    """The numbers of a team's ``games`` (final ones, by id) from their box scores (game id,
    team id, stats JSON)."""
    own: dict[str, float] = {}
    allowed: dict[str, float] = {}
    boxed = set()
    for gid, tid, raw in boxes:
        target = own if tid == team_id else allowed
        boxed.add(int(gid))
        for k, v in json.loads(raw).items():
            if isinstance(v, int | float):
                target[k] = target.get(k, 0.0) + float(v)
    n = len(games)
    points = sum((r.home_score if r.home_id == team_id else r.away_score) for r in games.values())
    against = sum((r.away_score if r.home_id == team_id else r.home_score)
                  for r in games.values())
    out: dict[str, Any] = {"games": n, "points_per_game": None, "points_allowed_per_game": None,
                           "yards_per_game": None, "yards_allowed_per_game": None,
                           "pass_share": None, "giveaways_per_game": None,
                           "sacks_per_game": None, "run_ypc_allowed": None,
                           "pass_ypa_allowed": None}
    if n < cfg.min_games:
        return out
    out["points_per_game"] = round(points / n, 1)
    out["points_allowed_per_game"] = round(against / n, 1)
    b = len(boxed & set(games))
    if b < cfg.min_games:
        return out
    dropbacks = own.get("pass_att", 0.0) + own.get("sacked", 0.0)
    snaps = dropbacks + own.get("rush_att", 0.0)
    out.update({
        "yards_per_game": round(own.get("total_yards", 0.0) / b, 1),
        "yards_allowed_per_game": round(allowed.get("total_yards", 0.0) / b, 1),
        "pass_share": round(100 * dropbacks / snaps) if snaps else None,
        "giveaways_per_game": round(own.get("turnovers", 0.0) / b, 1),
        "sacks_per_game": round(allowed.get("sacked", 0.0) / b, 1),
        "run_ypc_allowed": round(allowed["rush_yds"] / allowed["rush_att"], 1)
        if allowed.get("rush_att") else None,
        "pass_ypa_allowed": round(allowed["pass_yds"] / allowed["pass_att"], 1)
        if allowed.get("pass_att") else None,
    })
    return out


def _tendencies(conn: Connection, them: TeamRow, cfg: ScoutingDef
                ) -> tuple[list[dict[str, str]], list[dict[str, str]], dict[str, float]]:
    """What its playbooks and plan call (``tendencies``)."""
    row = conn.execute(select(team_scheme).where(team_scheme.c.team_id == them.id)).first()
    if row is None:
        return [], [], {}
    return tendencies(row.offense, row.defense, json.loads(row.plan or "{}"), cfg)


def tendencies(offense_book: str | None, defense_book: str | None, stored: Mapping[str, Any],
               cfg: ScoutingDef, league: str = "ncaa"
               ) -> tuple[list[dict[str, str]], list[dict[str, str]], dict[str, float]]:
    """What two playbooks and a plan call, at a neutral down and distance: the offense's and the
    defense's lines for the report, and the metrics for the tips."""
    from cfbcoach.engine.config import PASS, RPO, RUN, SCREEN, load_football
    from cfbcoach.engine.coordinator import _tilt

    fb = load_football(league)
    plan: dict[str, int] = {**plan_defaults(offense_book or "", defense_book or ""),
                            **{k: int(v) for k, v in stored.items() if isinstance(v, int)}}
    tilt = fb.coord.tilt
    metrics: dict[str, float] = {}
    offense: list[dict[str, str]] = []
    defense: list[dict[str, str]] = []
    book = fb.offense_books.get(offense_book or "")
    if book is not None:
        d = book.plan
        pass_tilt = _tilt(tilt.run_pass, plan.get("run_pass", d.run_pass), d.run_pass)
        deep_tilt = _tilt(tilt.deep_shots, plan.get("deep_shots", d.deep_shots), d.deep_shots)
        weighted: dict[str, float] = {}
        passes = screens = deep = total = 0.0
        for play, w in book.plays:
            weight = w / pass_tilt if play.tag == RUN else w * pass_tilt if play.tag >= PASS else w
            if play.deep:
                weight *= deep_tilt
            weighted[play.name] = weighted.get(play.name, 0.0) + weight
            total += weight
            passes += weight if play.tag >= PASS else weight / 2 if play.tag == RPO else 0.0
            screens += weight if play.tag == SCREEN else 0.0
            deep += weight if play.deep else 0.0
        if total:
            metrics.update(pass_share=round(100 * passes / total),
                           screen_share=round(100 * screens / total),
                           deep_share=round(100 * deep / total))
        metrics["tempo"] = plan.get("tempo", d.tempo)
        offense = [
            {"key": "playbook", "label": "Playbook", "value": book.name},
            {"key": "pass_share", "label": "Run or pass",
             "value": f"{metrics.get('pass_share', 50):.0f}% passes (playbook)"},
            {"key": "tempo", "label": "Tempo", "value": _level(metrics["tempo"], "Slow", "Normal",
                                                               "Up-tempo")},
            {"key": "deep_share", "label": "Deep shots",
             "value": f"{metrics.get('deep_share', 0):.0f}% of plays"},
            {"key": "formations", "label": "Favourite formations",
             "value": _top({f.name: w for f, w in book.formations}, cfg.formations)},
            {"key": "concepts", "label": "Favourite plays", "value": _top(weighted, cfg.concepts)},
        ]
    dbook = fb.defense_books.get(defense_book or "")
    if dbook is not None:
        dd = dbook.plan
        more = _tilt(tilt.blitz, plan.get("blitz_rate", dd.blitz_rate), dd.blitz_rate)
        two = _tilt(tilt.shell, plan.get("shell", dd.shell), dd.shell)
        man = _tilt(tilt.man_zone, plan.get("man_zone", dd.man_zone), dd.man_zone)
        blitz = sum(w * more for b, w in dbook.blitzes if b.rush)
        calm = sum(w for b, w in dbook.blitzes if not b.rush)
        covers: dict[str, float] = {}
        for c, w in dbook.coverages:
            covers[c.name] = covers.get(c.name, 0.0) + w * (two if c.shell == 2 else 1 / two) * (
                man if c.is_man else 1 / man)
        whole = sum(covers.values())
        if blitz + calm:
            metrics["blitz_share"] = round(100 * blitz / (blitz + calm))
        if whole:
            metrics["two_high_share"] = round(100 * sum(
                w * (two if c.shell == 2 else 1 / two) * (man if c.is_man else 1 / man)
                for c, w in dbook.coverages if c.shell == 2) / whole)
            metrics["man_share"] = round(100 * sum(
                w * (two if c.shell == 2 else 1 / two) * (man if c.is_man else 1 / man)
                for c, w in dbook.coverages if c.is_man) / whole)
        metrics["press"] = plan.get("press", dd.press)
        defense = [
            {"key": "playbook", "label": "Playbook", "value": dbook.name},
            {"key": "blitz_share", "label": "Blitz",
             "value": f"{metrics.get('blitz_share', 0):.0f}% of snaps"},
            {"key": "two_high_share", "label": "Safeties",
             "value": f"Two deep on {metrics.get('two_high_share', 0):.0f}% of snaps"},
            {"key": "man_share", "label": "Man or zone",
             "value": f"{metrics.get('man_share', 0):.0f}% man"},
            {"key": "press", "label": "Press coverage",
             "value": _level(metrics["press"], "Rarely", "Sometimes", "Often")},
            {"key": "coverages", "label": "Favourite coverages", "value": _top(covers,
                                                                               cfg.coverages)},
        ]
    return offense, defense, metrics


def _level(value: float, low: str, mid: str, high: str) -> str:
    return low if value < 35 else high if value > 65 else mid


def _top(weights: Mapping[str, float], n: int) -> str:
    total = sum(weights.values()) or 1.0
    best = sorted(weights.items(), key=lambda kv: (-kv[1], kv[0]))[:n]
    return ", ".join(f"{name} ({100 * w / total:.0f}%)" for name, w in best)


def suggestions(conn: Connection, team_id: int, metrics: Mapping[str, float], cfg: ScoutingDef,
                status: str = "active") -> list[dict[str, Any]]:
    """The first of weekly.yaml's tips that fit, from the user's coordinators (``status``:
    theirs in ``staff``)."""
    names = {r.role: f"{r.first_name} {r.last_name}" for r in conn.execute(
        select(staff.c.role, staff.c.first_name, staff.c.last_name).where(
            staff.c.team_id == team_id, staff.c.status == status,
            staff.c.role.in_(tuple(COACHES))))}
    out: list[dict[str, Any]] = []
    taken: dict[str, int] = {}
    for rule in cfg.rules:
        value = metrics.get(rule.metric)
        if value is None or len(out) >= cfg.suggestions or taken.get(rule.coach, 0) >= \
                cfg.per_coach:
            continue
        if (rule.above is not None and value < rule.above) or \
                (rule.below is not None and value > rule.below):
            continue
        shown = f"{value:.0f}" if rule.metric in SHARES else f"{value:.1f}"
        taken[rule.coach] = taken.get(rule.coach, 0) + 1
        out.append({"coach": rule.coach, "role": COACHES[rule.coach],
                    "name": names.get(rule.coach), "metric": rule.metric,
                    "text": rule.text.replace("{value}", shown)})
    if not out:
        out.append({"coach": "OC", "role": COACHES["OC"], "name": names.get("OC"),
                    "metric": None, "text": cfg.quiet})
    return out
