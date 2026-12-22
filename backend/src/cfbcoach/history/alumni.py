# Adapted from footsim backend/src/footsim/api/hall_of_fame.py @124b08b
"""The program's alumni (docs/SEASON.md, "Program alumni"): everyone who has played a game for the
user's program during the career, with his seasons and games there, his career line for it, his
honours (national awards, All-America and all-conference teams, the Hall of Fame), where he went
in the draft and where he is now; the greats (history.yaml's ``alumni``) and the user's favourites.

Finished seasons come from the stored season totals (``player_season_stat``), the season being
played from its game lines. The user's program is the one he coaches now.
"""

import json
from collections import Counter, defaultdict
from collections.abc import Mapping
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.career.meta import CareerError, read_career
from cfbcoach.career.teams import TeamRow, load_teams_info
from cfbcoach.history.config import load_history
from cfbcoach.history.stats import add_line, flat, line_text, production
from cfbcoach.history.tables import all_team, award, draft_entry, draft_pick, hall_of_fame
from cfbcoach.nfl.teams import NflTeams, load_nfl_teams
from cfbcoach.persistence.schema import (
    STAT_GROUPS,
    alumni_favourite,
    game,
    player,
    player_game_stat,
    player_season_stat,
)

Totals = dict[str, dict[str, float]]


def _groups(row: Any) -> dict[str, dict[str, Any]]:
    return {g: json.loads(raw) for g in STAT_GROUPS if (raw := getattr(row, g)) is not None}


def _played(conn: Connection, season: int, team_id: int
            ) -> tuple[dict[int, Totals], Counter[int], dict[int, set[int]]]:
    """Every player's totals, games and seasons for the team: (totals, games, seasons)."""
    totals: dict[int, Totals] = {}
    games: Counter[int] = Counter()
    seasons: dict[int, set[int]] = defaultdict(set)
    for r in conn.execute(select(player_season_stat).where(
            player_season_stat.c.team_id == team_id, player_season_stat.c.season < season)):
        pid = int(r.player_id)
        add_line(totals.setdefault(pid, {}), _groups(r))
        games[pid] += int(r.games)
        seasons[pid].add(int(r.season))
    lines = select(player_game_stat).join(game, game.c.id == player_game_stat.c.game_id)
    lines = lines.where(game.c.season == season, player_game_stat.c.team_id == team_id)
    for r in conn.execute(lines.order_by(game.c.date, game.c.id)):
        pid = int(r.player_id)
        add_line(totals.setdefault(pid, {}), _groups(r))
        games[pid] += 1
        seasons[pid].add(season)
    return totals, games, seasons


def _user(conn: Connection) -> tuple[Any, TeamRow, Any]:
    meta = read_career(conn)
    teams = load_teams_info(conn, meta.season)
    return meta, teams.by_key[meta.team], teams


def _honours(conn: Connection, ids: list[int], team_id: int
             ) -> tuple[dict[int, list[str]], Counter[int], Counter[int]]:
    """Each player's honours with the team, newest first, and his award wins and All-America
    teams."""
    names = {a.key: a.name for a in load_history().awards.list}
    found: dict[int, list[tuple[int, int, str]]] = defaultdict(list)
    awards: Counter[int] = Counter()
    america: Counter[int] = Counter()
    for r in conn.execute(select(award).where(award.c.player_id.in_(ids),
                                              award.c.team_id == team_id)):
        pid = int(r.player_id)
        if r.award == "heisman" and r.rank != 1 and r.finalist:
            found[pid].append((int(r.season), 1, f"Heisman finalist {r.season}"))
        elif r.rank == 1 and r.award.startswith("poy-"):
            side = "offensive" if r.award.endswith("offense") else "defensive"
            found[pid].append((int(r.season), 2, f"Conference {side} player of the year "
                                                 f"{r.season}"))
        elif r.rank == 1:
            awards[pid] += 1
            found[pid].append((int(r.season), 0, f"{names.get(r.award, r.award)} {r.season}"))
    for r in conn.execute(select(all_team.c.season, all_team.c.scope, all_team.c.team_no,
                                 all_team.c.player_id)
                          .where(all_team.c.player_id.in_(ids), all_team.c.team_id == team_id)):
        pid, no = int(r.player_id), int(r.team_no)
        if r.scope == "all-america":
            america[pid] += 1
            word = ("First" if no == 1 else "Second" if no == 2 else "Third") + "-team"
            found[pid].append((int(r.season), 3, f"{word} All-American {r.season}"))
        elif no == 1:
            found[pid].append((int(r.season), 4, f"First-team all-conference {r.season}"))
    return ({pid: [text for _, _, text in sorted(rows, key=lambda x: (-x[0], x[1]))]
             for pid, rows in found.items()}, awards, america)


def _great(f: Mapping[str, float], games: int, awards: int, america: int, hall: bool,
           draft_round: int | None) -> bool:
    cfg = load_history()
    a = cfg.alumni
    if games < a.great_games:
        return False
    if awards or america or hall:
        return True
    if draft_round is not None and draft_round <= a.great_draft_round:
        return True
    return any(bar > 0 and f.get(k, 0.0) >= a.great_stat_share * bar
               for k, bar in cfg.hall_of_fame.stats.items())


