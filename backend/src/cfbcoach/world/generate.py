"""Players nobody rated: walk-ons and long snappers on every roster, and in a ``--generated``
world every player; plus every player's hidden potential and development trait.

A generated player is made for a position and an overall wanted (``PlayerMaker.make``). His
ratings start from one of two sources:
- ``Templates`` (a world built from EA's data, as footsim's college rosters are made): one of the
  EA players of his position nearest that overall, each rating moved by a little noise;
- ``Profiles`` (a ``--generated`` world, no EA data at all): ratings/profiles.yaml's lines of
  each rating against the overall, for one of the position's styles.
Then every rating moves by the same amount until our overall formula (ratings/overall.py) gives
exactly the overall wanted (``shift_to``). A rating at 0 stays 0: EA rates some things for no
one (``release``). Long snappers, whom EA doesn't rate, take a tight end's shape of ratings and
are rated by the hand-made long-snapper formula.

Names come from world/names.yaml (never EA's), hometowns from world/places.yaml (mostly the
team's state or a recruiting hotbed), numbers from generation.yaml's ranges. Every draw comes from
the player's own stream, keyed by his content key, so a player never depends on who was made
before him. The settings are in data/config/world/generation.yaml.
"""

import math
import random
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from statistics import NormalDist
from typing import Annotated, Literal, Protocol, Self

from pydantic import Field, model_validator

from cfbcoach.core.paths import config_dir
from cfbcoach.core.rng import chance, derive_random, normal, pick_weighted, randint
from cfbcoach.defs.common import DefModel, Label, Unit
from cfbcoach.defs.loader import load_yaml
from cfbcoach.defs.world import StateCode
from cfbcoach.domain.positions import POSITION_KEYS
from cfbcoach.importers.ea_cfb import STATE_CODES
from cfbcoach.ratings.overall import OverallModel, Rated
from cfbcoach.ratings.profiles import PositionProfile, ProfilesDef

DevTrait = Literal["normal", "impact", "star", "elite"]
DEV_TRAITS: tuple[DevTrait, ...] = ("normal", "impact", "star", "elite")
ClassYear = Annotated[int, Field(ge=1, le=5)]
Weight = Annotated[float, Field(ge=0.0)]


# --- Settings ----------------------------------------------------------------------------------


class Spread(DefModel):
    mean: float
    sd: Weight


class PhysiqueNoise(DefModel):
    height: Weight
    weight: Weight


class PhysiqueBounds(DefModel):
    height: tuple[int, int]
    weight: tuple[int, int]


class LongSnappers(DefModel):
    like: str  # the position whose shape of ratings a long snapper takes
    height: Spread
    weight: Spread
    base: float
    second: Unit

    @model_validator(mode="after")
    def _known(self) -> Self:
        if self.like not in POSITION_KEYS or self.like == "LS":
            raise ValueError(f"long snappers can't take the shape of {self.like!r}")
        return self


class WalkOns(DefModel):
    base: Literal["p10", "p25", "p50", "p75", "p90", "mean"]
    drop: float
    team_factor: float
    sd: Weight
    min_overall: int = Field(ge=0, le=99)
    class_years: dict[ClassYear, Weight]
    home_state_share: Unit


class GeneratedRosters(DefModel):
    prestige_mid: float
    per_prestige: float
    team_sd: Weight
    player_sd: Weight
    min_overall: int = Field(ge=0, le=99)
    class_years: dict[ClassYear, Weight]
    home_state_share: Unit


class Potential(DefModel):
    room: dict[ClassYear, float]
    room_sd: Weight


class DevTraits(DefModel):
    shares: dict[DevTrait, Weight]
    tilt: dict[DevTrait, float]

    @model_validator(mode="after")
    def _every_trait(self) -> Self:
        if set(self.shares) != set(DEV_TRAITS) or set(self.tilt) != set(DEV_TRAITS):
            raise ValueError(f"shares and tilt must list every trait: {DEV_TRAITS}")
        return self


