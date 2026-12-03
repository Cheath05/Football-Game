"""NCAA rules (engine/rules.py, rules.yaml): the clock, kicks and scoring, tries, overtime and
penalty enforcement. Most tests set the game up in the spot they check and step it from there."""

from collections.abc import Callable

from cfbcoach.engine import GameSetup, rules
from cfbcoach.engine import penalties as pen
from cfbcoach.engine.config import Penalty, PenaltyDef, load_football
from cfbcoach.engine.game import Game
from cfbcoach.engine.resolve_special import kickoff, punt
from cfbcoach.engine.state import END, KICKOFF, ON_SNAP, READY, RUNNING, SCRIMMAGE, TRY, Result

Make = Callable[..., GameSetup]


def _game(make_setup: Make, seed: int = 3) -> Game:
    return Game(make_setup("ohio-state", "michigan", seed=seed))


def _scrimmage(g: Game, period: int, clock: float, offense: int = 0, yardline: int = 40) -> None:
    st = g.state
    st.phase = SCRIMMAGE
    st.period = period
    st.periods = [[0] * period, [0] * period]
    st.clock = clock
    st.offense = offense
    st.yardline = yardline
    st.down, st.distance = 1, 10


# --- The clock --------------------------------------------------------------------------------


def test_a_first_down_stops_the_clock_only_in_the_last_two_minutes(make_setup: Make) -> None:
    g = _game(make_setup)
    st = g.state
    run = Result("run")
    run.yards = 12
    _scrimmage(g, 4, 300.0)
    rules.after_play_clock(g, run, first_down=True)
    assert st.clock_mode == RUNNING
    _scrimmage(g, 2, 100.0)
    rules.after_play_clock(g, run, first_down=True)
    assert st.clock_mode == READY  # stopped to move the chains, restarts on the ready
    rules.after_play_clock(g, run, first_down=False)
    assert st.clock_mode == RUNNING


def test_out_of_bounds_and_incompletions_stop_the_clock(make_setup: Make) -> None:
    g = _game(make_setup)
    st = g.state
    out = Result("run")
    out.oob = True
    _scrimmage(g, 3, 400.0)
    rules.after_play_clock(g, out, first_down=False)
    assert st.clock_mode == READY
    _scrimmage(g, 4, 90.0)
    rules.after_play_clock(g, out, first_down=False)
    assert st.clock_mode == ON_SNAP  # in the last 2:00, until the snap
    rules.after_play_clock(g, Result("pass"), first_down=False)  # incomplete
    assert st.clock_mode == ON_SNAP


def test_the_two_minute_timeout_between_plays(make_setup: Make) -> None:
    g = _game(make_setup)
    st = g.state
    _scrimmage(g, 2, 130.0)
    st.clock_mode = RUNNING
    assert not rules.run_clock(g, 30.0, 0, between=True)
    assert st.clock == 120.0 and st.two_minute and st.clock_mode == ON_SNAP
    assert (g.log[-1].kind, g.log[-1].text) == ("timeout", "Two-minute timeout")
    entries = len(g.log)
    rules.run_clock(g, 30.0, 0, between=True)  # only once a half
    assert st.clock == 90.0 and len(g.log) == entries


def test_the_two_minute_timeout_during_a_play(make_setup: Make) -> None:
    g = _game(make_setup)
    st = g.state
    _scrimmage(g, 4, 125.0)
    rules.run_clock(g, 10.0, 0, between=False)
    assert st.clock == 115.0 and g.two_minute_due
    rules.after_play_clock(g, Result("run"), first_down=False)
    assert st.clock_mode == ON_SNAP and g.log[-1].text == "Two-minute timeout"


def test_the_clock_running_out_ends_the_quarter_and_the_half(make_setup: Make) -> None:
    g = _game(make_setup)
    st = g.state
    _scrimmage(g, 1, 0.0, offense=1, yardline=33)
    st.down, st.distance = 3, 4
    rules.end_period(g)
    assert (st.period, st.clock, st.offense, st.yardline, st.down) == (2, 900.0, 1, 33, 3)
    st.clock = 0.0
    st.timeouts = [0, 1]
    rules.end_period(g)  # halftime: the team that received first kicks off
    assert st.period == 3 and st.phase == KICKOFF
    assert st.offense == 1 - st.first_half_kicker and st.timeouts == [3, 3]
    assert [e.kind for e in g.log[-2:]] == ["period_end", "period_end"]


def test_a_game_runs_four_quarters_of_clock(make_setup: Make) -> None:
    g = _game(make_setup, seed=8)
    report = g.run()
    assert len(report.periods[0]) >= 4
    ends = [p.text for p in g.log if p.kind == "period_end"]
    assert ends[:3] == ["End of 1st Quarter", "End of 2nd Quarter", "End of 3rd Quarter"]
    assert all(p.clock is None or 0 <= p.clock <= 900 for p in g.log)


# --- Kicks and scoring -------------------------------------------------------------------------


