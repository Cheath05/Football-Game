"""The head coaches' game management (engine/coordinator.py, coordinators.yaml): playing for the
last kick, spikes, icing the kicker, the end of the 1st half, 4th downs and onside kicks when
trailing late. Each test sets a game up in the spot it checks."""

from collections.abc import Callable

from cfbcoach.engine import GameSetup
from cfbcoach.engine.config import load_football
from cfbcoach.engine.coordinator import (
    CLOCK_HURRY,
    CLOCK_PROTECT,
    clock_mode,
    fourth_down,
    kneel,
    onside,
    resolve_plan,
    spike,
)
from cfbcoach.engine.game import Game
from cfbcoach.engine.state import KICKOFF, ON_SNAP, READY, RUNNING, SCRIMMAGE

Make = Callable[..., GameSetup]


def _game(make_setup: Make, period: int, clock: float, yardline: int, score: tuple[int, int],
          down: int = 1, distance: int = 10, mode: int = RUNNING) -> Game:
    g = Game(make_setup("ohio-state", "michigan", seed=5))
    st = g.state
    st.phase = SCRIMMAGE
    st.period = period
    st.periods = [[0] * period, [0] * period]
    st.two_minute = True
    st.clock = clock
    st.offense = 0
    st.yardline = yardline
    st.down, st.distance = down, distance
    st.score = list(score)
    st.clock_mode = mode
    return g


def test_tied_late_in_range_it_runs_the_clock_down_and_kicks(make_setup: Make) -> None:
    g = _game(make_setup, 4, 30.0, 85, (17, 17))
    st = g.state
    assert st.kick_from[0] <= 85
    assert clock_mode(st, 0, g.fb) == CLOCK_PROTECT
    g.snap()
    kinds = [p.kind for p in g.log]
    assert "timeout" in kinds and "fg" in kinds, kinds
    timeout = next(p for p in g.log if p.kind == "timeout")
    assert timeout.text.startswith(f"Timeout {g.setup.home.school}")
    kick = next(p for p in g.log if p.kind == "fg")
    assert kick.clock is not None and kick.clock <= g.fb.coord.clock.kick_leave + 0.01


def test_a_kick_to_tie_or_win_gets_iced(make_setup: Make) -> None:
    g = _game(make_setup, 4, 20.0, 85, (17, 17), down=4, distance=6, mode=ON_SNAP)
    g.snap()
    texts = [p.text for p in g.log]
    assert any(t.startswith(f"Timeout {g.setup.away.school}") for t in texts), texts
    assert "fg" in [p.kind for p in g.log]


def test_no_timeouts_and_the_clock_running_it_spikes(make_setup: Make) -> None:
    g = _game(make_setup, 4, 40.0, 55, (17, 21))
    st = g.state
    st.timeouts = [0, 3]
    assert clock_mode(st, 0, g.fb) == CLOCK_HURRY and spike(g.fb, st)
    p = g.snap()
    assert p.kind == "spike"
    assert p.clock is not None and p.clock >= 40.0 - g.fb.coord.tempo.spike - 0.01
    # after a first down (the clock restarts on the ready-for-play) it saves its last timeout
    g2 = _game(make_setup, 4, 40.0, 55, (17, 21), mode=READY)
    g2.state.timeouts = [1, 3]
    assert spike(g2.fb, g2.state)
    g2.state.timeouts = [2, 3]
    assert not spike(g2.fb, g2.state)


def test_a_hurrying_offense_gets_the_snap_off(make_setup: Make) -> None:
    g = _game(make_setup, 4, 12.0, 40, (17, 21), down=3)
    g.state.timeouts = [0, 0]
    p = g.snap()
    assert p.kind in ("pass", "sack", "scramble", "run", "penalty")  # a snap, not 0:00
    assert p.clock is not None and p.clock >= 1.0


def test_backed_up_at_the_end_of_the_1st_half_it_kneels(make_setup: Make) -> None:
    g = _game(make_setup, 2, 25.0, 15, (7, 10), mode=ON_SNAP)
    g.state.timeouts = [0, 3]
    assert clock_mode(g.state, 0, g.fb) == CLOCK_PROTECT and kneel(g.fb, g.state)
    # with the field in reach and timeouts, the two-minute drill instead
    g2 = _game(make_setup, 2, 100.0, 40, (7, 10))
    assert clock_mode(g2.state, 0, g2.fb) == CLOCK_HURRY and not kneel(g2.fb, g2.state)


def test_down_two_scores_late_it_goes_for_it(make_setup: Make) -> None:
    fb = load_football()
    g = _game(make_setup, 4, 200.0, 35, (14, 28), down=4, distance=8)
    plan = resolve_plan(fb, g.setup.home)
    assert all(fourth_down(fb, g.state, plan, 0.0, u) == "go" for u in (0.01, 0.5, 0.99))
    # down 10 with time left and the kick in range: kick it and make it one score
    g2 = _game(make_setup, 4, 200.0, 80, (18, 28), down=4, distance=8)
    assert fourth_down(fb, g2.state, plan, 0.9, 0.99) == "fg"


def test_onside_kicks_late_unless_one_score_with_timeouts(make_setup: Make) -> None:
    fb = load_football()
    g = _game(make_setup, 4, 130.0, 35, (21, 24))
    st = g.state
    st.phase = KICKOFF
    assert onside(fb, st, 0.99) == (False, False)  # down 3 with 3 timeouts: kick deep
    st.timeouts = [1, 3]
    assert onside(fb, st, 0.99) == (True, False)
    st.timeouts, st.clock = [3, 3], 80.0
    assert onside(fb, st, 0.99) == (True, False)
    st.score, st.clock = [14, 24], 130.0  # two scores down: onside
    assert onside(fb, st, 0.99) == (True, False)
