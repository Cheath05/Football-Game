"""The NFL season's tables (schema v12, docs/NFL.md "What's built"), on the save's shared ``metadata``
(persistence/schema.py imports this module, so a new world or career has them).

The NFL's games live apart from college football's (``game``): nothing a college process reads
can see them, so a college season plays exactly the same with or without the NFL season running.

- ``nfl_game``: every NFL game, with the NFL week stored on it (1-18, then 19-22 for the Wild
  Card, Divisional, Conference and Super Bowl rounds, as nflverse numbers them), ``kind``
  regular or playoff, ``round`` the playoff round's key. A tie is a final with equal scores.
- ``nfl_team_game_stat`` and ``nfl_player_game_stat``: box scores and players' lines, the shapes
  of ``team_game_stat`` and ``player_game_stat``.
- ``nfl_player_state``: injuries to pros, counted down a week at a time by the NFL's weeks.
- ``nfl_award``: a season's awards (``award`` mvp, opoy, dpoy, oroy, droy, sb_mvp; ``rank`` 1 the
  winner, then the finalists) and All-Pro teams (``award`` "all-pro", ``rank`` the team, 1 or 2,
  ``slot`` the position).

The season's progress (playoff seeds, the steps done) is the ``game_meta`` row ``nfl-<season>``
(nfl/state.py); the Super Bowl champion is a ``champion`` row of kind "nfl".
"""

from sqlalchemy import (
    Boolean,
    Column,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    SmallInteger,
    Table,
    Text,
)

from cfbcoach.persistence.schema import STAT_GROUPS, metadata

nfl_game = Table(
    "nfl_game",
    metadata,
    Column("id", Integer, primary_key=True),
    # Content key, which names the game's random streams: "nfl-2026-W01-new-england-patriots@
    # seattle-seahawks" ("vs" at a neutral site), "nfl-2026-wild-card-afc-2".
    Column("key", Text, nullable=False, unique=True),
    Column("season", Integer, nullable=False),
    Column("week", SmallInteger, nullable=False),
    Column("date", Text, nullable=False),
    Column("kind", Text, nullable=False),  # regular or playoff
    Column("round", Text),  # a playoff game's round: wild-card, divisional, conference, super-bowl
    Column("name", Text),  # "AFC Wild Card", "Super Bowl LXI"
    Column("home_id", Integer, ForeignKey("team.id"), nullable=False),  # nominal when neutral
    Column("away_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("neutral", Boolean, nullable=False, default=False),
    Column("site", Text),  # a neutral site ("Wembley Stadium")
    Column("division_game", Boolean, nullable=False, default=False),
    Column("conference_game", Boolean, nullable=False, default=False),
    Column("status", Text, nullable=False, default="scheduled"),  # scheduled or final
    Column("home_score", SmallInteger),
    Column("away_score", SmallInteger),
    Column("overtimes", SmallInteger, nullable=False, default=0),
    Column("periods", Text),  # JSON: {"home": [Q1..Q4, OT], "away": [...]}
)
Index("ix_nfl_game_date", nfl_game.c.season, nfl_game.c.date)
Index("ix_nfl_game_home", nfl_game.c.home_id, nfl_game.c.season)
Index("ix_nfl_game_away", nfl_game.c.away_id, nfl_game.c.season)

nfl_team_game_stat = Table(
    "nfl_team_game_stat",
    metadata,
    Column("game_id", Integer, ForeignKey("nfl_game.id", ondelete="CASCADE"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("stats", Text, nullable=False),  # JSON, docs/ENGINE.md's TeamStats
    PrimaryKeyConstraint("game_id", "team_id"),
)

nfl_player_game_stat = Table(
    "nfl_player_game_stat",
    metadata,
    Column("game_id", Integer, ForeignKey("nfl_game.id", ondelete="CASCADE"), nullable=False),
    Column("player_id", Integer, ForeignKey("player.id"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    *(Column(group, Text) for group in STAT_GROUPS),
    PrimaryKeyConstraint("game_id", "player_id"),
)
Index("ix_nfl_player_game_stat_player", nfl_player_game_stat.c.player_id)

nfl_player_state = Table(
    "nfl_player_state",
    metadata,
    Column("player_id", Integer, ForeignKey("player.id"), primary_key=True),
    Column("injury", Text),
    Column("injury_weeks", SmallInteger, nullable=False, default=0),  # games still to miss
)

nfl_award = Table(
    "nfl_award",
    metadata,
    Column("season", Integer, nullable=False),
    Column("award", Text, nullable=False),
    Column("rank", SmallInteger, nullable=False),
    Column("slot", Text, nullable=False, default=""),  # an All-Pro's position ("WR"); "" else
    Column("player_id", Integer, ForeignKey("player.id"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id")),
    Column("line", Text, nullable=False, default=""),  # his season (or game) in a few words
    PrimaryKeyConstraint("season", "award", "rank", "slot", "player_id"),
)

NFL_TABLES = (nfl_game, nfl_team_game_stat, nfl_player_game_stat, nfl_player_state, nfl_award)
