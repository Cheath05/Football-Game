"""The world as the pages browse it: the base world's summary, the conferences and their teams, a
team with its roster, and a player with his ratings.

Reads the loaded career's database, or with none loaded the base world (read only), so the world
can be browsed before a career starts. Both leagues are here (docs/NFL.md): /api/conferences lists
college football's by default and the NFL's with ``?league=nfl``; a team or player page answers
for either, with a pro's age, years in the league and college instead of a class. A player's
potential and development trait stay hidden; in a career the pages get the staff's view of them
(career/potential.py).
"""

import json
from collections import defaultdict
from collections.abc import Sequence
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import Connection, func, select
from sqlalchemy.exc import DBAPIError

from cfbcoach.api.routes import Session
from cfbcoach.api.session import NoWorld
from cfbcoach.career.coach import employed
from cfbcoach.career.fit import player_fit
from cfbcoach.career.meta import read_career
from cfbcoach.career.potential import potentials
from cfbcoach.career.season_start import start_overalls
from cfbcoach.career.stay import Watch, draft_watch, pitch
from cfbcoach.career.teams import load_teams_info
from cfbcoach.defs.aliases import load_aliases
from cfbcoach.defs.loader import load_game, load_world
from cfbcoach.defs.management import load_management
from cfbcoach.defs.roster_tools import load_roster_tools
from cfbcoach.domain.attributes import ATTRIBUTES, GROUPS
from cfbcoach.domain.positions import BY_KEY as POSITIONS
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.history.stats import add_line, player_seasons
from cfbcoach.nfl.front_queries import honours, pro_seasons, roster_contracts
from cfbcoach.persistence.database import SchemaMismatch
from cfbcoach.persistence.schema import (
    conference,
    game_meta,
    membership,
    player,
    player_attr,
    player_state,
    season,
    team,
    team_scheme,
)
from cfbcoach.world.eligibility import class_year
from cfbcoach.world.leagues import NCAA, NFL, League, college_player, pro_player
from cfbcoach.world.nfl import FREE_AGENT, age_on, season_day
from cfbcoach.world.team_ratings import TeamRatings, team_ratings

router = APIRouter(prefix="/api")

# Conferences in the order the pages list them: the Power Four, the Group of Six, the FBS
# independents, then FCS.
TIER_ORDER = {"P4": 0, "G6": 1, "IND": 2, "FCS": 3, "NFL": 4}
# A player's class by his year in the program (5-in-5: five seasons in five years).
CLASS_LABELS = ("Fr", "So", "Jr", "Sr", "5th")
_POSITION_ORDER = {key: i for i, key in enumerate(POSITION_KEYS)}


# --- Shapes --------------------------------------------------------------------------------


class WorldOut(BaseModel):
    built: bool
    file: str
    season: int
    # From the built world (null while it isn't built or can't be read):
    source: str | None  # where its ratings came from (the build's own name for it)
    iteration: str | None  # which of the source's rosters ("1-base": EA's launch ratings)
    teams_fbs: int | None
    teams_fcs: int | None
    players: int | None  # on the college teams' rosters
    built_at: str | None  # an instant
    teams_nfl: int | None = None
    players_nfl: int | None = None  # on the NFL's rosters (free agents not counted)


class RatingOut(BaseModel):
    overall: int
    offense: int
    defense: int
    special: int


class TeamSummaryOut(BaseModel):
    key: str
    school: str
    short_name: str
    nickname: str
    abbr: str
    colors: tuple[str, str]  # primary, secondary ("#bb0000")
    rating: RatingOut | None  # FBS: worked out from the roster
    fcs_rating: int | None  # FCS: a strength rating, as FCS rosters aren't stored
    prestige: int  # 1-100: the program's standing
    players: int
    aliases: list[str] = []  # what fans call it ("osu", "bama"): data/config/world/aliases.yaml
    division: str | None = None  # an NFL team's ("AFC East")


class ConferenceOut(BaseModel):
    key: str
    name: str
    short_name: str
    level: str  # FBS, FCS or NFL
    tier: str  # P4, G6, IND, FCS or NFL
    teams: list[TeamSummaryOut]  # strongest first
    aliases: list[str] = []  # "b1g", "mwc"