class FcsPrestige(DefModel):
    intercept: float
    per_rating: float


class GenerationDef(DefModel):
    template_pool: int = Field(ge=1)
    template_noise: Weight
    physique_noise: PhysiqueNoise
    physique_bounds: PhysiqueBounds
    redshirt_share: Unit
    roster_shape: dict[str, int]
    long_snappers: LongSnappers
    walk_ons: WalkOns
    generated: GeneratedRosters
    class_offset: dict[ClassYear, float]
    hotbeds: dict[StateCode, Weight]
    name_suffixes: dict[str, Unit]
    jerseys: dict[str, tuple[tuple[int, int], ...]]
    potential: Potential
    dev_traits: DevTraits
    fcs_prestige: FcsPrestige

    @model_validator(mode="after")
    def _check(self) -> Self:
        problems = []
        if set(self.roster_shape) - set(POSITION_KEYS) or "LS" in self.roster_shape:
            problems.append("roster_shape lists positions the game doesn't have (or LS)")
        if any(n < 0 for n in self.roster_shape.values()):
            problems.append("roster_shape counts can't be negative")
        if set(self.jerseys) != set(POSITION_KEYS):
            problems.append(f"jerseys must list every position: {sorted(POSITION_KEYS)}")
        if any(not 0 <= lo <= hi <= 99 for ranges in self.jerseys.values() for lo, hi in ranges):
            problems.append("jersey ranges must be within 0-99")
        years = set(range(1, 6))
        for name, table in (("class_offset", self.class_offset),
                            ("potential.room", self.potential.room),
                            ("walk_ons.class_years", self.walk_ons.class_years),
                            ("generated.class_years", self.generated.class_years)):
            if set(table) != years:
                problems.append(f"{name} must list years 1-5")
        if set(self.hotbeds) - STATE_CODES:
            problems.append(f"hotbeds: unknown states {sorted(set(self.hotbeds) - STATE_CODES)}")
        if sum(self.name_suffixes.values()) > 1:
            problems.append("name_suffixes' chances sum to more than 1")
        if problems:
            raise ValueError("; ".join(problems))
        return self


class NamesDef(DefModel):
    first: tuple[Label, ...] = Field(min_length=50)
    last: tuple[Label, ...] = Field(min_length=50)

    @model_validator(mode="after")
    def _unique(self) -> Self:
        for name, values in (("first", self.first), ("last", self.last)):
            twice = sorted({v for v in values if values.count(v) > 1})
            if twice:
                raise ValueError(f"{name} names repeat: {twice}")
        return self


class PlacesDef(DefModel):
    towns: dict[StateCode, tuple[Label, ...]]

    @model_validator(mode="after")
    def _every_state(self) -> Self:
        missing = sorted(STATE_CODES - set(self.towns))
        unknown = sorted(set(self.towns) - STATE_CODES)
        empty = sorted(s for s, towns in self.towns.items() if not towns)
        if missing or unknown or empty:
            raise ValueError(f"towns: missing {missing}, unknown {unknown}, empty {empty}")
        return self


WORLD = Path("world")


def load_generation() -> GenerationDef:
    """data/config/world/generation.yaml, read once per config folder."""
    return _generation(config_dir())


def load_names() -> NamesDef:
    return _names(config_dir())


def load_places() -> PlacesDef:
    return _places(config_dir())


@cache
def _generation(root: Path) -> GenerationDef:
    return load_yaml(root / WORLD / "generation.yaml", GenerationDef)


@cache
def _names(root: Path) -> NamesDef:
    return load_yaml(root / WORLD / "names.yaml", NamesDef)


@cache
def _places(root: Path) -> PlacesDef:
    return load_yaml(root / WORLD / "places.yaml", PlacesDef)


# --- Ratings -----------------------------------------------------------------------------------


