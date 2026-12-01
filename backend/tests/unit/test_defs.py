"""The definition files: data/config/game.yaml loads, and mistakes in a file are refused."""

from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.game import GameDef
from cfbcoach.defs.loader import DefinitionError, load_game, load_yaml


def _game_yaml() -> dict[str, Any]:
    raw: dict[str, Any] = yaml.safe_load((config_dir() / "game.yaml").read_text())
    return raw


def _write(directory: Path, raw: object) -> Path:
    path = directory / "game.yaml"
    path.write_text(yaml.safe_dump(raw))
    return path


def test_game_yaml_loads() -> None:
    game = load_game()
    assert game.name == "CFB Coach"
    assert game.first_season == 2026
    assert game.career_start == date(2026, 7, 1)
    assert game.ratings_source
    assert [m.id for m in game.roadmap] == [f"M{n}" for n in range(10)]
    assert sum(m.status == "current" for m in game.roadmap) <= 1


def test_load_game_reads_the_configured_folder(tmp_path: Path,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _game_yaml()
    raw["name"] = "Another Game"
    _write(tmp_path, raw)
    monkeypatch.setenv("CFBCOACH_CONFIG_DIR", str(tmp_path))
    assert load_game().name == "Another Game"


def test_an_unknown_key_is_refused(tmp_path: Path) -> None:
    raw = _game_yaml()
    raw["nmae"] = "CFB Coach"
    path = _write(tmp_path, raw)
    with pytest.raises(DefinitionError, match="nmae") as refused:
        load_yaml(path, GameDef)
    assert str(path) in str(refused.value)  # the error names the file


def test_an_unknown_key_in_the_roadmap_is_refused(tmp_path: Path) -> None:
    raw = _game_yaml()
    raw["roadmap"][0]["summery"] = "typo"
    with pytest.raises(DefinitionError, match="summery"):
        load_yaml(_write(tmp_path, raw), GameDef)


@pytest.mark.parametrize(("change", "message"), [
    (lambda raw: raw["roadmap"][1].update(status="started"), "status"),
    (lambda raw: raw["roadmap"][1].update(id="M0"), "more than once"),
    (lambda raw: [m.update(status="current") for m in raw["roadmap"][:2]], "only one"),
    (lambda raw: raw.update(career_start="July 1st"), "career_start"),
    (lambda raw: raw.update(name="  "), "name"),
    (lambda raw: raw.pop("ratings_source"), "ratings_source"),
])
def test_mistakes_are_refused(tmp_path: Path, change: Callable[[dict[str, Any]], object],
                              message: str) -> None:
    raw = _game_yaml()
    change(raw)
    with pytest.raises(DefinitionError, match=message):
        load_yaml(_write(tmp_path, raw), GameDef)


def test_broken_yaml_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "game.yaml"
    path.write_text("name: [CFB Coach\n")
    with pytest.raises(DefinitionError, match="game.yaml"):
        load_yaml(path, GameDef)