class ConferencesOut(BaseModel):
    season: int
    conferences: list[ConferenceOut]


class ConferenceRef(BaseModel):
    key: str
    short_name: str
    name: str


class PotentialOut(BaseModel):
    """The user's view of a player's potential (his projected peak overall): for his own players
    the staff's estimate (``value``, ``low``-``high`` its ±) and the development trait; for
    everyone else's a scouted range (``value`` its middle). career/potential.py."""
    value: int
    low: int
    high: int
    trait: str | None  # normal, impact, star or elite: his own players only
    own: bool
    tier: str | None = None  # roster_tools.yaml's potential tier of ``value`` ("elite")


class RosterContractOut(BaseModel):
    average: int  # dollars a year
    end: int  # his last season under it
    hit: int  # this season's cap hit
    kind: str


class RosterPlayerOut(BaseModel):
    id: int
    first_name: str
    last_name: str
    position: str
    ea_position: str | None  # EA's own, side-specific ("LT")
    jersey: int | None
    class_year: int  # year in the program, 1 = first season
    class_label: str  # Fr, So, Jr, Sr or 5th
    seasons_left: int  # of eligibility, counting this one (5-in-5)
    redshirted: bool  # had a redshirt year before the 5-in-5 rule
    overall: int
    height_in: int
    weight_lb: int
    home_town: str | None
    home_state: str | None
    source: str  # ea or generated
    # In a career (null in the base world):
    morale: int | None = None  # 0-100
    injury: str | None = None
    injury_weeks: int = 0  # games still to miss
    season_ending: bool = False
    scheme_fit: int | None = None  # 0-100 in his team's playbook (career/fit.py)
    potential: PotentialOut | None = None
    overall_start: int | None = None  # his overall as the season began (career/season_start.py)
    draft_watch: str | None = None  # the user's players: likely, watch, staying or declared
    # A pro's (null for college players):
    age: int | None = None  # on July 1 of the season
    years_pro: int | None = None  # NFL seasons before this one (0: a rookie)
    college: str | None = None  # where he played in college
    # An NFL roster's, in a career with front offices (nfl/front_queries.py):
    contract: RosterContractOut | None = None
    slot: str = "active"  # active, practice (the practice squad) or reserve (injured reserve)


class SchemeFitOut(BaseModel):
    playbook: str  # his team's, on his side of the ball
    fit: int | None  # 0-100; null: the playbook doesn't lean on his position
    best: str | None  # the playbook he'd fit best
    best_fit: int | None


class TeamOut(BaseModel):
    key: str
    school: str
    short_name: str
    nickname: str
    abbr: str
    level: str  # FBS, FCS or NFL
    conference: ConferenceRef | None
    league: str = NCAA  # ncaa or nfl
    division: str | None = None  # an NFL team's ("AFC East")
    city: str
    state: str
    stadium: str | None
    capacity: int | None
    colors: tuple[str, str]
    prestige: int
    rating: RatingOut | None
    fcs_rating: int | None
    roster: list[RosterPlayerOut]  # by position (POSITION_KEYS), then best first
    position_counts: dict[str, int]  # every position, in order


class TeamRef(BaseModel):
    key: str
    school: str
    abbr: str
    colors: tuple[str, str]


class AttributeOut(BaseModel):
    key: str
    abbr: str
    label: str
    value: int


class AttributeGroupOut(BaseModel):
    group: str
    label: str
    items: list[AttributeOut]


class PlayerSeasonOut(BaseModel):
    """A player's season at a school: games with a stat line and every stat group's totals
    (``long`` the longest play)."""
    season: int
    team: TeamRef | None
    games: int
    current: bool  # the season still being played
    stats: dict[str, dict[str, float]]  # group (passing, rushing...) -> field -> total


class PlayerCareerOut(BaseModel):
    seasons: int
    games: int
    stats: dict[str, dict[str, float]]


class DraftWatchOut(BaseModel):
    """career/stay.py: likely ("May leave"), watch ("Draft watch"), staying (agreed to stay)
    or declared (the class is set)."""
    status: str
    chance: float  # of declaring: his year's rule's for likely, 1 once declared, else 0