def alumni(conn: Connection) -> dict[str, Any]:
    """docs/SEASON.md's AlumniOut."""
    meta, me, teams = _user(conn)
    totals, games, seasons = _played(conn, meta.season, me.id)
    ids = sorted(totals)
    people = {int(r.id): r for r in conn.execute(select(
        player.c.id, player.c.first_name, player.c.last_name, player.c.position,
        player.c.team_id, player.c.status, player.c.last_season,
        player.c.years_pro).where(player.c.id.in_(ids)))}
    honours, awards, america = _honours(conn, ids, me.id)
    picks = {int(r.player_id): r for r in conn.execute(
        select(draft_pick).where(draft_pick.c.player_id.in_(ids)))}
    declared = {int(pid) for (pid,) in conn.execute(select(draft_entry.c.player_id).where(
        draft_entry.c.player_id.in_(ids), draft_entry.c.declared))}
    hall = {int(pid) for (pid,) in conn.execute(select(hall_of_fame.c.player_id).where(
        hall_of_fame.c.player_id.in_(ids)))}
    favourites = {int(pid) for (pid,) in conn.execute(select(alumni_favourite.c.player_id))}
    weights = load_history().awards
    pros = load_nfl_teams(conn, meta.season) \
        if any(p.years_pro is not None for p in people.values()) else None
    out: list[dict[str, Any]] = []
    for pid in ids:
        p = people.get(pid)
        if p is None:
            continue
        f = flat(totals[pid])
        pick = picks.get(pid)
        out.append({
            "player": {"id": pid, "name": f"{p.first_name} {p.last_name}",
                       "position": p.position},
            "first_season": min(seasons[pid]), "last_season": max(seasons[pid]),
            "seasons": len(seasons[pid]), "games": games[pid],
            "line": line_text(p.position, f), "production": round(production(f, weights), 1),
            "honours": honours.get(pid, []), "awards": awards[pid],
            "all_america": america[pid], "hall_of_fame": pid in hall,
            "drafted": None if pick is None else {
                "year": int(pick.year), "round": int(pick.round), "pick": int(pick.round_pick),
                "overall": int(pick.overall)},
            "now": _now(p, me, teams, pick, pid in declared, meta.season)
            if pros is None or p.years_pro is None else _pro_now(p, pros, pick),
            "great": _great(f, games[pid], awards[pid], america[pid], pid in hall,
                            None if pick is None else int(pick.round)),
            "favourite": pid in favourites,
        })
    out.sort(key=lambda a: (-a["last_season"], -a["games"], a["player"]["name"]))
    return {"team": me.brief(), "season": meta.season, "alumni": out}


def _now(p: Any, me: TeamRow, teams: Any, pick: Any, declared: bool,
         season: int) -> dict[str, Any]:
    """Where he is now: {status, text, team}."""
    if p.status == "active" and p.team_id == me.id:
        return {"status": "roster", "text": "On the roster", "team": None}
    if p.status == "active" and p.team_id is not None and p.team_id in teams.by_id:
        t = teams.by_id[int(p.team_id)]
        return {"status": "transferred", "text": f"Transferred to {t.school}", "team": t.brief()}
    if pick is not None:
        return {"status": "drafted", "text": f"NFL: drafted {pick.year}, round {pick.round}, "
                                             f"pick {pick.round_pick}", "team": None}
    if declared:
        return {"status": "declared", "text": "Declared for the draft, went undrafted",
                "team": None}
    if int(p.last_season) <= season:
        return {"status": "graduated", "text": "Out of eligibility", "team": None}
    return {"status": "left", "text": "Left college football", "team": None}


def _pro_now(p: Any, pros: NflTeams, pick: Any) -> dict[str, Any]:
    """A pro's: his NFL club, a free agent, or retired; and where he was drafted."""
    how = "undrafted" if pick is None else f"drafted {pick.year}, round {pick.round}, pick " \
                                           f"{pick.round_pick}"
    club = pros.by_id.get(int(p.team_id)) if p.team_id is not None else None
    if club is not None:
        return {"status": "nfl", "text": f"NFL: {club.name} ({how})", "team": club.brief()}
    word = "retired" if p.status == "retired" else "free agent"
    return {"status": "drafted" if pick is not None else "nfl", "text": f"NFL: {word} ({how})",
            "team": None}


def set_favourite(conn: Connection, player_id: int, on: bool) -> None:
    """Star (or unstar) one of the program's alumni. ``CareerError`` for anyone else."""
    meta, me, _ = _user(conn)
    if on:
        played = conn.execute(select(player_season_stat.c.player_id).where(
            player_season_stat.c.player_id == player_id,
            player_season_stat.c.team_id == me.id).limit(1)).first() or conn.execute(
            select(player_game_stat.c.player_id).where(
                player_game_stat.c.player_id == player_id,
                player_game_stat.c.team_id == me.id).limit(1)).first()
        if played is None:
            raise CareerError(f"player {player_id} hasn't played for {me.school}")
        conn.execute(alumni_favourite.delete().where(alumni_favourite.c.player_id == player_id))
        conn.execute(alumni_favourite.insert(), [{"player_id": player_id,
                                                  "added": meta.game_date}])
    else:
        conn.execute(alumni_favourite.delete().where(alumni_favourite.c.player_id == player_id))
