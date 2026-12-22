"""The world's two leagues (docs/NFL.md): college football ("ncaa": FBS and FCS) and the NFL.

Every team and conference names its league. A player belongs to the NFL once he has a
``years_pro`` (a rookie's is 0); a college player's is NULL. That one column, on the player row
itself, is what keeps the college processes (the rollover, team ratings, the draft board, awards,
records, leaders) to college players: each player-wide query adds ``college_player()``. NFL teams
have the level "NFL", so everything that picks FBS or FCS teams by level leaves them out, and
``career.teams.load_teams_info`` (what the career loop and its pages read) lists college teams
only.

The NFL's players take ids from ``NFL_PLAYER_BASE`` up, and the college players a career makes
(freshmen, walk-ons, recruits) are numbered after the highest college id
(``next_college_player_id``), so a college career's ids, and so every row, are the same whether
or not the NFL is in its world.
"""

from typing import Final, Literal

from sqlalchemy import ColumnElement, Connection, func, select

from cfbcoach.persistence.schema import player, team

League = Literal["ncaa", "nfl"]
NCAA: Final = "ncaa"
NFL: Final = "nfl"
LEAGUES: tuple[League, ...] = (NCAA, NFL)
NFL_LEVEL: Final = "NFL"  # an NFL team's and conference's ``level`` (and a conference's tier)
NFL_PLAYER_BASE: Final = 10_000_000  # the NFL's player ids are above it; college ones below


def college_player() -> ColumnElement[bool]:
    """A college player (not a pro): what college processes keep their queries to."""
    return player.c.years_pro.is_(None)


def pro_player() -> ColumnElement[bool]:
    return player.c.years_pro.is_not(None)


def college_team() -> ColumnElement[bool]:
    return team.c.league == NCAA


def nfl_team() -> ColumnElement[bool]:
    return team.c.league == NFL


def next_college_player_id(conn: Connection) -> int:
    """The id for the next college player a career makes: after the highest college id (the
    NFL's ids, far above, don't move it; a college player who turned pro keeps his, which stays
    taken)."""
    top = conn.execute(select(func.max(player.c.id)).where(
        college_player() | (player.c.id < NFL_PLAYER_BASE))).scalar()
    return int(top or 0) + 1
