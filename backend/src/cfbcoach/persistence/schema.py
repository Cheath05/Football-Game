# Adapted from footsim backend/src/footsim/persistence/schema.py @124b08b
"""SQLite schema (SQLAlchemy Core). One database per save slot: a career starts as a copy of
the built base world.

Conventions: dates as ISO-8601 TEXT, money as INTEGER US cents, JSON as TEXT. Rows that random
streams are drawn for carry a content key ("ohio-state"), as streams never use row ids.
"""

from sqlalchemy import (
    Boolean,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    PrimaryKeyConstraint,
    SmallInteger,
    Table,
    Text,
)

from cfbcoach.domain.attributes import ATTRIBUTE_KEYS

SCHEMA_VERSION = 2  # bump on any schema change and add a step to persistence/migrations.py

metadata = MetaData()

# The game's own metadata: schema version, and for a built world where it came from (ratings
# source and iteration, build time); a career adds its own state here in M3.
game_meta = Table(
    "game_meta",
    metadata,
    Column("key", Text, primary_key=True),
    Column("value", Text, nullable=False),  # JSON
)

# --- The world (v2) -------------------------------------------------------------------------

season = Table(
    "season",
    metadata,
    Column("year", Integer, primary_key=True),  # 2026 is the 2026 season (Aug 2026 - Jan 2027)
    Column("label", Text, nullable=False),  # "2026"
)

conference = Table(
    "conference",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("key", Text, nullable=False, unique=True),  # "big-ten"
    Column("name", Text, nullable=False),  # "Big Ten Conference"
    Column("short_name", Text, nullable=False),  # "Big Ten"
    Column("level", Text, nullable=False),  # FBS or FCS
    Column("tier", Text, nullable=False),  # P4, G6, IND (FBS independents) or FCS
)

team = Table(
    "team",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("key", Text, nullable=False, unique=True),  # "ohio-state"
    Column("school", Text, nullable=False),  # "Ohio State"
    Column("short_name", Text, nullable=False),  # "Ohio St."
    Column("nickname", Text, nullable=False),  # "Buckeyes"
    Column("abbr", Text, nullable=False),  # "OSU"
    Column("level", Text, nullable=False),  # FBS or FCS
    Column("state", Text, nullable=False),  # two letters
    Column("city", Text, nullable=False),
    Column("latitude", Float, nullable=False),
    Column("longitude", Float, nullable=False),
    Column("color_primary", Text, nullable=False),  # "#bb0000"
    Column("color_secondary", Text, nullable=False),
    Column("stadium", Text),
    Column("capacity", Integer),
    Column("prestige", SmallInteger, nullable=False),  # 1-100: the program's standing
    # FCS teams have no stored roster: a strength rating instead (lineups are generated when
    # they play an FBS team, M2/M3).
    Column("fcs_rating", SmallInteger),
    Column("ea_team_id", Integer, unique=True),  # EA's team id, for FBS teams
    Column("ea_label", Text),  # EA's name for it ("Miami (Ohio)")
)

membership = Table(
    "membership",
    metadata,
    Column("season", Integer, ForeignKey("season.year"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("conference_id", Integer, ForeignKey("conference.id"), nullable=False),
    Column("division", Text),  # unused in 2026 (no FBS conference uses divisions)
    PrimaryKeyConstraint("season", "team_id"),
)
Index("ix_membership_conference", membership.c.season, membership.c.conference_id)

player = Table(
    "player",
    metadata,
    Column("id", Integer, primary_key=True),
    # Content key for random streams: "ea-<EA id>" for EA's players, "gen-..." for generated ones.
    Column("key", Text, nullable=False, unique=True),
    Column("team_id", Integer, ForeignKey("team.id")),  # NULL: not on a roster
    Column("first_name", Text, nullable=False),
    Column("last_name", Text, nullable=False),
    Column("position", Text, nullable=False),  # domain/positions.py
    Column("ea_position", Text),  # EA's own (LT, LOLB, ...), when the player is EA's
    Column("jersey", SmallInteger),
    Column("height_in", SmallInteger, nullable=False),
    Column("weight_lb", SmallInteger, nullable=False),
    Column("home_town", Text),
    Column("home_state", Text),  # two letters where known
    # Eligibility under the NCAA's 5-in-5 rule (June 2026): five seasons within five years of
    # enrolling, no redshirts. ``class_year`` is the year in the program (1 = first season).
    Column("enrolled_season", Integer, nullable=False),
    Column("last_season", Integer, nullable=False),
    Column("redshirted", Boolean, nullable=False, default=False),  # had a redshirt year before
    Column("overall", SmallInteger, nullable=False),  # ours (ratings/overall.py), 0-99
    Column("ea_overall", SmallInteger),  # EA's, kept for comparison
    Column("potential", SmallInteger, nullable=False),  # hidden ceiling, 0-99
    Column("dev_trait", Text, nullable=False),  # normal, impact, star or elite
    Column("source", Text, nullable=False),  # ea or generated
    Column("ea_id", Integer, unique=True),
    Column("status", Text, nullable=False, default="active"),
)
Index("ix_player_team", player.c.team_id, player.c.position)

# One row per player, a column per rating (domain/attributes.py), 0-99.
player_attr = Table(
    "player_attr",
    metadata,
    Column("player_id", Integer, ForeignKey("player.id", ondelete="CASCADE"), primary_key=True),
    *(Column(key, SmallInteger, nullable=False) for key in ATTRIBUTE_KEYS),
)

WORLD_TABLES = (season, conference, team, membership, player, player_attr)
