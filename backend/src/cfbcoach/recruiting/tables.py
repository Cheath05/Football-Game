"""Recruiting's tables (M7), on the save's shared ``metadata`` (persistence/schema.py imports this
module, so a new world or career has them).

Until the schema migration that adds them is sequenced after M6's, a save from an older build
gains them through ``ensure_tables`` (``CREATE TABLE IF NOT EXISTS``), which every recruiting entry
point calls first.

- ``recruit``: a high-school prospect of a class (``class_year``: the season he enrolls in). His
  true overall, potential, trait and ratings are hidden; the public part is his stars, composite
  rating and ranks. ``team_id`` is the program he's committed or signed to.
- ``recruit_interest``: a prospect and a program that recruits him (on its board): his interest
  in it, and for the user's program the knowledge from scouting and the weekly contact plan.
- ``recruit_offer``: scholarship offers (``nil`` in cents, for M8).
- ``recruit_visit``: official visits (to a home game) and unofficial ones.
- ``recruit_event``: what happened to a prospect: commitments, flips, decommitments, signings.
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

# A prospect's status.
OPEN = "open"
COMMITTED = "committed"
SIGNED = "signed"
ENROLLED = "enrolled"
GONE = "gone"  # unsigned at the class's close: gone to FCS, junior college or elsewhere

recruit = Table(
    "recruit",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("key", Text, nullable=False, unique=True),  # content key: "hs-2027-0042"
    Column("class_year", Integer, nullable=False),  # the season he enrolls in
    Column("first_name", Text, nullable=False),
    Column("last_name", Text, nullable=False),
    Column("position", Text, nullable=False),
    Column("height_in", SmallInteger, nullable=False),
    Column("weight_lb", SmallInteger, nullable=False),
    Column("home_town", Text, nullable=False),
    Column("home_state", Text, nullable=False),
    Column("stars", SmallInteger, nullable=False),  # 0: unrated
    Column("rating", Float),  # the 247-style composite, 0.7-1.0; NULL when unrated
    Column("national_rank", Integer, nullable=False),
    Column("position_rank", Integer, nullable=False),
    Column("state_rank", Integer, nullable=False),
    # Hidden: his overall as a freshman, ceiling, trait and ratings (JSON, ATTRIBUTE_KEYS order).
    Column("overall", SmallInteger, nullable=False),
    Column("potential", SmallInteger, nullable=False),
    Column("dev_trait", Text, nullable=False),
    Column("ratings", Text, nullable=False),
    Column("grade", Float, nullable=False),  # the services' grade the ranks come from
    Column("matters", Text, nullable=False),  # JSON: the factors that matter most to him, in order
    Column("pace", Float, nullable=False),  # readiness gained a week
    Column("readiness", Float, nullable=False),  # 1: ready to commit
    Column("status", Text, nullable=False, default=OPEN),
    Column("team_id", Integer, ForeignKey("team.id")),
    Column("committed_on", Text),
    Column("signed_on", Text),
    Column("source", Text, nullable=False),  # generated or cfbd
    Column("player_id", Integer, ForeignKey("player.id")),  # once enrolled
)
Index("ix_recruit_class", recruit.c.class_year, recruit.c.status)
Index("ix_recruit_team", recruit.c.team_id, recruit.c.class_year)

recruit_interest = Table(
    "recruit_interest",
    metadata,
    Column("recruit_id", Integer, ForeignKey("recruit.id", ondelete="CASCADE"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("interest", Float, nullable=False),  # 0-100
    Column("on_board", Boolean, nullable=False, default=True),
    Column("added_on", Text, nullable=False),
    Column("last_points", Float, nullable=False, default=0.0),  # effort the last week
    # The user's program: scouting knowledge (0-1) and the weekly contact plan.
    Column("knowledge", Float, nullable=False, default=0.0),
    Column("calls", SmallInteger, nullable=False, default=0),
    Column("texts", SmallInteger, nullable=False, default=0),
    Column("coach_visit", Boolean, nullable=False, default=False),  # this week only
    Column("coach_visits", SmallInteger, nullable=False, default=0),  # made this cycle
    Column("view", Float, nullable=False, default=0.0),  # the program's read of his grade
    PrimaryKeyConstraint("recruit_id", "team_id"),
)
Index("ix_recruit_interest_team", recruit_interest.c.team_id)

recruit_offer = Table(
    "recruit_offer",
    metadata,
    Column("recruit_id", Integer, ForeignKey("recruit.id", ondelete="CASCADE"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("made_on", Text, nullable=False),
    Column("status", Text, nullable=False),  # open, pulled, accepted or declined
    Column("nil", Integer, nullable=False, default=0),  # US cents (M8)
    PrimaryKeyConstraint("recruit_id", "team_id"),
)
Index("ix_recruit_offer_team", recruit_offer.c.team_id)

recruit_visit = Table(
    "recruit_visit",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("recruit_id", Integer, ForeignKey("recruit.id", ondelete="CASCADE"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("kind", Text, nullable=False),  # official or unofficial
    Column("game_id", Integer, ForeignKey("game.id")),  # an official visit's home game
    Column("date", Text, nullable=False),
    Column("status", Text, nullable=False),  # scheduled, done or cancelled
    Column("boost", Float),  # the interest it added, once done
)
Index("ix_recruit_visit_recruit", recruit_visit.c.recruit_id)

recruit_event = Table(
    "recruit_event",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("recruit_id", Integer, ForeignKey("recruit.id", ondelete="CASCADE"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id")),
    Column("date", Text, nullable=False),
    Column("kind", Text, nullable=False),  # commit, flip, decommit, sign
    Column("note", Text),  # a flip: the program he left
)
Index("ix_recruit_event_recruit", recruit_event.c.recruit_id)

RECRUITING_TABLES = (recruit, recruit_interest, recruit_offer, recruit_visit, recruit_event)


def ensure_tables(conn: Connection) -> None:
    """Create recruiting's tables in a save from before them (idempotent)."""
    for table in RECRUITING_TABLES:
        table.create(conn, checkfirst=True)
