# Adapted from footsim backend/src/footsim/defs/loader.py @124b08b
"""Loads the game's definition files (data/config), each validated by its Pydantic model, so a
broken file fails loudly with its name instead of mid-season."""

from functools import cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ValidationError

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.game import GameDef


class DefinitionError(Exception):
    pass


def load_yaml[M: BaseModel](path: Path, model: type[M]) -> M:
    """One YAML file, validated as ``model``. Errors name the file."""
    try:
        with path.open(encoding="utf-8") as fh:
            raw = yaml.safe_load(fh)
        return model.model_validate(raw)
    except (yaml.YAMLError, ValidationError) as exc:
        raise DefinitionError(f"{path}: {exc}") from exc


def load_game() -> GameDef:
    """data/config/game.yaml, read once per config folder."""
    return _game(config_dir())


@cache
def _game(root: Path) -> GameDef:
    return load_yaml(root / "game.yaml", GameDef)
