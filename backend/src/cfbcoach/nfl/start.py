"""The clubs a new NFL career can start with (docs/NFL.md, N4a), read from the base world."""

from typing import Any

from sqlalchemy import Connection

from cfbcoach.career.new import world_season
from cfbcoach.defs.loader import load_game
from cfbcoach.defs.nfl_coach import load_nfl_coach
from cfbcoach.nfl.job import career_openings, expected_wins, ranking
from cfbcoach.nfl.office import FrontOffice
from cfbcoach.nfl.teams import load_nfl_teams


def start_clubs(conn: Connection) -> dict[str, Any]:
    """The 32 clubs by division: rating, cap room, last season and what the owner expects, with
    coach mode's openings marked."""
    season = world_season(conn)
    teams = load_nfl_teams(conn, season)
    c = load_nfl_coach().start
    office = FrontOffice.load(conn, seed=0, season=season, day=load_game().career_start,
                              teams=teams)
    signed = any(p.contract is not None for p in office.pros.values())
    place = {t.key: i + 1 for i, t in enumerate(ranking(teams))}
    wins = expected_wins(teams)
    open_jobs = {t.key for t in career_openings(conn, season)}
    return {"season": season, "last_season": c.last_season, "divisions": [
        {"name": name, "clubs": [
            {"team": teams.by_key[k].brief(), "division": name, "rank": place[k],
             "cap_room": office.room(teams.by_key[k].id) if signed else None,
             "last_season": c.last_records.get(k), "expected_wins": wins[k],
             "opening": k in open_jobs} for k in keys]}
        for name, keys in teams.divisions.items()]}
