# Adapted from footsim backend/src/footsim/persistence/schema.py @124b08b
"""SQLite schema (SQLAlchemy Core). One database per save slot: a career starts as a copy of
the built base world.

Conventions: dates as ISO-8601 TEXT, money as INTEGER US cents, JSON as TEXT. Rows that random
streams are drawn for carry a content key ("ohio-state"), as streams never use row ids.
"""

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    PrimaryKeyConstraint,
    SmallInteger,
    Table,
    Text,
)

from cfbcoach.domain.attributes import ATTRIBUTE_KEYS

SCHEMA_VERSION = 13  # bump on any schema change and add a step to persistence/migrations.py

metadata = MetaData()

# The game's own metadata: schema version, and for a built world where it came from (ratings
# source and iteration, build time). A career keeps its state in the row "career" (CareerMeta,
# docs/SEASON.md).
game_meta = Table(
    "game_meta",
    metadata,
    Column("key", Text, primary_key=True),
    Column("value", Text, nullable=False),  # JSON
)

# A ``game_meta`` key with this prefix holds bulk data (the setups NFL games are watched again
# from, nfl/replays.py), not metadata: reading a database's metadata as a whole (the save slots'
# summaries, ``read_meta``) leaves those rows out.
BULK = "bulk:"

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
    Column("level", Text, nullable=False),  # FBS, FCS or NFL
    Column("tier", Text, nullable=False),  # P4, G6, IND (FBS independents), FCS or NFL
    # v11: the league it belongs to (world/leagues.py): ncaa (college football) or nfl.
    Column("league", Text, nullable=False, server_default="ncaa"),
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
    Column("level", Text, nullable=False),  # FBS, FCS or NFL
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
    Column("ea_team_id", Integer),  # EA's team id, for FBS and NFL teams (unique in a league)
    Column("ea_label", Text),  # EA's name for it ("Miami (Ohio)")
    # v11: the league it plays in (world/leagues.py): ncaa (college football) or nfl. An NFL
    # team's ``school`` is its city ("Kansas City"), its ``nickname`` the club ("Chiefs").
    Column("league", Text, nullable=False, server_default="ncaa"),
)
# EA's team ids are only unique within one of its games (CFB 27's Boston College and Madden 27's
# Bengals are both 13...). Saves made before v11 keep their old UNIQUE on ea_team_id alone.
Index("ux_team_ea", team.c.league, team.c.ea_team_id, unique=True)

