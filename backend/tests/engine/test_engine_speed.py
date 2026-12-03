"""A loose speed guard: the target is 5 ms a game on the Mac (`cfbcoach bench`); this only
catches something going badly wrong, so it never flakes on a busy machine."""

import time
from collections.abc import Callable

from cfbcoach.engine import GameSetup
from cfbcoach.engine.game import Game

LIMIT_MS = 40.0


def test_a_game_takes_well_under_40_ms(make_setup: Callable[..., GameSetup]) -> None:
    setups = [make_setup("ohio-state", "michigan", seed=s) for s in range(8)]
    Game(setups[0]).run()  # the definitions and composites load once
    start = time.perf_counter()
    for setup in setups:
        Game(setup).run()
    per_game = 1000 * (time.perf_counter() - start) / len(setups)
    assert per_game < LIMIT_MS, f"{per_game:.1f} ms a game"
