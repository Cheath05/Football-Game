"""Our overall rating (0-99): how good a player is at his position, on EA's scale.

Each position has one or more *styles*, the shapes players of that position come in (EA's
archetypes: a pocket passer and a scrambler are rated on different things). A style is a linear
formula, ``intercept + sum(weight x rating)``, with every weight 0 or more, so raising a rating
never lowers an overall. A player's overall is his best style's, rounded (halves up) and clamped
to 0-99. EA's own overall behaves this way: one formula per position misses many of EA's
quarterbacks by 3 or more, while the best of a few matches nearly all of them exactly.

The formulas are in ``data/config/ratings/overall.yaml``, written by ``cfbcoach fit-overall``
(ratings/fit.py) from EA's players. Long snappers, whom EA doesn't rate, have a hand-made one.
The game rates every player with this module; EA's own overall is kept as ``ea_overall``.

Ratings are passed as a sequence in ``ATTRIBUTE_KEYS`` order. The sums run in plain Python in a
fixed order, so an overall is the same on every platform.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Protocol, Self

from pydantic import field_validator, model_validator

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.common import DefModel, Label
from cfbcoach.defs.loader import DefinitionError, load_yaml
from cfbcoach.domain.attributes import ATTRIBUTE_KEYS
from cfbcoach.domain.positions import POSITION_KEYS


class Rated(Protocol):
    """A player EA rated (importers/ea_cfb.EaPlayer, importers/madden.MaddenPlayer)."""

    @property
    def ea_id(self) -> int: ...
    @property
    def position(self) -> str: ...
    @property
    def ratings(self) -> tuple[int, ...]: ...
    @property
    def ea_overall(self) -> int: ...
    @property
    def height_in(self) -> int: ...
    @property
    def weight_lb(self) -> int: ...


OVERALL_FILE = Path("ratings") / "overall.yaml"
# Each league's model (docs/NFL.md): college football's fitted to College Football 27, the NFL's
# to Madden NFL 27 (``cfbcoach fit-overall --league nfl``).
OVERALL_FILES = {"ncaa": OVERALL_FILE, "nfl": Path("leagues") / "nfl" / "overall.yaml"}
_INDEX = {key: i for i, key in enumerate(ATTRIBUTE_KEYS)}


class StyleDef(DefModel):
    name: Label  # "qb-1"
    intercept: float
    weights: dict[str, float]  # rating -> weight (0 or more); ratings left out weigh 0
    hand_made: bool = False  # not fitted (a position EA doesn't rate)

    @field_validator("weights")
    @classmethod
    def _check_weights(cls, weights: dict[str, float]) -> dict[str, float]:
        unknown = sorted(set(weights) - set(ATTRIBUTE_KEYS))
        if unknown:
            raise ValueError(f"unknown ratings: {unknown}")
        bad = sorted(k for k, w in weights.items() if not (math.isfinite(w) and w >= 0))
        if bad:
            raise ValueError(f"weights must be finite and not negative: {bad}")
        if not any(w > 0 for w in weights.values()):
            raise ValueError("a style needs at least one weight above 0")
        return weights


class OverallDef(DefModel):
    iteration: str | None = None  # the EA roster the formulas were fitted to
    players: int = 0  # how many of EA's players
    positions: dict[str, tuple[StyleDef, ...]]

    @model_validator(mode="after")
    def _check(self) -> Self:
        missing = sorted(set(POSITION_KEYS) - set(self.positions))
        unknown = sorted(set(self.positions) - set(POSITION_KEYS))
        if missing or unknown:
            raise ValueError(f"positions missing {missing}, unknown {unknown}")
        names = [s.name for styles in self.positions.values() for s in styles]
        twice = sorted({n for n in names if names.count(n) > 1})
        if twice:
            raise ValueError(f"style names repeat: {twice}")
        empty = sorted(p for p, styles in self.positions.items() if not styles)
        if empty:
            raise ValueError(f"positions without a formula: {empty}")
        return self


@dataclass(frozen=True)
class _Formula:
    intercept: float
    terms: tuple[tuple[int, float], ...]  # (index in ATTRIBUTE_KEYS, weight), in index order

    def raw(self, ratings: Sequence[float]) -> float:
        total = self.intercept
        for index, weight in self.terms:
            total += weight * ratings[index]
        return total


def to_overall(raw: float) -> int:
    """A formula's value as an overall: rounded, halves up, and clamped to 0-99."""
    return max(0, min(99, math.floor(raw + 0.5)))


class OverallModel:
    """Overalls from ratings, by position (see the module's docstring)."""

    def __init__(self, definition: OverallDef) -> None:
        self.definition = definition
        self._formulas: dict[str, tuple[_Formula, ...]] = {
            position: tuple(
                _Formula(s.intercept, tuple(sorted((_INDEX[k], w)
                                                   for k, w in s.weights.items() if w > 0)))
                for s in styles)
            for position, styles in definition.positions.items()}

    def styles(self, position: str) -> tuple[StyleDef, ...]:
        return self.definition.positions[position]

    def style_raws(self, position: str, ratings: Sequence[float]) -> list[float]:
        """Each style's unrounded value for these ratings."""
        return [f.raw(ratings) for f in self._formulas[position]]

    def raw(self, position: str, ratings: Sequence[float]) -> float:
        """The best style's unrounded value."""
        return max(f.raw(ratings) for f in self._formulas[position])

    def best_style(self, position: str, ratings: Sequence[float]) -> int:
        """Which style (its index in ``styles``) rates these ratings highest: the first, on a
        tie."""
        raws = self.style_raws(position, ratings)
        return raws.index(max(raws))

    def overall(self, position: str, ratings: Sequence[float]) -> int:
        return to_overall(self.raw(position, ratings))

    def dense(self, position: str) -> list[tuple[float, list[float]]]:
        """Each style as (intercept, a weight for every rating in ATTRIBUTE_KEYS order)."""
        out = []
        for f in self._formulas[position]:
            weights = [0.0] * len(ATTRIBUTE_KEYS)
            for index, weight in f.terms:
                weights[index] = weight
            out.append((f.intercept, weights))
        return out


def overall_path(root: Path | None = None, league: str = "ncaa") -> Path:
    return (root or config_dir()) / OVERALL_FILES[league]


def load_overall(league: str = "ncaa") -> OverallModel:
    """The model in the configured folder's ratings/overall.yaml (the NFL's:
    leagues/nfl/overall.yaml), read once per folder."""
    return _load(config_dir(), league)


@cache
def _load(root: Path, league: str = "ncaa") -> OverallModel:
    path = overall_path(root, league)
    if not path.exists():
        flag = " --league nfl" if league == "nfl" else ""
        raise DefinitionError(f"{path} is missing: run `cfbcoach fit-overall{flag}` (needs "
                              f"EA's ratings, fetched by `cfbcoach fetch-ratings`)")
    return OverallModel(load_yaml(path, OverallDef))


def forget_loaded() -> None:
    """Read overall.yaml again next time (after fit-overall rewrites it)."""
    _load.cache_clear()