class StayPitchOut(BaseModel):
    can_ask: bool
    chance: float  # that he agrees, 0-1
    asked: str | None  # "stays" or "leaving" once asked this season
    reason: str | None  # why he can't be asked


class PlayerOut(BaseModel):
    id: int
    first_name: str
    last_name: str
    position: str
    position_label: str
    ea_position: str | None
    jersey: int | None
    team: TeamRef | None  # null: not on a roster
    class_year: int
    class_label: str
    redshirted: bool
    enrolled_season: int
    last_season: int  # his last season of eligibility
    seasons_left: int  # counting this one
    height_in: int
    weight_lb: int
    home_town: str | None
    home_state: str | None
    overall: int
    source: str
    attributes: list[AttributeGroupOut]  # every group (domain/attributes.py), in order
    # In a career (null in the base world):
    morale: int | None = None
    injury: str | None = None
    injury_weeks: int = 0
    season_ending: bool = False
    scheme_fit: SchemeFitOut | None = None
    potential: PotentialOut | None = None
    overall_start: int | None = None  # his overall as the season began
    seasons: list[PlayerSeasonOut] = []  # oldest first: a line per season and school
    career_stats: PlayerCareerOut | None = None  # every season's totals (null: no stats yet)
    nfl_seasons: list[PlayerSeasonOut] = []  # a pro's regular seasons, oldest first
    nfl_career: PlayerCareerOut | None = None
    nfl_honours: list[str] = []  # newest first
    draft_watch: DraftWatchOut | None = None  # the user's own players who may leave early
    stay: StayPitchOut | None = None  # asking him to stay: the user's likely leavers
    # A pro's (null for college players):
    league: str = NCAA  # ncaa, or nfl for a pro
    free_agent: bool = False  # an NFL free agent (no team)
    birth_date: str | None = None
    age: int | None = None  # on July 1 of the season
    years_pro: int | None = None
    college: str | None = None  # where he played, as EA names it
    college_team: TeamRef | None = None  # that school, when it is one of the world's teams


# --- Endpoints ------------------------------------------------------------------------------


@router.get("/world")
def world(session: Session) -> WorldOut:
    """Whether the base world, the database every career starts from, has been built, and if
    so where its ratings came from and how many teams and players it has."""
    out = WorldOut(built=session.base_world.exists(), file=session.base_world.name,
                   season=load_game().first_season, source=None, iteration=None,
                   teams_fbs=None, teams_fcs=None, players=None, built_at=None)
    if not out.built:
        return out
    try:
        with session.read_base_world() as conn:
            return out.model_copy(update=_summary(conn))
    except (NoWorld, SchemaMismatch, DBAPIError):
        return out  # built, but unreadable: the pages that browse it say why


@router.get("/conferences")
def conferences(session: Session, league: Literal["ncaa", "nfl"] = NCAA) -> ConferencesOut:
    """This season's conferences of a league (college football's by default; ``league=nfl``:
    the AFC and NFC, their teams by division), each with its teams and their ratings."""
    with session.read_world() as conn:
        year = _season(conn)
        ratings = _league_ratings(conn, league)
        counts = _player_counts(conn, pros=league == NFL)
        aliases = load_aliases()
        members: dict[int, list[TeamSummaryOut]] = defaultdict(list)
        query = (select(membership.c.conference_id, membership.c.division, *_team_columns())
                 .join(team, team.c.id == membership.c.team_id)
                 .where(membership.c.season == year, team.c.league == league))
        for row in conn.execute(query):
            members[row.conference_id].append(TeamSummaryOut(
                key=row.key, school=row.school, short_name=row.short_name,
                nickname=row.nickname, abbr=row.abbr,
                colors=(row.color_primary, row.color_secondary),
                rating=_rating(ratings.get(row.id)),
                fcs_rating=row.fcs_rating, prestige=row.prestige,
                players=counts.get(row.id, 0), aliases=aliases.team(row.key),
                division=row.division if league == NFL else None))
        confs = conn.execute(select(conference).where(conference.c.league == league)).all()
    listed = [
        ConferenceOut(key=c.key, name=c.name, short_name=c.short_name, level=c.level,
                      tier=c.tier, teams=sorted(members[c.id], key=_division_then_strongest),
                      aliases=aliases.conference(c.key))
        for c in confs if members[c.id]
    ]
    listed.sort(key=lambda c: (TIER_ORDER.get(c.tier, len(TIER_ORDER)),
                               "independent" in c.key, c.short_name.lower()))
    return ConferencesOut(season=year, conferences=listed)


