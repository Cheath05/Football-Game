"""The play clock the user uses (docs/ENGINE.md, "Commands"; LIVE.md, "Clocks"): a call made in
real time snaps when the user called it (never before the offense can line up), a timeout stops
the clock where it was called, letting the clock run out is a delay of game, and a game with such
commands plays again the same; looking at the play clock's plan changes nothing."""

from typing import Any

import pytest
from conftest import MakeSetup

from cfbcoach.engine import Game
from cfbcoach.engine.report import clock_text
from cfbcoach.engine.state import SCRIMMAGE


def _to_running(game: Game) -> dict[str, Any]:
    """Snap until the clock runs before a regular down early in a half."""
    while True:
        plan = game.play_clock_plan()
        if plan is not None and plan["mode"] == "running" and plan["seconds"] > 300 \
                and game.state.down < 4:
            return plan
        game.snap()


def test_looking_at_the_play_clock_changes_nothing(make_setup: MakeSetup) -> None:
    plain = Game(make_setup("ohio-state", "michigan", seed=11)).run().to_json()
    game = Game(make_setup("ohio-state", "michigan", seed=11))
    while not game.done:
        game.play_clock_plan()
        game.next_decision()
        game.snap()
    assert game.report().to_json() == plain


def test_the_snap_comes_when_the_user_calls_it(make_setup: MakeSetup) -> None:
    game = Game(make_setup("georgia", "kent-state", seed=3))
    plan = _to_running(game)
    assert plan["play_clock"] == 40 and 3.0 <= plan["min_used"] < plan["used"] <= 39.0
    before = game.state.clock
    game.apply({"type": "clock", "used": 31.5, "delay": False})
    play = game.snap()
    assert game.last_used == 31.5
    assert play.clock == pytest.approx(before - 31.5)
    # too quick to line up: it snaps when the offense is ready
    plan = _to_running(game)
    game.apply({"type": "clock", "used": 0.5, "delay": False})
    game.snap()
    assert game.last_used == plan["min_used"]


def test_a_timeout_stops_the_clock_where_it_was_called(make_setup: MakeSetup) -> None:
    game = Game(make_setup("georgia", "kent-state", seed=4))
    _to_running(game)
    before = game.state.clock
    side = "home" if game.state.offense == 0 else "away"
    left = game.state.timeouts[game.state.offense]
    game.apply({"type": "timeout", "team": side, "used": 12.0})
    game.apply({"type": "clock", "used": 30.0, "delay": False})  # the clock's stopped now
    logged = len(game.log)
    play = game.snap()
    timeout = game.log[logged]
    assert timeout.kind == "timeout" and clock_text(before - 12.0) in timeout.text
    assert game.state.timeouts[0 if side == "home" else 1] == left - 1
    assert play.clock == pytest.approx(before - 12.0)  # it started again on the snap


def test_letting_the_play_clock_run_out_is_a_delay_of_game(make_setup: MakeSetup) -> None:
    game = Game(make_setup("georgia", "kent-state", seed=5))
    _to_running(game)
    before, line, down = game.state.clock, game.state.yardline, game.state.down
    game.apply({"type": "clock", "used": 40.0, "delay": True})
    play = game.snap()
    assert play.kind == "penalty" and "Delay of Game" in play.text
    assert game.state.phase == SCRIMMAGE and game.state.down == down
    assert game.state.yardline == line - 5
    assert play.clock == pytest.approx(before - 40.0)


def test_a_game_called_in_real_time_plays_again(make_setup: MakeSetup) -> None:
    setup = make_setup("michigan", "georgia", seed=8)
    game = Game(setup)
    n = 0
    while not game.done:
        plan = game.play_clock_plan()
        if plan is not None and game.state.offense == 1:
            n += 1
            if n % 7 == 0 and game.state.timeouts[1] > 0 and plan["mode"] == "running":
                game.apply({"type": "timeout", "team": "away", "used": 9.0})
            game.apply({"type": "clock", "used": 5.0 + (n * 3.7) % 34.0, "delay": n % 23 == 0})
        game.snap()
    report = game.report().to_json()
    assert report != Game(setup).run().to_json()
    again = Game.replay(setup, game.commands)
    assert again.report().to_json() == report
    assert any(p.kind == "penalty" and "Delay of Game" in p.text for p in game.log)
