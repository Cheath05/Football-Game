"""The user's favourite NFL team (Settings; ``CareerSettings.nfl_team``): its games are always
played by the engine, so they can be watched again (nfl/season.py), its next game and last result
are on Home's Around the NFL card, its news is marked, and Sim to goes to its next game."""

from typing import Any

from sqlalchemy import Connection, or_, select

from cfbcoach.career.meta import CareerError, CareerMeta, read_career, write_career
from cfbcoach.nfl.tables import nfl_game
from cfbcoach.nfl.teams import NflTeam, load_nfl_teams
from cfbcoach.persistence.schema import team
from cfbcoach.world.leagues import nfl_team


def favorite(conn: Connection, meta: CareerMeta) -> Any | None:
    """The favourite's ``team`` row (its id, key, school and nickname), or None."""
    if meta.settings.nfl_team is None:
        return None
    return conn.execute(select(team.c.id, team.c.key, team.c.school, team.c.nickname).where(
        team.c.key == meta.settings.nfl_team, nfl_team())).first()


def next_date(conn: Connection, meta: CareerMeta, team_id: int) -> str | None:
    """The day of the team's next game (None: it has none on the schedule yet)."""
    found = conn.execute(select(nfl_game.c.date).where(
        nfl_game.c.season == meta.season, nfl_game.c.status == "scheduled",
        or_(nfl_game.c.home_id == team_id, nfl_game.c.away_id == team_id))
        .order_by(nfl_game.c.date).limit(1)).scalar()
    return None if found is None else str(found)


def is_about(fav: Any | None, team_id: int | None, headline: str) -> bool:
    """Whether an NFL news item is about the favourite: it is the team's own, or it names it
    ("The Bills stun the Chiefs")."""
    if fav is None:
        return False
    return team_id == fav.id or fav.nickname in headline


def choose(conn: Connection, key: str | None) -> NflTeam | None:
    """Set the favourite (``None``: none). ``CareerError`` for a team that isn't the NFL's."""
    meta = read_career(conn)
    chosen = None
    if key is not None:
        chosen = load_nfl_teams(conn, meta.season).by_key.get(key)
        if chosen is None:
            raise CareerError(f"no NFL team {key!r}")
    write_career(conn, meta.model_copy(update={
        "settings": meta.settings.model_copy(update={"nfl_team": key})}))
    return chosen
