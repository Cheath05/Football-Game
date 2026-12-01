# Adapted from footsim backend/src/footsim/persistence/schema.py @124b08b
"""SQLite schema (SQLAlchemy Core). One database per save slot: a career starts as a copy of
the built base world.

Conventions: dates as ISO-8601 TEXT, money as INTEGER US cents, JSON as TEXT. Rows that random
streams are drawn for carry a content key ("ohio-state"), as streams never use row ids.
"""

from sqlalchemy import Column, MetaData, Table, Text

SCHEMA_VERSION = 1  # bump on any schema change and add a step to persistence/migrations.py

metadata = MetaData()

# Only the game's own metadata for now: the world's tables arrive in M1.
game_meta = Table(
    "game_meta",
    metadata,
    Column("key", Text, primary_key=True),
    Column("value", Text, nullable=False),  # JSON
)
