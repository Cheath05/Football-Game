# Adapted from footsim backend/src/footsim/defs/loader.py @124b08b
"""Loads the game's definition files (data/config), each validated by its Pydantic model, so a
broken file fails loudly with its name instead of mid-season."""

from functools import cache
from pathlib import Path
from typing import Literal, overload

import yaml
from pydantic import BaseModel, ValidationError

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.game import GameDef
from cfbcoach.defs.nfl import NflColleges, NflGenerationDef, NflWorldDefs
from cfbcoach.defs.world import WorldDefs

# Where each league's own definitions are (docs/NFL.md). College football's are where they have
# always been (world/, ratings/); the NFL's under leagues/nfl/.
NFL_FOLDER = Path("leagues") / "nfl"


class DefinitionError(Exception):
    pass


def _read(path: Path) -> object:
    try:
        with path.open(encoding="utf-8") as fh:
            return yaml.safe_load(fh)
    except (OSError, yaml.YAMLError) as exc:
        raise DefinitionError(f"{path}: {exc}") from exc


def load_yaml[M: BaseModel](path: Path, model: type[M]) -> M:
    """One YAML file, validated as ``model``. Errors name the file."""
    raw = _read(path)
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        raise DefinitionError(f"{path}: {exc}") from exc


def load_game() -> GameDef:
    """data/config/game.yaml, read once per config folder."""
    return _game(config_dir())


@cache
def _game(root: Path) -> GameDef:
    return load_yaml(root / "game.yaml", GameDef)


@overload
def load_world(league: Literal["ncaa"] = "ncaa") -> WorldDefs: ...
@overload
def load_world(league: Literal["nfl"]) -> NflWorldDefs: ...
def load_world(league: Literal["ncaa", "nfl"] = "ncaa") -> WorldDefs | NflWorldDefs:
    """College football's world (the default): data/config/world/: conferences.yaml (with the
    season), teams_fbs.yaml, teams_fcs.yaml and roster.yaml, validated together (every team's
    conference exists, member counts match, keys and EA ids don't repeat). Or the NFL's
    (``"nfl"``): data/config/leagues/nfl/teams.yaml and roster.yaml. Read once per config
    folder."""
    if league == "nfl":
        return _nfl_world(config_dir())
    return _world(config_dir())


def load_nfl_generation() -> NflGenerationDef:
    """data/config/leagues/nfl/generation.yaml: how pros are generated (world/nfl.py)."""
    return _nfl_generation(config_dir())


def load_nfl_colleges() -> dict[str, tuple[str, ...]]:
    """data/config/leagues/nfl/colleges.yaml: Madden's spellings of colleges, by world team key
    (world/nfl.py)."""
    return _nfl_colleges(config_dir())


@cache
def _nfl_colleges(root: Path) -> dict[str, tuple[str, ...]]:
    path = root / NFL_FOLDER / "colleges.yaml"
    if not path.exists():
        return {}
    return load_yaml(path, NflColleges).root


@cache
def _nfl_world(root: Path) -> NflWorldDefs:
    folder = root / NFL_FOLDER
    teams = _read(folder / "teams.yaml")
    if not isinstance(teams, dict):
        raise DefinitionError(f"{folder / 'teams.yaml'}: must be a mapping")
    try:
        return NflWorldDefs.model_validate({**teams, "roster": _read(folder / "roster.yaml")})
    except ValidationError as exc:
        raise DefinitionError(f"{folder}: {exc}") from exc


@cache
def _nfl_generation(root: Path) -> NflGenerationDef:
    return load_yaml(root / NFL_FOLDER / "generation.yaml", NflGenerationDef)


@cache
def _world(root: Path) -> WorldDefs:
    folder = root / "world"
    conferences = _read(folder / "conferences.yaml")
    fbs = _read(folder / "teams_fbs.yaml")
    fcs = _read(folder / "teams_fcs.yaml")
    roster = _read(folder / "roster.yaml")
    if not all(isinstance(doc, dict) for doc in (conferences, fbs, fcs)):
        raise DefinitionError(f"{folder}: conferences and teams files must be mappings")
    assert isinstance(conferences, dict) and isinstance(fbs, dict) and isinstance(fcs, dict)
    try:
        return WorldDefs.model_validate({
            "season": conferences.get("season"),
            "conferences": conferences.get("conferences"),
            "fbs": fbs.get("teams"),
            "fcs": fcs.get("teams"),
            "roster": roster,
        })
    except ValidationError as exc:
        raise DefinitionError(f"{folder}: {exc}") from exc
