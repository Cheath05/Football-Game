"""The NFL season's tables (schema v12; the front office's, v13, are at the end; docs/NFL.md
"What's built"), on the save's shared ``metadata`` (persistence/schema.py imports this module, so a
new world or career has them).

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
    BigInteger,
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

# --- The front office (v13, N3): contracts, the cap, picks, transactions and season totals ------
#
# Money is in whole US dollars. A league year is named by its season: the 2027 league year opens in
# March 2027. The front office's own progress (its league year, the league's talent levels) is the
# game_meta row "nfl-front" (nfl/office.py).

# A player's deals, one row each: his current one is ``active``. ``base`` and ``bonus`` are JSON
# lists, a year each from ``start``: the base salary, and the part of the signing bonus that counts
# that year. ``guaranteed`` (JSON too) is the part of each base salary he is paid even if cut.
nfl_contract = Table(
    "nfl_contract",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("player_id", Integer, ForeignKey("player.id"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    # veteran, minimum, rookie (drafted), udfa, tag, option or practice (the practice squad)
    Column("kind", Text, nullable=False),
    Column("signed", Text, nullable=False),  # date
    Column("start", Integer, nullable=False),  # its first league year
    Column("years", SmallInteger, nullable=False),
    Column("signing_bonus", BigInteger, nullable=False, default=0),
    Column("base", Text, nullable=False),
    Column("bonus", Text, nullable=False),
    Column("guaranteed", Text, nullable=False),
    Column("pick", SmallInteger),  # a rookie deal's overall pick
    Column("status", Text, nullable=False, default="active"),  # active, expired, cut, traded, ended
)
Index("ix_nfl_contract_player", nfl_contract.c.player_id)
Index("ix_nfl_contract_team", nfl_contract.c.team_id, nfl_contract.c.status)

# Cap charges for players a club no longer has (bonus money that speeds up, guarantees still owed).
nfl_dead_money = Table(
    "nfl_dead_money",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("season", Integer, nullable=False),  # the league year it counts in
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("player_id", Integer, ForeignKey("player.id")),  # NULL: gone before the career began
    Column("amount", BigInteger, nullable=False),
    Column("reason", Text, nullable=False),  # cut, traded, retired or earlier
)
Index("ix_nfl_dead_money_team", nfl_dead_money.c.team_id, nfl_dead_money.c.season)

# A club's cap in a league year: the league's, and the room it carried over from the last.
nfl_cap = Table(
    "nfl_cap",
    metadata,
    Column("season", Integer, nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("cap", BigInteger, nullable=False),
    Column("rollover", BigInteger, nullable=False, default=0),
    PrimaryKeyConstraint("season", "team_id"),
)

# Draft picks, from the years ahead (no ``overall`` until the order is set) to the players taken.
nfl_pick = Table(
    "nfl_pick",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("year", Integer, nullable=False),  # the draft's
    Column("round", SmallInteger, nullable=False),
    Column("original_id", Integer, ForeignKey("team.id"), nullable=False),  # whose pick it was
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),  # who holds it
    Column("compensatory", Boolean, nullable=False, default=False),
    Column("round_pick", SmallInteger),
    Column("overall", SmallInteger),
    Column("player_id", Integer, ForeignKey("player.id")),  # who was taken
)
Index("ix_nfl_pick_year", nfl_pick.c.year, nfl_pick.c.overall)
Index("ix_nfl_pick_player", nfl_pick.c.player_id)

# Everything a front office did: the Transactions page.
nfl_transaction = Table(
    "nfl_transaction",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("season", Integer, nullable=False),  # the league year
    Column("date", Text, nullable=False),
    # signed, resigned, tagged, option, released, waived, claimed, traded, drafted, undrafted,
    # practice, promoted, reserve, activated, restructured or retired
    Column("kind", Text, nullable=False),
    Column("team_id", Integer, ForeignKey("team.id")),
    Column("other_id", Integer, ForeignKey("team.id")),  # the other club (his last, a trade's)
    Column("player_id", Integer, ForeignKey("player.id")),
    Column("years", SmallInteger),
    Column("amount", BigInteger),  # a deal's average a year
    Column("detail", Text, nullable=False, default=""),
    Column("minor", Boolean, nullable=False, default=False),  # roster churn: pruned after a year
)
Index("ix_nfl_transaction_season", nfl_transaction.c.season, nfl_transaction.c.id)
Index("ix_nfl_transaction_player", nfl_transaction.c.player_id)

# A pro who isn't on his club's active roster in the season: practice squad or injured reserve.
nfl_slot = Table(
    "nfl_slot",
    metadata,
    Column("player_id", Integer, ForeignKey("player.id"), primary_key=True),
    Column("slot", Text, nullable=False),  # practice or reserve
)

# A pro's regular-season totals for a club, kept when his game lines are pruned.
nfl_season_stat = Table(
    "nfl_season_stat",
    metadata,
    Column("season", Integer, nullable=False),
    Column("player_id", Integer, ForeignKey("player.id"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("games", SmallInteger, nullable=False),
    *(Column(group, Text) for group in STAT_GROUPS),
    PrimaryKeyConstraint("season", "player_id", "team_id"),
)
Index("ix_nfl_season_stat_player", nfl_season_stat.c.player_id)

NFL_FRONT_TABLES = (nfl_contract, nfl_dead_money, nfl_cap, nfl_pick, nfl_transaction, nfl_slot,
                    nfl_season_stat)
