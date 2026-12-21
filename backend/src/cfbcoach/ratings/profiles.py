"""Position profiles: what EA's players of each position look like, as summary statistics only
(``data/config/ratings/profiles.yaml``, written by ``cfbcoach fit-overall``). A ``--generated``
world, built without EA's data, makes its players from them (world/generate.py).

Per position: the spread of the overall, height, and weight as a line in height. Per style (as
named in overall.yaml): its share of the position's players and, for each rating, a line in the
overall with the scatter about it: ``[a, b, sd]`` means rating = a + b x overall, give or take sd.
"""

from functools import cache
from pathlib import Path
from typing import Annotated, Self

from pydantic import Field, model_validator

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel
from cfbcoach.defs.loader import DefinitionError, load_yaml
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.domain.positions import POSITION_KEYS

PROFILES_FILE = Path("ratings") / "profiles.yaml"
# Each league's (docs/NFL.md): college football's where it has always been, the NFL's from Madden.
PROFILES_FILES = {"ncaa": PROFILES_FILE, "nfl": Path("leagues") / "nfl" / "profiles.yaml"}
NonNegative = Annotated[float, Field(ge=0.0)]


class OverallSpread(DefModel):
    mean: float
    sd: NonNegative
    p10: float
    p25: float
    p50: float
    p75: float
    p90: float


class Spread(DefModel):
    mean: float
    sd: NonNegative


class Line(DefModel):
    intercept: float
    slope: float
    sd: NonNegative


class StyleProfile(DefModel):
    share: Annotated[float, Field(ge=0.0, le=1.0)]
    ratings: dict[str, tuple[float, float, NonNegative]]  # rating -> (a, b, sd)

    @model_validator(mode="after")
    def _every_rating(self) -> Self:
        if set(self.ratings) != set(ATTRIBUTE_KEYS):
            missing = sorted(set(ATTRIBUTE_KEYS) - set(self.ratings))
            unknown = sorted(set(self.ratings) - set(ATTRIBUTE_KEYS))
            raise ValueError(f"ratings missing {missing}, unknown {unknown}")
        return self


class PositionProfile(DefModel):
    players: int = Field(ge=1)
    overall: OverallSpread
    height: Spread  # inches
    weight: Line  # pounds, as a line in height
    styles: dict[str, StyleProfile]  # by the style's name in overall.yaml

    @model_validator(mode="after")
    def _shares(self) -> Self:
        if not self.styles:
            raise ValueError("a position needs at least one style")
        if abs(sum(s.share for s in self.styles.values()) - 1.0) > 0.01:
            raise ValueError("style shares must sum to 1")
        return self


class ProfilesDef(DefModel):
    iteration: str | None = None
    players: int = 0
    positions: dict[str, PositionProfile]  # every position EA rates (not long snappers)

    @model_validator(mode="after")
    def _known(self) -> Self:
        unknown = sorted(set(self.positions) - set(POSITION_KEYS))
        if unknown:
            raise ValueError(f"unknown positions: {unknown}")
        return self


def profiles_path(root: Path | None = None, league: str = "ncaa") -> Path:
    return (root or config_dir()) / PROFILES_FILES[league]


def load_profiles(league: str = "ncaa") -> ProfilesDef:
    """The configured folder's ratings/profiles.yaml (the NFL's: leagues/nfl/profiles.yaml),
    read once per folder."""
    return _load(config_dir(), league)


@cache
def _load(root: Path, league: str = "ncaa") -> ProfilesDef:
    path = profiles_path(root, league)
    if not path.exists():
        raise DefinitionError(f"{path} is missing: run `cfbcoach fit-overall"
                              f"{' --league nfl' if league == 'nfl' else ''}`")
    return load_yaml(path, ProfilesDef)


def forget_loaded() -> None:
    _load.cache_clear()
