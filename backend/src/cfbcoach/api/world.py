"""The world as the pages browse it: the base world's summary, the conferences and their teams, a
team with its roster, and a player with his ratings.

Reads the loaded career's database, or with none loaded the base world (read only), so the world
can be browsed before a career starts. A player's potential and development trait stay hidden:
scouting reveals them later.
"""

import json
from collections import defaultdict
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import Connection, func, select
from sqlalchemy.exc import DBAPIError

from cfbcoach.api.routes import Session
from cfbcoach.api.session import NoWorld
from cfbcoach.defs.loader import load_game, load_world
from cfbcoach.domain.attributes import ATTRIBUTES, GROUPS
from cfbcoach.domain.positions import BY_KEY as POSITIONS
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.persistence.database import SchemaMismatch
from cfbcoach.persistence.schema import (
    conference,
    game_meta,
    membership,
    player,
    player_attr,
    season,
    team,
)
from cfbcoach.world.eligibility import class_year
from cfbcoach.world.team_ratings import TeamRatings, team_ratings

router = APIRouter(prefix="/api")

# Conferences in the order the pages list them: the Power Four, the Group of Six, the FBS
# independents, then FCS.
TIER_ORDER = {"P4": 0, "G6": 1, "IND": 2, "FCS": 3}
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
    players: int | None  # on the teams' rosters
    built_at: str | None  # an instant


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


class ConferenceOut(BaseModel):
    key: str
    name: str
    short_name: str
    level: str  # FBS or FCS
    tier: str  # P4, G6, IND or FCS
    teams: list[TeamSummaryOut]  # strongest first


class ConferencesOut(BaseModel):
    season: int
    conferences: list[ConferenceOut]


class ConferenceRef(BaseModel):
    key: str
    short_name: str
    name: str


class RosterPlayerOut(BaseModel):
    id: int
    first_name: str
    last_name: str
    position: str
    ea_position: str | None  # EA's own, side-specific ("LT")
    jersey: int | None
    class_year: int  # year in the program, 1 = first season
    class_label: str  # Fr, So, Jr, Sr or 5th
    redshirted: bool  # had a redshirt year before the 5-in-5 rule
    overall: int
    height_in: int
    weight_lb: int
    home_town: str | None
    home_state: str | None
    source: str  # ea or generated


class TeamOut(BaseModel):
    key: str
    school: str
    short_name: str
    nickname: str
    abbr: str
    level: str
    conference: ConferenceRef | None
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
def conferences(session: Session) -> ConferencesOut:
    """This season's conferences, each with its teams and their ratings."""
    with session.read_world() as conn:
        year = _season(conn)
        ratings = team_ratings(conn, load_world().roster)
        counts = _player_counts(conn)
        members: dict[int, list[TeamSummaryOut]] = defaultdict(list)
        query = (select(membership.c.conference_id, *_team_columns())
                 .join(team, team.c.id == membership.c.team_id)
                 .where(membership.c.season == year))
        for row in conn.execute(query):
            members[row.conference_id].append(TeamSummaryOut(
                key=row.key, school=row.school, short_name=row.short_name,
                nickname=row.nickname, abbr=row.abbr,
                colors=(row.color_primary, row.color_secondary),
                rating=_rating(ratings.get(row.id)),
                fcs_rating=row.fcs_rating, prestige=row.prestige,
                players=counts.get(row.id, 0)))
        confs = conn.execute(select(conference)).all()
    listed = [
        ConferenceOut(key=c.key, name=c.name, short_name=c.short_name, level=c.level,
                      tier=c.tier, teams=sorted(members[c.id], key=_strongest_first))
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
        ratings = team_ratings(conn, load_world().roster, [row.id])
        players = conn.execute(
            select(player).where(player.c.team_id == row.id, player.c.status == "active")).all()
    roster = sorted(players, key=lambda p: (_POSITION_ORDER.get(p.position, len(POSITION_KEYS)),
                                            -p.overall, p.last_name, p.first_name, p.id))
    counts = dict.fromkeys(POSITION_KEYS, 0)
    for p in roster:
        counts[p.position] = counts.get(p.position, 0) + 1
    return TeamOut(
        key=row.key, school=row.school, short_name=row.short_name, nickname=row.nickname,
        abbr=row.abbr, level=row.level,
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
            **_class(p.enrolled_season, year)) for p in roster],
        position_counts=counts,
    )


@router.get("/players/{player_id}")
def player_detail(player_id: int, session: Session) -> PlayerOut:
    """A player: who he is, his eligibility and his ratings. Not his potential or development
    trait, which stay hidden."""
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
    values: dict[str, Any] = {} if attrs is None else dict(attrs._mapping)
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
        last_season=p.last_season, seasons_left=max(0, p.last_season - year + 1),
        height_in=p.height_in, weight_lb=p.weight_lb, home_town=p.home_town,
        home_state=p.home_state, overall=p.overall, source=p.source, attributes=groups,
        **_class(p.enrolled_season, year),
    )


# --- Helpers --------------------------------------------------------------------------------


def _summary(conn: Connection) -> dict[str, Any]:
    """The built world's facts for /api/world: its build record and what it holds."""
    meta = conn.execute(select(game_meta.c.value).where(game_meta.c.key == "world")).scalar()
    decoded = json.loads(meta) if meta is not None else None
    record: dict[str, Any] = decoded if isinstance(decoded, dict) else {}
    levels: dict[str, int] = {
        str(level): int(count)
        for level, count in conn.execute(select(team.c.level, func.count()).group_by(team.c.level))}
    players = sum(_player_counts(conn).values())

    def text(value: object) -> str | None:
        return None if value is None else str(value)

    return {"source": text(record.get("source")), "iteration": text(record.get("iteration")),
            "built_at": text(record.get("built_at")), "teams_fbs": levels.get("FBS", 0),
            "teams_fcs": levels.get("FCS", 0), "players": players}


def _season(conn: Connection) -> int:
    """The season the world is in: its latest (a career's current season from M3)."""
    year = conn.execute(select(func.max(season.c.year))).scalar()
    return int(year) if year is not None else load_game().first_season


def _team_columns() -> tuple[Any, ...]:
    return (team.c.id, team.c.key, team.c.school, team.c.short_name, team.c.nickname,
            team.c.abbr, team.c.color_primary, team.c.color_secondary, team.c.fcs_rating,
            team.c.prestige)


def _player_counts(conn: Connection) -> dict[int, int]:
    query = (select(player.c.team_id, func.count())
             .where(player.c.team_id.is_not(None), player.c.status == "active")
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


def _class(enrolled_season: int, year: int) -> dict[str, Any]:
    """A player's year in the program this season (world/eligibility.py), and its label: a
    redshirt sophomore under the old rules is in his third year, a junior."""
    in_program = max(1, class_year(year, enrolled_season))
    return {"class_year": in_program,
            "class_label": CLASS_LABELS[min(in_program, len(CLASS_LABELS)) - 1]}
