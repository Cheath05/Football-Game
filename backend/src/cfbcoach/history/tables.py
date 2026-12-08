"""The honours' tables (M9), on the save's shared ``metadata`` (persistence/schema.py imports this
module, so a new world or career has them).

Until the migration that adds them is sequenced, a save from an older build gains them through
``ensure_tables`` (``CREATE TABLE IF NOT EXISTS``), which every entry point calls first.

- ``award``: a season's awards. A player award has ``player_id``, a coach award ``staff_id``.
  ``rank`` 1 is the winner; the Heisman keeps its vote's top ten (``points``, ``first_place``),
  position awards their finalists. Conference players of the year carry the conference's key.
- ``all_team``: All-America (``scope`` "all-america", teams 1-3) and all-conference teams
  (``scope`` the conference key, teams 1-2), a row per player and slot.
- ``draft_entry``: the season's draft class: players out of eligibility, and underclassmen who
  declared (``declared``), with their draft grade.
- ``draft_pick``: the draft (``year`` is the draft's, the season after the college season).
- ``record_entry``: the top of each record list: ``scope`` "fbs" or a team's key, ``kind``
  ``game``, ``season`` or ``career``, ``stat`` a key of history.yaml's records.
- ``hall_of_fame``: inductees, players and coaches.
"""

from sqlalchemy import (
    Boolean,
    Column,
    Connection,
    Float,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    SmallInteger,
    Table,
    Text,
)

from cfbcoach.persistence.schema import metadata

award = Table(
    "award",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("season", Integer, nullable=False),
    Column("award", Text, nullable=False),  # history.yaml's key, or "poy-offense" / "poy-defense"
    Column("conference", Text, nullable=False, default=""),  # a conference POY's conference key
    Column("rank", SmallInteger, nullable=False),  # 1: the winner
    Column("player_id", Integer, ForeignKey("player.id")),
    Column("staff_id", Integer, ForeignKey("staff.id")),
    Column("team_id", Integer, ForeignKey("team.id")),
    Column("points", Integer),  # the Heisman vote
    Column("first_place", Integer),
    Column("finalist", Boolean, nullable=False, default=False),
    Column("line", Text),  # what he did: "4,120 pass yds, 38 TD"
)
Index("ix_award_season", award.c.season, award.c.award)
Index("ix_award_player", award.c.player_id)

all_team = Table(
    "all_team",
    metadata,
    Column("season", Integer, nullable=False),
    Column("scope", Text, nullable=False),  # all-america, or a conference key
    Column("team_no", SmallInteger, nullable=False),  # 1, 2, 3
    Column("slot", Text, nullable=False),  # QB, RB, ..., K, P, RET
    Column("place", SmallInteger, nullable=False),  # within the slot: 1, 2, ...
    Column("player_id", Integer, ForeignKey("player.id"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("line", Text),
    PrimaryKeyConstraint("season", "scope", "team_no", "slot", "place"),
)
Index("ix_all_team_player", all_team.c.player_id)

draft_entry = Table(
    "draft_entry",
    metadata,
    Column("season", Integer, nullable=False),  # the college season just finished
    Column("player_id", Integer, ForeignKey("player.id"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("grade", Float, nullable=False),
    Column("declared", Boolean, nullable=False, default=False),  # an underclassman who declared
    PrimaryKeyConstraint("season", "player_id"),
)

draft_pick = Table(
    "draft_pick",
    metadata,
    Column("year", Integer, nullable=False),  # the draft's year
    Column("overall", SmallInteger, nullable=False),  # 1-257
    Column("round", SmallInteger, nullable=False),
    Column("round_pick", SmallInteger, nullable=False),
    Column("player_id", Integer, ForeignKey("player.id"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),  # his college
    Column("position", Text, nullable=False),
    Column("grade", Float, nullable=False),
    Column("declared", Boolean, nullable=False, default=False),
    PrimaryKeyConstraint("year", "overall"),
)
Index("ix_draft_pick_team", draft_pick.c.team_id)

record_entry = Table(
    "record_entry",
    metadata,
    Column("scope", Text, nullable=False),  # fbs, or a team's key
    Column("kind", Text, nullable=False),  # game, season, career
    Column("stat", Text, nullable=False),
    Column("rank", SmallInteger, nullable=False),
    Column("value", Float, nullable=False),
    Column("player_id", Integer, ForeignKey("player.id"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("season", Integer, nullable=False),  # set in (a career's: its last)
    Column("game_id", Integer, ForeignKey("game.id")),  # a single-game record's game
    Column("date", Text),
    PrimaryKeyConstraint("scope", "kind", "stat", "rank"),
)

hall_of_fame = Table(
    "hall_of_fame",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("year", Integer, nullable=False),  # the induction class
    Column("kind", Text, nullable=False),  # player or coach
    Column("player_id", Integer, ForeignKey("player.id")),
    Column("staff_id", Integer, ForeignKey("staff.id")),
    Column("team_id", Integer, ForeignKey("team.id")),  # his main program
    Column("score", Float, nullable=False),
    Column("summary", Text, nullable=False),  # "Heisman Trophy 2027 · 2× All-American"
)

HISTORY_M9_TABLES = (award, all_team, draft_entry, draft_pick, record_entry, hall_of_fame)


def ensure_tables(conn: Connection) -> None:
    """Create the honours' tables in a save from before them (idempotent)."""
    for table in HISTORY_M9_TABLES:
        table.create(conn, checkfirst=True)
