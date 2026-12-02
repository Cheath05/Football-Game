# Adapted from footsim backend/src/footsim/defs/loader.py @124b08b
"""Loads the game's definition files (data/config), each validated by its Pydantic model, so a
broken file fails loudly with its name instead of mid-season."""

from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ValidationError

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.game import GameDef
from cfbcoach.defs.world import WorldDefs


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


def load_world() -> WorldDefs:
    """data/config/world/: conferences.yaml (with the season), teams_fbs.yaml, teams_fcs.yaml and
    roster.yaml, validated together (every team's conference exists, member counts match, keys
    and EA ids don't repeat). Read once per config folder."""
    return _world(config_dir())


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
