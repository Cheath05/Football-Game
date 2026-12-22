"""The NFL's rules in the one snap engine (docs/ENGINE.md, "League rules"): the league override
layer, the clock, tries, the dynamic kickoff, overtime and ties, determinism and an NFL golden
game. The games are between two NFL teams of the generated world (its generated NFL)."""

import hashlib
import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Protocol

import pytest
from sqlalchemy import Engine

from cfbcoach.engine import GameSetup, TeamInput, load_teams, rules
from cfbcoach.engine.config import load_football
from cfbcoach.engine.coordinator import kick_for_it
from cfbcoach.engine.game import Game, composite_spec
from cfbcoach.engine.leagues import football_for, league_of_levels
from cfbcoach.engine.lineup import COMPOSITES
from cfbcoach.engine.load import season_of
from cfbcoach.engine.resolve_special import kickoff
from cfbcoach.engine.state import END, KICKOFF, READY, RUNNING, SCRIMMAGE, TRY, Result
from cfbcoach.live.session import LiveGame
from cfbcoach.season.results import GameResult

NFL = ("kansas-city-chiefs", "buffalo-bills", "philadelphia-eagles", "detroit-lions")
GOLDEN = Path(__file__).with_name("engine_golden_nfl.json")
GOLDEN_GAME = {"home": "kansas-city-chiefs", "away": "buffalo-bills", "seed": 20270117}


class MakeNfl(Protocol):
    def __call__(self, home: str = ..., away: str = ..., seed: int = 1,
                 playoff: bool = False) -> GameSetup:
        ...


@pytest.fixture(scope="module")
def nfl_teams(gen_engine: Engine) -> Iterator[dict[str, TeamInput]]:
    with gen_engine.connect() as c:
        yield load_teams(c, NFL, season=season_of(c))


@pytest.fixture(scope="module")
def make_nfl(nfl_teams: dict[str, TeamInput]) -> MakeNfl:
    def make(home: str = NFL[0], away: str = NFL[1], seed: int = 1,
             playoff: bool = False) -> GameSetup:
        return GameSetup(nfl_teams[home], nfl_teams[away], f"nfl-{away}@{home}", seed,
                         season=2026, playoff=playoff)
    return make


def _scrimmage(g: Game, period: int, clock: float, offense: int = 0, yardline: int = 40) -> None:
    st = g.state
    st.phase = SCRIMMAGE
    st.period = period
    st.periods = [[0] * period, [0] * period]
    st.clock = clock
    st.offense = offense
    st.yardline = yardline
    st.down, st.distance = 1, 10


def _hash(report: dict[str, Any]) -> str:
    plays = json.dumps(report["plays"], sort_keys=True, separators=(",", ":"))
    return hashlib.blake2b(plays.encode(), digest_size=12).hexdigest()


# --- The league layer --------------------------------------------------------------------------


def test_the_nfl_rules_merge_over_college_football() -> None:
    ncaa, nfl = football_for("ncaa"), football_for("nfl")
    assert ncaa is load_football() and nfl is football_for("nfl")  # cached
    assert (ncaa.rules.first_down_stops_late, nfl.rules.first_down_stops_late) == (True, False)
    assert ncaa.rules.overtime.style == "ncaa" and not ncaa.rules.overtime.ties
    assert nfl.rules.overtime.style == "nfl" and nfl.rules.overtime.ties
    assert nfl.rules.overtime.period_seconds == 600 and nfl.rules.overtime.timeouts == 2
    assert (nfl.rules.kick_try_spot, nfl.rules.try_spot) == (85, 98)
    assert ncaa.rules.kick_try_spot is None
    assert ncaa.special.kickoff.style == "ncaa" and nfl.special.kickoff.style == "dynamic"
    assert nfl.rules.two_minute_name == "Two-minute warning"
    # what the NFL leaves alone is college football's
    assert nfl.rules.quarter_seconds == ncaa.rules.quarter_seconds
    assert set(nfl.play) == set(ncaa.play) and set(nfl.offense_books) == set(ncaa.offense_books)


