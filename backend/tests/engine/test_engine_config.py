"""The football definitions (data/config/football/): they load and compile, every reference
between files is checked, and the game plan changes what is called (never how well)."""

import shutil
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from cfbcoach.core.paths import config_dir
from cfbcoach.defs.loader import DefinitionError
from cfbcoach.engine import GamePlan, GameSetup
from cfbcoach.engine.config import _football, load_football
from cfbcoach.engine.game import Game


def test_the_definitions_load() -> None:
    fb = load_football()
    assert set(fb.offense_books) == {"spread-rpo", "pro-style", "air-raid", "power-i"}
    assert set(fb.defense_books) == {"4-3", "3-4", "4-2-5", "3-3-5-tite"}
    for book in fb.offense_books.values():
        for play, _ in book.plays:
            formations, _ = book.play_formations[play.index]
            assert formations and all(play.fits(f) for f in formations)
    assert fb.tuning.pass_.separation.base[0] > fb.tuning.pass_.separation.base[2]


def _copy(tmp_path: Path) -> Path:
    root = tmp_path / "config"
    shutil.copytree(config_dir(), root)
    return root


def test_a_playbook_naming_an_unknown_play_is_refused(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    path = root / "football" / "playbooks" / "offense" / "air-raid.yaml"
    book = yaml.safe_load(path.read_text())
    book["plays"]["philly-special"] = 3
    path.write_text(yaml.safe_dump(book))
    with pytest.raises(DefinitionError, match="unknown play philly-special"):
        _football(root)


def test_a_play_no_formation_can_run_is_refused(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    path = root / "football" / "playbooks" / "offense" / "air-raid.yaml"
    book = yaml.safe_load(path.read_text())
    book["plays"]["iso"] = 3  # an I-formation run in a four-wide shotgun book
    path.write_text(yaml.safe_dump(book))
    with pytest.raises(DefinitionError, match="no formation can run iso"):
        _football(root)


def test_a_missing_tuning_knob_is_refused(tmp_path: Path) -> None:
    root = _copy(tmp_path)
    path = root / "football" / "tuning.yaml"
    tuning = yaml.safe_load(path.read_text())
    del tuning["run"]["gain"]
    path.write_text(yaml.safe_dump(tuning))
    with pytest.raises(DefinitionError, match="run.gain"):
        _football(root)


def test_the_game_plan_changes_the_calls(make_setup: Callable[..., GameSetup]) -> None:
    """Sliders change choices: a run-heavy plan calls more runs than a pass-heavy one."""
    base = make_setup("ohio-state", "michigan", seed=17)

    def runs(run_pass: int) -> float:
        home = replace(base.home, plan=GamePlan(run_pass=run_pass))
        tags: Counter[str] = Counter()
        for seed in range(4):
            game = Game(replace(base, home=home, seed=seed))
            game.run()
            tags.update("run" if p.kind in ("run", "kneel") else "pass"
                        for p in game.log if p.offense == 0 and p.kind in
                        ("run", "pass", "sack", "scramble", "kneel"))
        return tags["run"] / max(1, sum(tags.values()))

    assert runs(10) > runs(90) + 0.15
