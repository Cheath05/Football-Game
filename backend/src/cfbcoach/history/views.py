"""The honours' reads for the API (docs/SEASON.md, "M9"): awards and All-Americans, the Heisman
watch, the draft, records and the Hall of Fame. Plain dicts in the documented shapes."""

import copy
from collections import OrderedDict, defaultdict
from typing import Any, cast

from sqlalchemy import Connection, func, select, text

from cfbcoach.career.meta import Phase, calendar_format_season, read_career
from cfbcoach.career.postseason import college_phase
from cfbcoach.career.teams import TeamRow, Teams, load_teams_info
from cfbcoach.defs.season import load_season_config
from cfbcoach.history.awards import VOTED_KINDS, ap_ranks, team_records, watch_list
from cfbcoach.history.config import load_history
from cfbcoach.history.hall import coach_case
from cfbcoach.history.leaders import reason, weeks_played
from cfbcoach.history.records import KIND_LABELS
from cfbcoach.history.tables import (
    all_team,
    award,
    draft_entry,
    draft_pick,
    hall_of_fame,
    record_entry,
)
from cfbcoach.nfl.front_queries import picked_by
from cfbcoach.persistence.schema import game, player, staff
from cfbcoach.season.calendar import season_calendar

SLOT_ORDER = ("QB", "RB", "WR", "TE", "OT", "OG", "C", "EDGE", "DT", "LB", "CB", "S", "K", "P",
              "RET")


class NotFound(Exception):
    pass


def _players(conn: Connection, ids: set[int]) -> dict[int, dict[str, Any]]:
    if not ids:
        return {}
    return {int(r.id): {"id": int(r.id), "name": f"{r.first_name} {r.last_name}",
                        "position": r.position}
            for r in conn.execute(select(player.c.id, player.c.first_name, player.c.last_name,
                                         player.c.position).where(player.c.id.in_(sorted(ids))))}


def _coaches(conn: Connection, ids: set[int]) -> dict[int, dict[str, Any]]:
    if not ids:
        return {}
    return {int(r.id): {"id": int(r.id), "name": f"{r.first_name} {r.last_name}", "role": r.role,
                        "is_user": bool(r.is_user)}
            for r in conn.execute(select(staff.c.id, staff.c.first_name, staff.c.last_name,
                                         staff.c.role, staff.c.is_user)
                                  .where(staff.c.id.in_(sorted(ids))))}


def _brief(teams: Teams, team_id: int | None) -> dict[str, Any] | None:
    return None if team_id is None or team_id not in teams.by_id else teams.by_id[team_id].brief()


def award_seasons(conn: Connection) -> list[int]:
    return [int(row[0]) for row in conn.execute(select(award.c.season).distinct()
                                                .order_by(award.c.season.desc()))]


def awards(conn: Connection, season: int | None, conference: str | None) -> dict[str, Any]:
    meta = read_career(conn)
    teams = load_teams_info(conn, meta.season)
    seasons = award_seasons(conn)
    year = season if season is not None else (seasons[0] if seasons else meta.season)
    rows = list(conn.execute(select(award).where(award.c.season == year)
                             .order_by(award.c.award, award.c.conference, award.c.rank)))
    people = _players(conn, {int(r.player_id) for r in rows if r.player_id is not None})
    coaches = _coaches(conn, {int(r.staff_id) for r in rows if r.staff_id is not None})

    def entry(r: Any) -> dict[str, Any]:
        return {"rank": int(r.rank),
                "player": people.get(int(r.player_id)) if r.player_id is not None else None,
                "coach": coaches.get(int(r.staff_id)) if r.staff_id is not None else None,
                "team": _brief(teams, r.team_id), "line": r.line,
                "points": r.points, "first_place": r.first_place, "finalist": bool(r.finalist)}

    by_award: dict[str, list[Any]] = defaultdict(list)
    poy: dict[str, dict[str, Any]] = defaultdict(dict)
    for r in rows:
        if r.award.startswith("poy-"):
            poy[r.conference][r.award.removeprefix("poy-")] = entry(r)
        else:
            by_award[r.award].append(r)
    listed = []
    for d in load_history().awards.list:
        entries = [entry(r) for r in by_award.get(d.key, [])]
        listed.append({"key": d.key, "name": d.name, "about": d.about,
                       "winner": entries[0] if entries else None,
                       "finalists": entries[1:] if d.key != "heisman" else []})
    picked = conference or (teams.by_key[meta.team].conference if meta.league == "ncaa"
                            else _first_conference(teams))

    def conf_name(key: str) -> str:
        return teams.conference_names.get(key, key)

    return {"season": year, "seasons": seasons,
            "heisman": [entry(r) for r in by_award.get("heisman", [])],
            "awards": listed,
            "all_america": _all_teams(conn, teams, year, "all-america"),
            "conferences": [{"conference": c, "name": teams.conference_names.get(c, c),
                             "offense": v.get("offense"), "defense": v.get("defense")}
                            for c, v in sorted(poy.items(),
                                               key=lambda kv: conf_name(kv[0]))],
            "all_conference": {"conference": picked,
                               "name": teams.conference_names.get(picked, picked),
                               "teams": _all_teams(conn, teams, year, picked)}}


