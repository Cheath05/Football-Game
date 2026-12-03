"""Determinism: the same seed and setup give the same game, to the last character of its report;
other seeds give other games. And golden values: one fixed game on the generated world, its
score and a hash of its play log, so any change in how games play shows up here.

After an intended change to how games play (tuning, rules, play calling), refresh the golden
values with one command, from backend/:

    CFBCOACH_REFRESH_GOLDEN=1 .venv/bin/pytest tests/engine/test_engine_determinism.py

and commit engine_golden.json with the change.
"""

import hashlib
import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from cfbcoach.engine import GameSetup, play_game
from cfbcoach.engine.game import Game

GOLDEN = Path(__file__).with_name("engine_golden.json")
GOLDEN_GAME = {"home": "ohio-state", "away": "michigan", "seed": 20261128}


def _hash(report: dict[str, Any]) -> str:
    plays = json.dumps(report["plays"], sort_keys=True, separators=(",", ":"))
    return hashlib.blake2b(plays.encode(), digest_size=12).hexdigest()


def test_the_same_seed_gives_the_same_game(make_setup: Callable[..., GameSetup]) -> None:
    first = play_game(make_setup("ohio-state", "michigan", seed=5)).to_json()
    second = play_game(make_setup("ohio-state", "michigan", seed=5)).to_json()
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def test_other_seeds_give_other_games(make_setup: Callable[..., GameSetup]) -> None:
    hashes = {_hash(play_game(make_setup("georgia", "kent-state", seed=s)).to_json())
              for s in range(4)}
    assert len(hashes) == 4


def test_the_game_key_names_the_streams(make_setup: Callable[..., GameSetup]) -> None:
    """Two games with the same seed but different keys are different games."""
    setup = make_setup("ohio-state", "michigan", seed=5)
    other = GameSetup(setup.home, setup.away, "another-key", setup.seed, season=2026)
    assert _hash(play_game(setup).to_json()) != _hash(play_game(other).to_json())


def test_golden_game(make_setup: Callable[..., GameSetup]) -> None:
    game = Game(make_setup(GOLDEN_GAME["home"], GOLDEN_GAME["away"], seed=GOLDEN_GAME["seed"]))
    report = game.run().to_json()
    found = {**GOLDEN_GAME, "score": [report["home"]["score"], report["away"]["score"]],
             "overtimes": report["overtimes"], "plays": len(report["plays"]),
             "plays_hash": _hash(report)}
    if os.environ.get("CFBCOACH_REFRESH_GOLDEN"):
        GOLDEN.write_text(json.dumps(found, indent=2) + "\n", encoding="utf-8")
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert found == expected, (
        "the golden game changed: if that's intended, refresh it with "
        "CFBCOACH_REFRESH_GOLDEN=1 .venv/bin/pytest tests/engine/test_engine_determinism.py")
