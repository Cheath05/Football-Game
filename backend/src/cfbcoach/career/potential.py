"""What the user's staff can tell of players' potential (data/config/potential.yaml).

A player's potential (his projected peak overall) and development trait stay hidden in the
database. In a career the pages show:

- **his own players:** the staff's estimate of the potential, as a number with a small ± that
  narrows with his years in the program and with his position coach's development rating, and his
  development trait;
- **everyone else's:** a range about a noisy centre, as recruits' scouted ranges work.

Every draw comes from a stream keyed by the career's seed, the user's team, the player and the
season, so an estimate stands all season and is drawn afresh the next.
"""

import math
from collections.abc import Iterable
from functools import cache
from pathlib import Path
from typing import Any

from pydantic import Field
from sqlalchemy import Connection, select

from cfbcoach.career.coach import employed
from cfbcoach.career.meta import CareerMeta
from cfbcoach.core.paths import config_dir
from cfbcoach.core.rng import derive_random, normal
from cfbcoach.defs.common import DefModel
from cfbcoach.defs.loader import load_yaml
from cfbcoach.defs.management import load_management
from cfbcoach.persistence.schema import player, staff, team
from cfbcoach.world.eligibility import class_year

# A player's class by his year in the program (5-in-5: five seasons in five years).
CLASS_LABELS = ("Fr", "So", "Jr", "Sr", "5th")


class OwnDef(DefModel):
    error_sd: float = Field(ge=0)
    per_year: float = Field(gt=0, le=1)
    per_development: float = Field(ge=0)
    min_sd: float = Field(ge=0)
    margin_sds: float = Field(gt=0)
    vacant_development: int = Field(ge=0, le=100)


class OtherDef(DefModel):
    error_sd: float = Field(ge=0)
    half_width: float = Field(ge=0)


class PotentialDef(DefModel):
    own: OwnDef
    other: OtherDef


def load_potential() -> PotentialDef:
    return _potential(config_dir())


@cache
def _potential(root: Path) -> PotentialDef:
    return load_yaml(root / "potential.yaml", PotentialDef)


def class_of(enrolled_season: int, last_season: int, year: int) -> dict[str, Any]:
    """A player's year in the program this season, its label, and the seasons he has left
    (counting this one)."""
    in_program = max(1, class_year(year, enrolled_season))
    return {"class_year": in_program,
            "class_label": CLASS_LABELS[min(in_program, len(CLASS_LABELS)) - 1],
            "seasons_left": max(0, last_season - year + 1)}


def own_sd(cfg: OwnDef, years: int, development: int) -> float:
    """The staff's error for a player in his ``years``-th year in the program."""
    shrink = max(0.2, 1.0 - cfg.per_development * (development - 60))
    return max(cfg.min_sd, cfg.error_sd * cfg.per_year ** max(0, years - 1) * shrink)


def estimate(cfg: PotentialDef, *, seed: int, team_key: str, player_key: str, season: int,
             potential: int, overall: int, dev_trait: str, years: int, development: int,
             own: bool) -> dict[str, Any]:
    """The user's view of a player's potential: ``value`` (the estimate, or the range's middle),
    ``low`` and ``high``, ``trait`` (his own players only) and ``own``."""
    rng = derive_random(seed, "potential", team_key, player_key, season)
    true = max(potential, overall)
    if own:
        sd = own_sd(cfg.own, years, development)
        value = max(overall, min(99, round(true + normal(rng, 0.0, sd))))
        margin = max(1, math.ceil(cfg.own.margin_sds * sd))
        return {"value": value, "low": max(overall, value - margin),
                "high": min(99, value + margin), "trait": dev_trait, "own": True}
    centre = true + normal(rng, 0.0, cfg.other.error_sd)
    half = cfg.other.half_width
    low = max(overall, min(99, math.floor(centre - half)))
    high = max(low, min(99, math.ceil(centre + half)))
    return {"value": round((low + high) / 2), "low": low, "high": high, "trait": None,
            "own": False}


def potentials(conn: Connection, meta: CareerMeta | None,
               ids: Iterable[int]) -> dict[int, dict[str, Any]]:
    """The user's view of these players' potential (see ``estimate``); nothing outside a
    career. His own players are those of the team he coaches (none while he is out of work)."""
    wanted = sorted(set(ids))
    if meta is None or not wanted:
        return {}
    cfg = load_potential()
    rows = conn.execute(select(player.c.id, player.c.key, player.c.team_id, player.c.position,
                               player.c.overall, player.c.potential, player.c.dev_trait,
                               player.c.enrolled_season)
                        .where(player.c.id.in_(wanted))).all()
    mine = conn.execute(select(team.c.id).where(team.c.key == meta.team)).scalar() \
        if employed(conn) else None
    development = _development(conn, mine, cfg.own.vacant_development) if mine is not None \
        else {}
    out: dict[int, dict[str, Any]] = {}
    for r in rows:
        own = mine is not None and r.team_id == mine
        out[int(r.id)] = estimate(
            cfg, seed=meta.seed, team_key=meta.team, player_key=str(r.key), season=meta.season,
            potential=int(r.potential), overall=int(r.overall), dev_trait=str(r.dev_trait),
            years=max(1, class_year(meta.season, int(r.enrolled_season))),
            development=development.get(r.position, cfg.own.vacant_development), own=own)
    return out


def _development(conn: Connection, team_id: int, vacant: int) -> dict[str, int]:
    """The development rating of the position coach who has each position on the team."""
    by_role = {str(role): int(dev) for role, dev in conn.execute(
        select(staff.c.role, staff.c.development)
        .where(staff.c.team_id == team_id, staff.c.status == "active"))}
    groups = load_management().staff.groups
    return {position: by_role.get(role, vacant)
            for role, positions in groups.items() for position in positions}