def _first_conference(teams: Teams) -> str:
    """An NFL user's page opens on the first power conference."""
    power = [(t.conference_name, t.conference) for t in teams.by_key.values() if t.tier == "P4"]
    return min(power)[1] if power else next(iter(teams.conference_names))


def _first_school(teams: Teams) -> TeamRow:
    """Whose program an NFL user sees when he names none: the biggest."""
    return min((t for t in teams.by_key.values() if t.level == "FBS"),
               key=lambda t: (-t.prestige, t.key))


def _all_teams(conn: Connection, teams: Teams, season: int, scope: str) -> list[dict[str, Any]]:
    rows = list(conn.execute(select(all_team).where(all_team.c.season == season,
                                                    all_team.c.scope == scope)))
    people = _players(conn, {int(r.player_id) for r in rows})
    order = {s: i for i, s in enumerate(SLOT_ORDER)}
    out: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in sorted(rows, key=lambda r: (r.team_no, order.get(r.slot, 99), r.place)):
        out[int(r.team_no)].append({"slot": r.slot, "player": people[int(r.player_id)],
                                    "team": _brief(teams, r.team_id), "line": r.line})
    return [{"team_no": no, "players": players} for no, players in sorted(out.items())]


# The Heisman watch sums every stat line of the season (most of a second late in a season, more
# on a phone), and Home asks for it on every visit: it is kept per state of the career, worked
# out again once anything it reads has changed (a Continue, a game played on its own, a poll,
# the vote), never served stale.
_WATCH_CACHE: OrderedDict[tuple[Any, ...], dict[str, Any]] = OrderedDict()
_WATCH_KEEP = 4


def _watch_key(conn: Connection) -> tuple[Any, ...]:
    """What the watch depends on: the career (its database, seed and team), the day and phase,
    and the newest stat line, final game, poll and award row."""
    meta = read_career(conn)
    newest = conn.execute(text(
        "SELECT (SELECT max(rowid) FROM player_game_stat), "
        "(SELECT count(*) FROM game WHERE season = :season AND status = 'final'), "
        "(SELECT max(rowid) FROM poll), (SELECT max(rowid) FROM award), "
        "(SELECT count(*) FROM award)"), {"season": meta.season}).one()
    return (str(conn.engine.url), meta.seed, meta.team, meta.season, meta.phase,
            meta.game_date, *tuple(newest))


def watch(conn: Connection) -> dict[str, Any]:
    """The Heisman watch (``_watch``), kept per state of the career."""
    key = _watch_key(conn)
    found = _WATCH_CACHE.get(key)
    if found is None:
        found = _watch(conn)
        _WATCH_CACHE[key] = found
        while len(_WATCH_CACHE) > _WATCH_KEEP:
            _WATCH_CACHE.popitem(last=False)
    else:
        _WATCH_CACHE.move_to_end(key)
    return copy.deepcopy(found)