def _half_up(value: float) -> int:
    return math.floor(value + 0.5)


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def shift_to(model: OverallModel, position: str, base: Sequence[float],
             target: int) -> tuple[int, ...]:
    """``base``'s ratings, all moved by the same amount (each rounded, 0-99; a rating at 0
    stays 0) so that ``model`` rates them ``target`` at ``position``. When rounding makes
    several ratings step up at once and jump past the target, they step up one by one instead.
    Where no shift reaches the target (it asks for more than 99s give), the nearest."""
    movable = [i for i, v in enumerate(base) if v > 0]
    pairs = [(i, base[i]) for i in movable]
    floor = math.floor

    def at(shift: float) -> list[int]:
        # _clamp(_half_up(b + shift), 0, 99), inlined: this is the hot loop of every generated
        # player and every rollover's progression (same arithmetic, same order).
        ratings = [0] * len(base)
        for i, b in pairs:
            v = floor(b + shift + 0.5)
            ratings[i] = 0 if v < 0 else 99 if v > 99 else v
        return ratings

    def rate(ratings: Sequence[int]) -> int:
        return model.overall(position, ratings)

    low, high = -100.0, 100.0
    upper, lower = at(high), at(low)
    if rate(upper) < target:
        return tuple(upper)
    if rate(lower) > target:
        return tuple(lower)
    def one_step(upper: list[int], lower: list[int]) -> bool:
        """Whether every rating that differs between the ends rises by one, at the same shift."""
        steps = set()
        for i in movable:
            if upper[i] != lower[i]:
                if upper[i] - lower[i] > 1:
                    return False
                steps.add(lower[i] + 0.5 - base[i])
        return len(steps) <= 1

    # The smallest shift that reaches the target. Each rating only rises with the shift, so once
    # the ends differ by a single step, nothing else changes between them and narrowing further
    # would end with the same two sets of ratings.
    while high - low > 1e-7 and not one_step(upper, lower):
        mid = (low + high) / 2
        ratings = at(mid)
        if rate(ratings) >= target:
            high, upper = mid, ratings
        else:
            low, lower = mid, ratings
    if rate(upper) == target:
        return tuple(upper)
    ratings = lower  # below the target: step the ratings that differ up one at a time
    for i in movable:
        while ratings[i] < upper[i]:
            ratings[i] += 1
            if rate(ratings) >= target:
                return tuple(ratings)
    return tuple(upper)


@dataclass(frozen=True)
class Shape:
    """Where a generated player's ratings start, and his build."""

    ratings: list[float]
    height_in: int
    weight_lb: int


class RatingSource(Protocol):
    def shape(self, position: str, overall: int, rng: random.Random) -> Shape: ...

    def overall_point(self, position: str, point: str) -> float: ...


@dataclass(frozen=True)
class _Template:
    overall: int
    ratings: tuple[int, ...]
    height_in: int
    weight_lb: int


class Templates:
    """EA's players by position, to copy ratings from (an EA world's generated players; the
    NFL's from Madden's)."""

    def __init__(self, players: Sequence[Rated], model: OverallModel,
                 settings: GenerationDef) -> None:
        self.settings = settings
        self._by_position: dict[str, list[_Template]] = {}
        for p in sorted(players, key=lambda p: p.ea_id):
            overall = model.overall(p.position, p.ratings)
            self._by_position.setdefault(p.position, []).append(
                _Template(overall, p.ratings, p.height_in, p.weight_lb))
        for group in self._by_position.values():
            group.sort(key=lambda t: t.overall)  # stable: by EA id within an overall
        self._spread = {pos: sorted(t.overall for t in group)
                        for pos, group in self._by_position.items()}

    def shape(self, position: str, overall: int, rng: random.Random) -> Shape:
        group = self._by_position.get(position)
        if not group:
            raise ValueError(f"no EA {position} to copy a generated player's ratings from")
        nearest = sorted(range(len(group)), key=lambda i: (abs(group[i].overall - overall), i))
        pool = nearest[: self.settings.template_pool]
        t = group[pool[randint(rng, 0, len(pool) - 1)]]
        noise = self.settings.template_noise
        ratings = [0.0 if v == 0 else v + normal(rng, 0.0, noise) for v in t.ratings]
        jitter = self.settings.physique_noise
        return Shape(ratings, _half_up(t.height_in + normal(rng, 0.0, jitter.height)),
                     _half_up(t.weight_lb + normal(rng, 0.0, jitter.weight)))

    def positions(self) -> set[str]:
        """The positions it has players to copy from."""
        return set(self._by_position)

    def overall_point(self, position: str, point: str) -> float:
        values = self._spread[position]
        if point == "mean":
            return sum(values) / len(values)
        share = int(point[1:]) / 100
        return float(values[min(len(values) - 1, int(share * len(values)))])


