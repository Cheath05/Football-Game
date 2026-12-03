"""FCS lineups: FCS teams have no stored roster, only a strength rating (``team.fcs_rating``, on
the FBS team-rating scale: the average overall of a base lineup's starters). When one plays an
FBS team, it gets a generated two-deep, made with the world build's machinery
(``world/generate.py``'s ``PlayerMaker`` from ratings/profiles.yaml, so no EA data is needed).

Its starters are made at the rating plus fcs.yaml's ``level`` (M1's FCS ratings run on a
stretched scale; the offset makes FBS-against-FCS results real), its backups a little below.

The lineup is seeded by (season, team key) under the world's seed, so a team's players keep
their names, numbers and ratings all season; its players get negative ids, so they never collide
with stored players. Lineups are kept once made (making one takes a few tens of milliseconds).
"""

from functools import cache
from pathlib import Path

from pydantic import Field

from cfbcoach.core.paths import config_dir
from cfbcoach.core.rng import derive_random, derive_seed, normal
from cfbcoach.defs.common import DefModel
from cfbcoach.defs.loader import load_yaml
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.engine.config import load_football
from cfbcoach.engine.inputs import PlayerInput
from cfbcoach.ratings.overall import load_overall
from cfbcoach.ratings.profiles import load_profiles
from cfbcoach.world.generate import (
    PlayerMaker,
    Profiles,
    load_generation,
    load_names,
    load_places,
)

# The starters the rating averages, by depth spot (roster.yaml's lineup: QB, RB, 3 WR, TE,
# 2 OT, 2 OG, C, 2 EDGE, 2 DT, 3 LB, 2 CB, 2 S, K, P); everyone below them is a backup.
_STARTERS = {"QB": 1, "RB": 1, "FB": 1, "WR": 3, "TE": 1, "OT": 2, "OG": 2, "C": 1, "EDGE": 2,
             "DT": 2, "LB": 3, "CB": 2, "S": 2, "K": 1, "P": 1, "LS": 1}
IDS_PER_TEAM = 100  # FCS player ids: -(team id x 100 + n)


class FcsDef(DefModel):
    """data/config/football/fcs.yaml (see it for why the level offset exists)."""

    level: float
    backup_drop: float = Field(ge=0)
    spread: float = Field(ge=0)
    lowest: int = Field(ge=1, le=99)
    highest: int = Field(ge=1, le=99)


def load_fcs() -> FcsDef:
    return _fcs(config_dir())


@cache
def _fcs(root: Path) -> FcsDef:
    return load_yaml(root / "football" / "fcs.yaml", FcsDef)


def fcs_lineup(team_id: int, key: str, state: str, rating: int, season: int,
               seed: int) -> tuple[PlayerInput, ...]:
    """A generated two-deep for the FCS team ``key`` (row id ``team_id``) rated ``rating``."""
    return _lineup(team_id, key, state, rating, season, seed)


@cache
def _lineup(team_id: int, key: str, state: str, rating: int, season: int,
            seed: int) -> tuple[PlayerInput, ...]:
    model = load_overall()
    gen = load_generation()
    maker = PlayerMaker(model, Profiles(load_profiles(), model), gen, load_names(),
                        load_places(), derive_seed(seed, "fcs-lineup", season, key))
    chart = load_football().composites.chart
    d = load_fcs()
    names: set[tuple[str, str]] = set()
    jerseys: set[int] = set()
    players: list[PlayerInput] = []
    n = 0
    for pos in POSITION_KEYS:
        for spot in range(chart[pos]):
            pkey = f"fcs-{season}-{key}-{pos.lower()}-{spot + 1}"
            rng = derive_random(seed, "fcs-player", season, pkey)
            wanted = rating + d.level + d.spread * normal(rng)
            if spot >= _STARTERS[pos]:
                wanted -= d.backup_drop
            overall = max(d.lowest, min(d.highest, round(wanted)))
            made = maker.make(pkey, pos, overall, state, gen.walk_ons.home_state_share, names,
                              jerseys)
            n += 1
            players.append(PlayerInput(id=-(team_id * IDS_PER_TEAM + n),
                                       name=f"{made.first_name} {made.last_name}", pos=pos,
                                       jersey=made.jersey, ratings=made.ratings,
                                       overall=made.overall))
    if n >= IDS_PER_TEAM:
        raise ValueError(f"{key}: an FCS lineup of {n} players runs into the next team's ids")
    return tuple(players)
