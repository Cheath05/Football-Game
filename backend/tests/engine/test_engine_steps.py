"""The steppable game (engine/game.py): ``next_decision()`` costs no draws, ``apply(command)``
overrides the next snap, ``snap()`` and ``run()`` agree, and replaying the command log gives
the same game."""

import json
from collections.abc import Callable
from typing import Any

import pytest

from cfbcoach.engine import GameSetup
from cfbcoach.engine.config import load_football
from cfbcoach.engine.game import Game
from cfbcoach.engine.state import RUNNING, SCRIMMAGE

Make = Callable[..., GameSetup]


def _same(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def _to_scrimmage(g: Game, down_below: int = 4) -> None:
    """Step until the next snap is a down from scrimmage before ``down_below``."""
    while not (g.state.phase == SCRIMMAGE and g.state.down < down_below):
        g.snap()


def test_run_equals_stepping_and_asking(make_setup: Make) -> None:
    setup = make_setup("georgia", "ohio-state", seed=12)
    whole = Game(setup).run().to_json()
    g = Game(setup)
    while not g.done:
        decision = g.next_decision()
        assert decision["snap"] == g.snaps
        g.next_decision()  # asking twice changes nothing either
        g.snap()
    assert _same(g.report().to_json(), whole)


def test_next_decision_says_what_is_decided(make_setup: Make) -> None:
    fb = load_football()
    g = Game(make_setup("ohio-state", "michigan", seed=2))
    first = g.next_decision()
    assert first["kind"] == "kickoff" and first["suggested"]["choice"] in ("deep", "onside")
    g.snap()
    d = g.next_decision()
    assert d["kind"] in ("play", "fourth") and d["down"] == g.state.down
    offense, defense = d["offense"], d["defense"]
    assert offense["suggested"]["play"] in fb.play
    assert offense["suggested"]["formation"] in fb.formation
    assert 1 <= len(offense["top"]) <= 3
    assert all(t["play"] != offense["suggested"]["play"] for t in offense["top"])
    assert defense["suggested"]["front"] in fb.front
    assert defense["suggested"]["coverage"] in fb.coverage
    assert defense["suggested"]["blitz"] in fb.blitz
    assert len(defense["top"]) <= 3


def test_an_offensive_call_takes_effect(make_setup: Make) -> None:
    g = Game(make_setup("ohio-state", "michigan", seed=4))
    _to_scrimmage(g)
    g.apply({"type": "offense", "play": "rb-screen"})
    play = g.snap()
    assert play.call is not None and play.call[1] == "RB Screen"


def test_a_defensive_call_takes_effect(make_setup: Make) -> None:
    g = Game(make_setup("ohio-state", "michigan", seed=4))
    _to_scrimmage(g)
    g.apply({"type": "defense", "front": "nickel-4-2-5", "coverage": "cover-0",
             "blitz": "zero"})
    play = g.snap()
    assert play.call is not None and play.call[2:] == ("Nickel 4-2-5", "Cover 0", "Zero Blitz")


def test_a_fourth_down_choice_takes_effect(make_setup: Make) -> None:
    g = Game(make_setup("ohio-state", "michigan", seed=4))
    _to_scrimmage(g)
    st = g.state
    st.down, st.distance, st.yardline = 4, 9, 25  # the AI punts here
    assert g.next_decision()["suggested"]["choice"] == "punt"
    g.apply({"type": "fourth", "choice": "go"})
    play = g.snap()
    assert play.kind not in ("punt", "fg") and play.down == 4


def test_a_timeout_stops_the_clock_before_the_snap(make_setup: Make) -> None:
    g = Game(make_setup("ohio-state", "michigan", seed=4))
    _to_scrimmage(g)
    g.state.clock_mode = RUNNING
    clock = g.state.clock
    g.apply({"type": "timeout", "team": "away"})
    g.snap()
    timeouts = [p for p in g.log if p.kind == "timeout" and p.text.startswith("Timeout")]
    assert timeouts and timeouts[-1].text.startswith("Timeout Michigan")
    assert timeouts[-1].clock == clock  # called before the play clock ran
    assert g.state.timeouts[1] == 2


def test_bad_commands_are_refused(make_setup: Make) -> None:
    g = Game(make_setup("ohio-state", "michigan", seed=4))
    for bad in ({"type": "dance"}, {"type": "offense", "play": "statue-of-liberty"},
                {"type": "offense", "play": "iso", "formation": "gun-empty"},
                {"type": "defense"}, {"type": "defense", "coverage": "cover-9"},
                {"type": "fourth", "choice": "maybe"}, {"type": "timeout", "team": "visitors"}):
        with pytest.raises(ValueError):
            g.apply(bad)
    g.state.timeouts[0] = 0
    with pytest.raises(ValueError):
        g.apply({"type": "timeout", "team": "home"})
    assert g.commands == []


def test_replaying_the_command_log_gives_the_same_game(make_setup: Make) -> None:
    setup = make_setup("michigan", "georgia", seed=31)
    g = Game(setup)
    plan = {3: {"type": "offense", "play": "four-verts"},
            6: {"type": "defense", "coverage": "cover-1", "blitz": "mike"},
            9: {"type": "offense", "play": "power", "formation": "i-form-pro"},
            14: {"type": "kickoff", "choice": "onside"},
            40: {"type": "timeout", "team": "home"}}
    while not g.done:
        command = plan.get(g.snaps)
        if command is not None:
            g.apply(command)
        g.snap()
    assert [n for n, _ in g.commands] == sorted(plan)
    again = Game.replay(setup, g.commands)
    assert _same(again.report().to_json(), g.report().to_json())
    plain = Game(setup).run()
    assert not _same(plain.to_json(), g.report().to_json())  # the commands did something


def test_an_override_keeps_the_call_stream_in_step(make_setup: Make) -> None:
    """The AI draws its call whether or not it's overridden: snap for snap, both games see the
    same call-stream draws."""
    setup = make_setup("ohio-state", "kent-state", seed=9)
    plain, steered = Game(setup), Game(setup)
    draws_plain, draws_steered = [], []
    for n in range(30):
        draws_plain.append(list(plain._uniforms()))
        draws_steered.append(list(steered._uniforms()))
        if n == 3:
            steered.apply({"type": "offense", "play": "hail-mary"})
        plain.snap()
        steered.snap()
    assert draws_plain == draws_steered