class Profiles:
    """ratings/profiles.yaml (a --generated world's players)."""

    def __init__(self, profiles: ProfilesDef, model: OverallModel) -> None:
        self.profiles = profiles
        self.model = model

    def _profile(self, position: str) -> PositionProfile:
        profile = self.profiles.positions.get(position)
        if profile is None:
            raise ValueError(f"profiles.yaml has no {position}")
        return profile

    def shape(self, position: str, overall: int, rng: random.Random) -> Shape:
        profile = self._profile(position)
        names = list(profile.styles)
        style = profile.styles[pick_weighted(rng, names, [profile.styles[n].share
                                                          for n in names])]
        ratings = []
        for a, b, sd in style.ratings.values():
            centre = a + b * overall
            ratings.append(0.0 if centre <= 0 and sd == 0 else
                           max(1.0, centre + normal(rng, 0.0, sd)))
        height = profile.height.mean + normal(rng, 0.0, profile.height.sd)
        weight = (profile.weight.intercept + profile.weight.slope * height
                  + normal(rng, 0.0, profile.weight.sd))
        return Shape(ratings, _half_up(height), _half_up(weight))

    def overall_point(self, position: str, point: str) -> float:
        spread = self._profile(position).overall
        return float(getattr(spread, point))


# --- Players -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class MadePlayer:
    key: str
    first_name: str
    last_name: str
    position: str
    ratings: tuple[int, ...]
    overall: int
    height_in: int
    weight_lb: int
    home_town: str
    home_state: str
    jersey: int


class PlayerMaker:
    """Makes generated players; see the module's docstring."""

    def __init__(self, model: OverallModel, source: RatingSource, settings: GenerationDef,
                 names: NamesDef, places: PlacesDef, seed: int) -> None:
        self.model, self.source, self.settings = model, source, settings
        self.names, self.places, self.seed = names, places, seed
        self._hotbeds = sorted(settings.hotbeds)
        self._hotbed_weights = [settings.hotbeds[s] for s in self._hotbeds]
        self._suffixes = sorted(settings.name_suffixes)

    def overall_point(self, position: str, point: str) -> float:
        """A point of the position's overalls ("p10", "mean"): what walk-ons start from."""
        if position == "LS":
            return self.settings.long_snappers.base
        return self.source.overall_point(position, point)

    def make(self, key: str, position: str, overall: int, team_state: str,
             home_share: float, taken_names: set[tuple[str, str]],
             taken_jerseys: set[int]) -> MadePlayer:
        """A player of ``position`` rated ``overall``, for a team in ``team_state``. Adds his
        name and number to the team's ``taken_*``."""
        rng = derive_random(self.seed, "generated-player", key)
        s = self.settings
        like = s.long_snappers.like if position == "LS" else position
        shape = self.source.shape(like, overall, rng)
        height, weight = shape.height_in, shape.weight_lb
        if position == "LS":
            ls = s.long_snappers
            height = _half_up(normal(rng, ls.height.mean, ls.height.sd))
            weight = _half_up(normal(rng, ls.weight.mean, ls.weight.sd))
        bounds = s.physique_bounds
        ratings = shift_to(self.model, position, shape.ratings, overall)
        first, last = self._name(rng, taken_names)
        state = (team_state if chance(rng, home_share)
                 else pick_weighted(rng, self._hotbeds, self._hotbed_weights))
        towns = self.places.towns.get(state) or self.places.towns[team_state]
        return MadePlayer(
            key=key, first_name=first, last_name=last, position=position, ratings=ratings,
            overall=self.model.overall(position, ratings),
            height_in=_clamp(height, *bounds.height), weight_lb=_clamp(weight, *bounds.weight),
            home_town=towns[randint(rng, 0, len(towns) - 1)], home_state=state,
            jersey=self._jersey(rng, position, taken_jerseys))

    def _name(self, rng: random.Random, taken: set[tuple[str, str]]) -> tuple[str, str]:
        first, last = self.names.first, self.names.last
        name = ("", "")
        for _ in range(25):  # a team's generated players never share a name
            name = (first[randint(rng, 0, len(first) - 1)], last[randint(rng, 0, len(last) - 1)])
            if name not in taken:
                break
        roll = rng.random()
        for suffix in self._suffixes:
            roll -= self.settings.name_suffixes[suffix]
            if roll < 0:
                name = (name[0], f"{name[1]} {suffix}")
                break
        taken.add(name)
        return name

    def _jersey(self, rng: random.Random, position: str, taken: set[int]) -> int:
        wanted = sorted({n for lo, hi in self.settings.jerseys[position]
                         for n in range(lo, hi + 1)})
        free = [n for n in wanted if n not in taken] or \
            [n for n in range(100) if n not in taken] or wanted
        number = free[randint(rng, 0, len(free) - 1)]
        taken.add(number)
        return number