def test_touchbacks_and_fair_catches_inside_the_25_go_to_the_25(make_setup: Make) -> None:
    g = _game(make_setup)
    seen = set()
    for _ in range(400):
        k = kickoff(g, g.rosters[0], g.rosters[1], 35, onside=False, surprise=False)
        if k.touchback or k.fair_catch:
            assert k.spot == 25
            seen.add("touchback" if k.touchback else "fair catch")
        elif not k.oob and not k.td:
            seen.add("return")
            assert 1 <= k.spot < 100
    assert seen == {"touchback", "fair catch", "return"}


def test_a_punt_touchback_goes_to_the_20(make_setup: Make) -> None:
    g = _game(make_setup)
    touchbacks = 0
    for _ in range(300):
        k = punt(g, g.rosters[0], g.rosters[1], 60)  # from the opponent's 40
        if k.touchback:
            touchbacks += 1
            assert k.spot == 20
    assert touchbacks > 0


def test_a_safety_scores_two_and_the_team_scored_on_free_kicks_from_its_20(
        make_setup: Make) -> None:
    g = _game(make_setup)
    st = g.state
    _scrimmage(g, 2, 500.0, offense=0, yardline=2)
    rules.safety(g, 0, "Safety")
    assert st.score == [0, 2] and g.scoring[-1].kind == "SAFETY" and g.scoring[-1].team == 1
    assert (st.phase, st.offense, st.yardline, st.free_kick) == (KICKOFF, 0, 20, True)
    p = g.snap()
    assert p.kind == "kickoff" and p.yardline == 20 and p.offense == 0 and p.drive is None
    assert not st.free_kick


def test_an_extra_point_after_a_touchdown(make_setup: Make) -> None:
    g = _game(make_setup)
    st = g.state
    _scrimmage(g, 1, 600.0, offense=0, yardline=90)
    rules.touchdown(g, 0, "Test Back 10 yd run")
    assert st.phase == TRY and st.yardline == 97 and st.score == [6, 0]
    g.apply({"type": "try", "choice": "kick"})
    p = g.snap()
    assert p.kind == "xp" and p.down is None and p.offense == 0
    assert st.score[0] in (6, 7) and st.phase == KICKOFF and st.offense == 0
    assert g.scoring[-1].text.startswith("Test Back 10 yd run (")


def test_a_two_point_try(make_setup: Make) -> None:
    g = _game(make_setup)
    st = g.state
    _scrimmage(g, 3, 600.0, offense=1, yardline=95)
    rules.touchdown(g, 1, "Test Back 5 yd run")
    g.apply({"type": "try", "choice": "two"})
    p = g.snap()
    assert p.kind == "two_point" and "two_point" in p.tags
    assert g.tallies[1].two_att == 1 and st.score[1] in (6, 8)
    assert ("score" in p.tags) == (st.score[1] == 8)


def test_a_try_isnt_in_the_drive_but_belongs_to_it(make_setup: Make) -> None:
    g = _game(make_setup, seed=21)
    g.run()
    drives = {d.n: d for d in g.drives}
    for p in g.log:
        if p.kind == "kickoff":
            assert p.drive is None
        if p.kind in ("xp", "two_point") and p.drive is not None:
            assert drives[p.drive].result == "TD"
            assert drives[p.drive].team == p.offense


# --- Overtime ---------------------------------------------------------------------------------


def _tied_at_the_end(g: Game) -> None:
    st = g.state
    _scrimmage(g, 4, 0.0, offense=0, yardline=40)
    st.score = [24, 24]
    st.periods = [[7, 7, 3, 7], [3, 7, 7, 7]]


def test_overtime_starts_from_the_25(make_setup: Make) -> None:
    g = _game(make_setup)
    st = g.state
    _tied_at_the_end(g)
    rules.end_period(g)
    assert (st.ot, st.period, st.phase, st.yardline, st.down) == (1, 5, SCRIMMAGE, 75, 1)
    assert st.offense == st.ot_order[0] and st.ot_turn == 0
    assert st.timeouts == [1, 1] and len(st.periods[0]) == 5


def test_overtime_order_alternates_and_two_point_tries_from_the_2nd(make_setup: Make) -> None:
    g = _game(make_setup)
    st = g.state
    _tied_at_the_end(g)
    rules.end_period(g)
    first, second = st.ot_order
    rules.ot_next(g)  # the first possession ends without a score
    assert st.ot_turn == 1 and st.offense == second
    rules.ot_next(g)  # so does the second: still tied, on to the 2nd overtime
    assert (st.ot, st.period) == (2, 6) and st.ot_order == (second, first)
    assert st.offense == second and st.phase == SCRIMMAGE and st.yardline == 75
    rules.touchdown(g, second, "Test 25 yd run")
    assert g.try_two_only
    g.apply({"type": "try", "choice": "kick"})  # not allowed now: it's a 2-point try
    assert g.snap().kind == "two_point"