@router.get("/teams/{key}")
def team_detail(key: str, session: Session) -> TeamOut:
    """A team: who it is, where it plays, its ratings and its roster."""
    with session.read_world() as conn:
        row = conn.execute(select(team).where(team.c.key == key)).first()
        if row is None:
            raise HTTPException(404, f"no team {key!r}")
        year = _season(conn)
        conf = conn.execute(
            select(conference.c.key, conference.c.short_name, conference.c.name)
            .join(membership, membership.c.conference_id == conference.c.id)
            .where(membership.c.team_id == row.id, membership.c.season == year)).first()
        league: League = NFL if row.league == NFL else NCAA
        division = conn.execute(select(membership.c.division).where(
            membership.c.team_id == row.id, membership.c.season == year)).scalar()
        ratings = team_ratings(conn, _rules(league), [row.id], league=league)
        players = conn.execute(
            select(player).where(player.c.team_id == row.id, player.c.status == "active")).all()
        today = _today(conn, year)
        states = _states(conn, [p.id for p in players])
        schemes = _schemes(conn, row.id)
        attrs = _attributes(conn, [p.id for p in players]) if schemes else {}
        seen = _potentials(conn, [p.id for p in players])
        starts = _starts(conn, year, [p.id for p in players])
        watch = _watch(conn, row.id)
        deals = _deals(conn, row.id) if league == NFL else {}
    roster = sorted(players, key=lambda p: (_POSITION_ORDER.get(p.position, len(POSITION_KEYS)),
                                            -p.overall, p.last_name, p.first_name, p.id))
    counts = dict.fromkeys(POSITION_KEYS, 0)
    for p in roster:
        counts[p.position] = counts.get(p.position, 0) + 1
    return TeamOut(
        key=row.key, school=row.school, short_name=row.short_name, nickname=row.nickname,
        abbr=row.abbr, level=row.level, league=league,
        division=division if league == NFL else None,
        conference=None if conf is None else ConferenceRef(
            key=conf.key, short_name=conf.short_name, name=conf.name),
        city=row.city, state=row.state, stadium=row.stadium, capacity=row.capacity,
        colors=(row.color_primary, row.color_secondary), prestige=row.prestige,
        rating=_rating(ratings.get(row.id)), fcs_rating=row.fcs_rating,
        roster=[RosterPlayerOut(
            id=p.id, first_name=p.first_name, last_name=p.last_name, position=p.position,
            ea_position=p.ea_position, jersey=p.jersey, redshirted=bool(p.redshirted),
            overall=p.overall, height_in=p.height_in, weight_lb=p.weight_lb,
            home_town=p.home_town, home_state=p.home_state, source=p.source,
            scheme_fit=_fit(p, attrs.get(p.id), schemes, brief=True),
            potential=seen.get(p.id), overall_start=starts.get(p.id),
            draft_watch=None if p.id not in watch else watch[p.id].status,
            **{**states.get(p.id, {}), "seasons_left": max(0, p.last_season - year + 1),
               **_class(p.enrolled_season, year), **_pro(p, today, brief=True),
               **deals.get(p.id, {})})
            for p in roster],
        position_counts=counts,
    )


