"""The NFL's 32 teams as the NFL season reads them: names, colours, conference (AFC or NFC) and
division from the season's membership, and the team rating from the roster (the NFL's lineup
rules). College football's ``career.teams`` never lists them."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Connection, func, select

from cfbcoach.defs.loader import load_world
from cfbcoach.persistence.schema import conference, membership, team
from cfbcoach.world.leagues import NFL, nfl_team
from cfbcoach.world.team_ratings import team_ratings


@dataclass(frozen=True)
class NflTeam:
    id: int
    key: str
    school: str  # the place ("Kansas City")
    nickname: str  # "Chiefs"
    abbr: str
    color_primary: str
    color_secondary: str
    conference: str  # "afc"
    conference_name: str  # "AFC"
    division: str  # "AFC West"
    overall: int | None
    stadium: str | None

    @property
    def name(self) -> str:
        return f"{self.school} {self.nickname}"

    def brief(self) -> dict[str, Any]:
        """docs/SEASON.md's TeamBrief, for an NFL team (level NFL, no prestige)."""
        return {"key": self.key, "school": self.school, "abbr": self.abbr,
                "nickname": self.nickname, "color_primary": self.color_primary,
                "color_secondary": self.color_secondary, "level": "NFL",
                "conference": self.conference, "overall": self.overall, "prestige": 0}


@dataclass(frozen=True)
class NflTeams:
    by_key: Mapping[str, NflTeam]
    by_id: Mapping[int, NflTeam]
    divisions: Mapping[str, tuple[str, ...]]  # "AFC East" -> team keys, in teams.yaml order
    conferences: Mapping[str, tuple[str, ...]]  # "afc" -> its divisions: East, North, South, West

    def division_of(self, key: str) -> str:
        return self.by_key[key].division

    def conference_of(self, key: str) -> str:
        return self.by_key[key].conference


def has_nfl(conn: Connection) -> bool:
    """Whether the save's world holds the NFL (a world built with ``--no-nfl`` doesn't)."""
    return bool(conn.execute(select(func.count()).select_from(team).where(nfl_team())).scalar())


def load_nfl_teams(conn: Connection, season: int) -> NflTeams:
    """The NFL's teams in ``season`` (its membership, or the latest before it), in teams.yaml's
    order within each division."""
    defs = load_world(NFL)
    order = {t.key: i for i, t in enumerate(defs.teams)}
    division_order = {d.name: i for i, d in enumerate(defs.divisions)}
    confs = {int(r.id): r for r in conn.execute(
        select(conference.c.id, conference.c.key, conference.c.short_name)
        .where(conference.c.league == NFL))}
    year = conn.execute(select(func.max(membership.c.season)).where(
        membership.c.season <= season,
        membership.c.conference_id.in_(list(confs)))).scalar()
    member: dict[int, tuple[int, str]] = {}
    if year is not None:
        member = {int(r.team_id): (int(r.conference_id), str(r.division or ""))
                  for r in conn.execute(select(membership).where(
                      membership.c.season == year, membership.c.conference_id.in_(list(confs))))}
    ratings = team_ratings(conn, defs.roster, league=NFL)
    rows: list[NflTeam] = []
    for r in conn.execute(select(team).where(nfl_team())):
        conf_id, division = member.get(int(r.id), (0, ""))
        conf = confs.get(conf_id)
        rated = ratings.get(int(r.id))
        rows.append(NflTeam(
            id=int(r.id), key=r.key, school=r.school, nickname=r.nickname, abbr=r.abbr,
            color_primary=r.color_primary, color_secondary=r.color_secondary,
            conference=conf.key if conf is not None else "",
            conference_name=conf.short_name if conf is not None else "",
            division=division, overall=rated.overall if rated is not None else None,
            stadium=r.stadium))
    rows.sort(key=lambda t: (division_order.get(t.division, 99), order.get(t.key, 99), t.key))
    divisions: dict[str, list[str]] = {}
    conferences: dict[str, list[str]] = {}
    for t in rows:
        divisions.setdefault(t.division, []).append(t.key)
        if t.division not in conferences.setdefault(t.conference, []):
            conferences[t.conference].append(t.division)
    return NflTeams(by_key={t.key: t for t in rows}, by_id={t.id: t for t in rows},
                    divisions={k: tuple(v) for k, v in divisions.items()},
                    conferences={k: tuple(v) for k, v in conferences.items()})