def test_an_unknown_league_is_refused() -> None:
    with pytest.raises(ValueError):
        football_for("cfl")
    with pytest.raises(ValueError):
        load_football("xfl")


def test_the_league_comes_from_the_teams_levels(make_nfl: MakeNfl,
                                                 teams: dict[str, TeamInput]) -> None:
    assert league_of_levels("NFL", "NFL") == "nfl"
    assert league_of_levels("FBS", "FCS") == "ncaa"
    with pytest.raises(ValueError):
        league_of_levels("NFL", "FBS")
    assert Game(make_nfl()).fb is football_for("nfl")
    college = GameSetup(teams["ohio-state"], teams["michigan"], "c", 1, season=2026)
    assert Game(college).fb is football_for("ncaa")
    s = make_nfl()
    forced = GameSetup(s.home, s.away, s.key, s.seed, season=2026, league="ncaa")
    assert Game(forced).fb is football_for("ncaa")
    with pytest.raises(ValueError):
        GameSetup(s.home, s.away, s.key, s.seed, league="cfl")


def test_nfl_ratings_are_moved_onto_the_college_scale(nfl_teams: dict[str, TeamInput]) -> None:
    """Each NFL composite: its distance from the NFL centre stretched, plus the offset (tuning.yaml
    ``ratings``); college football's composites are as they were."""
    ncaa, nfl = composite_spec(football_for("ncaa")), composite_spec(football_for("nfl"))
    assert ncaa.offset is None and nfl.offset is not None
    r = football_for("nfl").tuning.ratings
    k = r.stretch
    player = nfl_teams[NFL[0]].players[0]
    for i, (raw, moved) in enumerate(zip(ncaa.values(player), nfl.values(player), strict=True)):
        name = COMPOSITES[i]
        want = raw + getattr(r.offset, name) + (k - 1.0) * (raw - getattr(r.centre, name))
        assert moved == pytest.approx(want)


def test_the_tying_kick_is_played_for_only_at_the_very_end(make_nfl: MakeNfl,
                                                            teams: dict[str, TeamInput]) -> None:
    """Trailing by 3 in field-goal range: the NFL plays for the tying kick only inside
    ``clock.kick_tie``; college football for its whole kick window. A kick that wins is played
    for in both."""
    nfl = Game(make_nfl())
    college = Game(GameSetup(teams["ohio-state"], teams["michigan"], "c", 1, season=2026))
    window = football_for("nfl").coord.clock.kick_tie
    for g in (nfl, college):
        _scrimmage(g, 4, 90.0, yardline=80)
        g.state.kick_from = [60, 60]
        g.state.score = [17, 20]
    assert not kick_for_it(nfl.fb, nfl.state, 0, 90.0)
    assert kick_for_it(college.fb, college.state, 0, 90.0)
    assert kick_for_it(nfl.fb, nfl.state, 0, float(window))
    nfl.state.score = [19, 20]  # the kick wins
    assert kick_for_it(nfl.fb, nfl.state, 0, 90.0)


def test_an_nfl_try_is_untimed() -> None:
    assert football_for("nfl").coord.two_point.untimed
    assert not football_for("ncaa").coord.two_point.untimed


# --- The clock ---------------------------------------------------------------------------------


def test_a_first_down_doesnt_stop_the_clock(make_nfl: MakeNfl) -> None:
    g = Game(make_nfl())
    _scrimmage(g, 4, 90.0)  # inside the last two minutes: college football would stop it
    g.state.clock_mode = RUNNING
    res = Result("run")
    res.yards = 12
    rules.first_down(g, 52)
    rules.after_play_clock(g, res, first_down=True)
    assert g.state.clock_mode == RUNNING


def test_out_of_bounds_stops_the_clock_only_late_in_a_half(make_nfl: MakeNfl) -> None:
    def mode(period: int, clock: float) -> int:
        g = Game(make_nfl())
        _scrimmage(g, period, clock)
        res = Result("run")
        res.yards, res.oob = 6, True
        rules.after_play_clock(g, res, first_down=False)
        return g.state.clock_mode

    assert mode(1, 400.0) == READY and mode(2, 400.0) == READY  # restarts on the ready
    assert mode(2, 100.0) != READY  # the last 2:00 of the 1st half: stopped till the snap
    assert mode(4, 400.0) == READY
    assert mode(4, 280.0) != READY  # the last 5:00 of the game