def _watch(conn: Connection) -> dict[str, Any]:
    """The Heisman watch: the leaders on this season's stats, scored as the vote scores them
    (awards.py's ``candidates``), once ``watch_after_weeks`` weeks are played; then the vote.
    Each has a reason: his season, his team's ranking and record. ``awards_day`` and
    ``heisman_day``: when the season's honours and the Heisman are given."""
    meta = read_career(conn)
    teams = load_teams_info(conn, meta.season)
    after = load_history().awards.heisman.watch_after_weeks
    cal = season_calendar(load_season_config().calendar, meta.season,
                          format_season=calendar_format_season(meta))
    days = {"awards_day": cal.awards_show.isoformat(), "heisman_day": cal.heisman.isoformat()}
    voted = conn.execute(select(award.c.id).where(award.c.season == meta.season,
                                                  award.c.award == "heisman").limit(1)).first()
    if voted is not None:
        out = awards(conn, meta.season, None)
        return {"season": meta.season, "final": True, "starts_after": after, **days,
                "weeks_played": weeks_played(conn, meta.season),
                "players": [{"rank": e["rank"], "player": e["player"], "team": e["team"],
                             "line": e["line"], "reason": e["line"], "games": None}
                            for e in out["heisman"]]}
    played = weeks_played(conn, meta.season)
    if played < max(1, after):
        return {"season": meta.season, "final": False, "starts_after": after, **days,
                "weeks_played": played, "players": []}
    phase = cast(Phase, college_phase(conn, meta))
    leaders = watch_list(conn, meta.model_copy(update={"phase": phase}), teams)
    records = team_records(conn, meta.season, VOTED_KINDS)
    ranks = ap_ranks(conn, meta.season)
    return {"season": meta.season, "final": False, "starts_after": after, **days,
            "weeks_played": played,
            "players": [{"rank": i + 1,
                         "player": {"id": c.id, "name": c.name, "position": c.position},
                         "team": _brief(teams, c.team_id), "line": c.line,
                         "reason": reason(c.line, teams.by_id[c.team_id].school,
                                          records.get(c.team_id), ranks.get(c.team_id)),
                         "games": c.games}
                        for i, c in enumerate(leaders)]}


def _pick(r: Any, people: dict[int, dict[str, Any]], teams: Teams,
          clubs: dict[int, dict[str, Any]]) -> dict[str, Any]:
    return {"overall": int(r.overall), "round": int(r.round), "round_pick": int(r.round_pick),
            "player": people[int(r.player_id)], "team": _brief(teams, r.team_id),
            "position": r.position, "grade": round(float(r.grade), 1),
            "declared": bool(r.declared), "nfl_team": clubs.get(int(r.player_id))}


def draft(conn: Connection, year: int | None, team: str | None) -> dict[str, Any]:
    meta = read_career(conn)
    teams = load_teams_info(conn, meta.season)
    years = [int(row[0]) for row in conn.execute(select(draft_pick.c.year).distinct()
                                                 .order_by(draft_pick.c.year.desc()))]
    which = year if year is not None else (years[0] if years else None)
    if year is not None and year not in years:
        raise NotFound(f"no {year} draft")
    school = teams.by_key.get(team or meta.team) if team or meta.league == "ncaa" \
        else _first_school(teams)
    if school is None:
        raise NotFound(f"no team {team!r}")
    picks = [] if which is None else list(conn.execute(
        select(draft_pick).where(draft_pick.c.year == which).order_by(draft_pick.c.overall)))
    history_rows = list(conn.execute(select(draft_pick).where(draft_pick.c.team_id == school.id)
                                     .order_by(draft_pick.c.year.desc(), draft_pick.c.overall)))
    entries = list(conn.execute(select(draft_entry).where(draft_entry.c.season == meta.season)
                                .order_by(draft_entry.c.grade.desc())))
    upcoming = bool(entries) and meta.season + 1 not in years
    people = _players(conn, {int(r.player_id) for r in picks + history_rows}
                      | ({int(e.player_id) for e in entries[:64]} if upcoming else set()))
    clubs = picked_by(conn, [int(r.player_id) for r in picks + history_rows])
    rounds: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in picks:
        rounds[int(r.round)].append(_pick(r, people, teams, clubs))
    by_year: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for r in history_rows:
        by_year[int(r.year)].append(_pick(r, people, teams, clubs))
    return {
        "year": which, "years": years,
        "rounds": [{"round": n, "picks": p} for n, p in sorted(rounds.items())],
        "team": school.brief(),
        "mine": [p for p in (_pick(r, people, teams, clubs) for r in picks) if p["team"]
                 and p["team"]["key"] == school.key],
        "history": [{"year": y, "count": len(p),
                     "first_round": sum(1 for x in p if x["round"] == 1), "picks": p}
                    for y, p in sorted(by_year.items(), reverse=True)],
        "upcoming": None if not upcoming else {
            "year": meta.season + 1,
            "entrants": len(entries),
            "declared": sum(1 for e in entries if e.declared),
            "top": [{"rank": i + 1, "player": people[int(e.player_id)],
                     "team": _brief(teams, e.team_id), "grade": round(float(e.grade), 1),
                     "declared": bool(e.declared)} for i, e in enumerate(entries[:64])],
        },
    }