def test_from_the_3rd_overtime_teams_alternate_two_point_plays(make_setup: Make) -> None:
    g = _game(make_setup)
    st = g.state
    _tied_at_the_end(g)
    rules.end_period(g)
    for _ in range(4):  # two scoreless periods
        rules.ot_next(g)
    assert st.ot == 3 and st.phase == TRY and st.yardline == 97 and g.ot_two
    order = st.ot_order
    p = g.snap()
    assert p.kind == "two_point" and p.offense == order[0]
    if st.phase != END:
        assert st.offense == order[1] and st.phase == TRY
        assert g.snap().offense == order[1]
    good = [s for s in g.scoring if s.kind == "TWO_PT"]
    assert all(s.clock is None and s.period == 7 for s in good)


def test_overtime_always_ends_with_a_winner(make_setup: Make) -> None:
    for seed in range(12):
        g = _game(make_setup, seed=100 + seed)
        _tied_at_the_end(g)
        rules.end_period(g)
        report = g.run()
        assert report.score[0] != report.score[1]
        assert report.overtimes >= 1
        assert len(report.periods[0]) == 4 + report.overtimes
        assert sum(report.periods[0]) == report.score[0]


# --- Penalties ---------------------------------------------------------------------------------


def _penalty(yards: int, **kw: object) -> Penalty:
    d = PenaltyDef(key="test", name="Test", side="defense", when="live", rate=0.0, yards=yards,
                   who=("CB",), **kw)  # type: ignore[arg-type]
    return Penalty(d, 0, 1.0)


def test_half_the_distance_to_the_goal(make_setup: Make) -> None:
    g = _game(make_setup)
    man = g.rosters[0].men[0]
    hold = pen.Foul(_penalty(15), True, man)  # on the offense at its own 6
    pen.enforce(hold, 6, 1, 10)
    assert (hold.yards, hold.new_yardline, hold.new_down, hold.new_distance) == (-3, 3, 1, 13)
    mask = pen.Foul(_penalty(15, first_down=True), False, man)  # on the defense at its 6
    pen.enforce(mask, 94, 2, 6)
    assert (mask.yards, mask.new_yardline, mask.new_down, mask.new_distance) == (3, 97, 1, 3)


def test_enforcement_and_first_downs(make_setup: Make) -> None:
    g = _game(make_setup)
    man = g.rosters[0].men[0]
    offside = pen.Foul(_penalty(5), False, man)  # 3rd and 3: the 5 yards make the line to gain
    pen.enforce(offside, 50, 3, 3)
    assert (offside.new_yardline, offside.new_down, offside.new_distance) == (55, 1, 10)
    short = pen.Foul(_penalty(5), False, man)  # 3rd and 8: replay the down, 3 to go
    pen.enforce(short, 50, 3, 8)
    assert (short.new_yardline, short.new_down, short.new_distance) == (55, 3, 3)
    holding = pen.Foul(_penalty(10), True, man)
    pen.enforce(holding, 30, 2, 5)
    assert (holding.new_yardline, holding.new_down, holding.new_distance) == (20, 2, 15)
    grounding = pen.Foul(_penalty(5, loss_of_down=True), True, man)
    pen.enforce(grounding, 40, 4, 6)
    assert grounding.turnover


def test_pass_interference_is_a_spot_foul_with_a_first_down(make_setup: Make) -> None:
    g = _game(make_setup)
    man = g.rosters[1].men[0]
    dpi = _penalty(15, spot=True, first_down=True)
    near = pen.Foul(dpi, False, man)
    pen.enforce(near, 40, 3, 10, spot_yards=8)
    assert (near.yards, near.new_down) == (8, 1)
    far = pen.Foul(dpi, False, man)
    pen.enforce(far, 40, 3, 10, spot_yards=30)
    assert far.yards == 15
    end_zone = pen.Foul(dpi, False, man)  # in the end zone: first and goal at the 2
    pen.enforce(end_zone, 88, 2, 10, spot_yards=20)
    assert end_zone.new_yardline == 98 and end_zone.new_distance == 2


def test_penalties_are_taken_or_declined_by_expected_points(make_setup: Make) -> None:
    fb = load_football()
    g = _game(make_setup)
    man = g.rosters[0].men[0]
    holding = pen.Foul(_penalty(10), True, man)
    pen.enforce(holding, 30, 1, 10)
    after_long_gain = pen.expected_points(fb, 55, 1, 10)
    assert pen.accept(fb, holding, after_long_gain)  # the defense takes the yards back
    after_sack = pen.expected_points(fb, 22, 2, 18)
    assert not pen.accept(fb, holding, after_sack)  # the sack is worse for the offense
    offside = pen.Foul(_penalty(5), False, man)
    pen.enforce(offside, 30, 1, 10)
    touchdown = fb.coord.expected_points.touchdown
    assert not pen.accept(fb, offside, touchdown)  # the offense keeps its touchdown