def test_the_two_minute_warning(make_nfl: MakeNfl) -> None:
    for period in (2, 4):
        g = Game(make_nfl(seed=period))
        _scrimmage(g, period, 125.0)
        g.state.clock_mode = RUNNING
        while g.state.period == period and g.state.clock > 100 and g.state.phase != END:
            g.snap()
        warnings = [p for p in g.log if p.kind == "timeout" and "warning" in p.text]
        assert [p.text for p in warnings] == ["Two-minute warning"]


def test_the_10_second_runoff(make_nfl: MakeNfl) -> None:
    g = Game(make_nfl())
    _scrimmage(g, 4, 45.0)
    st = g.state
    st.clock_mode = RUNNING
    g._clock_ran = True
    clock = st.clock
    g._foul_runoff(0)
    assert st.clock == clock - 10 and st.clock_mode == READY
    _scrimmage(g, 4, 300.0)  # not inside the last minute: no runoff
    st.clock_mode = RUNNING
    g._foul_runoff(0)
    assert st.clock == 300.0
    _scrimmage(g, 2, 6.0)  # the half can end on it
    st.clock_mode = RUNNING
    g._foul_runoff(0)
    assert st.clock == 0.0


# --- Tries and kickoffs ------------------------------------------------------------------------


def test_a_kicked_try_from_the_15_and_a_2_point_try_from_the_2(make_nfl: MakeNfl) -> None:
    made = tries = 0
    for seed in range(40):
        g = Game(make_nfl(seed=seed))
        _scrimmage(g, 1, 600.0)
        rules.touchdown(g, 0, "Test 20 yd run")
        assert g.state.phase == TRY and g.state.yardline == 98
        g.apply({"type": "try", "choice": "kick"})
        p = g.snap()
        assert p.kind == "xp" and p.yardline == 85
        tries += 1
        made += g.state.score[0] == 7
        g2 = Game(make_nfl(seed=seed))
        _scrimmage(g2, 1, 600.0)
        rules.touchdown(g2, 0, "Test 20 yd run")
        g2.apply({"type": "try", "choice": "two"})
        p = g2.snap()
        assert p.kind == "two_point" and p.yardline == 98
    assert 0.8 <= made / tries < 1.0


def test_the_dynamic_kickoff(make_nfl: MakeNfl) -> None:
    g = Game(make_nfl())
    seen: set[str] = set()
    for aim in (True, False):
        for _ in range(600):
            k = kickoff(g, g.rosters[0], g.rosters[1], 35, onside=False, surprise=False,
                        aim_zone=aim)
            assert not k.fair_catch  # no fair catch
            land = 65 - k.distance  # where it came down, from the receiving goal line
            if k.touchback:
                if k.spot == 35:
                    seen.add("end zone")
                    assert land <= 1
                else:
                    seen.add("rolled in")
                    assert k.spot == 20 and -1 <= land <= 5
            elif k.short or k.oob:
                seen.add("short" if k.short else "out of bounds")
                assert k.spot == 40
                if k.short:
                    assert land >= 19
            elif not k.td and not k.recovered:
                seen.add("returned")
                assert land <= 21 and 1 <= k.spot < 100
    assert seen >= {"end zone", "rolled in", "short", "returned"}


def test_kickoffs_in_a_game_are_mostly_returned(make_nfl: MakeNfl) -> None:
    returned = kicks = 0
    for seed in range(6):
        g = Game(make_nfl(seed=seed))
        g.run()
        for p in g.log:
            if p.kind == "kickoff" and "onside" not in p.tags:
                kicks += 1
                returned += "touchback" not in p.text and "short of" not in p.text \
                    and "out of bounds" not in p.text
    assert 0.55 < returned / kicks < 0.9


def test_an_onside_kick_is_declared(make_nfl: MakeNfl) -> None:
    assert football_for("nfl").coord.onside.surprise == 0.0