def class_and_redshirt(rng: random.Random, weights: dict[int, float],
                       redshirt_share: float) -> tuple[int, bool]:
    """Years in the program (1-5, by ``weights``) and whether he had a redshirt year: always in
    a fifth year (five years in the program meant one under the old rules), never in a first."""
    years = sorted(weights)
    year = pick_weighted(rng, years, [weights[y] for y in years])
    redshirted = chance(rng, redshirt_share)  # drawn always, to keep the stream's place
    return year, year == 5 or (1 < year < 5 and redshirted)


@cache
def _trait_bases(shares: tuple[float, ...], tilts: tuple[float, ...]) -> tuple[float, ...]:
    """Base weights that, tilted by ``exp(tilt x z)`` for a standard normal z, give each trait
    its share on average (found by iterative scaling over normal quantiles: no randomness)."""
    quantiles = [NormalDist().inv_cdf((k + 0.5) / 400) for k in range(400)]
    total = sum(shares)
    wanted = [s / total for s in shares]
    bases = list(wanted)
    for _ in range(200):
        got = [0.0] * len(bases)
        for z in quantiles:
            weights = [b * math.exp(t * z) for b, t in zip(bases, tilts, strict=True)]
            whole = sum(weights)
            for i, w in enumerate(weights):
                got[i] += w / whole / len(quantiles)
        bases = [b * want / g if g > 0 else b
                 for b, want, g in zip(bases, wanted, got, strict=True)]
    return tuple(bases)


def potential_and_trait(seed: int, key: str, overall: int, class_year: int,
                        settings: GenerationDef) -> tuple[int, str]:
    """A player's hidden potential (his overall plus room to grow: more in his early years) and
    development trait (tilted towards the rarer ones when his room is above his year's usual,
    the shares across all players staying as set). From his own stream, keyed by his content
    key."""
    rng = derive_random(seed, "potential", key)
    p, traits = settings.potential, settings.dev_traits
    z = normal(rng)
    room = max(0.0, p.room[class_year] + p.room_sd * z)
    potential = max(overall, min(99, overall + _half_up(room)))
    tilts = tuple(traits.tilt[t] for t in DEV_TRAITS)
    bases = _trait_bases(tuple(traits.shares[t] for t in DEV_TRAITS), tilts)
    weights = [b * math.exp(t * z) for b, t in zip(bases, tilts, strict=True)]
    return potential, pick_weighted(rng, DEV_TRAITS, weights)