@router.get("/players/{player_id}")
def player_detail(player_id: int, session: Session) -> PlayerOut:
    """A player: who he is, his eligibility and his ratings. His true potential and development
    trait stay hidden: in a career, what the user's staff can tell of them."""
    with session.read_world() as conn:
        p = conn.execute(select(player).where(player.c.id == player_id)).first()
        if p is None:
            raise HTTPException(404, f"no player {player_id}")
        year = _season(conn)
        club = None if p.team_id is None else conn.execute(
            select(team.c.key, team.c.school, team.c.abbr, team.c.color_primary,
                   team.c.color_secondary).where(team.c.id == p.team_id)).first()
        attrs = conn.execute(
            select(player_attr).where(player_attr.c.player_id == player_id)).first()
        state = _states(conn, [player_id]).get(player_id, {})
        schemes = None if p.team_id is None else _schemes(conn, p.team_id)
        seen = _potentials(conn, [player_id]).get(player_id)
        extra = _player_career(conn, p, year)
        pro = _pro(p, _today(conn, year), brief=False)
        if p.college_key is not None:
            school = conn.execute(
                select(team.c.key, team.c.school, team.c.abbr, team.c.color_primary,
                       team.c.color_secondary).where(team.c.key == p.college_key)).first()
            if school is not None:
                pro["college_team"] = TeamRef(key=school.key, school=school.school,
                                              abbr=school.abbr, colors=(school.color_primary,
                                                                        school.color_secondary))
    values: dict[str, Any] = {} if attrs is None else dict(attrs._mapping)
    fit = _fit(p, values, schemes, brief=False)
    groups = [
        AttributeGroupOut(group=group, label=label, items=[
            AttributeOut(key=a.key, abbr=a.abbr, label=a.label, value=values[a.key])
            for a in ATTRIBUTES if a.group == group])
        for group, label in GROUPS
    ] if values else []
    position = POSITIONS.get(p.position)
    return PlayerOut(
        id=p.id, first_name=p.first_name, last_name=p.last_name, position=p.position,
        position_label=position.label if position else p.position, ea_position=p.ea_position,
        jersey=p.jersey,
        team=None if club is None else TeamRef(
            key=club.key, school=club.school, abbr=club.abbr,
            colors=(club.color_primary, club.color_secondary)),
        redshirted=bool(p.redshirted), enrolled_season=p.enrolled_season,
        last_season=p.last_season,
        height_in=p.height_in, weight_lb=p.weight_lb, home_town=p.home_town,
        home_state=p.home_state, overall=p.overall, source=p.source, attributes=groups,
        scheme_fit=None if fit is None else SchemeFitOut.model_validate(fit),
        potential=seen, **state, **extra,
        **{"seasons_left": max(0, p.last_season - year + 1), **_class(p.enrolled_season, year),
           **pro},
    )


# --- Helpers --------------------------------------------------------------------------------


def _states(conn: Connection, ids: list[int]) -> dict[int, dict[str, Any]]:
    """Players' career state (morale, injury); nothing in the base world."""
    try:
        if not _in_career(conn):
            return {}
        rows = conn.execute(select(player_state).where(player_state.c.player_id.in_(ids))).all()
    except DBAPIError:  # a world without the career's tables
        return {}
    start = load_management().morale.start
    known = {int(r.player_id): {"morale": int(r.morale), "injury": r.injury,
                                "injury_weeks": int(r.injury_weeks),
                                "season_ending": bool(r.season_ending)} for r in rows}
    return {i: known.get(i, {"morale": start}) for i in ids}


def _potentials(conn: Connection, ids: list[int]) -> dict[int, PotentialOut]:
    """In a career, what the user's staff can tell of these players' potential."""
    try:
        if not _in_career(conn):
            return {}
        meta = read_career(conn)
        tools = load_roster_tools()
        return {i: PotentialOut.model_validate({**v, "tier": tools.tier(int(v["value"]))})
                for i, v in potentials(conn, meta, ids).items()}
    except DBAPIError:  # a world without the career's tables
        return {}


def _starts(conn: Connection, year: int, ids: list[int]) -> dict[int, int]:
    """In a career, these players' overalls as the season began."""
    try:
        if not _in_career(conn):
            return {}
        return start_overalls(conn, year, ids)
    except DBAPIError:  # a world without the career's tables
        return {}


def _watch(conn: Connection, team_id: int) -> dict[int, Watch]:
    """The draft watch, for the user's own team while he coaches it (career/stay.py)."""
    try:
        if not _in_career(conn):
            return {}
        meta = read_career(conn)
        if not employed(conn) or load_teams_info(conn, meta.season).by_key[meta.team].id \
                != team_id:
            return {}
        return draft_watch(conn, meta, team_id)
    except DBAPIError:
        return {}