# --- Overtime and ties -------------------------------------------------------------------------


def _tied_at_the_end(g: Game) -> None:
    st = g.state
    _scrimmage(g, 4, 0.0)
    st.score = [17, 17]
    st.periods = [[7, 3, 0, 7], [0, 7, 3, 7]]


def test_overtime_is_a_10_minute_period_from_a_kickoff(make_nfl: MakeNfl) -> None:
    g = Game(make_nfl())
    st = g.state
    _tied_at_the_end(g)
    rules.end_period(g)
    assert (st.xt, st.ot, st.period, st.clock, st.phase) == (1, 0, 5, 600.0, KICKOFF)
    assert st.timeouts == [2, 2] and st.xt_had == [False, False]
    assert len(st.periods[0]) == 5
    g2 = Game(make_nfl(playoff=True))
    _tied_at_the_end(g2)
    rules.end_period(g2)
    assert (g2.state.clock, g2.state.timeouts) == (900.0, [3, 3])


def test_a_first_possession_touchdown_doesnt_end_it(make_nfl: MakeNfl) -> None:
    g = Game(make_nfl())
    st = g.state
    _tied_at_the_end(g)
    rules.end_period(g)
    receiving = 1 - st.offense
    rules.new_series(g, receiving, 25, None)  # the return
    rules.touchdown(g, receiving, "Test 75 yd run")
    assert st.phase == TRY  # the other side still gets the ball
    rules.after_try(g, receiving)
    assert st.phase == KICKOFF and st.offense == receiving
    rules.new_series(g, 1 - receiving, 30, None)
    assert st.phase == SCRIMMAGE and st.offense == 1 - receiving
    # it answers with a field goal: still behind, and the game is over at the change
    rules.field_goal_made(g, 1 - receiving, "Test 40 yd FG")
    rules.new_series(g, receiving, 25, None)
    assert st.phase == END


def test_then_its_sudden_death(make_nfl: MakeNfl) -> None:
    g = Game(make_nfl())
    st = g.state
    _tied_at_the_end(g)
    rules.end_period(g)
    receiving = 1 - st.offense
    rules.new_series(g, receiving, 25, None)
    rules.field_goal_made(g, receiving, "Test 45 yd FG")
    assert st.phase == KICKOFF
    rules.new_series(g, 1 - receiving, 25, None)
    rules.field_goal_made(g, 1 - receiving, "Test 50 yd FG")  # level again: on it goes
    assert st.phase == KICKOFF
    rules.new_series(g, receiving, 25, None)
    rules.field_goal_made(g, receiving, "Test 30 yd FG")  # the next score wins
    assert st.phase == END and st.score[receiving] > st.score[1 - receiving]


def test_a_safety_on_the_first_possession_ends_it(make_nfl: MakeNfl) -> None:
    g = Game(make_nfl())
    st = g.state
    _tied_at_the_end(g)
    rules.end_period(g)
    kicking = st.offense
    rules.new_series(g, 1 - kicking, 5, None)
    rules.safety(g, 1 - kicking, "Test sack in the end zone")
    assert st.phase == END and st.score[kicking] == 19


def test_a_regular_season_game_can_end_level(make_nfl: MakeNfl) -> None:
    g = Game(make_nfl())
    st = g.state
    _tied_at_the_end(g)
    rules.end_period(g)
    rules.new_series(g, 1 - st.offense, 25, None)
    st.clock = 0.0
    rules.end_period(g)
    report = g.report()
    assert st.phase == END and report.tied and report.winner is None
    assert report.overtimes == 1 and report.to_json()["winner"] is None
    result = GameResult("a", "b", 17, 17, tie_allowed=True)
    assert result.tied and result.outcome("a") == "T"
    with pytest.raises(ValueError):
        GameResult("a", "b", 17, 17)  # a college game can't
    with pytest.raises(ValueError):
        _ = result.winner