def records(conn: Connection, scope: str, team: str | None) -> dict[str, Any]:
    meta = read_career(conn)
    teams = load_teams_info(conn, meta.season)
    if scope == "fbs":
        key, school = "fbs", None
    else:
        school = teams.by_key.get(team or meta.team) if team or meta.league == "ncaa" \
            else _first_school(teams)
        if school is None:
            raise NotFound(f"no team {team!r}")
        key = school.key
    rows = list(conn.execute(select(record_entry).where(record_entry.c.scope == key)
                             .order_by(record_entry.c.rank)))
    people = _players(conn, {int(r.player_id) for r in rows})
    lists: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        lists[(r.kind, r.stat)].append({
            "rank": int(r.rank), "value": float(r.value), "player": people[int(r.player_id)],
            "team": _brief(teams, r.team_id), "season": int(r.season),
            "game_id": r.game_id, "date": r.date})
    cfg = load_history().records
    return {"scope": "fbs" if school is None else "program",
            "team": None if school is None else school.brief(),
            "since": _first_season(conn, meta.season),
            "kinds": [{"kind": kind, "label": label.capitalize(),
                       "stats": [{"stat": s.key, "label": s.label,
                                  "entries": lists.get((kind, s.key), [])} for s in cfg.stats]}
                      for kind, label in KIND_LABELS.items()]}


def _first_season(conn: Connection, season: int) -> int:
    first = conn.execute(select(func.min(game.c.season))).scalar()
    return int(first) if first is not None else season


def hall(conn: Connection) -> dict[str, Any]:
    meta = read_career(conn)
    teams = load_teams_info(conn, meta.season)
    cfg = load_history().hall_of_fame
    rows = list(conn.execute(select(hall_of_fame).order_by(hall_of_fame.c.year.desc(),
                                                           hall_of_fame.c.score.desc())))
    people = _players(conn, {int(r.player_id) for r in rows if r.player_id is not None})
    coaches = _coaches(conn, {int(r.staff_id) for r in rows if r.staff_id is not None})

    def inductee(r: Any) -> dict[str, Any]:
        who = (people.get(int(r.player_id)) if r.player_id is not None
               else coaches.get(int(r.staff_id)))
        return {"year": int(r.year), "kind": r.kind, "id": who["id"] if who else None,
                "name": who["name"] if who else "Unknown",
                "position": who.get("position") if who else None,
                "team": _brief(teams, r.team_id), "summary": r.summary, "score": float(r.score)}

    me = conn.execute(select(staff.c.id, staff.c.first_name, staff.c.last_name)
                      .where(staff.c.is_user)).first()
    yours = None
    if me is not None:
        score, summary, _ = coach_case(conn, int(me.id), cfg)
        yours = {"name": f"{me.first_name} {me.last_name}", "score": score, "bar": cfg.bar,
                 "summary": summary,
                 "inducted": any(r.staff_id == me.id for r in rows)}
    return {"players": [inductee(r) for r in rows if r.kind == "player"],
            "coaches": [inductee(r) for r in rows if r.kind == "coach"],
            "your_coach": yours, "bar": cfg.bar}

