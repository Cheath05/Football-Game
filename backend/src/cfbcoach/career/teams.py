"""Every college team of a career's world as the career pages and the loop read them: names,
colors, level, conference (the season's membership), prestige and the team rating (FBS from the
roster, FCS the stored strength rating). The NFL's teams aren't here: the college season leaves
them be (world/leagues.py)."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, select

from cfbcoach.defs.loader import load_world
from cfbcoach.persistence.schema import conference, membership, team
from cfbcoach.season.rankings import TeamPrior
from cfbcoach.world.leagues import college_team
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
    return Teams(by_key=rows, by_id={t.id: t for t in rows.values()},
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