def test_a_playoff_game_plays_on_until_a_winner(make_nfl: MakeNfl) -> None:
    g = Game(make_nfl(playoff=True))
    st = g.state
    _tied_at_the_end(g)
    rules.end_period(g)
    rules.new_series(g, 1 - st.offense, 25, None)
    offense = st.offense
    st.clock = 0.0
    rules.end_period(g)  # the 1st overtime period runs out level
    assert st.phase != END and (st.xt, st.period, st.clock) == (2, 6, 900.0)
    assert st.offense == offense  # the possession goes on
    for seed in range(8):
        g = Game(make_nfl(seed=300 + seed, playoff=True))
        _tied_at_the_end(g)
        rules.end_period(g)
        report = g.run()
        assert not report.tied and report.overtimes >= 1
        assert len(report.periods[0]) == 4 + report.overtimes
        assert sum(report.periods[1]) == report.score[1]


def test_whole_regular_season_games_end_tied_now_and_then(make_nfl: MakeNfl) -> None:
    ties = overtimes = 0
    for seed in range(40):
        g = Game(make_nfl(seed=seed))
        _tied_at_the_end(g)
        rules.end_period(g)
        report = g.run()
        overtimes += 1
        ties += report.tied
        assert len(report.periods[0]) == 5
    assert 0 < ties < overtimes / 2


# --- Determinism and the golden game ---------------------------------------------------------


def test_watched_instant_and_replayed_nfl_games_are_the_same(make_nfl: MakeNfl) -> None:
    setup = make_nfl(seed=12)
    instant = Game(setup).run()
    again = Game(setup).run()
    assert json.dumps(instant.to_json(), sort_keys=True) == \
        json.dumps(again.to_json(), sort_keys=True)
    traced = Game(setup)
    traced.tracing = True
    assert traced.run().to_json() == instant.to_json()
    live = LiveGame("t", setup)
    live.opening()
    plays: list[dict[str, Any]] = []
    for _ in range(3000):
        answer = live.handle({"type": "next"})
        plays.extend(m["play"] for m in answer if m["type"] == "play")
        if live.ended:
            break
    assert plays == [p.to_json() for p in instant.plays]
    assert Game.replay(setup, []).report().to_json() == instant.to_json()
    plan = {3: {"type": "offense", "play": "four-verts"},
            6: {"type": "defense", "coverage": "cover-1", "blitz": "mike"},
            14: {"type": "kickoff", "choice": "onside"},
            40: {"type": "timeout", "team": "home"}}
    g = Game(setup)
    while not g.done:
        command = plan.get(g.snaps)
        if command is not None:
            g.apply(command)
        g.snap()
    assert Game.replay(setup, g.commands).report().to_json() == g.report().to_json()


def test_the_leagues_dont_share_call_tables(make_nfl: MakeNfl,
                                           teams: dict[str, TeamInput]) -> None:
    """A college game is the same game before and after an NFL one, and so is an NFL game
    around a college one (the coordinators' cached call tables are each league's own)."""
    college = GameSetup(teams["georgia"], teams["kent-state"], "c-mix", 77, season=2026)
    nfl = make_nfl(NFL[2], NFL[3], seed=77)
    first_c = _hash(Game(college).run().to_json())
    first_n = _hash(Game(nfl).run().to_json())
    assert _hash(Game(college).run().to_json()) == first_c
    assert _hash(Game(nfl).run().to_json()) == first_n


def test_nfl_golden_game(make_nfl: MakeNfl) -> None:
    game = Game(make_nfl(GOLDEN_GAME["home"], GOLDEN_GAME["away"],  # type: ignore[arg-type]
                         seed=GOLDEN_GAME["seed"]))  # type: ignore[arg-type]
    report = game.run().to_json()
    found = {**GOLDEN_GAME, "score": [report["home"]["score"], report["away"]["score"]],
             "overtimes": report["overtimes"], "plays": len(report["plays"]),
             "plays_hash": _hash(report)}
    if os.environ.get("CFBCOACH_REFRESH_GOLDEN"):
        GOLDEN.write_text(json.dumps(found, indent=2) + "\n", encoding="utf-8")
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert found == expected, (
        "the NFL golden game changed: if that's intended, refresh it with "
        "CFBCOACH_REFRESH_GOLDEN=1 .venv/bin/pytest tests/engine/test_engine_nfl.py")
