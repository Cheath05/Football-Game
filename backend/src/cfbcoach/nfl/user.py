"""The NFL club the user runs, if he coaches in the NFL (docs/NFL.md, N4). The front offices' steps
leave that club's decisions to him; everything that asks "is this the user's club?" asks here."""

from sqlalchemy import Connection, select

from cfbcoach.career.meta import CareerMeta
from cfbcoach.persistence.schema import team
from cfbcoach.world.leagues import NFL


def last_club(conn: Connection, meta: CareerMeta) -> int | None:
    """The id of the club ``meta.team`` names: the one he runs, or ran last when he is out of
    work. None while he coaches in college."""
    if meta.league != NFL:
        return None
    found = conn.execute(select(team.c.id).where(team.c.key == meta.team,
                                                 team.c.league == NFL)).scalar()
    return None if found is None else int(found)


def user_club(conn: Connection, meta: CareerMeta) -> int | None:
    """The id of the user's NFL club, or None while he coaches in college or has no job (his old
    club is then run like any other)."""
    from cfbcoach.career.coach import employed

    if meta.league != NFL or not employed(conn):
        return None
    return last_club(conn, meta)