membership = Table(
    "membership",
    metadata,
    Column("season", Integer, ForeignKey("season.year"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("conference_id", Integer, ForeignKey("conference.id"), nullable=False),
    Column("division", Text),  # unused by FBS in 2026; an NFL team's division ("AFC East")
    PrimaryKeyConstraint("season", "team_id"),
)
Index("ix_membership_conference", membership.c.season, membership.c.conference_id)

player = Table(
    "player",
    metadata,
    Column("id", Integer, primary_key=True),
    # Content key for random streams: "ea-<EA id>" for EA's college players, "madden-<EA id>" for
    # Madden's pros, "gen-..." for generated ones.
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
    # enrolling, no redshirts. ``class_year`` is the year in the program (1 = first season). A pro
    # (``years_pro`` set) has used his up: his college years, worked out from his NFL ones.
    Column("enrolled_season", Integer, nullable=False),
    Column("last_season", Integer, nullable=False),
    Column("redshirted", Boolean, nullable=False, default=False),  # had a redshirt year before
    Column("overall", SmallInteger, nullable=False),  # ours (ratings/overall.py), 0-99
    Column("ea_overall", SmallInteger),  # EA's, kept for comparison
    Column("potential", SmallInteger, nullable=False),  # hidden ceiling, 0-99
    Column("dev_trait", Text, nullable=False),  # normal, impact, star or elite
    Column("source", Text, nullable=False),  # ea (College Football), madden or generated
    Column("ea_id", Integer),  # EA's id in its ``source`` game (unique with it)
    # active, departed, drafted...; free_agent: an NFL free agent (no team)
    Column("status", Text, nullable=False, default="active"),
    # v11, the pros (NULL for college players: a set ``years_pro`` is what makes a player a pro,
    # world/leagues.py):
    Column("birth_date", Text),  # ISO date
    Column("years_pro", SmallInteger),  # NFL seasons before this one (0: a rookie)
    Column("college", Text),  # where he played in college, as EA names it ("Ohio State")
    Column("college_key", Text),  # that school's world team key, when it is one
)
Index("ix_player_team", player.c.team_id, player.c.position)
# EA's ids are only unique within one of its games: a Madden id can equal a College Football one.
# (Saves made before v11 also keep their old UNIQUE on ea_id alone: their players are all EA's
# college players.)
Index("ux_player_ea", player.c.source, player.c.ea_id, unique=True)
PLAYER_V11 = {"birth_date": "TEXT", "years_pro": "SMALLINT", "college": "TEXT",
              "college_key": "TEXT"}

# One row per player, a column per rating (domain/attributes.py), 0-99.
player_attr = Table(
    "player_attr",
    metadata,
    Column("player_id", Integer, ForeignKey("player.id", ondelete="CASCADE"), primary_key=True),
    *(Column(key, SmallInteger, nullable=False) for key in ATTRIBUTE_KEYS),
)

WORLD_TABLES = (season, conference, team, membership, player, player_attr)


# --- Careers (v3, M3): games, their stats and reports, polls, schemes, player state, news ----

game = Table(
    "game",
    metadata,
    Column("id", Integer, primary_key=True),
    # Content key, which names the game's random streams: "2026-W05-michigan@ohio-state"
    # ("vs" instead of "@" at a neutral site).
    Column("key", Text, nullable=False, unique=True),
    Column("season", Integer, nullable=False),
    Column("week", SmallInteger, nullable=False),  # the calendar's week, 0-based
    Column("date", Text, nullable=False),
    Column("kind", Text, nullable=False),  # regular; later title, bowl, cfp, fcs_playoff
    Column("name", Text),  # a rivalry's or bowl's name
    Column("home_id", Integer, ForeignKey("team.id"), nullable=False),  # nominal when neutral
    Column("away_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("neutral", Boolean, nullable=False, default=False),
    Column("conference_game", Boolean, nullable=False, default=False),
    Column("site", Text),  # a neutral site
    Column("status", Text, nullable=False, default="scheduled"),  # scheduled or final
    Column("home_score", SmallInteger),
    Column("away_score", SmallInteger),
    Column("overtimes", SmallInteger, nullable=False, default=0),
    Column("periods", Text),  # JSON: {"home": [Q1, Q2, Q3, Q4, OT...], "away": [...]}
)
Index("ix_game_week", game.c.season, game.c.week)
Index("ix_game_home", game.c.home_id, game.c.season)
Index("ix_game_away", game.c.away_id, game.c.season)

# A team's box score in a game (docs/ENGINE.md, TeamStats); none for score-model games.
team_game_stat = Table(
    "team_game_stat",
    metadata,
    Column("game_id", Integer, ForeignKey("game.id", ondelete="CASCADE"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("stats", Text, nullable=False),  # JSON
    PrimaryKeyConstraint("game_id", "team_id"),
)

# A real player's lines in a game (generated FCS players, with negative ids, aren't kept): a
# column per stat group, each the line from docs/ENGINE.md's PlayerLines as JSON, NULL when he
# has none.
STAT_GROUPS = ("passing", "rushing", "receiving", "defense", "kicking", "punting", "returns")
player_game_stat = Table(
    "player_game_stat",
    metadata,
    Column("game_id", Integer, ForeignKey("game.id", ondelete="CASCADE"), nullable=False),
    Column("player_id", Integer, ForeignKey("player.id"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    *(Column(group, Text) for group in STAT_GROUPS),
    PrimaryKeyConstraint("game_id", "player_id"),
)
Index("ix_player_game_stat_player", player_game_stat.c.player_id)

# The full GameReport of the user's games, zlib-compressed JSON (docs/ENGINE.md).
game_report = Table(
    "game_report",
    metadata,
    Column("game_id", Integer, ForeignKey("game.id", ondelete="CASCADE"), primary_key=True),
    Column("report", LargeBinary, nullable=False),
)

# Polls and rankings: "ap", "coaches" and "cfp". ``week`` is the week the poll looks ahead to,
# as the AP numbers them: the preseason poll is week 0, the one after week 0's games week 1.
# Others receiving votes have no rank.
poll = Table(
    "poll",
    metadata,
    Column("season", Integer, nullable=False),
    Column("week", SmallInteger, nullable=False),
    Column("poll", Text, nullable=False),
    Column("rank", SmallInteger),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("points", Integer),
    Column("first_place", SmallInteger),
    PrimaryKeyConstraint("season", "poll", "week", "team_id"),
)

# Each team's playbooks and game plan (engine.playbook_catalog() keys; the plan as JSON).
team_scheme = Table(
    "team_scheme",
    metadata,
    Column("team_id", Integer, ForeignKey("team.id"), primary_key=True),
    Column("offense", Text, nullable=False),
    Column("defense", Text, nullable=False),
    Column("plan", Text, nullable=False),
)

# What changes about a player during a career (M6 adds morale and the rest). A row only once
# something happened to him.
player_state = Table(
    "player_state",
    metadata,
    Column("player_id", Integer, ForeignKey("player.id"), primary_key=True),
    Column("injury", Text),  # what it is ("knee sprain"), NULL when healthy
    Column("injury_weeks", SmallInteger, nullable=False, default=0),  # games still to miss
    # v5 (M6):
    Column("season_ending", Boolean, nullable=False, default=False),  # out past the season
    Column("morale", SmallInteger, nullable=False, default=70),  # 0-100
    Column("dev_points", Float, nullable=False, default=0.0),  # practice: toward the next point
)
PLAYER_STATE_V5 = {"season_ending": "BOOLEAN NOT NULL DEFAULT 0",
                   "morale": "SMALLINT NOT NULL DEFAULT 70",
                   "dev_points": "FLOAT NOT NULL DEFAULT 0"}

news = Table(
    "news",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("date", Text, nullable=False),
    Column("season", Integer, nullable=False),
    Column("kind", Text, nullable=False),  # result, ranking, upset, injury, career, season
    Column("team_id", Integer, ForeignKey("team.id")),
    Column("headline", Text, nullable=False),
    Column("body", Text, nullable=False),
)
Index("ix_news_season", news.c.season, news.c.id)

CAREER_TABLES = (game, team_game_stat, player_game_stat, game_report, poll, team_scheme,
                 player_state, news)


# --- History (v4, M5): each season's results, champions and players' season totals -----------

# A team's season, written when the season ends.
team_season = Table(
    "team_season",
    metadata,
    Column("season", Integer, nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("wins", SmallInteger, nullable=False),
    Column("losses", SmallInteger, nullable=False),
    Column("conf_wins", SmallInteger, nullable=False),
    Column("conf_losses", SmallInteger, nullable=False),
    Column("ap_rank", SmallInteger),  # the final AP poll
    Column("cfp_rank", SmallInteger),  # the committee's final (selection-day) ranking
    Column("conference_champion", Boolean, nullable=False, default=False),
    Column("bowl", Text),  # the bowl's name
    Column("bowl_result", Text),  # W or L
    Column("cfp_seed", SmallInteger),
    Column("cfp_result", Text),  # "champion", or the round it went out in ("quarterfinals")
    PrimaryKeyConstraint("season", "team_id"),
)

# Champions: kind "national" (the CFP), "fcs" (the FCS playoff), or a conference's key.
champion = Table(
    "champion",
    metadata,
    Column("season", Integer, nullable=False),
    Column("kind", Text, nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    PrimaryKeyConstraint("season", "kind"),
)

# A player's season totals for a team (game lines summed; "long" the longest), kept when the
# season's game lines are pruned at the rollover.
player_season_stat = Table(
    "player_season_stat",
    metadata,
    Column("season", Integer, nullable=False),
    Column("player_id", Integer, ForeignKey("player.id"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("games", SmallInteger, nullable=False),
    *(Column(group, Text) for group in STAT_GROUPS),
    PrimaryKeyConstraint("season", "player_id", "team_id"),
)
Index("ix_player_season_stat_player", player_season_stat.c.player_id)

HISTORY_TABLES = (team_season, champion, player_season_stat)


# --- Management (v5, M6): depth charts, staff, team state ------------------------------------

# A team's depth chart: per engine position (and "KR", "PR"), its player ids best first.
depth_chart = Table(
    "depth_chart",
    metadata,
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("position", Text, nullable=False),
    Column("players", Text, nullable=False),  # JSON list of player ids
    PrimaryKeyConstraint("team_id", "position"),
)

# Coaches: the head coach (the user, or the AI), coordinators, position coaches, the recruiting
# coordinator and the strength coach; with no team, a free agent. Ratings 0-100.
staff = Table(
    "staff",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("key", Text, nullable=False, unique=True),  # content key: "staff-2026-0123"
    Column("first_name", Text, nullable=False),
    Column("last_name", Text, nullable=False),
    Column("team_id", Integer, ForeignKey("team.id")),
    Column("role", Text, nullable=False),  # HC, OC, DC, STC, QB, RB, WR, TE, OL, DL, LB, DB, RC, SC
    Column("is_user", Boolean, nullable=False, default=False),
    Column("play_calling", SmallInteger, nullable=False),
    Column("development", SmallInteger, nullable=False),
    Column("recruiting", SmallInteger, nullable=False),
    Column("discipline", SmallInteger, nullable=False),
    Column("offense", Text),  # preferred playbooks
    Column("defense", Text),
    Column("age", SmallInteger, nullable=False),
    Column("salary", Integer, nullable=False),  # US cents a year
    Column("contract_years", SmallInteger, nullable=False),
    Column("status", Text, nullable=False, default="active"),  # active or retired
)
Index("ix_staff_team", staff.c.team_id, staff.c.role)

# What happened to a coach: hired, fired, poached, retired, and each season coached.
staff_history = Table(
    "staff_history",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("staff_id", Integer, ForeignKey("staff.id"), nullable=False),
    Column("season", Integer, nullable=False),
    Column("team_id", Integer, ForeignKey("team.id")),
    Column("role", Text, nullable=False),
    Column("event", Text, nullable=False),  # coached, hired, fired, poached, retired
    Column("note", Text),
)
Index("ix_staff_history_staff", staff_history.c.staff_id)

# A team's own state: its staff budget, chemistry and the user's practice focus.
team_state = Table(
    "team_state",
    metadata,
    Column("team_id", Integer, ForeignKey("team.id"), primary_key=True),
    Column("staff_budget", Integer, nullable=False, default=0),  # US cents a year
    Column("chemistry", SmallInteger, nullable=False, default=50),  # 0-100
    Column("practice", Text),  # the weekly practice focus (the user's team)
)

MANAGEMENT_TABLES = (depth_chart, staff, staff_history, team_state)


# --- Money and the portal (v6, M8) ------------------------------------------------------------

# A program's season: the athletic director's budget and expectations, and its NIL collective.
finance = Table(
    "finance",
    metadata,
    Column("season", Integer, nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("budget", BigInteger, nullable=False),  # US cents: what the program may spend
    Column("expected_wins", Float, nullable=False),
    Column("goal", Text, nullable=False),  # "bowl game", "playoff"...
    Column("nil_collective", BigInteger, nullable=False),  # the collective's money this season
    Column("nil_spent", BigInteger, nullable=False, default=0),
    PrimaryKeyConstraint("season", "team_id"),
)

# Every amount in or out of a program's books (revenue positive, costs negative).
ledger = Table(
    "ledger",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("season", Integer, nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("date", Text, nullable=False),
    Column("kind", Text, nullable=False),  # money/finance.py's KINDS
    Column("amount", BigInteger, nullable=False),  # US cents
    Column("note", Text),
)
Index("ix_ledger_team", ledger.c.team_id, ledger.c.season)

# A program's facilities, 1-10, and an upgrade under way.
facility = Table(
    "facility",
    metadata,
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("kind", Text, nullable=False),  # stadium, training, academic, recruiting, weight_room
    Column("level", SmallInteger, nullable=False),
    Column("upgrading_to", SmallInteger),
    Column("ready", Text),  # the date the upgrade is done
    PrimaryKeyConstraint("team_id", "kind"),
)

# What a player is paid for a season: revenue share (counts against the cap) and NIL (from the
# collective), and any role he was promised.
player_pay = Table(
    "player_pay",
    metadata,
    Column("season", Integer, nullable=False),
    Column("player_id", Integer, ForeignKey("player.id"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("revenue_share", BigInteger, nullable=False, default=0),  # US cents a year
    Column("nil", BigInteger, nullable=False, default=0),
    Column("role", Text),  # starter or rotation: what he was promised
    Column("source", Text, nullable=False),  # auto, user, retention, portal
    PrimaryKeyConstraint("season", "player_id"),
)
Index("ix_player_pay_team", player_pay.c.team_id, player_pay.c.season)

# The transfer portal: who entered in a season's window, and where he went.
portal_entry = Table(
    "portal_entry",
    metadata,
    Column("season", Integer, nullable=False),  # the season just played (the window is after it)
    Column("player_id", Integer, ForeignKey("player.id"), nullable=False),
    Column("from_team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("reason", Text, nullable=False),  # what weighed most
    Column("entered", Text, nullable=False),  # date
    Column("decides", Text, nullable=False),  # the date he chooses
    Column("status", Text, nullable=False),  # open, committed, signed, unsigned
    Column("to_team_id", Integer, ForeignKey("team.id")),
    Column("committed", Text),  # date
    PrimaryKeyConstraint("season", "player_id"),
)

# Offers to portal players, and the user's retention offers (to his own players, before the
# window).
portal_offer = Table(
    "portal_offer",
    metadata,
    Column("season", Integer, nullable=False),
    Column("player_id", Integer, ForeignKey("player.id"), nullable=False),
    Column("team_id", Integer, ForeignKey("team.id"), nullable=False),
    Column("kind", Text, nullable=False),  # transfer or retention
    Column("revenue_share", BigInteger, nullable=False),  # next season's, US cents
    Column("nil", BigInteger, nullable=False),
    Column("role", Text),  # starter, rotation, or null
    Column("date", Text, nullable=False),
    Column("status", Text, nullable=False),  # open, accepted, declined
    PrimaryKeyConstraint("season", "player_id", "team_id"),
)

MONEY_TABLES = (finance, ledger, facility, player_pay, portal_entry, portal_offer)

# --- Saved game plans and alumni favourites (v9) ---------------------------------------------

# The user's saved game plans (career/plans.py): both playbooks and every slider under a name,
# and the depth chart too when saved with it. A name is used once; saving under it replaces it.
saved_plan = Table(
    "saved_plan",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("name", Text, nullable=False, unique=True),
    Column("offense", Text, nullable=False),
    Column("defense", Text, nullable=False),
    Column("plan", Text, nullable=False),  # JSON: the sliders set (the rest follow the books)
    Column("depth", Text),  # JSON chart (position -> player ids), or NULL: not saved with it
    Column("team_id", Integer, ForeignKey("team.id")),  # the team it was saved at
    Column("saved", Text, nullable=False),  # the career's date
)

# Former and current players of the user's program the user starred (history/alumni.py).
alumni_favourite = Table(
    "alumni_favourite",
    metadata,
    Column("player_id", Integer, ForeignKey("player.id"), primary_key=True),
    Column("added", Text, nullable=False),  # the career's date
)

MANAGE_V9_TABLES = (saved_plan, alumni_favourite)

# --- Players' season start and asking them to stay (v10) -------------------------------------

# Every player's overall as a season began (career/season_start.py): taken at the rollover before
# the offseason's growth (freshmen as they arrive) and at a career's start, so the pages can show
# how he has changed since. The current and the previous season are kept.
player_season_start = Table(
    "player_season_start",
    metadata,
    Column("season", Integer, nullable=False),
    Column("player_id", Integer, ForeignKey("player.id"), nullable=False),
    Column("overall", SmallInteger, nullable=False),
    PrimaryKeyConstraint("season", "player_id"),
)

# The user asking a player who may leave early for the NFL Draft to stay (career/stay.py): once a
# season, his chance and his answer.
stay_pitch = Table(
    "stay_pitch",
    metadata,
    Column("season", Integer, nullable=False),
    Column("player_id", Integer, ForeignKey("player.id"), nullable=False),
    Column("chance", Float, nullable=False),
    Column("stays", Boolean, nullable=False),
    Column("date", Text, nullable=False),  # the career's date
    PrimaryKeyConstraint("season", "player_id"),
)

PLAYER_V10_TABLES = (player_season_start, stay_pitch)

# --- Recruiting (M7): defined in recruiting/tables.py on this metadata ------------------------
# --- Honours (M9): defined in history/tables.py on this metadata -----------------------------
# --- The NFL season (v12, N2b) and front office (v13, N3): in nfl/tables.py on this metadata ----
import cfbcoach.history.tables  # noqa: E402, F401
import cfbcoach.nfl.tables  # noqa: E402, F401
import cfbcoach.recruiting.tables  # noqa: E402, F401