def _player_career(conn: Connection, p: Any, year: int) -> dict[str, Any]:
    """A player page's seasons (any world), and in a career his overall as the season began,
    his draft watch and whether he can be asked to stay."""
    out: dict[str, Any] = {}
    try:
        lines = player_seasons(conn, int(p.id), year)
    except DBAPIError:
        lines = []
    if lines:
        out["seasons"], out["career_stats"] = _season_lines(conn, lines)
    if p.years_pro is not None and _in_career(conn):
        pros = pro_seasons(conn, [int(p.id)], year).get(int(p.id), [])
        if pros:
            out["nfl_seasons"], out["nfl_career"] = _season_lines(conn, pros)
        out["nfl_honours"] = honours(conn, [int(p.id)]).get(int(p.id), [])
    out["overall_start"] = _starts(conn, year, [int(p.id)]).get(int(p.id))
    if p.team_id is None:
        return out
    watch = _watch(conn, int(p.team_id)).get(int(p.id))
    if watch is None:
        return out
    out["draft_watch"] = DraftWatchOut(status=watch.status, chance=watch.chance)
    asked = pitch(conn, read_career(conn), int(p.id), watch)
    if asked.can_ask or asked.asked is not None:
        out["stay"] = StayPitchOut(can_ask=asked.can_ask, chance=asked.chance, asked=asked.asked,
                                   reason=asked.reason)
    return out


def _season_lines(conn: Connection,
                  lines: Sequence[tuple[int, int, int, dict[str, dict[str, float]], bool]]
                  ) -> tuple[list[PlayerSeasonOut], PlayerCareerOut]:
    """A player's seasons (season, team, games, stats, whether it is being played) and their
    totals."""
    clubs = {int(r.id): r for r in conn.execute(
        select(team.c.id, team.c.key, team.c.school, team.c.abbr, team.c.color_primary,
               team.c.color_secondary).where(team.c.id.in_({t for _, t, _, _, _ in lines})))}
    total: dict[str, dict[str, float]] = {}
    for _, _, _, groups, _ in lines:
        add_line(total, groups)
    return [PlayerSeasonOut(
        season=season, games=games, current=current, stats=groups,
        team=None if (c := clubs.get(tid)) is None else TeamRef(
            key=c.key, school=c.school, abbr=c.abbr,
            colors=(c.color_primary, c.color_secondary)))
        for season, tid, games, groups, current in lines], PlayerCareerOut(
            seasons=len({season for season, *_ in lines}),
            games=sum(games for _, _, games, _, _ in lines), stats=total)


def _deals(conn: Connection, team_id: int) -> dict[int, dict[str, Any]]:
    """An NFL roster's contracts and squads; nothing before the front offices came."""
    try:
        return roster_contracts(conn, team_id)
    except DBAPIError:  # a world from before them
        return {}


def _in_career(conn: Connection) -> bool:
    return conn.execute(select(game_meta.c.key).where(game_meta.c.key == "career")).first() \
        is not None


def _schemes(conn: Connection, team_id: int) -> tuple[str, str] | None:
    try:
        row = conn.execute(select(team_scheme.c.offense, team_scheme.c.defense)
                           .where(team_scheme.c.team_id == team_id)).first()
    except DBAPIError:
        return None
    return None if row is None else (row.offense, row.defense)


def _attributes(conn: Connection, ids: list[int]) -> dict[int, dict[str, Any]]:
    return {int(r.player_id): dict(r._mapping) for r in conn.execute(
        select(player_attr).where(player_attr.c.player_id.in_(ids)))}


def _fit(p: Any, ratings: dict[str, Any] | None, schemes: tuple[str, str] | None, *,
         brief: bool) -> Any:
    """His scheme fit on his team's playbook (the number alone when ``brief``)."""
    if schemes is None or ratings is None:
        return None
    fit = player_fit(p.position, int(p.overall), ratings, schemes)
    if brief:
        return None if fit is None else fit["fit"]
    return fit


def _rules(league: League) -> Any:
    """A league's roster rules (its team rating's lineup)."""
    return load_world(NFL).roster if league == NFL else load_world().roster


