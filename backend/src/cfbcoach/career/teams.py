"""Every college team of a career's world as the career pages and the loop read them: names,
colors, level, conference (the season's membership), prestige and the team rating (FBS from the
roster, FCS the stored strength rating). The NFL's teams aren't here: the college season leaves
them be (world/leagues.py).

A user who coaches in the NFL has no college team, and every college team is the AI's. What asks
for "the user's team" (``teams.by_key[meta.team]``) then gets his club, a row of level "NFL" that no
college row names: the maps answer for a club when it is asked for by its key or id, but never list
one (``in``, ``get`` and iterating see college teams only)."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.defs.loader import load_world
from cfbcoach.persistence.schema import conference, membership, team
from cfbcoach.season.rankings import TeamPrior
from cfbcoach.world.leagues import NFL_LEVEL, college_team, nfl_team
from cfbcoach.world.team_ratings import team_ratings


@dataclass(frozen=True)
class TeamRow:
    id: int
    key: str
    school: str
    abbr: str
    nickname: str
    color_primary: str
    color_secondary: str
    level: str  # FBS or FCS
    conference: str  # the conference's key
    conference_name: str  # its short name ("Big Ten")
    tier: str  # P4, G6, IND or FCS
    prestige: int
    overall: int | None  # the team rating

    def brief(self) -> dict[str, Any]:
        """docs/SEASON.md's TeamBrief."""
        return {"key": self.key, "school": self.school, "abbr": self.abbr,
                "nickname": self.nickname, "color_primary": self.color_primary,
                "color_secondary": self.color_secondary, "level": self.level,
                "conference": self.conference, "overall": self.overall,
                "prestige": self.prestige}


@dataclass(frozen=True)
class Teams:
    by_key: Mapping[str, TeamRow]
    by_id: Mapping[int, TeamRow]
    conference_names: Mapping[str, str]  # key -> name ("Big Ten Conference")
    conference_tiers: Mapping[str, str]

    def members(self, conference_key: str) -> list[TeamRow]:
        return sorted((t for t in self.by_key.values() if t.conference == conference_key),
                      key=lambda t: t.key)


class _WithClubs[K](dict[K, TeamRow]):
    """College teams, answering for an NFL club too when it is asked for by name (the module's
    docstring). ``find`` looks one up."""

    def __init__(self, rows: Mapping[K, TeamRow], find: Callable[[K], TeamRow | None]) -> None:
        super().__init__(rows)
        self._find = find

    def __missing__(self, key: K) -> TeamRow:
        club = self._find(key)
        if club is None:
            raise KeyError(key)
        return club


def club_row(conn: Connection, season: int, *, key: str | None = None,
             team_id: int | None = None) -> TeamRow | None:
    """An NFL club as a ``TeamRow``: its conference is the AFC or the NFC, and it has no
    prestige."""
    wanted = team.c.key == key if key is not None else team.c.id == team_id
    r = conn.execute(select(team).where(nfl_team(), wanted)).first()
    if r is None:
        return None
    conf = conn.execute(select(conference.c.key, conference.c.short_name)
                        .join(membership, membership.c.conference_id == conference.c.id)
                        .where(membership.c.team_id == r.id, membership.c.season <= season)
                        .order_by(membership.c.season.desc()).limit(1)).first()
    rated = team_ratings(conn, load_world("nfl").roster, [int(r.id)], league="nfl").get(int(r.id))
    return TeamRow(int(r.id), r.key, r.school, r.abbr, r.nickname, r.color_primary,
                   r.color_secondary, NFL_LEVEL, "" if conf is None else conf.key,
                   "" if conf is None else conf.short_name, NFL_LEVEL, 0,
                   None if rated is None else int(rated.overall))


def load_teams_info(conn: Connection, season: int) -> Teams:
    ratings = team_ratings(conn, load_world().roster)
    confs = {r.id: r for r in conn.execute(
        select(conference.c.id, conference.c.key, conference.c.name, conference.c.short_name,
               conference.c.tier).where(conference.c.league == "ncaa"))}
    member_of: dict[int, int] = {
        int(tid): int(cid) for tid, cid in conn.execute(
            select(membership.c.team_id, membership.c.conference_id)
            .where(membership.c.season == season))}
    rows: dict[str, TeamRow] = {}
    for r in conn.execute(select(team.c.id, team.c.key, team.c.school, team.c.abbr,
                                 team.c.nickname, team.c.color_primary, team.c.color_secondary,
                                 team.c.level, team.c.prestige, team.c.fcs_rating)
                          .where(college_team()).order_by(team.c.key)):
        conf = confs[member_of[r.id]]
        rated = ratings.get(r.id)
        overall = rated.overall if rated is not None else r.fcs_rating
        rows[r.key] = TeamRow(r.id, r.key, r.school, r.abbr, r.nickname, r.color_primary,
                              r.color_secondary, r.level, conf.key, conf.short_name, conf.tier,
                              int(r.prestige), None if overall is None else int(overall))
    return Teams(by_key=_WithClubs(rows, lambda key: club_row(conn, season, key=key)),
                 by_id=_WithClubs({t.id: t for t in rows.values()},
                                  lambda tid: club_row(conn, season, team_id=tid)),
                 conference_names={c.key: c.name for c in confs.values()},
                 conference_tiers={c.key: c.tier for c in confs.values()})


def priors(teams: Teams) -> tuple[TeamPrior, ...]:
    """The polls' prior for every team: its rating and prestige (FBS independents have no
    conference)."""
    out = []
    for t in teams.by_key.values():
        conf = None if t.tier == "IND" else t.conference
        rating = float(t.overall if t.overall is not None else 50)
        out.append(TeamPrior(t.key, conf, "FBS" if t.level == "FBS" else "FCS", rating,
                             float(t.prestige)))
    return tuple(out)