def _league_ratings(conn: Connection, league: League) -> dict[int, TeamRatings]:
    return team_ratings(conn, _rules(league), league=league)


def _today(conn: Connection, year: int) -> date:
    """The day ages are counted on: the career's date, else the season's July 1."""
    try:
        if _in_career(conn):
            return date.fromisoformat(read_career(conn).game_date)
    except DBAPIError:
        pass
    return season_day(year)


def _pro(p: Any, today: date, *, brief: bool) -> dict[str, Any]:
    """A pro's age, years in the league and college; for the roster (``brief``) also no class
    (a pro has none: "Pro")."""
    if p.years_pro is None:
        return {}
    born = date.fromisoformat(p.birth_date) if p.birth_date else None
    out: dict[str, Any] = {"age": None if born is None else age_on(born, today),
                           "years_pro": int(p.years_pro), "college": p.college,
                           "class_year": 0, "class_label": "Pro"}
    if brief:
        out["seasons_left"] = 0
    else:
        out |= {"league": NFL, "birth_date": p.birth_date, "free_agent": p.status == FREE_AGENT,
                "seasons_left": 0}
    return out


def _summary(conn: Connection) -> dict[str, Any]:
    """The built world's facts for /api/world: its build record and what it holds."""
    meta = conn.execute(select(game_meta.c.value).where(game_meta.c.key == "world")).scalar()
    decoded = json.loads(meta) if meta is not None else None
    record: dict[str, Any] = decoded if isinstance(decoded, dict) else {}
    levels: dict[str, int] = {
        str(level): int(count)
        for level, count in conn.execute(select(team.c.level, func.count()).group_by(team.c.level))}
    players = sum(_player_counts(conn).values())
    pros = sum(_player_counts(conn, pros=True).values())

    def text(value: object) -> str | None:
        return None if value is None else str(value)

    return {"source": text(record.get("source")), "iteration": text(record.get("iteration")),
            "built_at": text(record.get("built_at")), "teams_fbs": levels.get("FBS", 0),
            "teams_fcs": levels.get("FCS", 0), "players": players,
            "teams_nfl": levels.get("NFL", 0), "players_nfl": pros}


def _season(conn: Connection) -> int:
    """The season the world is in: its latest (a career's current season from M3)."""
    year = conn.execute(select(func.max(season.c.year))).scalar()
    return int(year) if year is not None else load_game().first_season


def _team_columns() -> tuple[Any, ...]:
    return (team.c.id, team.c.key, team.c.school, team.c.short_name, team.c.nickname,
            team.c.abbr, team.c.color_primary, team.c.color_secondary, team.c.fcs_rating,
            team.c.prestige)


def _player_counts(conn: Connection, pros: bool = False) -> dict[int, int]:
    """Rostered players by team: college football's (or the NFL's, ``pros``)."""
    query = (select(player.c.team_id, func.count())
             .where(player.c.team_id.is_not(None), player.c.status == "active",
                    pro_player() if pros else college_player())
             .group_by(player.c.team_id))
    return {int(team_id): int(count) for team_id, count in conn.execute(query)}


def _rating(ratings: TeamRatings | None) -> RatingOut | None:
    if ratings is None:
        return None
    return RatingOut(overall=ratings.overall, offense=ratings.offense, defense=ratings.defense,
                     special=ratings.special)


def _strongest_first(t: TeamSummaryOut) -> tuple[int, str]:
    strength = t.rating.overall if t.rating is not None else t.fcs_rating
    return (-(strength if strength is not None else -1), t.school)


def _division_then_strongest(t: TeamSummaryOut) -> tuple[str, int, str]:
    """NFL teams by division (East, North, South, West), then strongest first; college teams
    (no division) strongest first."""
    strength, school = _strongest_first(t)
    return (t.division or "", strength, school)


def _class(enrolled_season: int, year: int) -> dict[str, Any]:
    """A player's year in the program this season (world/eligibility.py), and its label: a
    redshirt sophomore under the old rules is in his third year, a junior."""
    in_program = max(1, class_year(year, enrolled_season))
    return {"class_year": in_program,
            "class_label": CLASS_LABELS[min(in_program, len(CLASS_LABELS)) - 1]}
